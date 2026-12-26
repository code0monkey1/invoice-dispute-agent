"""Calendar dates as the app compares and writes them."""
from datetime import date, datetime, timezone


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def long_date(value: date) -> str:
    """'Friday, January 1, 2027'"""
    return f"{value:%A}, {value:%B} {value.day}, {value.year}"
