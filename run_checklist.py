"""入退社の手続きチェック表を作る。

  python3 run_checklist.py --as-of 2027-01-15
  → out/checklist.csv・out/report.html・out/monthly.md
  終了コード 0 = 期限切れなし / 1 = 期限切れあり / 2 = 入力や表が壊れていて作れない
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from checklist.build import OVERDUE, build, read_done, read_events
from checklist.dates import Calendar, parse_date
from checklist.render import render_html, render_monthly, write_csv
from checklist.rules import Company, load_procedures

HERE = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--as-of", default=None, help="基準日 YYYY-MM-DD(省略時は今日)")
    ap.add_argument("--events", default=str(HERE / "samples/events.csv"))
    ap.add_argument("--done", default=str(HERE / "samples/done.csv"))
    ap.add_argument("--rules", default=str(HERE / "rules"))
    ap.add_argument("--out", default=str(HERE / "out"))
    a = ap.parse_args(argv)
    as_of = parse_date(a.as_of) if a.as_of else date.today()
    if as_of is None:
        print(f"基準日が読めません: {a.as_of!r}", file=sys.stderr)
        return 2
    rules = Path(a.rules)
    try:
        company = Company.load(rules / "company.json")
        cal = Calendar.load(rules / "holidays.csv", company.calendar_covers)
        procs = load_procedures(rules / "procedures.csv")
        emps, rejected = read_events(a.events)
        done = read_done(a.done)
        res = build(emps, rejected, procs, done, company, cal, as_of)
    except (ValueError, KeyError, IndexError, TypeError, OSError) as ex:
        print(f"作れません: {ex}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(res, out / "checklist.csv")
    (out / "report.html").write_text(render_html(res), encoding="utf-8")
    (out / "monthly.md").write_text(render_monthly(res), encoding="utf-8")
    overdue = sum(1 for it in res.items if it.status == OVERDUE)
    print(f"手続き {len(res.items)}件・期限切れ {overdue}件・読めなかった行 {len(res.rejected)}件・記録の注意 {len(res.warnings)}件 → {out}")
    return 1 if overdue else 0


if __name__ == "__main__":
    raise SystemExit(main())
