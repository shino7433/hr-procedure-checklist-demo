"""出力: 一覧の CSV・スマホで読める HTML 1枚・月次報告(Markdown)。"""
from __future__ import annotations

import csv
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from .build import DONE, DONE_LATE, OVERDUE, REVIEW, STATUS_ORDER, TODO, URGENT, Item, Result
from .dates import add_months, with_weekday

CSV_COLUMNS = ["状態", "社内の締め", "期限", "届の期限(延びる手続きだけ休日なら翌開庁日)", "社員番号", "氏名", "入社/退職", "入社/退職日", "手続き",
               "提出先・渡す相手", "済んだ日", "メモ", "根拠"]


def _cell(v: str) -> str:
    """表計算ソフトで数式として動かないように、= + - @ などで始まる文字は ' を付ける。"""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def write_csv(res: Result, path: str | Path) -> None:
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(CSV_COLUMNS)
        for it in res.items:
            e, p = it.employee, it.procedure
            wr.writerow([it.status, it.internal_deadline.isoformat(), it.deadline.isoformat(),
                         it.legal_deadline.isoformat(), _cell(e.employee_id), _cell(e.name), e.event,
                         e.event_date.isoformat(), _cell(p.name), _cell(p.to),
                         it.done_date.isoformat() if it.done_date else "", _cell(" / ".join(it.notes)), _cell(p.basis)])


_CLS = {OVERDUE: "overdue", REVIEW: "review", URGENT: "urgent", TODO: "todo", DONE_LATE: "late", DONE: "done"}

_CSS = """
:root{--ink:#1d232a;--sub:#5b6570;--line:#e3e7eb;--bg:#f6f7f9;--overdue:#b42318;--review:#b54708;
--urgent:#9a6700;--todo:#475467;--late:#7a5af8;--done:#067647}
*{box-sizing:border-box}body{margin:0;font:15px/1.6 -apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP",sans-serif;
color:var(--ink);background:var(--bg)}main{max-width:880px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:8px 0 2px}.meta{color:var(--sub);font-size:13px;margin:0 0 16px}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:20px}
.tile{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.tile b{display:block;font-size:24px;line-height:1.2}.tile span{font-size:12px;color:var(--sub)}
h2{font-size:16px;margin:24px 0 8px;display:flex;gap:8px;align-items:center}
.item{background:#fff;border:1px solid var(--line);border-left:4px solid var(--c);border-radius:8px;
padding:10px 12px;margin-bottom:8px}.item .top{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}
.item .top>div{min-width:0;overflow-wrap:anywhere}.item .proc{font-weight:600}.item .who{color:var(--sub);font-size:13px}.item .due{font-variant-numeric:tabular-nums;white-space:nowrap}
.item .notes{margin:6px 0 0;padding-left:18px;font-size:13px}.tag{font-size:12px;color:#fff;background:var(--c);
border-radius:999px;padding:1px 8px}.small{font-size:12px;color:var(--sub)}
.overdue{--c:var(--overdue)}.review{--c:var(--review)}.urgent{--c:var(--urgent)}.todo{--c:var(--todo)}
.late{--c:var(--late)}.done{--c:var(--done)}
.box{background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px 12px}.box li{margin:2px 0}
details summary{cursor:pointer;color:var(--sub)}footer{margin:28px 0 8px;font-size:12px;color:var(--sub)}
@media (min-width:640px){.tiles{grid-template-columns:repeat(6,1fr)}}
"""


def _item_html(it: Item) -> str:
    e, p = it.employee, it.procedure
    if it.legal_deadline != it.deadline:
        sub = f"期限 {with_weekday(it.deadline)}は休み → 届は {with_weekday(it.legal_deadline)}まで"
    elif it.internal_deadline != it.deadline:
        sub = f"期限 {with_weekday(it.deadline)}(休み)"
    else:
        sub = ""
    if it.done_date:
        due = f"済 {with_weekday(it.done_date)}"
        sub = sub or f"期限 {with_weekday(it.deadline)}"
    else:
        due = f"締め {with_weekday(it.internal_deadline)}"
    if sub:
        due += f'<br><span class="small">{escape(sub)}</span>'
    notes = "".join(f"<li>{escape(n)}</li>" for n in it.notes)
    return (f'<div class="item {_CLS[it.status]}"><div class="top"><div><div class="proc">{escape(p.name)}</div>'
            f'<div class="who">{escape(e.employee_id)} {escape(e.name)}・{escape(e.event)} {with_weekday(e.event_date)}'
            f'・{escape(p.to)}</div></div><div class="due">{due}</div></div>'
            + (f'<ul class="notes">{notes}</ul>' if notes else "")
            + f'<div class="small">根拠: {escape(p.basis)}</div></div>')


def render_html(res: Result) -> str:
    counts = Counter(it.status for it in res.items)
    tiles = "".join(f'<div class="tile {_CLS[s]}"><b style="color:var(--c)">{counts.get(s, 0)}</b><span>{s}</span></div>'
                    for s in STATUS_ORDER)
    sections = []
    for s in STATUS_ORDER:
        its = [it for it in res.items if it.status == s]
        if not its:
            continue
        body = "".join(_item_html(it) for it in its)
        if s in (DONE, DONE_LATE):
            body = f"<details><summary>{len(its)}件を表示</summary>{body}</details>"
        sections.append(f'<h2 class="{_CLS[s]}"><span class="tag">{s}</span>{len(its)}件</h2>{body}')
    if res.rejected:
        lis = "".join(f"<li><b>{escape(r.employee_id or '(社員番号なし)')} {escape(r.name)}</b>(入退社の一覧 {r.line}行目): "
                      f"{escape('/'.join(r.reasons))}</li>" for r in res.rejected)
        sections.append(f'<h2 class="review"><span class="tag">読めなかった行</span>{len(res.rejected)}件</h2>'
                        f'<div class="box"><p class="small">この行の人は手続きを1つも作っていません。元の一覧を直してもう一度流してください。</p><ul>{lis}</ul></div>')
    if res.warnings:
        lis = "".join(f"<li>{escape(w)}</li>" for w in res.warnings)
        sections.append(f'<h2 class="todo"><span class="tag">記録の注意</span>{len(res.warnings)}件</h2><div class="box"><ul>{lis}</ul></div>')
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>入退社の手続きチェック表 — {escape(res.company.name)}</title><style>{_CSS}</style></head>
<body><main>
<h1>入退社の手続きチェック表</h1>
<p class="meta">{escape(res.company.name)}(架空)・基準日 {with_weekday(res.as_of)}・「締め」= 社内の締め(期限が休みなら前の営業日)・遅れの判定は届の期限(法律で延びる届は休みなら翌開庁日)</p>
<div class="tiles">{tiles}</div>
{''.join(sections)}
<footer>登場する会社・社員はすべて架空です。手続きの条件と期限は簡略化した見本で、実際の運用では社労士の確認を受けた表に差し替えます。</footer>
</main></body></html>
"""


def render_monthly(res: Result) -> str:
    """基準日の月の報告(保守の契約先へ毎月出す1枚の見本)。"""
    m0 = res.as_of.replace(day=1)
    m1 = add_months(m0, 1)
    m2 = add_months(m0, 2)
    # 月の振り分けは、表に出す日付(社内の締め)でする
    this = [it for it in res.items if m0 <= it.internal_deadline < m1]
    nxt = [it for it in res.items if m1 <= it.internal_deadline < m2 and it.status not in (DONE, DONE_LATE)]
    c = Counter(it.status for it in this)
    lines = [f"# {m0.year}年{m0.month}月の手続き報告({res.company.name} 様)", "",
             f"基準日 {with_weekday(res.as_of)} 時点", "",
             f"- 今月が締めの手続き: {len(this)}件",
             f"  - 期限内に済み: {c.get(DONE, 0)}件 / 遅れて済み: {c.get(DONE_LATE, 0)}件",
             f"  - 期限切れ: {c.get(OVERDUE, 0)}件 / 急ぎ: {c.get(URGENT, 0)}件 / 未着手: {c.get(TODO, 0)}件 / 要確認: {c.get(REVIEW, 0)}件",
             f"- 読めなかった行: {len(res.rejected)}件 / 記録の注意: {len(res.warnings)}件", ""]
    open_now = [it for it in res.items if it.status in (OVERDUE, URGENT, REVIEW)]
    if open_now:
        lines += ["## いま手を打つもの", ""]
        for it in open_now:
            note = f"({it.notes[0]})" if it.notes else ""
            lines.append(f"- [{it.status}] {it.internal_deadline.isoformat()} {it.employee.name} — {it.procedure.name}{note}")
        lines.append("")
    if nxt:
        lines += [f"## 来月({m1.month}月)が締めのもの", ""]
        for it in nxt:
            lines.append(f"- {it.internal_deadline.isoformat()} {it.employee.name} — {it.procedure.name}")
        lines.append("")
    return "\n".join(lines)
