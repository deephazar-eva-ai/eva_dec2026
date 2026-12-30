"""Fake clinic API answers, in the clinic app's shapes, seeded with sentinel personal details that
must never come out of a tool."""

# Anything here appearing in a tool's result is a leak.
SENTINELS = ["Asha Demo-Patil", "p-secret-1", "c-secret-1", "i-secret-1", "+91 98765 43210", "asha@example.com",
             "SENTINEL-NOTE", "v-secret-1", "DPA-SECRET-REF", "t-secret-1", "staff-secret-1",
             "d-secret-1", "sw-secret-1", "f-secret-1", "SERIAL-SECRET", "Priya's own iPhone"]

READINESS = [
    {"rule": "rule3", "label": "Rule 3", "ready": False, "gaps": ["No notice in Marathi"], "owner": {"id": "staff-secret-1", "name": "Ravi"}},
    {"rule": "rule9", "label": "Rule 9", "ready": True, "gaps": [], "owner": None},
    {"rule": "rule8", "label": "Rule 8", "ready": False, "gaps": ["2 proposals"], "owner": None},
]

CASES = [{
    "id": "c-secret-1", "number": "R-1", "patientId": "p-secret-1", "patientName": "Asha Demo-Patil", "type": "access",
    "receivedAt": "2026-12-18T05:00:00Z", "verification": "pending", "status": "open", "acknowledgedAt": None,
    "ackDueAt": "2026-12-21T05:00:00Z", "targetAt": "2027-01-17T05:00:00Z", "dueAt": "2027-02-01T05:00:00Z", "sla": "on_track",
    "requesterContact": "+91 98765 43210", "notes": "SENTINEL-NOTE",
}]

INCIDENTS = [
    {"id": "i-secret-1", "number": "INC-1", "scenario": "lost_device", "awareAt": "2026-12-19T01:30:00Z", "status": "open",
     "isCyber": True, "personalData": "yes", "notes": "SENTINEL-NOTE: laptop had Asha Demo-Patil's scan",
     "clocks": [
         {"key": "cert_in", "label": "Report to CERT-In (6 hours)", "dueAt": "2026-12-19T07:30:00Z", "applies": True, "doneAt": None, "state": "due_soon"},
         {"key": "board_initial", "label": "Board", "dueAt": "2026-12-20T01:30:00Z", "applies": False, "doneAt": None, "state": "not_needed"},
     ]},
    {"id": "i0", "number": "INC-0", "status": "closed", "clocks": []},
]

SECURITY = [
    {"control": "two_factor_accounts", "label": "Two-step sign-in", "status": "done", "evidenceRef": None, "reviewedAt": "2026-11-01T00:00:00Z", "nextReview": "2027-05-01", "overdue": False},
    {"control": "unique_logins", "label": "Own logins", "status": "partial", "evidenceRef": "Asked Asha Demo-Patil, +91 98765 43210", "reviewedAt": None, "nextReview": None, "overdue": False},
    {"control": "updates", "label": "Automatic updates", "status": "done", "evidenceRef": None, "reviewedAt": "2026-01-01T00:00:00Z", "nextReview": "2026-07-01", "overdue": True},
    {"control": "device_encryption", "label": "Laptops encrypted", "status": "not_done", "evidenceRef": None, "reviewedAt": None, "nextReview": None, "overdue": False},
    {"control": "remote_wipe", "label": "Remote wipe", "status": None, "evidenceRef": None, "reviewedAt": None, "nextReview": None, "overdue": False},
    {"control": "visitors", "label": "Visitor register", "status": "not_applicable", "evidenceRef": None, "reviewedAt": None, "nextReview": None, "overdue": False},
]


def _clauses(missing=()):
    keys = ["purpose", "security", "confidentiality", "breach_24h", "subprocessor", "rights_help", "erase_return", "audit"]
    return {k: {"present": k not in missing, "evidenceRef": "DPA-SECRET-REF" if k == "security" else None} for k in keys}


VENDORS = [
    {"id": "v-secret-1", "name": "Lab One", "category": "lab", "isPlatform": False, "receivesPatientData": True, "dpaStatus": "requested",
     "dpaSignedOn": None, "dpaRef": "DPA-SECRET-REF", "storageCountry": "IN", "incidentContact": "+91 98765 43210, asha@example.com",
     "breachNoticeHours": None, "ddReviewedAt": None, "ddNextReview": "2027-06-01", "offboardedAt": None, "erasureConfirmedAt": None,
     "erasureRef": None, "clauses": _clauses(("security", "audit")), "dd": {}, "activities": [],
     "flags": [{"code": "no_security_clause", "severity": "high", "text": "No security clause", "link": "", "requirement": "", "why": "", "steps": []}]},
    {"id": "v2", "name": "SMS Co", "category": "messaging", "isPlatform": False, "receivesPatientData": True, "dpaStatus": "signed",
     "dpaSignedOn": "2025-01-01", "dpaRef": None, "storageCountry": "IN", "incidentContact": None, "breachNoticeHours": 24,
     "ddReviewedAt": None, "ddNextReview": "2026-11-01", "offboardedAt": None, "erasureConfirmedAt": None, "erasureRef": None,
     "clauses": _clauses(), "dd": {}, "activities": [], "flags": []},
    {"id": "v3", "name": "Backup Co", "category": "storage", "isPlatform": False, "receivesPatientData": True, "dpaStatus": "signed",
     "dpaSignedOn": "2026-09-01", "dpaRef": None, "storageCountry": "IN", "incidentContact": None, "breachNoticeHours": 12,
     "ddReviewedAt": None, "ddNextReview": "2027-09-01", "offboardedAt": None, "erasureConfirmedAt": None, "erasureRef": None,
     "clauses": _clauses(), "dd": {}, "activities": [], "flags": []},
    {"id": "v4", "name": "Gone Co", "category": "billing", "isPlatform": False, "receivesPatientData": True, "dpaStatus": "none",
     "dpaSignedOn": None, "dpaRef": None, "storageCountry": "IN", "incidentContact": None, "breachNoticeHours": None,
     "ddReviewedAt": None, "ddNextReview": None, "offboardedAt": "2026-10-01T00:00:00Z", "erasureConfirmedAt": None, "erasureRef": None,
     "clauses": _clauses(), "dd": {}, "activities": [], "flags": []},
]

NOTICE_CURRENT = {"id": "n-1", "version": "2026-11", "lang": "en", "title": "Notice", "body": "SENTINEL-NOTE full text",
                  "sha256": "abc", "effectiveFrom": "2026-11-20T04:30:00Z", "isDraftTranslation": False, "purposeCodes": []}
NOTICE_READINESS = [
    {"lang": "en", "isDraftTranslation": False, "draftStrings": 0, "purposesInEnglish": []},
    {"lang": "mr", "isDraftTranslation": True, "draftStrings": 14, "purposesInEnglish": [{"code": "sms_reminders", "reason": "no_translation"}]},
]

TRAINING = {
    "records": [
        {"id": "t-secret-1", "staffId": "staff-secret-1", "staffName": "Ravi", "role": "privacy_contact", "module": "privacy_contact",
         "assignedAt": "2026-08-01T00:00:00Z", "dueAt": "2026-08-15T00:00:00Z", "completedAt": "2026-08-10T00:00:00Z", "refresherDue": "2027-08-10", "overdue": False},
        {"id": "t2", "staffId": "s3", "staffName": "Priya", "role": "reception", "module": "reception",
         "assignedAt": "2026-11-01T00:00:00Z", "dueAt": "2026-11-15T00:00:00Z", "completedAt": None, "refresherDue": None, "overdue": True},
    ],
    "acknowledgements": [
        {"staffId": "staff-secret-1", "name": "Ravi", "role": "privacy_contact", "acknowledgedAt": "2026-08-01T00:00:00Z", "version": "v2"},
        {"staffId": "s3", "name": "Priya", "role": "reception", "acknowledgedAt": None, "version": None},
        {"staffId": "s4", "name": "Arjun", "role": "clinician", "acknowledgedAt": "2026-08-01T00:00:00Z", "version": "v2"},
    ],
}


def _finding(cve, state="affected", ransomware=False):
    return {"id": "f-secret-1", "cve": cve, "state": state, "fixedIn": "7.4.8", "ransomware": ransomware, "added": "2026-12-01", "what": "A weakness",
            "firstSeenAt": "2026-12-02T00:00:00Z", "acceptedReason": "SENTINEL-NOTE" if state == "accepted" else None,
            "acceptedUntil": "2027-01-31" if state == "accepted" else None}


def _device(tag, name, kind, attention, software, **more):
    return {"id": "d-secret-1", "assetTag": tag, "name": name, "kind": kind, "ownership": "clinic", "maker": None, "model": None,
            "serialNo": "SERIAL-SECRET", "location": "Front desk", "owner": {"id": "staff-secret-1", "name": "Ravi"}, "vendor": None,
            "holdsPatientData": True, "internetFacing": False, "status": "in_use", "confirmedAt": "2026-12-10T05:00:00Z", "confirmDue": False,
            "attention": attention, "software": software, **more}


def _program(name, version, findings=(), **more):
    return {"id": "sw-secret-1", "product": None, "name": name, "vendor": "Maker", "version": version, "versionSeenAt": None, "source": "manual",
            "updateTo": None, "supportEnds": None, "supportEnded": False, "findings": list(findings), **more}


DEVICES = {
    "devices": [
        _device("PC-01", "Front desk computer", "desktop", "none", [_program("Google Chrome", "143.0.1", product="chrome", findings=[_finding("CVE-2026-0009", "accepted")])]),
        _device("FW-01", "Firewall", "firewall", "update_now", [
            _program("Fortinet FortiGate (FortiOS)", "7.4.3", [_finding(f"CVE-2026-000{n}", ransomware=n == 7) for n in range(1, 8)], updateTo="7.4.8")],
            internetFacing=True, vendor={"id": "v-secret-1", "name": "Net Co"}, owner=None),
        _device("PH-01", "Priya's own iPhone", "phone", "check_version", [_program("iOS", None, [_finding("CVE-2026-0020", "possibly_affected")], product="ios")],
                ownership="staff_personal"),
        _device("PC-02", "Old laptop", "laptop", "none", [], status="lost"),
        _device("PC-03", "Broken laptop", "laptop", "not_checked", [], status="retired"),
    ],
    "lists": {"fetchedAt": "2026-12-19T01:00:00Z", "old": False},
}

# Each clinic tool: the arguments to call it with, and the paths it reads.
CALLS = {
    "get_readiness_gaps": ({"only_gaps": False}, {"/api/governance/readiness": READINESS}),
    "list_open_deadlines": ({"kind": "both"}, {"/api/rights-cases?status=open": CASES, "/api/incidents": INCIDENTS}),
    "get_security_checklist": ({"only_open": False}, {"/api/governance/security": SECURITY}),
    "get_vendor_status": ({"only_problems": False}, {"/api/governance/vendors": VENDORS}),
    "get_notice_status": ({"only_problems": False}, {"/api/privacy/notices/current?lang=en": NOTICE_CURRENT, "/api/privacy/notices/readiness": NOTICE_READINESS}),
    "get_training_status": ({"only_overdue": False}, {"/api/governance/training": TRAINING}),
    "get_device_inventory": ({"only_problems": False}, {"/api/governance/devices": DEVICES}),
}
