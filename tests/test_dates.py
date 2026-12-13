from datetime import date

from checklist.dates import Calendar, add_months, age_on, next_month_day, parse_date


def test_parse_date_accepts_two_formats_and_rejects_impossible():
    assert parse_date("2027-01-04") == date(2027, 1, 4)
    assert parse_date("2027/1/4") == date(2027, 1, 4)
    assert parse_date("2027-02-30") is None
    assert parse_date("令和9年1月4日") is None
    assert parse_date("") is None and parse_date(None) is None


def test_add_months_clamps_to_month_end():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2026, 12, 25), 1) == date(2027, 1, 25)


def test_next_month_day_crosses_year():
    assert next_month_day(date(2026, 12, 14), 10) == date(2027, 1, 10)


def test_age_turns_on_the_day_before_birthday():
    birth = date(1957, 1, 6)
    assert age_on(birth, date(2027, 1, 4)) == 69
    assert age_on(birth, date(2027, 1, 5)) == 70   # 誕生日の前日に70歳


def test_calendar_moves_back_over_weekend_and_holidays():
    cal = Calendar({date(2027, 1, 11): "成人の日"}, date(2027, 1, 1), date(2027, 12, 31))
    assert cal.on_or_before(date(2027, 1, 10)) == date(2027, 1, 8)    # 日 → 金
    assert cal.on_or_before(date(2027, 1, 11)) == date(2027, 1, 8)    # 祝 → 土日を越えて金
    assert cal.on_or_before(date(2027, 1, 12)) == date(2027, 1, 12)
    assert cal.covers(date(2027, 6, 1)) and not cal.covers(date(2028, 1, 1))
