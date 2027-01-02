"""Calendar rules: which day a client means by "Friday", and how days are shown.

A promise is counted from the day the client wrote it, never from the day the
agent runs. The model only proposes a date; settle_promise_date has the last
word, so a wrong week, month or year can't reach the approval card.
"""
import calendar
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

# A sender's clock further than this from the arrival time is wrong, so it is ignored.
MAX_CLOCK_DIFFERENCE = timedelta(days=2)
MAX_PROMISE_AHEAD = timedelta(days=366)
# "December 20" written on December 26 means last week, not next year.
RECENT_PAST = timedelta(days=31)

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december")
NUMBERS = {word: n for n, word in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), 1)} | {"a": 1, "couple of": 2}

# No "sat" or "sun": they are ordinary words.
_WEEKDAY = r"(?P<weekday>mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs?(?:day)?)?|fri(?:day)?|saturday|sunday)"
_MONTH = (r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
          r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<year>20\d{2}))?"
_LEAD = rf"(?:{_WEEKDAY.replace('?P<weekday>', '?:')},?\s+(?:the\s+)?)?"

_PATTERNS = [(name, re.compile(rf"\b{pattern}\b", re.IGNORECASE)) for name, pattern in (
    ("iso", r"(?P<iso>\d{4}-\d{2}-\d{2})"),
    ("calendar", _LEAD + _MONTH + r"\s+(?:the\s+)?" + _DAY + _YEAR),
    ("calendar", _LEAD + _DAY + r"\s+(?:of\s+)?" + _MONTH + _YEAR),
    ("skip", rf"(?:last|past|previous|every|each)\s+{_WEEKDAY}|(?:the\s+)?{_WEEKDAY.replace('weekday', 'other')}\s+after\s+next"),
    ("weekday_and_day", _WEEKDAY + r",?\s+(?:the\s+)?(?P<day>\d{1,2})(?:st|nd|rd|th)"),
    ("next_week", rf"(?:{_WEEKDAY}(?:\s+of)?\s+next\s+week|next\s+week\s+(?:on\s+)?{_WEEKDAY.replace('weekday', 'after')})"),
    ("weekday", rf"(?:(?P<which>this|this\s+coming|coming|next)\s+)?{_WEEKDAY}"),
    ("day_of_month", r"(?:by|on|before)\s+the\s+(?P<day>\d{1,2})(?:st|nd|rd|th)"),
    ("days", r"(?P<days>day\s+after\s+tomorrow|tomorrow|today|tonight)"),
    ("span", rf"(?:in|within)\s+(?:a\s+)?(?:the\s+next\s+)?(?P<count>\d{{1,3}}|{'|'.join(NUMBERS)})\s+(?P<unit>day|week)s?"),
    ("month_end", r"end\s+of\s+(?P<which>the|this|next)\s+month"),
    ("week_end", r"end\s+of\s+(?P<which>the|this|next)\s+week"),
)]

# Everything from here on is the email being replied to.
_QUOTE = re.compile(r"^\s*(?:>|on\b[^\n]{0,200}(?:\n[^\n]{0,200})?\bwrote:|-{2,}\s*original message|_{10,}\s*$)",
                    re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Mention:
    """A day named in a message. *or_day* is the other day the same words can mean."""
    phrase: str
    kind: str  # "weekday", "calendar" or "relative"
    day: date
    or_day: Optional[date] = None


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def _parse(value) -> Optional[date]:
    try:
        return date.fromisoformat(value.strip())
    except (AttributeError, ValueError):
        return None


def long_date(value) -> str:
    """"2027-01-01" as "Friday, January 1, 2027". Anything else is returned as it is."""
    day = value if isinstance(value, date) else _parse(value)
    return f"{day:%A}, {day:%B} {day.day}, {day.year}" if day else str(value)


def written_on(date_header, received_at) -> date:
    """The day the sender wrote an email, on their own calendar.

    The Date header carries the sender's time zone. If it is missing, or its
    clock is wrong, the day the email arrived (UTC) is used.
    """
    try:
        received = datetime.fromisoformat(str(received_at).replace("Z", "+00:00"))
    except ValueError:
        received = datetime.now(timezone.utc)
    if received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)
    try:
        written = parsedate_to_datetime(date_header)
        if written.tzinfo is not None and abs(written - received) <= MAX_CLOCK_DIFFERENCE:
            return written.date()
    except (TypeError, ValueError, AttributeError, IndexError, OverflowError):
        pass
    return received.astimezone(timezone.utc).date()


def _index(name: str, names: tuple) -> int:
    return next(i for i, full in enumerate(names) if full.startswith(name.lower()[:3]))


def _date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _resolve(name: str, match: re.Match, wrote: date) -> Optional[tuple[str, date, Optional[date]]]:
    """(kind, day, other possible day) for one phrase, or None if it names no clear day."""
    found = match.groupdict()
    monday = wrote - timedelta(days=wrote.weekday())
    if name == "iso":
        day = _parse(found["iso"])
        return ("calendar", day, None) if day else None
    if name == "calendar":
        month, number = _index(found["month"], MONTHS) + 1, int(found["day"])
        if found["year"]:
            day = _date(int(found["year"]), month, number)
        else:
            years = (_date(wrote.year + n, month, number) for n in range(-1, 9))
            day = next((d for d in years if d and d >= wrote - RECENT_PAST), None)
        return ("calendar", day, None) if day else None
    if name in ("weekday_and_day", "day_of_month"):
        ahead = (wrote + timedelta(days=n) for n in range(62))
        weekday = _index(found["weekday"], WEEKDAYS) if name == "weekday_and_day" else None
        day = next((d for d in ahead if d.day == int(found["day"])), None)
        return ("calendar", day, None) if day and weekday in (None, day.weekday()) else None
    if name == "next_week":
        weekday = _index(found["weekday"] or found["after"], WEEKDAYS)
        return "weekday", monday + timedelta(days=7 + weekday), None
    if name == "weekday":
        weekday = _index(found["weekday"], WEEKDAYS)
        which = " ".join((found["which"] or "").lower().split())
        ahead = (weekday - wrote.weekday()) % 7
        if which == "next":
            day, other = monday + timedelta(days=7 + weekday), wrote + timedelta(days=ahead or 7)
        elif ahead == 0 and which != "this":
            # On a Friday people say "today", so a bare "Friday" is the next one.
            day, other = wrote + timedelta(days=7), wrote
        else:
            day = other = wrote + timedelta(days=ahead)
        return "weekday", day, None if other == day else other
    if name == "days":
        words = " ".join(found["days"].lower().split())
        return "relative", wrote + timedelta(days={"tomorrow": 1, "day after tomorrow": 2}.get(words, 0)), None
    if name == "span":
        count = found["count"].lower()
        size = 7 if found["unit"].lower() == "week" else 1
        return "relative", wrote + timedelta(days=size * (NUMBERS.get(count) or int(count))), None
    if name == "month_end":
        end = _month_end(wrote)
        return "relative", _month_end(end + timedelta(days=1)) if found["which"].lower() == "next" else end, None
    if name == "week_end":
        friday = monday + timedelta(days=4)
        return "relative", friday + timedelta(days=7) if found["which"].lower() == "next" or friday < wrote else friday, None
    return None


def mentioned_dates(text: str, wrote: date) -> list[Mention]:
    """The days *text* names, counted from *wrote*. Unclear phrases are left out, not guessed."""
    text = str(text or "")
    quote = _QUOTE.search(text)
    if quote:
        text = text[:quote.start()]
    mentions = []
    for name, pattern in _PATTERNS:
        def take(match, name=name):
            resolved = _resolve(name, match, wrote)
            if resolved:
                mentions.append((match.start(), Mention(" ".join(match.group(0).split()), *resolved)))
            return "\0" * len(match.group(0))  # keep positions; one phrase counts once
        text = pattern.sub(take, text)
    return [mention for _, mention in sorted(mentions, key=lambda m: m[0])]


def _only(days: Iterable[date]) -> Optional[date]:
    unique = set(days)
    return unique.pop() if len(unique) == 1 else None


def settle_promise_date(proposed, text: str, wrote: date) -> Optional[str]:
    """The date to put on the approval card, or None if there is no believable one.

    *proposed* is the model's. It stays if the client named that day, or named
    no day. The right weekday in the wrong week, or the right day in the wrong
    year, becomes the day the client named.
    """
    mentions = mentioned_dates(text, wrote)
    day = _parse(proposed) or _only(m.day for m in mentioned_dates(proposed, wrote))
    if day in {m.day for m in mentions}:
        return day.isoformat()
    if day:
        same = _only(m.day for m in mentions
                     if (m.kind == "weekday" and m.day.weekday() == day.weekday())
                     or (m.kind == "calendar" and (m.day.month, m.day.day) == (day.month, day.day)))
        if same:
            return same.isoformat()
        if wrote <= day <= wrote + MAX_PROMISE_AHEAD:
            return day.isoformat()
    named = _only(m.day for m in mentions if m.day >= wrote)
    return named.isoformat() if named else None


def date_notes(mentions: Iterable[Mention]) -> str:
    """The days in a message, spelled out for the model."""
    notes = []
    for m in dict.fromkeys(mentions):
        note = f'"{m.phrase}" is {long_date(m.day)} ({m.day.isoformat()})'
        if m.or_day:
            note += f", though it could mean {long_date(m.or_day)}; say so to the owner"
        notes.append(note)
    return "; ".join(notes)
