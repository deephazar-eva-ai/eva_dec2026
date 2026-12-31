"""The deadline rules against the clinic app's own golden fixtures, one test per fixture case."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from clinic_agent.rules import (add_working_days, case_deadlines, case_sla, hours_between, incident_deadlines,
                                iso_utc, ist_text, parse_iso, to_ist, with_weekdays)

FIX = Path(__file__).parent / "fixtures"
RIGHTS = json.loads((FIX / "rights-clocks.json").read_text())
INCIDENTS = json.loads((FIX / "incident-clocks.json").read_text())


@pytest.mark.parametrize("case", RIGHTS["workingDays"], ids=lambda c: f"{c['from']}+{c['days']}")
def test_working_days_skip_sundays_in_india(case):
    assert iso_utc(add_working_days(parse_iso(case["from"]), case["days"])) == case["want"]


@pytest.mark.parametrize("case", RIGHTS["deadlines"], ids=lambda c: f"{c['received']}/{c['publishedResponseDays']}d")
def test_privacy_request_deadlines(case):
    d = case_deadlines(parse_iso(case["received"]), case["publishedResponseDays"])
    got = {"ackDueAt": iso_utc(d["ack_due_at"]), "targetAt": iso_utc(d["target_at"]), "dueAt": iso_utc(d["due_at"])}
    assert got == case["want"]


@pytest.mark.parametrize("case", RIGHTS["sla"], ids=lambda c: f"{c['now']}->{c['want']}")
def test_privacy_request_state(case):
    assert case_sla(case["case"], parse_iso(case["now"])) == case["want"]


@pytest.mark.parametrize("case", INCIDENTS["deadlines"], ids=lambda c: c["awareAt"])
def test_incident_deadlines_6_24_72_hours(case):
    d = incident_deadlines(parse_iso(case["awareAt"]))
    got = {"certInDue": iso_utc(d["cert_in_due"]), "boardInitialDue": iso_utc(d["board_initial_due"]), "boardReportDue": iso_utc(d["board_report_due"])}
    assert got == case["want"]


def test_indian_time_formatting_around_midnight():
    d = datetime(2026, 12, 19, 18, 29, tzinfo=timezone.utc)
    assert to_ist(d) == "2026-12-19T23:59:00+05:30"
    assert ist_text(d) == "Sat 19 Dec 2026, 23:59 IST"
    assert to_ist(datetime(2026, 12, 19, 18, 30, tzinfo=timezone.utc)) == "2026-12-20T00:00:00+05:30"
    assert ist_text(datetime(2027, 1, 3, 4, 0, tzinfo=timezone.utc)) == "Sun 3 Jan 2027, 09:30 IST"


# Tenths of an hour that end in exactly .5 are where Math.round (halves up) and Python's round()
# (halves to even) disagree. hours_between must give Math.round's answer, as the clinic app does.
@pytest.mark.parametrize("minutes, want", [
    (15, 0.3),    #  2.5 tenths: Math.round →  3; round() →  2
    (-15, -0.2),  # -2.5 tenths: Math.round → -2; round() → -2
    (-21, -0.3),  # -3.5 tenths: Math.round → -3; round() → -4
    (45, 0.8),    #  7.5 tenths: Math.round →  8; round() →  8
    (-45, -0.7),  # -7.5 tenths: Math.round → -7; round() → -8
    (21, 0.4),    #  3.5 tenths: Math.round →  4; round() →  4
    (0, 0.0),
    (6 * 60, 6.0),
])
def test_hours_between_rounds_like_javascript(minutes, want):
    now = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)
    assert hours_between(now, now + timedelta(minutes=minutes)) == want


def test_parse_iso_needs_an_offset():
    assert parse_iso("2026-12-19T09:40:00Z") == datetime(2026, 12, 19, 9, 40, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        parse_iso("2026-12-19T09:40:00")


# ---- Dates in tool results -----------------------------------------------------------------------

@pytest.mark.parametrize("value, text", [
    ("2027-01-02", "Sat 2 Jan 2027"), ("2028-02-29", "Tue 29 Feb 2028"), ("2026-12-31T18:26:00+05:30", "Thu 31 Dec 2026, 18:26 IST"),
    ("2026-12-31T20:00:00Z", "Fri 1 Jan 2027, 01:30 IST"),   # the day in India, not in UTC
    ("2026-12-31T11:21+00:00", "Thu 31 Dec 2026, 16:51 IST"),
    ("2027-02-30", None), ("CVE-2026-1111", None), ("due 2027-01-02", None), ("2026-12-31T18:26:00", None), ("9999-12-31T23:59:59Z", None), ("", None), (5, None), (None, None), (True, None)])
def test_a_date_is_also_given_with_its_weekday(value, text):
    assert with_weekdays({"due": value}) == ({"due": value, "due_text": text} if text else {"due": value})


def test_weekdays_reach_every_level_and_replace_nothing():
    given = {"tasks": [{"due_date": "2027-01-02", "notes": [{"at": "2026-12-31T18:26:00+05:30", "text": "by Monday"}]}], "due": "2027-01-02", "due_text": "In 2 days",
             "ist": "2027-01-04", "text": "Mon 4 Jan 2027"}
    r = with_weekdays(given)
    assert r["tasks"][0]["due_date_text"] == "Sat 2 Jan 2027"
    assert r["tasks"][0]["notes"][0] == {"at": "2026-12-31T18:26:00+05:30", "at_text": "Thu 31 Dec 2026, 18:26 IST", "text": "by Monday"}
    assert (r["due_text"], "ist_text" in r) == ("In 2 days", False)   # its own words, or already said
    assert with_weekdays(r) == r and "due_date_text" not in given["tasks"][0]
