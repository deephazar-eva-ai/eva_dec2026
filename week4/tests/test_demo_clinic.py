"""The demo clinic: a real sign-in cookie, roles, read-only, and every endpoint in the shape the tools read."""

import json
import urllib.error
import urllib.request

import pytest

from clinic_agent.env import CliEnv
from clinic_agent.examples import sign_in
from clinic_agent.tools import CLINIC_TOOLS, run_tool
from clinic_data import CALLS

PATHS = ["/api/governance/readiness", "/api/rights-cases?status=open", "/api/incidents", "/api/governance/security",
         "/api/governance/vendors", "/api/privacy/notices/current?lang=en", "/api/privacy/notices/readiness", "/api/governance/training",
         "/api/governance/devices"]


def get(url, cookie=""):
    req = urllib.request.Request(url, headers={"cookie": cookie} if cookie else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_sign_in_sets_a_strict_http_only_cookie(demo_clinic):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    req = urllib.request.Request(demo_clinic + "/signin", data=b"role=owner", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.build_opener(NoRedirect).open(req)
    assert e.value.code == 303
    cookie = e.value.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie


@pytest.mark.parametrize("path", PATHS)
def test_signed_out_is_401(demo_clinic, path):
    assert get(demo_clinic + path)[0] == 401


@pytest.mark.parametrize("path", PATHS)
def test_the_owner_reads_everything(demo_clinic, path):
    status, body = get(demo_clinic + path, sign_in(demo_clinic, "owner"))
    assert status == 200 and json.loads(body)


@pytest.mark.parametrize("path", PATHS)
def test_the_receptionist_reads_only_privacy_requests(demo_clinic, path):
    status, _ = get(demo_clinic + path, sign_in(demo_clinic, "receptionist"))
    assert status == (200 if path.startswith("/api/rights-cases") else 403)


def test_it_is_read_only(demo_clinic):
    req = urllib.request.Request(demo_clinic + "/api/incidents", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 405


@pytest.mark.parametrize("name", sorted(CLINIC_TOOLS))
def test_every_clinic_tool_works_against_it_and_leaks_nothing(demo_clinic, tmp_path, name):
    env = CliEnv(demo_clinic, sign_in(demo_clinic, "owner"))
    r = run_tool(name, CALLS[name][0], env)
    assert r["ok"], r
    text = json.dumps(r, ensure_ascii=False)
    # The demo clinic's fictional patients, and the contact details it keeps for vendors and checklists.
    for secret in ["Asha", "Kiran Sample", "Neel Testwala", "Farah", "+91", "patientId", "Sunil", "Nisha", "textbridge.example", "SN-DEMO", "own iPhone"]:
        assert secret not in text, (name, secret)


def test_the_demo_data_tells_a_consistent_story(demo_clinic, tmp_path):
    env = CliEnv(demo_clinic, sign_in(demo_clinic, "owner"))
    gaps = {r["rule"]: r for r in run_tool("get_readiness_gaps", {"only_gaps": True}, env)["data"]["rules"]}
    assert "3 security checklist item(s) not answered" in gaps["rule6"]["gaps"]
    assert run_tool("get_security_checklist", {"only_open": False}, env)["data"]["counts"]["not_answered"] == 3
    vendors = run_tool("get_vendor_status", {"only_problems": True}, env)["data"]["vendors"]
    assert any(v["vendor"] == "Sunrise Diagnostics Lab" and "Keeps reasonable security safeguards (Rule 6)" in v["missing_clauses"] for v in vendors)
    notice = run_tool("get_notice_status", {"only_problems": True}, env)["data"]
    assert [x["language"] for x in notice["languages"]] == ["Marathi"]
    incidents = run_tool("list_open_deadlines", {"kind": "incidents"}, env)["data"]["incidents"]
    assert [i["number"] for i in incidents] == ["INC-2026-0003", "INC-2026-0002"]
