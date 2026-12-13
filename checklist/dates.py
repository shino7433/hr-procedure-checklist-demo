"""日付の読み取り・月の足し算・年齢・営業日。"""
from __future__ import annotations

import calendar
import csv
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

_DATE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")


def parse_date(text: str | None) -> date | None:
    """YYYY-MM-DD か YYYY/M/D だけを読む。存在しない日付・それ以外の書き方は None。"""
    if text is None:
        return None
    m = _DATE.match(text.strip())
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def add_months(d: date, months: int) -> date:
    """月を足す。行き先の月に同じ日が無ければ月末にする(1/31 + 1か月 = 2/28)。"""
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_month_day(d: date, day: int) -> date:
    """d の翌月の day 日。"""
    first = add_months(d.replace(day=1), 1)
    return first.replace(day=day)


def age_on(birth: date, on: date) -> int:
    """on の日の年齢。法律上は誕生日の前日に年をとるので、翌日の満年齢で数える。"""
    nxt = on + timedelta(days=1)
    years = nxt.year - birth.year
    if (nxt.month, nxt.day) < (birth.month, birth.day):
        years -= 1
    return years


WEEKDAYS_JA = "月火水木金土日"


def with_weekday(d: date) -> str:
    return f"{d.isoformat()}({WEEKDAYS_JA[d.weekday()]})"


@dataclass
class Calendar:
    """土日と休日表(rules/holidays.csv)で営業日を決める。表が覆う範囲を持つ。"""
    holidays: dict[date, str] = field(default_factory=dict)
    covers_from: date | None = None
    covers_to: date | None = None

    @classmethod
    def load(cls, path: str | Path, covers: list[str] | None = None) -> "Calendar":
        hol: dict[date, str] = {}
        try:
            with Path(path).open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                if reader.fieldnames != ["date", "name"]:
                    raise ValueError(f"休日表の列は date,name にしてください(今: {reader.fieldnames})")
                rows = list(reader)
        except UnicodeDecodeError:
            raise ValueError("休日表が UTF-8 ではありません。UTF-8 で保存し直してください") from None
        for row in rows:
            d = parse_date(row["date"])
            if d is None:
                raise ValueError(f"休日表の日付が読めません: {row['date']!r}")
            hol[d] = row["name"]
        lo = parse_date(covers[0]) if covers else None
        hi = parse_date(covers[1]) if covers else None
        return cls(hol, lo, hi)

    def covers(self, d: date) -> bool:
        if self.covers_from is None or self.covers_to is None:
            return False
        return self.covers_from <= d <= self.covers_to

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def on_or_before(self, d: date) -> date:
        """d が休みなら、その前の営業日。社内の締めはこちらに倒す(遅れないため)。"""
        while not self.is_business_day(d):
            d -= timedelta(days=1)
        return d

    def on_or_after(self, d: date) -> date:
        """d が休みなら、次の営業日(役所への届の期限が休日にあたるときの翌開庁日)。"""
        while not self.is_business_day(d):
            d += timedelta(days=1)
        return d
