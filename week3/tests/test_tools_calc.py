"""The pure tools: deadline_calculator, breach_applicability and dpdp_penalty_lookup, with every error."""

import itertools
import re

import pytest

from clinic_agent.tools import run_tool
from clinic_agent.tools.calc import PENALTIES
from conftest import FakeEnv

ENV = FakeEnv()


def calc(**args):
    return run_tool("deadline_calculator", args, ENV)


# ---- deadline_calculator -----------------------------------------------------------------

@pytest.mark.parametrize("rule, start, due", [
    ("cert_in_6h", "2026-12-19T09:40:00+05:30", "2026-12-19T15:40:00+05:30"),
    ("board_initial_24h", "2026-12-19T09:40:00+05:30", "2026-12-20T09:40:00+05:30"),
    ("board_report_72h", "2026-12-19T09:40:00+05:30", "2026-12-22T09:40:00+05:30"),
    ("rights_ack_2_working_days", "2026-12-19T10:00:00+05:30", "2026-12-22T10:00:00+05:30"),  # Sat → Mon, Tue: Sunday skipped
    ("rights_target_30_days", "2026-12-19T10:00:00+05:30", "2027-01-18T10:00:00+05:30"),
    ("cert_in_6h", "2026-12-31T23:30:00+05:30", "2027-01-01T05:30:00+05:30"),                 # midnight, month and year end
    ("cert_in_6h", "2026-12-19T04:10:00Z", "2026-12-19T15:40:00+05:30"),                      # UTC in, IST out
    ("rights_ack_2_working_days", "2026-12-26T23:59:00+05:30", "2026-12-29T23:59:00+05:30"),  # Sat night: Sunday still skipped
])
def test_each_rule(rule, start, due):
    r = calc(rule=rule, start=start)
    assert r["ok"], r
    assert r["data"]["due"] == due


def test_hours_left_and_overdue_from_now():
    r = calc(rule="cert_in_6h", start="2026-12-19T09:40:00+05:30")  # now is 11:30 IST
    assert (r["data"]["hours_left"], r["data"]["overdue"]) == (4.2, False)
    assert r["data"]["due_text"] == "Sat 19 Dec 2026, 15:40 IST"
    r = calc(rule="cert_in_6h", start="2026-12-19T02:00:00+05:30")
    assert (r["data"]["hours_left"], r["data"]["overdue"]) == (-3.5, True)


def test_a_shorter_published_period_caps_the_target():
    r = calc(rule="rights_target_30_days", start="2026-12-01T10:00:00+05:30", response_days=15)
    assert r["data"]["due"] == "2026-12-16T10:00:00+05:30"
    assert r["data"]["overdue"] is True
    assert calc(rule="rights_target_30_days", start="2026-12-01T10:00:00+05:30", response_days=45)["data"]["due"] == "2026-12-31T10:00:00+05:30"
    assert calc(rule="rights_target_30_days", start="2026-12-01T10:00:00+05:30", response_days=15.0)["ok"]  # Gemini sends 15.0


def test_acknowledging_notes_public_holidays():
    assert "Public holidays" in calc(rule="rights_ack_2_working_days", start="2026-12-19T10:00:00+05:30")["data"]["note"]
    assert "note" not in calc(rule="cert_in_6h", start="2026-12-19T10:00:00+05:30")["data"]


@pytest.mark.parametrize("args, message", [
    ({"rule": "cert_in_6h", "start": "19 Dec 9:40"}, r"ISO 8601.*\+05:30"),
    ({"rule": "cert_in_6h", "start": "2026-12-19T09:40:00"}, r"with an offset"),
    ({"rule": "cert_in_6h", "start": "2026-12-19"}, r"with an offset"),
    ({"rule": "cert_in_6h"}, r"ISO 8601"),
    ({"rule": "cert_in_6h", "start": "2026-13-45T09:40:00+05:30"}, r"not a real date"),
    ({"rule": "gdpr_72h", "start": "2026-12-19T09:40:00+05:30"}, r"Unknown rule.*cert_in_6h"),
    ({"start": "2026-12-19T09:40:00+05:30"}, r"Unknown rule"),
    ({"rule": "cert_in_6h", "start": "2026-12-19T09:40:00+05:30", "response_days": 10}, r"only for rights_target_30_days"),
    ({"rule": "rights_target_30_days", "start": "2026-12-19T09:40:00+05:30", "response_days": 120}, r"1 to 90"),
    ({"rule": "rights_target_30_days", "start": "2026-12-19T09:40:00+05:30", "response_days": 0}, r"1 to 90"),
    ({"rule": "rights_target_30_days", "start": "2026-12-19T09:40:00+05:30", "response_days": 7.5}, r"whole number"),
    ({"rule": "rights_target_30_days", "start": "2026-12-19T09:40:00+05:30", "response_days": True}, r"whole number"),
])
def test_deadline_errors_say_what_to_do(args, message):
    r = run_tool("deadline_calculator", args, ENV)
    assert r["ok"] is False
    assert re.search(message, r["error"]), r["error"]


# ---- breach_applicability ----------------------------------------------------------------

CERT_IN = "Report to CERT-In"
BOARD = "Tell the Data Protection Board and each affected patient"
REPORT = "Detailed report to the Board"


@pytest.mark.parametrize("is_cyber, personal, children", list(itertools.product([True, False], ["yes", "no", "unknown"], [True, False])))
def test_breach_applicability_all_12_combinations(is_cyber, personal, children):
    r = run_tool("breach_applicability", {"is_cyber": is_cyber, "personal_data": personal, "children_affected": children}, ENV)
    assert r["ok"], r
    d = r["data"]
    want = ([CERT_IN] if is_cyber else []) + ([BOARD, REPORT] if personal != "no" else [])
    assert d["applies"] == want
    rules = [c["rule"] for c in d["next_calls"]]
    assert rules == (["cert_in_6h"] if is_cyber else []) + (["board_initial_24h", "board_report_72h"] if personal != "no" else [])
    notes = " ".join(d.get("notes", []))
    assert ("guardian" in notes) == (children and personal != "no")
    assert ("No legal clock" in notes) == (not is_cyber and personal == "no")
    if personal == "unknown":
        assert "until the clinic knows" in d["clocks"][1]["why"]


def test_breach_applicability_children_can_be_left_out():
    assert run_tool("breach_applicability", {"is_cyber": False, "personal_data": "yes"}, ENV)["data"]["applies"] == [BOARD, REPORT]


@pytest.mark.parametrize("args, message", [
    ({"is_cyber": "yes", "personal_data": "yes"}, "is_cyber must be true or false"),
    ({"personal_data": "yes"}, "is_cyber must be true or false"),
    ({"is_cyber": True, "personal_data": "maybe"}, "use unknown"),
    ({"is_cyber": True}, "personal_data must be yes, no or unknown"),
    ({"is_cyber": True, "personal_data": "yes", "children_affected": "no"}, "children_affected must be true or false"),
])
def test_breach_applicability_errors(args, message):
    r = run_tool("breach_applicability", args, ENV)
    assert r["ok"] is False and message in r["error"]


# ---- dpdp_penalty_lookup -----------------------------------------------------------------

@pytest.mark.parametrize("obligation, item, cap", [
    ("security_safeguards", 1, "up to ₹250 crore"),
    ("breach_notification", 2, "up to ₹200 crore"),
    ("children", 3, "up to ₹200 crore"),
    ("significant_data_fiduciary", 4, "up to ₹150 crore"),
    ("data_principal_duties", 5, "up to ₹10,000"),
    ("voluntary_undertaking", 6, "up to the penalty for the breach the undertaking was about"),
    ("other", 7, "up to ₹50 crore"),
])
def test_penalty_for_every_schedule_item(obligation, item, cap):
    r = run_tool("dpdp_penalty_lookup", {"obligation": obligation}, ENV)
    assert r["ok"]
    assert (r["data"]["schedule_item"], r["data"]["maximum_penalty"]) == (item, cap)
    assert "maximum" in r["data"]["note"]


def test_penalty_rupee_amounts_match_the_text():
    assert PENALTIES["security_safeguards"][3] == 2_500_000_000
    assert PENALTIES["data_principal_duties"][3] == 10_000
    assert len(PENALTIES) == 7


def test_unknown_obligation_explains_the_mapping():
    r = run_tool("dpdp_penalty_lookup", {"obligation": "rule6"}, ENV)
    assert r["ok"] is False
    assert "security_safeguards" in r["error"] and "Rule 6 → security_safeguards" in r["error"]
