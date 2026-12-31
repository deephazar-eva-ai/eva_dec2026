"""A stand-in for the clinic app, with fictional data, so the agent can be tried without the real
(private) clinic app. It answers the read-only API paths the tools use, in the same shapes as the
clinic app, and needs a sign-in like the real one: a session cookie that is HttpOnly and
SameSite=Strict.

    python3 demo_clinic/server.py            → http://127.0.0.1:8795
    PORT=9000 python3 demo_clinic/server.py

Two sign-ins: the owner (sees everything) and the receptionist (privacy requests only; the
governance, privacy and incident paths answer 403, as in the clinic app).

Dates are set relative to when the server starts, so there is always something due soon.
Every name below is made up.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clinic_agent.env import CliEnv  # noqa: E402
from clinic_agent.rules import IST, case_deadlines, case_sla, incident_deadlines, iso_utc  # noqa: E402
from demo_clinic.mcp import DEMO_TOKEN, handle as handle_mcp  # noqa: E402

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
RESPONSE_DAYS = 45  # the clinic's published response period


def build(started: datetime) -> dict:
    """All the fictional data, relative to `started`."""
    ago = lambda d: started - d  # noqa: E731
    iso = iso_utc
    owner = {"id": "s1", "name": "Dr Meera Rao"}
    contact = {"id": "s2", "name": "Ravi Kumar"}

    readiness = [
        {"rule": r, "label": label, "owner": o, "ready": not gaps, "gaps": gaps}
        for r, label, o, gaps in [
            ("rule3", "Rule 3: notice before consent, in the patient’s language", contact, ["No notice in Marathi"]),
            ("rule6", "Rule 6: reasonable security safeguards", owner, ["3 security checklist item(s) not answered", "Lab partner: no security clause"]),
            ("rule7", "Rule 7: breach intimation (CERT-In, Board, patients)", contact, []),
            ("rule8", "Rule 8: erase when no longer needed; keep logs a year", None, ["2 deletion proposal(s) waiting more than 14 days"]),
            ("rule9", "Rule 9: published privacy contact, in every response", contact, []),
            ("rule10", "Rule 10: verifiable parental consent for children", contact, ["4 child record(s) with a guardian not yet verified"]),
            ("rule11", "Rule 11: consent from the lawful guardian of a person with disability", None, []),
            ("rule12", "Rule 12: children’s health-care exemption, and no promotion to children", owner, []),
            ("rule13", "Rule 13: Significant Data Fiduciary duties (only if the clinic is notified)", None, []),
            ("rule14", "Rule 14: how to exercise rights, response period, nominee", owner, ["How to nominate someone"]),
        ]
    ]

    def rights_case(number, patient_name, kind, received, acknowledged=None, verification="pending", status="open"):
        d = case_deadlines(received, RESPONSE_DAYS)
        return {
            "id": secrets.token_hex(8), "number": number, "patientId": secrets.token_hex(8), "patientName": patient_name,
            "type": kind, "channel": "desk", "requester": "patient", "receivedAt": iso(received),
            "verification": verification, "status": status, "outcome": None,
            "ackDueAt": iso(d["ack_due_at"]), "acknowledgedAt": acknowledged and iso(acknowledged),
            "targetAt": iso(d["target_at"]), "dueAt": iso(d["due_at"]), "closedAt": None,
        }

    cases = [
        rights_case("R-2026-0007", "Asha Demo-Patil", "access", ago(1 * DAY)),
        rights_case("R-2026-0005", "Kiran Sample", "erasure", ago(27 * DAY + 2 * HOUR), ago(26 * DAY), "verified"),
        rights_case("R-2026-0004", "Neel Testwala", "correction", ago(4 * DAY + 3 * HOUR)),
        rights_case("R-2026-0002", "Farah Example", "withdrawal", ago(40 * DAY), ago(39 * DAY), "verified", "closed"),
    ]

    def incident(number, scenario, aware, is_cyber, personal, sent=None, status="open"):
        d = incident_deadlines(aware)
        return {
            "id": secrets.token_hex(8), "number": number, "scenario": scenario, "source": "staff",
            "awareAt": iso(aware), "reportedAt": iso(aware), "status": status, "isCyber": is_cyber, "personalData": personal,
            # Worked out when the list is read (see clocks_now).
            "_due": {"cert_in": d["cert_in_due"], "board_initial": d["board_initial_due"], "board_report": d["board_report_due"]},
            "_applies": {"cert_in": is_cyber, "board_initial": personal != "no", "board_report": personal != "no"},
            "_sent": sent or {},
            # A patient detail the clinic app keeps on an incident; the tool must never pass it on.
            "notes": "Laptop had Asha Demo-Patil's scan on the desktop",
        }

    incidents = [
        incident("INC-2026-0003", "lost_device", ago(4.5 * HOUR), True, "yes"),
        incident("INC-2026-0002", "wrong_recipient", ago(30 * HOUR), False, "yes", {"board_initial": ago(10 * HOUR)}),
        incident("INC-2026-0001", "suspicious_login", ago(20 * DAY), True, "no", {"cert_in": ago(20 * DAY - 3 * HOUR)}, "closed"),
    ]

    day = lambda d: (started + d).astimezone(IST).date().isoformat()  # noqa: E731
    security_rows = [
        ("two_factor_accounts", "Two-step sign-in on clinic email, cloud storage and WhatsApp Business", "done", -40, False),
        ("unique_logins", "Everyone has their own login everywhere; passwords kept in a password manager", "partial", -40, False),
        ("updates", "Automatic updates for computers, phones and browsers", "done", -200, True),
        ("antivirus", "Licensed antivirus on every computer", "done", -40, False),
        ("device_encryption", "Laptops encrypted; phones locked with a PIN", "not_done", -40, False),
        ("remote_wipe", "Remote wipe set up on phones and laptops used for work", None, None, False),
        ("no_pen_drives", "No pen drives for patient files (secure links instead)", "done", -40, False),
        ("offline_backup", "Offline backup of any files kept outside the app", None, None, False),
        ("paper_records", "Paper records in locked cabinets; shredding for disposal", "done", -40, False),
        ("visitors", "Visitor register; patients don’t see screens or files of others", "not_applicable", -40, False),
        ("clean_desk", "Clean desk and screen lock when away", "done", -40, False),
        ("phishing_training", "Staff know how to spot fake calls, messages and emails", None, None, False),
    ]
    security = [
        {
            "control": c, "label": label, "status": status,
            "evidenceRef": "Asked Ravi Kumar, +91 98200 00000" if c == "unique_logins" else None,
            "reviewedAt": iso(started + reviewed * DAY) if reviewed is not None else None,
            "nextReview": day((reviewed + 180) * DAY) if reviewed is not None else None,
            "overdue": overdue,
        }
        for c, label, status, reviewed, overdue in security_rows
    ]

    all_clauses = ["purpose", "security", "confidentiality", "breach_24h", "subprocessor", "rights_help", "erase_return", "audit"]
    clauses = lambda missing=(): {k: {"present": k not in missing, "evidenceRef": None} for k in all_clauses}  # noqa: E731
    vendors = [
        {
            "id": secrets.token_hex(8), "name": "Sunrise Diagnostics Lab", "category": "lab", "isPlatform": False,
            "receivesPatientData": True, "dpaStatus": "requested", "dpaSignedOn": None, "dpaRef": None,
            "storageCountry": "IN", "incidentContact": "Sunil Pathak, +91 98111 11111", "breachNoticeHours": None,
            "ddReviewedAt": iso(ago(100 * DAY)), "ddNextReview": day(80 * DAY), "offboardedAt": None,
            "erasureConfirmedAt": None, "erasureRef": None, "clauses": clauses(("security", "breach_24h", "audit")),
            "dd": {}, "activities": ["lab_tests"],
            "flags": [{"code": "no_security_clause", "severity": "high", "text": "Gets patient data without a security clause in its contract",
                       "link": "/governance/vendors", "requirement": "R12.10", "why": "", "steps": []}],
        },
        {
            "id": secrets.token_hex(8), "name": "TextBridge SMS", "category": "messaging", "isPlatform": False,
            "receivesPatientData": True, "dpaStatus": "signed", "dpaSignedOn": day(-400 * DAY), "dpaRef": "DPA-TB-2025",
            "storageCountry": "IN", "incidentContact": "support@textbridge.example", "breachNoticeHours": 24,
            "ddReviewedAt": iso(ago(400 * DAY)), "ddNextReview": day(-35 * DAY), "offboardedAt": None,
            "erasureConfirmedAt": None, "erasureRef": None, "clauses": clauses(), "dd": {}, "activities": ["reminders"], "flags": [],
        },
        {
            "id": secrets.token_hex(8), "name": "CloudSafe Backup", "category": "storage", "isPlatform": False,
            "receivesPatientData": True, "dpaStatus": "signed", "dpaSignedOn": day(-90 * DAY), "dpaRef": "CSB-114",
            "storageCountry": "IN", "incidentContact": "Nisha Rao, +91 98222 22222", "breachNoticeHours": 12,
            "ddReviewedAt": iso(ago(90 * DAY)), "ddNextReview": day(275 * DAY), "offboardedAt": None,
            "erasureConfirmedAt": None, "erasureRef": None, "clauses": clauses(), "dd": {}, "activities": ["backup"], "flags": [],
        },
        {
            "id": secrets.token_hex(8), "name": "OldBill Accounting", "category": "billing", "isPlatform": False,
            "receivesPatientData": True, "dpaStatus": "signed", "dpaSignedOn": day(-900 * DAY), "dpaRef": None,
            "storageCountry": "IN", "incidentContact": None, "breachNoticeHours": None,
            "ddReviewedAt": None, "ddNextReview": None, "offboardedAt": iso(ago(60 * DAY)),
            "erasureConfirmedAt": iso(ago(50 * DAY)), "erasureRef": None, "clauses": clauses(), "dd": {}, "activities": [], "flags": [],
        },
    ]

    notice_current = {
        "id": secrets.token_hex(8), "version": "2026-11", "lang": "en", "title": "How Sunrise Family Clinic uses your information",
        "body": "…the full notice text…", "sha256": secrets.token_hex(32), "effectiveFrom": iso(ago(30 * DAY)),
        "isDraftTranslation": False, "purposeCodes": ["care", "billing", "sms_reminders"],
    }
    notice_readiness = [
        {"lang": "en", "isDraftTranslation": False, "draftStrings": 0, "purposesInEnglish": []},
        {"lang": "hi", "isDraftTranslation": False, "draftStrings": 0, "purposesInEnglish": []},
        {"lang": "mr", "isDraftTranslation": True, "draftStrings": 14,
         "purposesInEnglish": [{"code": "sms_reminders", "reason": "no_translation"}]},
    ]

    staff = [
        ("s1", "Dr Meera Rao", "owner", True),
        ("s2", "Ravi Kumar", "privacy_contact", True),
        ("s3", "Priya Nair", "reception", False),
        ("s4", "Arjun Shah", "clinician", True),
        ("s5", "Lata Joshi", "reception", True),
    ]
    training_rows = [
        ("s1", "induction", -120, -110, False),
        ("s2", "privacy_contact", -120, -100, False),
        ("s2", "incident_response", -60, -50, False),
        ("s3", "induction", -40, None, True),
        ("s3", "reception", -30, None, True),
        ("s4", "clinician", -90, -85, False),
        ("s4", "incident_response", -20, None, True),
        ("s5", "reception", -100, -95, False),
    ]
    names = {s[0]: s for s in staff}
    training = {
        "records": [
            {
                "id": secrets.token_hex(8), "staffId": sid, "staffName": names[sid][1], "role": names[sid][2], "module": module,
                "assignedAt": iso(started + (due - 14) * DAY), "dueAt": iso(started + due * DAY),
                "completedAt": iso(started + done * DAY) if done is not None else None,
                "refresherDue": day((done + 365) * DAY) if done is not None else None, "overdue": overdue,
            }
            for sid, module, due, done, overdue in training_rows
        ],
        "acknowledgements": [
            {"staffId": sid, "name": name, "role": role, "acknowledgedAt": iso(ago(100 * DAY)) if acked else None, "version": "v2" if acked else None}
            for sid, name, role, acked in staff
        ],
    }
    def device(tag, name, kind, location, who, attention, programs, *, ownership="clinic", patient=True, internet=False):
        return {
            "id": secrets.token_hex(8), "assetTag": tag, "name": name, "kind": kind, "ownership": ownership, "maker": None, "model": None,
            "serialNo": f"SN-DEMO-{tag}", "location": location, "owner": who, "vendor": None, "holdsPatientData": patient, "internetFacing": internet,
            "status": "in_use", "confirmedAt": iso(ago(20 * DAY)), "confirmDue": False, "attention": attention, "software": programs,
        }

    def program(code, name, vendor, version, *findings, update_to=None):
        return {
            "id": secrets.token_hex(8), "product": code, "name": name, "vendor": vendor, "version": version,
            "versionSeenAt": iso(ago(20 * DAY)) if version else None, "source": "manual", "updateTo": update_to,
            "supportEnds": None, "supportEnded": False,
            "findings": [
                {"id": secrets.token_hex(8), "cve": cve, "state": state, "fixedIn": update_to, "ransomware": ransomware, "added": added, "what": what,
                 "firstSeenAt": iso(ago(5 * DAY)), "acceptedReason": None, "acceptedUntil": None}
                for cve, state, ransomware, added, what in findings
            ],
        }

    # The CVEs are real; the devices are not. The real clinic app compares versions; the demo only repeats an answer.
    devices = {
        "devices": [
            device("FW-01", "Firewall", "firewall", "Server room", contact, "update_now", [
                program("fortios", "Fortinet FortiGate (FortiOS)", "Fortinet", "7.0.13",
                        ("CVE-2024-21762", "affected", True, "2024-02-09", "Fortinet FortiOS out-of-bound write"), update_to="7.0.14")],
                patient=False, internet=True),
            device("PC-01", "Front desk computer", "desktop", "Front desk", contact, "none", [program("chrome", "Google Chrome", "Google", "143.0.7499.170")]),
            device("PC-02", "Accounts computer", "desktop", "Accounts", contact, "check_version", [
                program("winrar", "WinRAR", "RARLAB", None, ("CVE-2025-8088", "possibly_affected", False, "2025-08-12", "RARLAB WinRAR path traversal"))]),
            device("PH-01", "Dr Rao's own iPhone", "phone", "With its owner", owner, "not_checked", [], ownership="staff_personal"),
        ],
        "lists": {"fetchedAt": iso(ago(3 * HOUR)), "old": False},
    }
    return {"devices": devices, "readiness": readiness, "cases": cases, "incidents": incidents, "security": security, "vendors": vendors,
            "notice_current": notice_current, "notice_readiness": notice_readiness, "training": training}


LABELS = {
    "cert_in": "Report to CERT-In (6 hours)",
    "board_initial": "Tell the Board and affected patients (without delay)",
    "board_report": "Detailed report to the Board (72 hours)",
}


def clocks_now(i: dict, now: datetime) -> list[dict]:
    """Each clock's state now, as the clinic app words it: due soon is under 2 hours to go."""
    out = []
    for key, label in LABELS.items():
        due, done, applies = i["_due"][key], i["_sent"].get(key), i["_applies"][key]
        if not applies:
            state = "not_needed"
        elif done:
            state = "done" if done <= due else "done_late"
        elif now > due:
            state = "overdue"
        elif due - now < 2 * HOUR:
            state = "due_soon"
        else:
            state = "on_time"
        out.append({"key": key, "label": label, "dueAt": iso_utc(due), "applies": applies, "doneAt": done and iso_utc(done), "state": state})
    return out


ROLES = {"owner": "Dr Meera Rao (owner)", "receptionist": "Lata Joshi (receptionist)"}
# The paths the receptionist may read (privacy requests); the rest answer 403, as in the clinic app.
DESK_PATHS = {"/api/rights-cases"}


def make_server(port: int = 8795, host: str = "127.0.0.1", *, quiet: bool = False, now=None) -> ThreadingHTTPServer:
    clock = now or (lambda: datetime.now(timezone.utc))
    started = clock().replace(second=0, microsecond=0)  # whole minutes, so times read cleanly
    data = build(started)
    sessions: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "DemoClinic/1"

        def log_message(self, fmt, *args):  # one line per request: shows the agent only reads
            if not quiet:
                sys.stderr.write(f"{datetime.now().isoformat(timespec='seconds')} {fmt % args}\n")

        def _session(self) -> str | None:
            for part in (self.headers.get("cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "demo_session" and v in sessions:
                    return sessions[v]
            return None

        def _send(self, status: int, body, ctype="application/json; charset=utf-8", headers=None):
            raw = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False) if ctype.startswith("application/json") else body).encode()
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("cache-control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _page(self, role):
            if role:
                who = f"<p>✅ Signed in as <b>{ROLES[role]}</b>.</p><form method='post' action='/signout'><button>Sign out</button></form>"
            else:
                who = ("<p>Not signed in.</p><form method='post' action='/signin'><button name='role' value='owner'>Sign in as the owner</button> "
                       "<button name='role' value='receptionist'>Sign in as the receptionist</button></form>")
            return f"""<!doctype html><meta charset="utf-8"><title>Demo clinic</title>
<style>body{{font:15px system-ui;max-width:640px;margin:40px auto;padding:0 16px;color:#1d2430}}code{{background:#eef1f5;padding:1px 4px}}button{{font:inherit}}</style>
<h1>Sunrise Family Clinic <small>(demo)</small></h1>
<p>A stand-in for the clinic app, with <b>fictional data</b>, for the Clinic Desk Agent.</p>
{who}
<p>Read-only API used by the agent: <code>/api/governance/readiness</code>, <code>/api/rights-cases?status=open</code>,
<code>/api/incidents</code>, <code>/api/governance/security</code>, <code>/api/governance/vendors</code>,
<code>/api/privacy/notices/current</code>, <code>/api/privacy/notices/readiness</code>, <code>/api/governance/training</code>, <code>/api/governance/devices</code>.</p>"""

        def do_GET(self):
            url = urlsplit(self.path)
            role = self._session()
            if url.path == "/":
                return self._send(200, self._page(role), "text/html; charset=utf-8")
            if not url.path.startswith("/api/"):
                return self._send(404, {"error": "Not found."})
            if not role:
                return self._send(401, {"error": "Sign in first."})
            if role != "owner" and url.path not in DESK_PATHS:
                return self._send(403, {"error": "You don't have access to this."})
            now = clock()
            q = parse_qs(url.query)
            p = url.path
            if p == "/api/governance/readiness":
                return self._send(200, data["readiness"])
            if p == "/api/rights-cases":
                status = (q.get("status") or [None])[0]
                if status and status not in ("open", "closed"):
                    return self._send(400, {"error": "status must be open or closed"})
                rows = [{**c, "sla": case_sla(c, now)} for c in data["cases"] if not status or c["status"] == status]
                return self._send(200, rows)
            if p == "/api/incidents":
                rows = [{k: v for k, v in i.items() if not k.startswith("_")} | {"clocks": clocks_now(i, now)} for i in data["incidents"]]
                return self._send(200, rows)
            if p == "/api/governance/security":
                return self._send(200, data["security"])
            if p == "/api/governance/vendors":
                return self._send(200, data["vendors"])
            if p == "/api/privacy/notices/current":
                lang = (q.get("lang") or ["en"])[0]
                if lang != "en":
                    return self._send(404, {"error": "No published notice in that language."})
                return self._send(200, data["notice_current"])
            if p == "/api/privacy/notices/readiness":
                return self._send(200, data["notice_readiness"])
            if p == "/api/governance/devices":
                return self._send(200, data["devices"])
            if p == "/api/governance/training":
                return self._send(200, data["training"])
            return self._send(404, {"error": "Not found."})

        def do_POST(self):
            url = urlsplit(self.path)
            length = int(self.headers.get("content-length") or 0)
            if url.path == "/mcp":
                if not 0 <= length <= 64 * 1024:
                    return self._send(413, {"message": "That is too much text."})
                inside = secrets.token_hex(16)   # a session of its own for this one request: its tools read this same server
                sessions[inside] = "owner"
                try:
                    status, answer = handle_mcp(self.headers.get("authorization") or "", self.rfile.read(length),
                                                CliEnv(f"http://127.0.0.1:{self.server.server_address[1]}", f"demo_session={inside}"), started)
                finally:
                    del sessions[inside]
                return self._send(status, b"" if answer is None else answer)
            form = parse_qs(self.rfile.read(length).decode()) if length else {}
            if url.path.startswith("/api/"):
                return self._send(405, {"error": "This demo is read-only."})
            if url.path == "/signin":
                role = (form.get("role") or parse_qs(url.query).get("role") or ["owner"])[0]
                if role not in ROLES:
                    return self._send(400, {"error": "role must be owner or receptionist"})
                sid = secrets.token_hex(16)
                sessions[sid] = role
                return self._send(303, b"", "text/plain", {"location": "/", "set-cookie": f"demo_session={sid}; Path=/; HttpOnly; SameSite=Strict"})
            if url.path == "/signout":
                for part in (self.headers.get("cookie") or "").split(";"):
                    k, _, v = part.strip().partition("=")
                    if k == "demo_session":
                        sessions.pop(v, None)
                return self._send(303, b"", "text/plain", {"location": "/", "set-cookie": "demo_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})
            return self._send(404, {"error": "Not found."})

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    port = int(os.environ.get("PORT", "8795"))
    srv = make_server(port)
    print(f"Demo clinic (fictional data) on http://127.0.0.1:{port}", flush=True)
    print(f"To let the agent read it over MCP, put this in week4/.env:\n  CLINIC_MCP_URL=http://127.0.0.1:{port}/mcp\n  CLINIC_MCP_TOKEN={DEMO_TOKEN}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
