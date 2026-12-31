"""The clinic app's deadline rules, as pure functions.

No network and no clock but the times passed in. They are the same rules the clinic app
uses, and tests/test_rules.py checks them against the app's own golden fixtures.
Every datetime here is timezone-aware.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")
UTC = timezone.utc
ACK_WORKING_DAYS = 2
TARGET_DAYS = 30

_DAY = timedelta(days=1)
_HOUR = timedelta(hours=1)
_SUNDAY = 6  # datetime.weekday(): Monday is 0


def add_working_days(start: datetime, days: int) -> datetime:
    """Adds working days: Monday to Saturday (clinics open on Saturdays), counted in IST.
    Public holidays are not skipped."""
    t = start
    left = days
    while left > 0:
        t += _DAY
        if t.astimezone(IST).weekday() != _SUNDAY:
            left -= 1
    return t


def incident_deadlines(aware_at: datetime) -> dict[str, datetime]:
    """Incident clocks run from when the clinic became aware: CERT-In 6 h, the Board 24 h,
    the Board's detailed report 72 h."""
    return {
        "cert_in_due": aware_at + 6 * _HOUR,
        "board_initial_due": aware_at + 24 * _HOUR,
        "board_report_due": aware_at + 72 * _HOUR,
    }


def case_deadlines(received: datetime, published_response_days: int) -> dict[str, datetime]:
    """A privacy request: acknowledge in 2 working days, target 30 days, and a hard stop at
    the clinic's published response period (the target never falls after it)."""
    due_at = received + published_response_days * _DAY
    target_at = min(received + TARGET_DAYS * _DAY, due_at)
    return {"ack_due_at": add_working_days(received, ACK_WORKING_DAYS), "target_at": target_at, "due_at": due_at}


def case_sla(case: dict, now: datetime) -> str:
    """Where an open request stands at `now`; the worst state wins. `case` uses the clinic
    API's field names (ISO strings)."""
    if case["status"] == "closed":
        return "closed"
    if now > parse_iso(case["dueAt"]):
        return "overdue"
    if now > parse_iso(case["targetAt"]):
        return "past_target"
    if not case.get("acknowledgedAt") and now > parse_iso(case["ackDueAt"]):
        return "ack_overdue"
    return "on_track"


def parse_iso(text: str) -> datetime:
    """An ISO 8601 instant with an offset (Z allowed). Raises ValueError without an offset."""
    d = datetime.fromisoformat(text)
    if d.tzinfo is None:
        raise ValueError(f"{text!r} has no offset")
    return d


def iso_utc(d: datetime) -> str:
    """As JavaScript's toISOString(): 2027-01-20T04:30:00.000Z."""
    u = d.astimezone(UTC)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{u.microsecond // 1000:03d}Z"


def to_ist(d: datetime) -> str:
    """An instant in Indian time with its offset, e.g. 2026-12-19T15:40:00+05:30."""
    return d.astimezone(IST).strftime("%Y-%m-%dT%H:%M:%S") + "+05:30"


def ist_text(d: datetime) -> str:
    """An instant as people read it, e.g. "Sat 19 Dec 2026, 15:40 IST"."""
    i = d.astimezone(IST)
    day = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[i.weekday()]
    month = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[i.month - 1]
    return f"{day} {i.day} {month} {i.year}, {i:%H:%M} IST"


def hours_between(now: datetime, due: datetime) -> float:
    """Hours from `now` to `due`, to one decimal; negative when past.

    Rounds halves up, as JavaScript's Math.round does (-0.25 → -0.2), not to even as
    Python's round() does, so the numbers match the clinic app's."""
    ms = (due - now) // timedelta(milliseconds=1)
    return math.floor(ms / 3_600_000 * 10 + 0.5) / 10


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})")


def _in_words(value) -> str | None:
    """"Sat 2 Jan 2027" for a date and "Thu 31 Dec 2026, 18:26 IST" for a time. None for anything else."""
    try:
        if _DATE.fullmatch(value):
            d = date.fromisoformat(value)
            return ist_text(datetime(d.year, d.month, d.day, tzinfo=IST)).split(",")[0]
        if _TIME.fullmatch(value):
            return ist_text(parse_iso(value))
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def with_weekdays(data):
    """A tool's result, with every date also as text, next to it: due_date and due_date_text. An LLM adds a weekday to a date that has
    none, and it is often the wrong one. The date itself stays, because tools need it in that form."""
    if isinstance(data, list):
        return [with_weekdays(x) for x in data]
    if not isinstance(data, dict):
        return data
    out = {}
    for k, v in data.items():
        out[k] = with_weekdays(v)
        text = _in_words(v)
        if text and f"{k}_text" not in data and text not in data.values():
            out[f"{k}_text"] = text
    return out
