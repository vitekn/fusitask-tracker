"""Read the date and period forms that draft schedule rows accept, and return canonical values.

The card model calls resolve_date and resolve_period, through resolve_changed_row for a changed row, and keeps no
date rules of its own.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from datetime import datetime, time, timedelta
import re

from .._utc import split_utc_timestamp
from .base_types import DocumentText, Duration, DATE_PATTERN, DATETIME_PATTERN, DURATION_PATTERN
from .errors import ParseError
from .fields import Field, field_row


_UNIT_WORDS = {
    word: unit
    for unit, words in (
        ("minute", ("minute", "minutes", "min", "mins")),
        ("hour", ("hour", "hours", "h", "hr", "hrs")),
        ("day", ("day", "days", "d")),
        ("week", ("week", "weeks", "w", "wk", "wks")),
        ("month", ("month", "months", "mo")),
        ("year", ("year", "years", "y", "yr", "yrs")),
    )
    for word in words
}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_KEYWORD_DAYS = {"yesterday": -1, "today": 0, "tomorrow": 1}
# A date given without a time is written at this UTC time in a date-time field.
_DEFAULT_TIME = time(9)
_DATE_FORMS = "a date such as today, in 2 weeks, 3 days ago, friday, 05.12 or 2026-12-05"
_PERIOD_FORMS = "a period such as 2 weeks, 36h or 1w 3d"
_RANGE = "a date in the years 1-9999"
_TERM = re.compile(r"([0-9]{0,9})([a-z]*)")
_CLOCK = re.compile(r"(.+) ([0-9]{1,2}):([0-9]{2})")
_DAY_MONTH_YEAR = re.compile(r"([0-9]{1,2})(?:\.([0-9]{1,2})(?:\.([0-9]{4}))?)?")


def _words(text: str) -> str:
    """Return `text` in lowercase with each run of whitespace replaced by one space."""
    return " ".join(text.lower().split())


def _parse_period(words: str) -> dict[str, int]:
    """Return the count of each unit in terms such as `2 weeks`, `1w 3d`, or `a week and 2 days`.

    Raises:
        ValueError - an unknown word, the unit `m`, a repeated unit, or a count without a unit
    """
    terms: dict[str, int] = {}
    count: int | None = None
    for token in words.replace(",", " ").split():
        if token == "and":
            continue
        match = _TERM.fullmatch("1" if token in ("a", "an") else token)
        if match is None:
            raise ValueError(_PERIOD_FORMS)
        number, word = match.groups()
        if number:
            if count is not None:
                raise ValueError(f"a unit after {count}")
            count = int(number)
        if not word:
            continue
        if word == "m":
            raise ValueError("min for minutes or mo for months instead of the ambiguous unit m")
        unit = _UNIT_WORDS.get(word)
        if unit is None:
            raise ValueError(f"a unit such as days, weeks or months instead of {word!r}")
        if unit in terms:
            raise ValueError(f"the unit {unit} only once")
        terms[unit] = 1 if count is None else count
        count = None
    if count is not None:
        raise ValueError(f"a unit after {count}")
    if not terms:
        raise ValueError(_PERIOD_FORMS)
    return terms


def _shift(start: datetime, terms: dict[str, int], sign: int) -> datetime:
    """Add the `terms` to `start`, or subtract them when `sign` is -1, months and years first.

    A day the target month lacks becomes its last day.

    Raises:
        ValueError - a result outside the years 1-9999
    """
    months = start.year * 12 + start.month - 1 + sign * (terms.get("year", 0) * 12 + terms.get("month", 0))
    year, month = divmod(months, 12)
    if not 1 <= year <= 9999:
        raise ValueError(_RANGE)
    shifted = start.replace(year=year, month=month + 1, day=min(start.day, monthrange(year, month + 1)[1]))
    days = terms.get("week", 0) * 7 + terms.get("day", 0)
    try:
        return shifted + sign * timedelta(days=days, hours=terms.get("hour", 0), minutes=terms.get("minute", 0))
    except OverflowError as error:
        raise ValueError(_RANGE) from error


def _read_day(words: str, reference: datetime) -> tuple[datetime, bool]:
    """Return the date `words` names relative to `reference`, and whether its time of day is exact.

    Raises:
        ValueError - an unknown form, a date that does not exist, or a bare period
    """
    if words in _KEYWORD_DAYS:
        return reference + timedelta(days=_KEYWORD_DAYS[words]), False
    if words == "now":
        return reference, True
    if words.startswith("in ") or words.endswith(" ago"):
        terms = _parse_period(words[3:] if words.startswith("in ") else words[:-4])
        return _shift(reference, terms, -1 if words.endswith(" ago") else 1), "hour" in terms or "minute" in terms

    name = words.removeprefix("next ")
    weekday = next((index for index, day in enumerate(_WEEKDAYS) if name in (day, day[:3])), None)
    if weekday is not None:
        ahead = (weekday - reference.weekday()) % 7 or (7 if name != words else 0)
        return reference + timedelta(days=ahead), False

    match = _DAY_MONTH_YEAR.fullmatch(words)
    try:
        if match is not None:
            day, month, year = match[1], match[2] or reference.month, match[3] or reference.year
            return reference.replace(year=int(year), month=int(month), day=int(day)), False
        if DATE_PATTERN.fullmatch(words):
            return datetime.fromisoformat(words), False
    except ValueError as error:
        raise ValueError(f"an existing date instead of {words}") from error

    try:
        _parse_period(words)
    except ValueError:
        raise ValueError(_DATE_FORMS) from None
    raise ValueError(f"in {words} for a date from today, or {words} in FIELD_DURATION")


def resolve_date(text: str, reference: datetime, *, with_time: bool) -> str:
    """Return the canonical date, or UTC date-time when `with_time` is set, that `text` names.

    Resolve relative forms from the aware UTC `reference`. Return a canonical value as written.

    Raises:
        ValueError - a form the field does not accept, naming the expected forms
    """
    value = text.strip()
    if (DATETIME_PATTERN if with_time else DATE_PATTERN).fullmatch(value):
        return value
    words = _words(value)
    clock = None
    match = _CLOCK.fullmatch(words)
    if match is not None:
        if not with_time:
            raise ValueError("a date without a time")
        words = match[1]
        if int(match[2]) > 23 or int(match[3]) > 59:
            raise ValueError("a time from 00:00 to 23:59")
        clock = time(int(match[2]), int(match[3]))

    day, exact = _read_day(words, reference.replace(tzinfo=None))
    if not with_time:
        if exact:
            raise ValueError("a date without now, hours or minutes")
        return day.date().isoformat()
    if exact:
        if clock is not None:
            raise ValueError("a time only after a date, not after now or a period with hours or minutes")
        return f"{day.isoformat()}Z"
    return f"{datetime.combine(day.date(), clock or _DEFAULT_TIME).isoformat()}Z"


def resolve_period(text: str, start: str | None) -> str:
    """Return the canonical duration `text` names. Months and years count the days from the canonical `start`.

    Return a canonical value as written.

    Raises:
        ValueError - an invalid period, or months or years without `start`
    """
    value = text.strip()
    if value == "PT0S" or DURATION_PATTERN.fullmatch(value):
        return value
    terms = _parse_period(_words(value))
    days = terms.get("week", 0) * 7 + terms.get("day", 0)
    seconds = ((days * 24 + terms.get("hour", 0)) * 60 + terms.get("minute", 0)) * 60
    if "month" in terms or "year" in terms:
        if start is None:
            raise ValueError("a FIELD_START_TIME to count months or years from, or a period in days or weeks")
        calendar_terms: dict[str, int] = {unit: terms[unit] for unit in ("year", "month") if unit in terms}
        end = _shift(datetime.fromisoformat(start[:19]), calendar_terms, 1)
        seconds += split_utc_timestamp(end.isoformat() + start[19:])[0] - split_utc_timestamp(start)[0]
    return Duration.format_seconds(seconds)


def resolve_changed_row(field: Field, resolve: Callable[[str], str]) -> Field:
    """Return `field`, or for a changed row with a value, the row holding `resolve` of its value.

    The new row keeps the line number and change markers of `field`.

    Raises:
        ParseError - at `field`, a value `resolve` rejects
    """
    value = field.field_value.normalized
    if not value or not field.has_changes():
        return field
    try:
        value = resolve(value)
    except ValueError as error:
        raise ParseError(field.original, str(error)) from error
    line_number, _ = next(iter(field.original))
    row = field_row(field.field_name.normalized, value)
    original = field.original
    return Field(DocumentText(original.path, original.filename, [(line_number, row)], original.changed_lines))
