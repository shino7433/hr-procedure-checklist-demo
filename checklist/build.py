"""入退社の一覧と済みの記録から、手続きごとの期限と状態を作る。"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .dates import Calendar, parse_date, with_weekday
from .rules import CHECK, CONDITIONS, DEADLINES, NO, Company, Employee, Procedure

# 状態(並べる順 = 急ぐ順)
OVERDUE, REVIEW, URGENT, TODO, DONE_LATE, DONE = "期限切れ", "要確認", "急ぎ", "未着手", "済(遅れ)", "済"
STATUS_ORDER = [OVERDUE, REVIEW, URGENT, TODO, DONE_LATE, DONE]

EVENT_COLUMNS = ["employee_id", "name", "event", "date", "birth_date", "employment_type", "weekly_hours",
                 "contract_months", "dependents", "prior_job_this_year", "shaho_enrolled", "koyo_enrolled",
                 "separation_notice", "resident_tax"]
_CHOICES = {
    "dependents": ("あり", "なし", ""),
    "prior_job_this_year": ("あり", "なし", ""),
    "shaho_enrolled": ("加入", "未加入", ""),
    "koyo_enrolled": ("加入", "未加入", ""),
    "separation_notice": ("希望", "不要", ""),
    "resident_tax": ("特別徴収", "普通徴収", ""),
}
_LEAVE_REQUIRED = {"shaho_enrolled": "社会保険の加入", "koyo_enrolled": "雇用保険の加入",
                   "resident_tax": "住民税の徴収方法"}


@dataclass
class Item:
    employee: Employee
    procedure: Procedure
    deadline: date               # 表の決め方で数えた期限(休日で延ばす前)
    internal_deadline: date      # 社内の締め: 期限が休みなら前の営業日
    legal_deadline: date         # 役所への届は、期限が休みなら翌開庁日まで延びる。本人へ渡すものは延ばさない
    status: str
    done_date: date | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class Rejected:
    """読めなかった行。手続きを1つも作らずに人へ回す。"""
    line: int
    employee_id: str
    name: str
    reasons: list[str]


@dataclass
class Result:
    as_of: date
    company: Company
    items: list[Item]
    rejected: list[Rejected]
    warnings: list[str]


def _due_text(deadline: date, legal: date) -> str:
    """延びた届なら翌開庁日を、それ以外は期限そのものを書く。"""
    if legal != deadline:
        return f"届の期限は {with_weekday(legal)}(期限が休みなので翌開庁日)"
    return f"期限は {with_weekday(deadline)}"


def read_events(path: str | Path) -> tuple[list[Employee], list[Rejected]]:
    emps: list[Employee] = []
    rejected: list[Rejected] = []
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            missing = [c for c in EVENT_COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise ValueError(f"入退社の一覧に列がありません: {', '.join(missing)}")
            rows = list(reader)
    except UnicodeDecodeError:
        raise ValueError("入退社の一覧が UTF-8 ではありません。Excel なら「CSV UTF-8」で保存し直してください") from None
    counts: dict[tuple[str, str], int] = {}
    for row in rows:
        k = ((row.get("employee_id") or "").strip(), (row.get("event") or "").strip())
        counts[k] = counts.get(k, 0) + 1
    for n, row in enumerate(rows, start=2):
        r = {k: (row.get(k) or "").strip() for k in EVENT_COLUMNS}
        reasons: list[str] = []
        for col, label in (("employee_id", "社員番号"), ("name", "氏名"), ("event", "入社/退職"),
                           ("date", "日付"), ("birth_date", "生年月日"), ("weekly_hours", "週の所定労働時間")):
            if not r[col]:
                reasons.append(f"{label}が空欄")
        if r["event"] and r["event"] not in ("入社", "退職"):
            reasons.append(f"入社/退職の欄が読めない: {r['event']!r}")
        ev = parse_date(r["date"])
        if r["date"] and ev is None:
            reasons.append(f"日付が読めない(存在しない日付か書き方の違い): {r['date']!r}")
        birth = parse_date(r["birth_date"])
        if r["birth_date"] and birth is None:
            reasons.append(f"生年月日が読めない: {r['birth_date']!r}")
        if birth and ev and birth >= ev:
            reasons.append("生年月日が入社/退職日より後")
        hours = None
        if r["weekly_hours"]:
            try:
                hours = float(r["weekly_hours"])
                if not 0 < hours <= 60:
                    reasons.append(f"週の所定労働時間がありえない値: {r['weekly_hours']}")
            except ValueError:
                reasons.append(f"週の所定労働時間を数字で書いていない: {r['weekly_hours']!r}")
        months = None
        if r["contract_months"]:
            if r["contract_months"].isdigit() and int(r["contract_months"]) > 0:
                months = int(r["contract_months"])
            else:
                reasons.append(f"契約の月数が読めない: {r['contract_months']!r}")
        for col, ok in _CHOICES.items():
            if r[col] not in ok:
                reasons.append(f"{col} の値が選択肢にない: {r[col]!r}")
        if r["event"] == "退職":
            for col, label in _LEAVE_REQUIRED.items():
                if not r[col]:
                    reasons.append(f"退職なのに{label}が空欄")
        if r["employee_id"] and counts[(r["employee_id"], r["event"])] > 1:
            reasons.append(f"同じ社員の{r['event']}が{counts[(r['employee_id'], r['event'])]}行ある(どれが正しいか決められないので全部回す)")
        if reasons:
            rejected.append(Rejected(n, r["employee_id"], r["name"], reasons))
            continue
        emps.append(Employee(r["employee_id"], r["name"], r["event"], ev, birth, r["employment_type"],
                             hours, months, r["dependents"], r["prior_job_this_year"], r["shaho_enrolled"],
                             r["koyo_enrolled"], r["separation_notice"], r["resident_tax"]))
    return emps, rejected


def read_done(path: str | Path) -> list[dict]:
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            return [{k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]
    except UnicodeDecodeError:
        raise ValueError("済みの記録が UTF-8 ではありません。Excel なら「CSV UTF-8」で保存し直してください") from None


def build(employees: list[Employee], rejected: list[Rejected], procedures: list[Procedure],
          done_rows: list[dict], company: Company, cal: Calendar, as_of: date) -> Result:
    warnings: list[str] = []
    by_id = {p.id: p for p in procedures}
    known = {e.employee_id for e in employees} | {r.employee_id for r in rejected}

    done: dict[tuple[str, str], tuple[date, str]] = {}
    for i, d in enumerate(done_rows, start=2):
        eid, pid, dd = d.get("employee_id", ""), d.get("procedure_id", ""), d.get("done_date", "")
        where = f"済みの記録 {i}行目({eid} {pid})"
        if pid not in by_id:
            warnings.append(f"{where}: 手続きの表に無い id")
            continue
        if eid not in known:
            warnings.append(f"{where}: 入退社の一覧に無い社員")
            continue
        day = parse_date(dd)
        if day is None:
            warnings.append(f"{where}: 済んだ日が読めない {dd!r}")
            continue
        if day > as_of:
            warnings.append(f"{where}: 済んだ日 {day} が基準日より後。済みとして数えない")
            continue
        if (eid, pid) in done:
            warnings.append(f"{where}: 同じ手続きの記録が2行ある。早い方を使う")
            day = min(day, done[(eid, pid)][0])
        done[(eid, pid)] = (day, d.get("memo", ""))

    items: list[Item] = []
    used: set[tuple[str, str]] = set()
    for e in employees:
        for p in procedures:
            if p.event != e.event:
                continue
            verdict, why = CONDITIONS[p.condition](e, company)
            key = (e.employee_id, p.id)
            if verdict == NO:
                continue
            used.add(key)
            dl = DEADLINES[p.deadline](e, company)
            internal = cal.on_or_before(dl)
            legal = cal.on_or_after(dl) if p.holiday_extends == "延びる" else dl
            if not (cal.covers(dl) and cal.covers(internal) and cal.covers(legal)):
                warnings.append(f"{e.employee_id} {p.name}: 期限 {dl} の前後が休日表の範囲の外。休日は土日だけで計算した")
            notes = [why] if why else []
            d = done.get(key)
            if d:
                day, memo = d
                status = DONE if day <= legal else DONE_LATE
                if memo:
                    notes.append(memo)
            elif verdict == CHECK:
                status = REVIEW
                if as_of > internal:
                    notes.append("期限を過ぎています。確かめたらすぐ出す" if as_of > legal
                                 else f"社内の締めを過ぎています({_due_text(dl, legal)})")
            elif as_of > legal:
                status = OVERDUE
            elif as_of > internal:
                status = URGENT
                notes.append(f"社内の締めを過ぎています。{_due_text(dl, legal)}")
            elif (internal - as_of).days <= company.urgent_days:
                status = URGENT
            else:
                status = TODO
            items.append(Item(e, p, dl, internal, legal, status, d[0] if d else None, notes))

    for (eid, pid), (day, memo) in sorted(done.items()):
        if (eid, pid) not in used and eid in {e.employee_id for e in employees}:
            warnings.append(f"{eid} {by_id[pid].name}: 対象外の手続きに済みの記録がある"
                            + (f"(メモ: {memo})" if memo else ""))

    items.sort(key=lambda it: (STATUS_ORDER.index(it.status), it.internal_deadline, it.employee.employee_id))
    return Result(as_of, company, items, rejected, warnings)
