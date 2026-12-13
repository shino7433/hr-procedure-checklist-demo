import csv
from datetime import date
from pathlib import Path

import pytest

from checklist.build import DONE, DONE_LATE, OVERDUE, REVIEW, TODO, URGENT, build, read_events
from checklist.dates import Calendar
from checklist.rules import Company, load_procedures

ROOT = Path(__file__).resolve().parents[1]
CO = Company.load(ROOT / "rules/company.json")
CAL = Calendar.load(ROOT / "rules/holidays.csv", CO.calendar_covers)
PROCS = load_procedures(ROOT / "rules/procedures.csv")
HEADER = ("employee_id,name,event,date,birth_date,employment_type,weekly_hours,contract_months,dependents,"
          "prior_job_this_year,shaho_enrolled,koyo_enrolled,separation_notice,resident_tax\n")


def events(tmp_path, *rows):
    p = tmp_path / "events.csv"
    p.write_text(HEADER + "".join(r + "\n" for r in rows), encoding="utf-8")
    return read_events(p)


def run(tmp_path, rows, done=(), as_of=date(2027, 1, 15)):
    emps, rej = events(tmp_path, *rows)
    return build(emps, rej, PROCS, list(done), CO, CAL, as_of)


def status(res, pid):
    return next(it.status for it in res.items if it.procedure.id == pid)


HIRE = "E1,佐藤 太郎,入社,{d},1990-01-01,正社員,40,,なし,なし,,,,"


def test_statuses_by_deadline_and_done(tmp_path):
    # 入社 1/12 → 資格取得届の期限 1/16(土)→ 社内の締め 1/15(金)= 基準日 → 急ぎ
    res = run(tmp_path, [HIRE.format(d="2027-01-12")])
    assert status(res, "J03") == URGENT
    assert status(res, "J05") == TODO          # 2/10
    # 入社 1/4 → 1/8 が期限 → 期限切れ
    res = run(tmp_path, [HIRE.format(d="2027-01-04")])
    assert status(res, "J03") == OVERDUE
    done = [{"employee_id": "E1", "procedure_id": "J03", "done_date": "2027-01-08", "memo": ""},
            {"employee_id": "E1", "procedure_id": "J02", "done_date": "2027-01-09", "memo": ""}]
    res = run(tmp_path, [HIRE.format(d="2027-01-04")], done)
    assert status(res, "J03") == DONE
    assert status(res, "J02") == DONE_LATE


def test_future_done_is_not_counted(tmp_path):
    done = [{"employee_id": "E1", "procedure_id": "J01", "done_date": "2027-01-20", "memo": ""}]
    res = run(tmp_path, [HIRE.format(d="2027-01-13")], done)
    assert status(res, "J01") == OVERDUE
    assert any("基準日より後" in w for w in res.warnings)


def test_done_for_not_applicable_or_unknown_is_warned(tmp_path):
    part = "E2,伊藤 一,入社,2027-01-06,2001-01-01,パート,15,6,なし,なし,,,,"
    done = [{"employee_id": "E2", "procedure_id": "J05", "done_date": "2027-01-08", "memo": ""},
            {"employee_id": "E9", "procedure_id": "J01", "done_date": "2027-01-08", "memo": ""},
            {"employee_id": "E2", "procedure_id": "X99", "done_date": "2027-01-08", "memo": ""}]
    res = run(tmp_path, [part], done)
    assert not any(it.procedure.id == "J05" for it in res.items)
    joined = "\n".join(res.warnings)
    assert "対象外の手続き" in joined and "一覧に無い社員" in joined and "表に無い id" in joined


def test_review_past_deadline_gets_note(tmp_path):
    old = "E3,山本 一,入社,2027-01-05,1956-03-02,契約社員,40,12,なし,なし,,,,"
    res = run(tmp_path, [old])
    it = next(i for i in res.items if i.procedure.id == "J03")
    assert it.status == REVIEW and any("期限を過ぎて" in n for n in it.notes)


@pytest.mark.parametrize("row,needle", [
    ("E4,小松 亮,入社,2027-02-30,1993-05-05,正社員,40,,なし,なし,,,,", "日付が読めない"),
    ("E5,木村 舞,入社,2027-01-19,1997-08-08,パート,週4日,,なし,なし,,,,", "数字で書いていない"),
    ("E6,,入社,2027-01-19,1997-08-08,パート,20,,なし,なし,,,,", "氏名が空欄"),
    ("E7,林 一,退職,2027-01-19,1997-08-08,正社員,40,,,,,加入,,普通徴収", "社会保険の加入が空欄"),
    ("E8,森 一,入社,2027-01-19,1997-08-08,正社員,40,,たぶん,なし,,,,", "選択肢にない"),
    ("E9,林 二,入社,2027-01-19,2028-01-01,正社員,40,,なし,なし,,,,", "生年月日が入社/退職日より後"),
])
def test_unreadable_rows_are_rejected_whole(tmp_path, row, needle):
    emps, rej = events(tmp_path, row)
    assert emps == [] and len(rej) == 1
    assert any(needle in r for r in rej[0].reasons)


def test_duplicate_event_rejects_every_row(tmp_path):
    emps, rej = events(tmp_path, HIRE.format(d="2027-01-04"), HIRE.format(d="2027-01-05"))
    assert emps == [] and len(rej) == 2 and all("2行ある" in r.reasons[0] for r in rej)


def test_filing_deadline_on_holiday_extends_for_offices_only(tmp_path):
    # 退職 12/31 → 雇用保険の喪失届 1/10(日)→ 1/11 は祝日 → 届の期限 1/12(火)。社内の締め 1/8(金)
    leave = "E2,林 一,退職,2026-12-31,1980-01-01,正社員,40,,,,加入,加入,不要,特別徴収"
    res = run(tmp_path, [leave], as_of=date(2027, 1, 11))
    it = next(i for i in res.items if i.procedure.id == "T02")
    assert (it.internal_deadline, it.legal_deadline) == (date(2027, 1, 8), date(2027, 1, 12))
    assert it.status == URGENT and any("届の期限は 2027-01-12(火)" in n for n in it.notes)
    done = [{"employee_id": "E2", "procedure_id": "T02", "done_date": "2027-01-12", "memo": ""}]
    res = run(tmp_path, [leave], done, as_of=date(2027, 1, 13))
    assert status(res, "T02") == DONE   # 翌開庁日に出したので遅れではない
    # 本人へ渡す源泉徴収票(1/30 土)は延ばさない
    it = next(i for i in res.items if i.procedure.id == "T04")
    assert it.legal_deadline == it.deadline == date(2027, 1, 30)


def test_shift_jis_input_gives_a_readable_error(tmp_path):
    p = tmp_path / "sjis.csv"
    p.write_bytes((HEADER + HIRE.format(d="2027-01-04") + "\n").encode("cp932"))
    with pytest.raises(ValueError, match="UTF-8"):
        read_events(p)


def test_out_of_calendar_deadline_warns(tmp_path):
    res = run(tmp_path, [HIRE.format(d="2027-12-20")], as_of=date(2027, 12, 20))
    assert any("休日表の範囲の外" in w for w in res.warnings)


def test_broken_procedure_table_stops(tmp_path):
    bad = tmp_path / "p.csv"
    bad.write_text("id,event,name,to,condition,deadline,holiday_extends,basis\nZ1,入社,x,y,nope,by_event,延びない,z\n", encoding="utf-8")
    with pytest.raises(ValueError, match="条件"):
        load_procedures(bad)


def test_due_date_type_filing_is_not_extended(tmp_path):
    # 入社 12/14 → 雇用保険の取得届は 1/10(日)。期日なので延ばさない → 1/11 に出したら遅れ
    hire = "E3,森 二,入社,2026-12-14,1990-01-01,正社員,40,,なし,なし,,,,"
    done = [{"employee_id": "E3", "procedure_id": "J05", "done_date": "2027-01-11", "memo": ""}]
    res = run(tmp_path, [hire], done, as_of=date(2027, 1, 15))
    it = next(i for i in res.items if i.procedure.id == "J05")
    assert it.legal_deadline == it.deadline == date(2027, 1, 10) and it.status == DONE_LATE


def test_extended_deadline_outside_calendar_warns(tmp_path):
    # 退職 12/19 → 雇用保険の喪失届 12/29(年末の休日)→ 翌開庁日は表の外(2028年)
    leave = "E4,林 三,退職,2027-12-19,1980-01-01,正社員,40,,,,加入,加入,不要,普通徴収"
    res = run(tmp_path, [leave], as_of=date(2027, 12, 20))
    assert any("雇用保険 被保険者資格喪失届" in w and "範囲の外" in w for w in res.warnings)


@pytest.mark.parametrize("name,content,needle", [
    ("holidays.csv", "\ufeffdate,name\n2027-01-01,元日\n", None),
    ("holidays.csv", "day,name\n2027-01-01,元日\n", "date,name"),
])
def test_holiday_table_bom_and_columns(tmp_path, name, content, needle):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    if needle is None:
        assert date(2027, 1, 1) in Calendar.load(p, ["2027-01-01", "2027-12-31"]).holidays
    else:
        with pytest.raises(ValueError, match=needle):
            Calendar.load(p, ["2027-01-01", "2027-12-31"])


def test_procedure_table_in_shift_jis_gives_japanese_error(tmp_path):
    p = tmp_path / "p.csv"
    p.write_bytes((ROOT / "rules/procedures.csv").read_text(encoding="utf-8").encode("cp932"))
    with pytest.raises(ValueError, match="UTF-8"):
        load_procedures(p)


def test_not_extended_item_note_shows_plain_deadline(tmp_path):
    # 1/4 入社 → 扶養控除等申告書は 1/24(日)・本人から回収なので延びない。基準日 1/23(土)は社内の締め 1/22 の後
    res = run(tmp_path, [HIRE.format(d="2027-01-04")], as_of=date(2027, 1, 23))
    it = next(i for i in res.items if i.procedure.id == "J06")
    assert it.status == URGENT
    assert any("期限は 2027-01-24(日)" in n for n in it.notes) and not any("翌開庁日" in n for n in it.notes)
