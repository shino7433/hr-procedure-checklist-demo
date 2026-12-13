import csv
from collections import Counter
from pathlib import Path

import run_checklist

ROOT = Path(__file__).resolve().parents[1]


def test_sample_run_matches_documented_numbers(tmp_path):
    rc = run_checklist.main(["--as-of", "2027-01-15", "--out", str(tmp_path)])
    assert rc == 1   # 期限切れがあるので 1
    with (tmp_path / "checklist.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    c = Counter(r["状態"] for r in rows)
    assert len(rows) == 58
    assert c == {"期限切れ": 3, "要確認": 7, "急ぎ": 5, "未着手": 21, "済(遅れ)": 2, "済": 20}
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and "読めなかった行" in html and "<script" not in html
    md = (tmp_path / "monthly.md").read_text(encoding="utf-8")
    assert "2027年1月の手続き報告" in md and "来月(2月)が締めのもの" in md


def test_bad_as_of_returns_2(tmp_path):
    assert run_checklist.main(["--as-of", "2027-13-01", "--out", str(tmp_path)]) == 2


def test_names_are_escaped(tmp_path):
    ev = tmp_path / "e.csv"
    src = (ROOT / "samples/events.csv").read_text(encoding="utf-8").replace("佐藤 健太", "<b>佐藤</b>")
    ev.write_text(src, encoding="utf-8")
    run_checklist.main(["--as-of", "2027-01-15", "--events", str(ev), "--out", str(tmp_path)])
    assert "<b>佐藤</b>" not in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_broken_config_returns_2(tmp_path):
    import shutil
    rules = tmp_path / "rules"
    shutil.copytree(ROOT / "rules", rules)
    cfg = rules / "company.json"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace('"12-10"', '"02-30"'), encoding="utf-8")
    assert run_checklist.main(["--as-of", "2027-01-15", "--rules", str(rules), "--out", str(tmp_path / "o")]) == 2
    procs = rules / "procedures.csv"
    shutil.copy(ROOT / "rules/company.json", cfg)
    procs.write_text(procs.read_text(encoding="utf-8").replace("basis", "basis,extra", 1), encoding="utf-8")
    assert run_checklist.main(["--as-of", "2027-01-15", "--rules", str(rules), "--out", str(tmp_path / "o")]) == 2


def test_csv_cells_cannot_become_formulas(tmp_path):
    done = tmp_path / "d.csv"
    done.write_text("employee_id,procedure_id,done_date,memo\nE1001,J06,2027-01-08,=HYPERLINK(\"x\")\n", encoding="utf-8")
    run_checklist.main(["--as-of", "2027-01-15", "--done", str(done), "--out", str(tmp_path)])
    with (tmp_path / "checklist.csv").open(encoding="utf-8-sig") as f:
        memo = [r["メモ"] for r in csv.DictReader(f) if r["社員番号"] == "E1001" and r["手続き"].startswith("扶養控除")]
    assert memo == ["'=HYPERLINK(\"x\")"]
