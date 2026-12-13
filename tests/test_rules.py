from datetime import date

import pytest

from checklist.rules import CHECK, CONDITIONS, DEADLINES, NO, YES, Company, Employee, first_payday, one_month_from

CO = Company("テスト", 40, True, 25, (12, 10), 3, ["2026-12-01", "2027-12-31"])


def emp(**kw):
    base = dict(employee_id="E1", name="テスト 太郎", event="入社", event_date=date(2027, 1, 4),
                birth_date=date(1990, 5, 5), employment_type="正社員", weekly_hours=40.0, contract_months=None,
                dependents="なし", prior_job_this_year="なし", shaho_enrolled="", koyo_enrolled="",
                separation_notice="", resident_tax="")
    base.update(kw)
    return Employee(**base)


@pytest.mark.parametrize("hours,tokutei,expected", [
    (40, True, YES), (30, True, YES), (29.5, True, CHECK), (20, True, CHECK), (24, False, NO), (19.5, True, NO)])
def test_shaho_by_hours(hours, tokutei, expected):
    co = Company("t", 40, tokutei, 25, (12, 10), 3, [])
    assert CONDITIONS["shaho"](emp(weekly_hours=hours), co)[0] == expected


def test_shaho_short_contract_and_age_need_review():
    assert CONDITIONS["shaho"](emp(contract_months=2), CO)[0] == CHECK
    assert CONDITIONS["shaho"](emp(contract_months=3), CO)[0] == YES
    assert CONDITIONS["shaho"](emp(birth_date=date(1956, 3, 2)), CO)[0] == CHECK


def test_dependents_form_follows_shaho_and_blank_is_review():
    assert CONDITIONS["shaho_dependents"](emp(dependents="あり"), CO)[0] == YES
    assert CONDITIONS["shaho_dependents"](emp(dependents="なし"), CO)[0] == NO
    assert CONDITIONS["shaho_dependents"](emp(dependents=""), CO)[0] == CHECK
    assert CONDITIONS["shaho_dependents"](emp(dependents="あり", weekly_hours=15), CO)[0] == NO


def test_koyo_hours_and_one_month_contract():
    assert CONDITIONS["koyo"](emp(weekly_hours=20), CO)[0] == YES
    assert CONDITIONS["koyo"](emp(weekly_hours=19), CO)[0] == NO
    assert CONDITIONS["koyo"](emp(contract_months=1), CO)[0] == CHECK


def test_prior_job_after_year_end_cutoff_is_review():
    assert CONDITIONS["prior_job"](emp(prior_job_this_year="あり"), CO)[0] == YES
    late = emp(prior_job_this_year="あり", event_date=date(2026, 12, 14))
    assert CONDITIONS["prior_job"](late, CO)[0] == CHECK


def test_separation_notice_required_at_59_regardless_of_wish():
    leave = dict(event="退職", koyo_enrolled="加入", event_date=date(2027, 1, 10))
    assert CONDITIONS["separation_notice"](emp(**leave, birth_date=date(1968, 1, 1), separation_notice="不要"), CO)[0] == YES
    assert CONDITIONS["separation_notice"](emp(**leave, separation_notice="不要"), CO)[0] == NO
    assert CONDITIONS["separation_notice"](emp(**leave, separation_notice=""), CO)[0] == CHECK
    assert CONDITIONS["separation_notice"](emp(**{**leave, "koyo_enrolled": "未加入"}), CO)[0] == NO


def test_deadlines_lean_early():
    e = emp(event_date=date(2027, 1, 4))
    assert DEADLINES["by_event"](e, CO) == date(2027, 1, 4)
    assert DEADLINES["event_plus_4"](e, CO) == date(2027, 1, 8)
    assert DEADLINES["next_month_10"](e, CO) == date(2027, 2, 10)
    r = emp(event="退職", event_date=date(2026, 12, 31))
    assert DEADLINES["loss_plus_4"](r, CO) == date(2027, 1, 5)      # 喪失日 1/1 から5日目
    assert DEADLINES["retire_plus_10"](r, CO) == date(2027, 1, 10)
    assert DEADLINES["plus_1_month"](r, CO) == date(2027, 1, 30)   # 退職日を1日目に数える
    assert DEADLINES["year_end_cutoff"](emp(event_date=date(2026, 12, 14)), CO) == date(2026, 12, 14)
    assert DEADLINES["year_end_cutoff"](emp(event_date=date(2027, 1, 12)), CO) == date(2027, 12, 10)


def test_first_payday():
    assert first_payday(date(2027, 1, 24), 25) == date(2027, 1, 25)
    assert first_payday(date(2027, 1, 25), 25) == date(2027, 2, 25)   # 入社日と同じ日の給与は数えない
    for d in (date(2027, 1, 4), date(2027, 1, 25), date(2027, 1, 26), date(2027, 1, 31)):
        assert first_payday(d, 25, offset=1) == date(2027, 2, 25)   # 月末締め・翌月払い: 1月のどの日でも 2/25
    assert DEADLINES["before_first_payday"](emp(event_date=date(2027, 1, 4)), CO) == date(2027, 1, 24)


@pytest.mark.parametrize("d,expected", [
    (date(2027, 1, 10), date(2027, 2, 9)), (date(2026, 12, 31), date(2027, 1, 30)),
    (date(2027, 1, 31), date(2027, 2, 28)), (date(2027, 1, 29), date(2027, 2, 28)), (date(2027, 1, 28), date(2027, 2, 27))])
def test_one_month_counts_first_day(d, expected):
    assert one_month_from(d) == expected


def test_shaho_drops_by_hours_before_contract_and_age():
    assert CONDITIONS["shaho"](emp(weekly_hours=15, contract_months=1), CO)[0] == NO
    assert CONDITIONS["shaho"](emp(weekly_hours=15, birth_date=date(1950, 1, 1)), CO)[0] == NO
    co = Company("t", 40, False, 25, (12, 10), 3, [])
    assert CONDITIONS["shaho"](emp(weekly_hours=24, contract_months=1), co)[0] == NO
    s, why = CONDITIONS["shaho"](emp(weekly_hours=24, contract_months=2), CO)
    assert s == CHECK and "週24時間" in why and "2か月以内" in why


def test_prior_job_blank_is_review():
    assert CONDITIONS["prior_job"](emp(prior_job_this_year=""), CO)[0] == CHECK
    assert CONDITIONS["prior_job"](emp(prior_job_this_year="なし"), CO)[0] == NO


@pytest.mark.parametrize("patch,needle", [
    ({"year_end_cutoff": "02-30"}, "year_end_cutoff"), ({"calendar_covers": ["2027-01-01"]}, "calendar_covers"),
    ({"urgent_days": -1}, "urgent_days"), ({"calendar_covers": ["2027-12-31", "2027-01-01"]}, "calendar_covers"), ({"pay_month_offset": 2}, "pay_month_offset"), ({"pay_day": 31}, "pay_day")])
def test_company_config_is_checked(tmp_path, patch, needle):
    import json
    from pathlib import Path
    raw = json.loads((Path(__file__).resolve().parents[1] / "rules/company.json").read_text(encoding="utf-8"))
    raw.update(patch)
    p = tmp_path / "c.json"
    p.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match=needle):
        Company.load(p)
