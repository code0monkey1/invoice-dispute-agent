"""Which day a client means: "by Friday" is worked out in code, from the day they wrote it."""
from datetime import date

import pytest

from src.domain.dates import date_notes, long_date, mentioned_dates, settle_promise_date, written_on

THURSDAY = date(2026, 12, 24)


def days(text, wrote):
    return [m.day.isoformat() for m in mentioned_dates(text, wrote)]


@pytest.mark.parametrize("wrote,text,expected", [
    # the plain weekday is the next one after the message
    ("2026-12-24", "I'll pay by Friday", "2026-12-25"),
    ("2026-12-23", "Paying on friday.", "2026-12-25"),
    ("2026-12-24", "will pay Fri", "2026-12-25"),
    # month and year boundaries
    ("2026-11-28", "I'll pay by Friday", "2026-12-04"),
    ("2026-12-26", "I'll pay by Friday", "2027-01-01"),
    ("2026-12-31", "I'll pay by Monday", "2027-01-04"),
    ("2028-02-26", "I'll pay by Tuesday", "2028-02-29"),
    # written on the same weekday
    ("2026-12-25", "I'll pay by Friday", "2027-01-01"),
    ("2026-12-25", "I'll pay this Friday", "2026-12-25"),
    # "next" is the following calendar week
    ("2026-12-24", "I'll pay next Friday", "2027-01-01"),
    ("2026-12-26", "I'll pay next Friday", "2027-01-01"),
    ("2026-12-21", "I'll pay Friday next week", "2027-01-01"),
    # relative days
    ("2026-12-31", "I'll pay tomorrow", "2027-01-01"),
    ("2026-12-31", "the day after tomorrow", "2027-01-02"),
    ("2026-12-24", "in two weeks", "2027-01-07"),
    ("2026-12-24", "within 10 days", "2027-01-03"),
    ("2026-12-24", "by the end of the month", "2026-12-31"),
    ("2026-12-24", "by the end of next month", "2027-01-31"),
    ("2026-12-24", "by the end of the week", "2026-12-25"),
    # calendar dates without a year
    ("2026-12-26", "on January 5", "2027-01-05"),
    ("2026-12-26", "on 5th of January", "2027-01-05"),
    ("2026-12-26", "on Tuesday, January 5th", "2027-01-05"),
    ("2026-12-26", "by the 8th", "2027-01-08"),
    ("2026-12-26", "by Friday the 8th", "2027-01-08"),
    # calendar dates with one
    ("2026-12-26", "on 2027-02-01", "2027-02-01"),
    ("2026-12-26", "on Feb 1, 2027", "2027-02-01"),
])
def test_a_promised_day_is_counted_from_the_day_it_was_written(wrote, text, expected):
    assert days(text, date.fromisoformat(wrote)) == [expected]


@pytest.mark.parametrize("text", [
    "I'll pay soon", "within 7 business days", "since last Friday", "the Friday after next",
    "on 3/4", "on February 30", "Friday the 9th", "every Friday", "",  # the 9th isn't a Friday
])
def test_unclear_or_past_phrases_are_not_guessed(text):
    assert days(text, THURSDAY) == []


@pytest.mark.parametrize("quote", [
    "\n\n> Please pay by Monday",
    "\n\nOn Mon, Dec 21, 2026 at 9:00 AM Dana <dana@x.example> wrote:\nPlease pay by Monday",
    "\n\nOn Mon, Dec 21, 2026 at 9:00 AM Dana Lee\n<dana@x.example> wrote:\nPlease pay by Monday",
    "\n\n-----Original Message-----\nPlease pay by Monday",
])
def test_dates_in_the_quoted_email_are_ignored(quote):
    assert days("I'll pay Friday." + quote, THURSDAY) == ["2026-12-25"]


def test_two_readings_of_next_friday_are_both_named():
    [mention] = mentioned_dates("next Friday", THURSDAY)
    assert mention.day == date(2027, 1, 1) and mention.or_day == date(2026, 12, 25)
    note = date_notes([mention])
    assert "Friday, January 1, 2027 (2027-01-01)" in note and "Friday, December 25, 2026" in note
    assert mentioned_dates("next Friday", date(2026, 12, 26))[0].or_day is None  # both readings agree


# --- correcting the model's date ---------------------------------------------------

@pytest.mark.parametrize("proposed,text,expected", [
    ("2026-12-25", "I'll pay by Friday", "2026-12-25"),    # right
    ("2027-01-01", "I'll pay by Friday", "2026-12-25"),    # the wrong week
    ("2026-11-27", "I'll pay by Friday", "2026-12-25"),    # the wrong month
    ("2025-12-26", "I'll pay by Friday", "2026-12-25"),    # the wrong year
    ("2026-01-05", "I'll pay on January 5", "2027-01-05"),
    ("next friday", "I'll pay next friday", "2027-01-01"),
    ("2025-01-03", "I'll pay in two weeks", "2027-01-07"),
    ("2026-12-29", "Out until Monday, I'll pay by Tuesday", "2026-12-29"),
    ("2027-01-05", "Out until Monday, I'll pay by Tuesday", "2026-12-29"),
    ("2026-12-31", "I'll pay when I'm back", "2026-12-31"),  # the client named no day: keep the proposal
    ("2026-12-01", "I'll pay on 2026-12-01", "2026-12-01"),  # exactly what the client wrote
])
def test_the_date_the_client_named_wins(proposed, text, expected):
    assert settle_promise_date(proposed, text, THURSDAY) == expected


@pytest.mark.parametrize("proposed,text", [
    ("2026-01-02", "I'll pay when I can"),
    ("2036-01-02", "I'll pay when I can"),
    ("soon", "I'll pay soon"),
    (None, "I'll pay soon"),
    ("2025-01-03", "Monday or Tuesday, not sure"),
])
def test_an_impossible_date_with_nothing_to_correct_it_is_refused(proposed, text):
    assert settle_promise_date(proposed, text, THURSDAY) is None


# --- the day the client wrote -------------------------------------------------------

def test_the_clients_own_time_zone_decides_the_day():
    # 23:30 on Thursday in Los Angeles is already Friday in UTC.
    assert written_on("Thu, 24 Dec 2026 23:30:00 -0800", "2026-12-25T07:30:09.000Z") == date(2026, 12, 24)
    # 01:00 on Friday in India is still Thursday in UTC.
    assert written_on("Fri, 25 Dec 2026 01:00:00 +0530", "2026-12-24T19:30:05.000Z") == date(2026, 12, 25)


@pytest.mark.parametrize("header", [None, "", "not a date", ["x"], "Thu, 24 Dec 2020 10:00:00 +0000"])
def test_a_missing_or_wrong_clock_falls_back_to_when_it_arrived(header):
    assert written_on(header, "2026-12-24T19:30:05.000Z") == date(2026, 12, 24)


def test_long_dates_name_the_weekday():
    assert long_date("2027-01-01") == "Friday, January 1, 2027"
    assert long_date("whenever") == "whenever"
