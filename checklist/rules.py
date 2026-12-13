"""手続きの表(rules/procedures.csv)と、対象かどうか・期限の決め方。

条件と期限は「コード名」で表から指す。中身はここに1か所だけ書く。
簡略化した見本のルールなので、実際の運用では社労士の確認を受けた表に差し替える。
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import calendar

from .dates import add_months, age_on, next_month_day, parse_date

YES, NO, CHECK = "対象", "対象外", "要確認"


@dataclass(frozen=True)
class Procedure:
    id: str
    event: str
    name: str
    to: str
    condition: str
    deadline: str
    holiday_extends: str   # 延びる = 期限が休みなら翌開庁日まで(法律で決まっているものだけ)/ 延びない
    basis: str


@dataclass(frozen=True)
class Company:
    name: str
    full_time_weekly_hours: float
    tokutei_tekiyo: bool
    pay_day: int
    year_end_cutoff: tuple[int, int]
    urgent_days: int
    calendar_covers: list[str]
    pay_month_offset: int = 0   # 0 = 当月の給与日に払う / 1 = 月末締め・翌月の給与日払い

    @classmethod
    def load(cls, path: str | Path) -> "Company":
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except UnicodeDecodeError:
            raise ValueError(f"{Path(path).name} が UTF-8 ではありません。UTF-8 で保存し直してください") from None
        try:
            mm, dd = (int(x) for x in str(raw["year_end_cutoff"]).split("-"))
            date(2001, mm, dd)
        except ValueError:
            raise ValueError(f"year_end_cutoff は実在する MM-DD にしてください: {raw.get('year_end_cutoff')!r}") from None
        if not 1 <= int(raw["pay_day"]) <= 28:
            raise ValueError("pay_day は 1〜28 の日にしてください(月末払いは別の扱いが要る)")
        if int(raw["urgent_days"]) < 0:
            raise ValueError("urgent_days は 0 以上にしてください")
        offset = int(raw.get("pay_month_offset", 0))
        if offset not in (0, 1):
            raise ValueError("pay_month_offset は 0(当月払い)か 1(翌月払い)です")
        covers = raw["calendar_covers"]
        if not (isinstance(covers, list) and len(covers) == 2 and all(parse_date(str(x)) for x in covers)
                and parse_date(str(covers[0])) <= parse_date(str(covers[1]))):
            raise ValueError("calendar_covers は [始まり, 終わり] の2つの日付(始まり ≤ 終わり)にしてください")
        if float(raw["full_time_weekly_hours"]) <= 0:
            raise ValueError("full_time_weekly_hours は正の数にしてください")
        return cls(raw["name"], float(raw["full_time_weekly_hours"]), bool(raw["tokutei_tekiyo"]),
                   int(raw["pay_day"]), (mm, dd), int(raw["urgent_days"]), list(covers), offset)


@dataclass(frozen=True)
class Employee:
    """1件の入社または退職。読み取りと検査を通ったものだけがここに来る。"""
    employee_id: str
    name: str
    event: str
    event_date: date
    birth_date: date
    employment_type: str
    weekly_hours: float
    contract_months: int | None  # None = 期間の定めなし
    dependents: str          # あり / なし / ""(空欄)
    prior_job_this_year: str
    shaho_enrolled: str      # 加入 / 未加入(退職のみ)
    koyo_enrolled: str
    separation_notice: str   # 希望 / 不要 / ""
    resident_tax: str        # 特別徴収 / 普通徴収


def load_procedures(path: str | Path) -> list[Procedure]:
    cols = ["id", "event", "name", "to", "condition", "deadline", "holiday_extends", "basis"]
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != cols:
                raise ValueError(f"手続きの表の列は {','.join(cols)} の順にしてください(今: {reader.fieldnames})")
            procs = [Procedure(**{k: (row.get(k) or "").strip() for k in cols}) for row in reader]
    except UnicodeDecodeError:
        raise ValueError("手続きの表が UTF-8 ではありません。UTF-8 で保存し直してください") from None
    ids = [p.id for p in procs]
    if len(ids) != len(set(ids)):
        raise ValueError("手続きの表に同じ id が2回あります")
    for p in procs:
        if p.event not in ("入社", "退職"):
            raise ValueError(f"{p.id}: event は 入社 か 退職 です({p.event!r})")
        if p.condition not in CONDITIONS:
            raise ValueError(f"{p.id}: 条件 {p.condition!r} はコードにありません")
        if p.deadline not in DEADLINES:
            raise ValueError(f"{p.id}: 期限 {p.deadline!r} はコードにありません")
        if p.holiday_extends not in ("延びる", "延びない"):
            raise ValueError(f"{p.id}: holiday_extends は 延びる か 延びない です({p.holiday_extends!r})")
    return procs


# ---- 対象かどうか ---------------------------------------------------------

def _shaho(e: Employee, c: Company) -> tuple[str, str]:
    """入社時に健康保険・厚生年金に入るか。まず時間で対象外を落とし、そのあと契約期間と年齢を見る。"""
    reasons: list[str] = []
    if e.weekly_hours >= c.full_time_weekly_hours * 0.75:
        pass
    elif e.weekly_hours >= 20 and c.tokutei_tekiyo:
        reasons.append(f"週{e.weekly_hours:g}時間: 短時間の加入の条件(月額8.8万円以上・学生でない 等。改正で変わる)を確かめる")
    else:
        return NO, ""
    if e.contract_months is not None and e.contract_months <= 2:
        reasons.append("2か月以内の契約: 更新の見込みがあれば最初から加入。契約書の更新の記載を確かめる")
    age = age_on(e.birth_date, e.event_date)
    if age >= 70:
        reasons.append(f"{age}歳: 70歳以上は厚生年金に入らない(75歳以上は健康保険も)。届の中身を確かめる")
    return (CHECK, " / ".join(reasons)) if reasons else (YES, "")


def _koyo(e: Employee, c: Company) -> tuple[str, str]:
    """入社時に雇用保険に入るか(週20時間以上・31日以上の見込み)。"""
    if e.weekly_hours < 20:
        return NO, ""
    if e.contract_months is not None and e.contract_months < 2:
        return CHECK, "1か月の契約: 31日以上働く見込み(更新の可能性の記載)があるかを確かめる"
    return YES, ""


def c_all(e, c):
    return YES, ""


def c_shaho(e, c):
    return _shaho(e, c)


def c_shaho_dependents(e, c):
    s, why = _shaho(e, c)
    if s == NO:
        return NO, ""
    if e.dependents == "":
        return CHECK, "扶養の有無が空欄"
    if e.dependents == "なし":
        return NO, ""
    return s, why


def c_koyo(e, c):
    return _koyo(e, c)


def c_prior_job(e, c):
    if e.prior_job_this_year == "":
        return CHECK, "前職の有無が空欄(その年に前職があれば源泉徴収票を回収する)"
    if e.prior_job_this_year != "あり":
        return NO, ""
    mm, dd = c.year_end_cutoff
    cutoff = date(e.event_date.year, mm, dd)
    if e.event_date > cutoff:
        return CHECK, "年末調整の締めの後の入社: 前職分を含めて年末調整するか、本人の確定申告にするかを決める"
    return YES, ""


def c_shaho_enrolled(e, c):
    return (YES, "") if e.shaho_enrolled == "加入" else (NO, "")


def c_koyo_enrolled(e, c):
    return (YES, "") if e.koyo_enrolled == "加入" else (NO, "")


def c_separation_notice(e, c):
    if e.koyo_enrolled != "加入":
        return NO, ""
    age = age_on(e.birth_date, e.event_date)
    if age >= 59:
        return YES, f"退職日に{age}歳: 59歳以上なので本人の希望にかかわらず出す"
    if e.separation_notice == "希望":
        return YES, ""
    if e.separation_notice == "不要":
        return NO, ""
    return CHECK, "離職票が要るか本人に確かめる(希望の欄が空欄)"


def c_special_collection(e, c):
    return (YES, "") if e.resident_tax == "特別徴収" else (NO, "")


CONDITIONS = {
    "all": c_all,
    "shaho": c_shaho,
    "shaho_dependents": c_shaho_dependents,
    "koyo": c_koyo,
    "prior_job": c_prior_job,
    "shaho_enrolled": c_shaho_enrolled,
    "koyo_enrolled": c_koyo_enrolled,
    "separation_notice": c_separation_notice,
    "special_collection": c_special_collection,
}

# ---- 期限 ------------------------------------------------------------------
# 数え方に解釈の幅があるものは、早い方(遅れない方)に倒す。

def first_payday(d: date, pay_day: int, offset: int = 0) -> date:
    """入社日 d のあとに来る最初の給与日。入社日と同じ日の給与は数えない。翌月払いなら1か月後ろへ。"""
    if offset == 1:   # 月末締め・翌月の給与日払い: その月のどの日に入っても、最初は翌月の給与日
        return next_month_day(d, pay_day)
    return d.replace(day=pay_day) if d.day < pay_day else next_month_day(d, pay_day)


def one_month_from(d: date) -> date:
    """d を1日目に数えて1か月(民法143条): 翌月の同じ日の前日。翌月に同じ日が無ければ翌月の末日。"""
    y, m = (d.year + (d.month // 12), d.month % 12 + 1)
    last = calendar.monthrange(y, m)[1]
    if d.day > last:
        return date(y, m, last)
    return date(y, m, d.day) - timedelta(days=1)


DEADLINES = {
    # 入社日まで
    "by_event": lambda e, c: e.event_date,
    # 入社日を1日目として5日目
    "event_plus_4": lambda e, c: e.event_date + timedelta(days=4),
    # 資格を失った日(退職日の翌日)を1日目として5日目
    "loss_plus_4": lambda e, c: e.event_date + timedelta(days=1 + 4),
    # 退職日の翌日を1日目として10日目
    "retire_plus_10": lambda e, c: e.event_date + timedelta(days=10),
    "next_month_10": lambda e, c: next_month_day(e.event_date, 10),
    "before_first_payday": lambda e, c: first_payday(e.event_date, c.pay_day, c.pay_month_offset) - timedelta(days=1),
    # 年末調整の締めまで。締めの後の入社は「すぐ決める」ので入社日を期限にする
    "year_end_cutoff": lambda e, c: max(date(e.event_date.year, *c.year_end_cutoff), e.event_date),
    # 退職の日「以後」1か月 = 退職日を1日目に数える
    "plus_1_month": lambda e, c: one_month_from(e.event_date),
}
