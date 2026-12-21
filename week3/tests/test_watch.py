"""The deadline watch: crossings, the first check, errors, privacy, the host messages and the CLI."""

import os
import re
import subprocess
import sys
from datetime import timedelta

import pytest

import clinic_data as D
from clinic_agent.logs import steps_to_markdown
from clinic_agent.watch import DeadlineWatch, alert_question, summary
from conftest import NOW, ROOT, FakeEnv, HostProcess, ok_json

ROUTES = {"/api/rights-cases?status=open": ok_json(D.CASES), "/api/incidents": ok_json(D.INCIDENTS)}
# At NOW, INC-1's CERT-In clock has exactly 1.5 hours left; R-1 is due to be acknowledged in 47 hours.


def env_at(minutes=0, routes=ROUTES):
    return FakeEnv(routes, now=NOW + timedelta(minutes=minutes))


def test_the_first_check_lists_the_clocks_and_never_alerts():
    r = DeadlineWatch(2).check(env_at())
    assert r["ok"] and r["check"] == 1 and (r["clocks"], r["overdue"]) == (3, 0)
    assert r["next"]["key"] == "INC-1 Report to CERT-In (6 hours)" and r["next"]["hours_left"] == 1.5
    assert [c["key"] for c in r["already_below"]] == ["INC-1 Report to CERT-In (6 hours)"]
    assert r["crossed"] == [] and r["question"] is None
    assert "Already below the line when the watch started (no alert)" in summary(r)


def test_a_clock_crossing_the_line_alerts_once():
    w = DeadlineWatch(1.4)
    assert w.check(env_at(0))["crossed"] == []      # 1.5 h left: above the line
    assert w.check(env_at(5))["crossed"] == []      # 1.42 h
    r = w.check(env_at(7))                          # 1.38 h: crossed
    assert [c["key"] for c in r["crossed"]] == ["INC-1 Report to CERT-In (6 hours)"]
    assert r["question"].startswith("Deadline watch alert: a clock has just gone below 1.4 hours left. INC-1: Report to CERT-In (6 hours), due Sat 19 Dec 2026, 13:00 IST (1.38 hours left).")
    assert r["question"].endswith("What must we do now, and by when?")
    assert "CROSSED: INC-1" in summary(r)
    assert w.check(env_at(8))["crossed"] == []      # still below: no second alert


def test_overdue_clocks_and_acknowledgements_are_watched():
    w = DeadlineWatch(1)
    w.check(env_at(0))
    r = w.check(env_at(47 * 60 - 30))               # R-1's acknowledgement has 0.5 h left; CERT-In long overdue
    assert [c["key"] for c in r["crossed"]] == ["INC-1 Report to CERT-In (6 hours)", "R-1 acknowledge"]
    assert "hours overdue" in r["question"] and "2 clocks have just gone below 1 hours left" in r["question"]
    assert r["overdue"] == 1 and r["next"]["key"] == "R-1 acknowledge"


def test_no_patient_detail_reaches_the_alert():
    w = DeadlineWatch(1.4)
    w.check(env_at(0))
    r = w.check(env_at(7))
    text = summary(r) + str(r)
    for s in D.SENTINELS:
        assert s not in text


def test_a_clinic_error_is_reported_not_raised():
    r = DeadlineWatch(2).check(env_at(routes={"/api/rights-cases?status=open": (401, "{}")}))
    assert r["ok"] is False and r["error"].startswith("Not signed in to the clinic app.")
    assert summary(r).startswith("check 1 at 11:30:00: Not signed in")


@pytest.mark.parametrize("bad", [0, -1, "2", None, True, 24 * 60 + 1])
def test_the_alert_line_must_be_a_sensible_number(bad):
    with pytest.raises(ValueError, match="above 0"):
        DeadlineWatch(bad)


def test_watch_steps_appear_in_the_markdown_log():
    md = steps_to_markdown([{"kind": "watch", "text": "check 1: 3 open clocks"}])
    assert "⏱ **Deadline watch** (no LLM call): check 1: 3 open clocks" in md


def test_alert_question_names_each_clock():
    c = {"item": "INC-9", "clock": "Board", "due": "2026-12-19T13:00:00+05:30", "hours_left": 0.5}
    assert "INC-9: Board, due Sat 19 Dec 2026, 13:00 IST (0.50 hours left)" in alert_question([c], 1)


# ---- the native messaging host -----------------------------------------------------------

def panel(path):
    status, body = ROUTES.get(path, (404, "{}"))
    return {"status": status, "body": body}


def test_the_host_runs_the_watch_without_calling_the_llm(host_env, fake_gemini):
    h = HostProcess(host_env)
    try:
        h.send({"type": "hello", "api_key": "AIzaTESTKEY", "model": "gemini-2.5-flash", "clinic_url": "http://127.0.0.1:8795"})
        h.until("ready")
        h.send({"type": "watch_start", "threshold_hours": 1.5})
        msgs = h.until("watch_result", answer=panel)
        assert [m["path"] for m in msgs if m["type"] == "clinic_get"] == ["/api/rights-cases?status=open", "/api/incidents"]
        r = msgs[-1]
        assert r["ok"] and r["check"] == 1 and r["clocks"] >= 1 and r["summary"].startswith("check 1 at ")
        h.send({"type": "watch_check"})
        assert h.until("watch_result", answer=panel)[-1]["check"] == 2
        assert fake_gemini.requests == []          # no LLM call for a check

        h.send({"type": "watch_stop"})
        h.until("watch_stopped")
        h.send({"type": "watch_check"})
        r = h.until("watch_result")[-1]
        assert r == {"type": "watch_result", "ok": False, "error": "The watch isn't running: start it first.", "stopped": True}
        h.send({"type": "watch_start", "threshold_hours": 0})
        assert "above 0" in h.until("watch_result")[-1]["error"]
    finally:
        h.close()


# ---- cli/watch.py -------------------------------------------------------------------------

def test_the_cli_watch_checks_the_demo_clinic(host_env):
    env = {**os.environ, **host_env, "GEMINI_API_KEY": "AIzaFAKE"}
    r = subprocess.run([sys.executable, "cli/watch.py", "--demo", "--threshold", "next", "--max-checks", "1"],
                       cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1, r.stdout + r.stderr          # one check, no crossing yet
    assert "⏱ Watching http://127.0.0.1:" in r.stdout and "check 1 at " in r.stdout
    assert "No clock crossed" in r.stdout
    assert "Next deadline: INC-2026-0003: Report to CERT-In" in r.stdout   # the demo's soonest running clock
    assert re.search(r"alert below 1\.4[89] h", r.stdout)  # "next": 36 s below 1.5 h, rounded to 0.01 h
