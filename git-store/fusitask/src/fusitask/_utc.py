"""Whole-second UTC arithmetic for tracker timestamps."""

from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta


# UTC dates of positive leap seconds through IERS Bulletin C 72.
# https://hpiers.obspm.fr/iers/bul/bulc/Leap_Second.dat lists the following day.
_POSITIVE_LEAP_SECOND_DATES = frozenset({
    "1972-06-30", "1972-12-31", "1973-12-31", "1974-12-31", "1975-12-31", "1976-12-31",
    "1977-12-31", "1978-12-31", "1979-12-31", "1981-06-30", "1982-06-30", "1983-06-30",
    "1985-06-30", "1987-12-31", "1989-12-31", "1990-12-31", "1992-06-30", "1993-06-30",
    "1994-06-30", "1995-12-31", "1997-06-30", "1998-12-31", "2005-12-31", "2008-12-31",
    "2012-06-30", "2015-06-30", "2016-12-31",
})

# Midnight following each insertion, first in civil time, then on a timeline
# that includes the inserted seconds.
_MIDNIGHTS = tuple(datetime.fromisoformat(day) + timedelta(days=1) for day in sorted(_POSITIVE_LEAP_SECOND_DATES))
_LEAP_SECONDS = tuple(
    (midnight - datetime.min) // timedelta(seconds=1) + index
    for index, midnight in enumerate(_MIDNIGHTS)
)


def split_utc_timestamp(text: str) -> tuple[int, str]:
    """Return the whole seconds since `0001-01-01T00:00:00`, counting leap seconds, and the fraction with its dot.

    `text` is a UTC timestamp ending in `Z`.

    Raises:
        ValueError - an invalid timestamp or leap second
    """
    whole = text[:19]
    leap = whole.endswith(":60")
    if leap:
        if whole[:10] not in _POSITIVE_LEAP_SECOND_DATES or whole[11:16] != "23:59":
            raise ValueError(f"Invalid UTC leap second {text}")
        whole = whole[:17] + "59"
    instant = datetime.fromisoformat(whole)
    elapsed = (instant - datetime.min) // timedelta(seconds=1)
    return elapsed + bisect_right(_MIDNIGHTS, instant) + int(leap), text[19:-1]


def format_utc_timestamp(seconds: int, fraction: str) -> str:
    """Return the UTC timestamp, ending in `Z`, for `seconds` from `split_utc_timestamp()` and `fraction`."""
    index = bisect_left(_LEAP_SECONDS, seconds)
    if index < len(_LEAP_SECONDS) and seconds == _LEAP_SECONDS[index]:
        day = (_MIDNIGHTS[index] - timedelta(days=1)).date()
        return f"{day}T23:59:60{fraction}Z"
    instant = datetime.min + timedelta(seconds=seconds - index)
    return f"{instant.isoformat()}{fraction}Z"
