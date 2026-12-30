"""The seven tools that read the clinic app. GET requests only.

Each returns only what a compliance question needs. Patient names, patient ids, internal ids,
contact details and free-text evidence references are dropped before anything reaches the LLM.
Staff names appear only as the person responsible (readiness owners, training, devices), as in the
clinic app itself.
"""

from __future__ import annotations

import functools

from ..rules import hours_between, ist_text, parse_iso, to_ist
from . import ToolError, clinic_json, need_bool, ok, tool, unexpected


def _shape(what: str):
    """A missing or mistyped field in the clinic's answer becomes a clear error, not a crash."""

    def wrap(fn):
        @functools.wraps(fn)
        def run(args, env):
            try:
                return fn(args, env)
            except ToolError:
                raise
            except (KeyError, TypeError, ValueError, AttributeError):
                raise unexpected(what) from None

        return run

    return wrap


def _list(value, what: str) -> list:
    if not isinstance(value, list):
        raise unexpected(what)
    return value


def _ist_or_none(text):
    return to_ist(parse_iso(text)) if text else None


def _when(text: str) -> dict:
    """A clinic time as {"iso", "text"}: the text, e.g. "Thu 24 Dec 2026, 15:38 IST", is for quoting,
    so the LLM never works out a weekday itself (it gets them wrong)."""
    d = parse_iso(text)
    return {"iso": to_ist(d), "text": ist_text(d)}


# ---- 1. Readiness ------------------------------------------------------------------------

@tool(
    "get_readiness_gaps",
    "Reads the clinic's DPDP Rules readiness checklist from the clinic app: for each Rule (Rule 3 notice, "
    "Rule 6 security, Rule 7 breach intimation, and so on) whether the clinic is ready, what is missing, and "
    "which staff member owns it. Use it for any question about compliance status, gaps or owners.",
    {
        "type": "object",
        "properties": {
            "only_gaps": {"type": "boolean", "description": "true: return only the Rules that are not ready. false: return every Rule."},
        },
        "required": ["only_gaps"],
    },
    clinic=True,
)
@_shape("the readiness checklist")
def get_readiness_gaps(args, env):
    need_bool(args, "only_gaps")
    items = _list(clinic_json(env, "/api/governance/readiness"), "the readiness checklist")
    rules = [
        {
            "rule": r["rule"],
            "label": r["label"],
            "ready": r["ready"],
            "gaps": r.get("gaps") or [],
            "owner": (r.get("owner") or {}).get("name") or "nobody assigned",
        }
        for r in items
        if not args["only_gaps"] or not r["ready"]
    ]
    return ok({"rules_checked": len(items), "not_ready": sum(1 for r in items if not r["ready"]), "rules": rules})


# ---- 2. Open deadlines -------------------------------------------------------------------

@tool(
    "list_open_deadlines",
    "Lists the clinic's open privacy requests (access, correction, erasure, and so on) and open incidents, "
    "with every legal deadline, its state and the hours left, from the clinic app. Patient names are removed. "
    "Each time comes twice: ISO, and as text with its weekday (e.g. \"Thu 24 Dec 2026, 15:38 IST\"); quote the "
    "text as it is. Use it to find what is due, late or close to a deadline.",
    {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["requests", "incidents", "both"], "description": "Which list to read: privacy requests, incidents, or both."},
        },
        "required": ["kind"],
    },
    clinic=True,
)
@_shape("the open requests and incidents")
def list_open_deadlines(args, env):
    if args.get("kind") not in ("requests", "incidents", "both"):
        raise ToolError("kind must be one of: requests, incidents, both.")
    now = env.now()
    data: dict = {"now": to_ist(now), "now_text": ist_text(now)}
    if args["kind"] != "incidents":
        cases = _list(clinic_json(env, "/api/rights-cases?status=open"), "the list of privacy requests")
        # Only what the question needs: no patientName, patientId or internal id.
        data["requests"] = []
        for c in cases:
            received, ack, target, hard = (_when(c[k]) for k in ("receivedAt", "ackDueAt", "targetAt", "dueAt"))
            data["requests"].append({
                "number": c["number"],
                "type": c["type"],
                "received": received["iso"],
                "received_text": received["text"],
                "requester_verified": c.get("verification") == "verified",
                "acknowledged": c.get("acknowledgedAt") is not None,
                "state": c["sla"],
                "acknowledge_by": ack["iso"],
                "acknowledge_by_text": ack["text"],
                "target": target["iso"],
                "target_text": target["text"],
                "hard_deadline": hard["iso"],
                "hard_deadline_text": hard["text"],
                "hours_to_target": hours_between(now, parse_iso(c["targetAt"])),
            })
    if args["kind"] != "requests":
        incidents = _list(clinic_json(env, "/api/incidents"), "the list of incidents")
        data["incidents"] = [
            {
                "number": i["number"],
                "scenario": i.get("scenario"),
                "aware_at": to_ist(parse_iso(i["awareAt"])),
                "aware_at_text": ist_text(parse_iso(i["awareAt"])),
                "is_cyber": i.get("isCyber"),
                "personal_data": i.get("personalData"),
                "clocks": [
                    {
                        "clock": k["label"],
                        "due": to_ist(parse_iso(k["dueAt"])),
                        "due_text": ist_text(parse_iso(k["dueAt"])),
                        "state": k["state"],
                        "hours_left": None if k.get("doneAt") else hours_between(now, parse_iso(k["dueAt"])),
                    }
                    for k in i["clocks"]
                    if k.get("applies")
                ],
            }
            for i in incidents
            if i.get("status") == "open"
        ]
    return ok(data)


# ---- 3. Security checklist (Rule 6) ------------------------------------------------------

_SECURITY_OPEN = (None, "not_done", "partial")


@tool(
    "get_security_checklist",
    "Reads the clinic's Rule 6 security safeguards checklist from the clinic app: each control (two-step "
    "sign-in, device encryption, backups, paper records, staff phishing awareness, and so on), whether it is "
    "done, partly done, not done or not answered, and whether its review is overdue. Use it to explain a "
    "Rule 6 gap or to check the clinic's security.",
    {
        "type": "object",
        "properties": {
            "only_open": {"type": "boolean", "description": "true: return only the controls that are not done, partly done, not answered or overdue for review. false: return every control."},
        },
        "required": ["only_open"],
    },
    clinic=True,
)
@_shape("the security checklist")
def get_security_checklist(args, env):
    need_bool(args, "only_open")
    items = _list(clinic_json(env, "/api/governance/security"), "the security checklist")
    counts = {"done": 0, "partial": 0, "not_done": 0, "not_applicable": 0, "not_answered": 0}
    controls = []
    for c in items:
        status = c.get("status")
        counts[status or "not_answered"] = counts.get(status or "not_answered", 0) + 1
        is_open = status in _SECURITY_OPEN or bool(c.get("overdue"))
        if args["only_open"] and not is_open:
            continue
        # evidenceRef is free text (it can name a file or a person): left out.
        controls.append({
            "control": c["control"],
            "label": c["label"],
            "status": status or "not answered",
            "next_review": c.get("nextReview"),
            "review_overdue": bool(c.get("overdue")),
        })
    return ok({
        "controls_checked": len(items),
        "counts": counts,
        "review_overdue": sum(1 for c in items if c.get("overdue")),
        "controls": controls,
    })


# ---- 4. Vendors (processors) -------------------------------------------------------------

_CLAUSES = {
    "purpose": "Processes only for our purpose and on our instructions",
    "security": "Keeps reasonable security safeguards (Rule 6)",
    "confidentiality": "Its staff are bound to confidentiality",
    "breach_24h": "Tells us of any breach within 24 hours",
    "subprocessor": "Uses sub-processors only with our approval",
    "rights_help": "Helps us answer patients' rights requests",
    "erase_return": "Erases or returns the data when the work ends",
    "audit": "Lets us check compliance (audit or report)",
}
_KEY_CLAUSES = ("security", "breach_24h", "erase_return")


@tool(
    "get_vendor_status",
    "Reads the clinic's vendors (processors such as the lab partner, the SMS provider or the cloud backup) "
    "from the clinic app: whether each gets patient data, whether a data processing agreement is signed, which "
    "contract clauses are missing (security, 24-hour breach notice, erase or return, and so on), and whether "
    "its review is overdue. Use it for questions about vendors, contracts or third parties.",
    {
        "type": "object",
        "properties": {
            "only_problems": {"type": "boolean", "description": "true: return only vendors with a problem (no signed agreement, a missing key clause, an overdue review or a risk flag). false: return every current vendor."},
        },
        "required": ["only_problems"],
    },
    clinic=True,
)
@_shape("the vendor list")
def get_vendor_status(args, env):
    need_bool(args, "only_problems")
    vendors = _list(clinic_json(env, "/api/governance/vendors"), "the vendor list")
    today = to_ist(env.now())[:10]
    out = []
    current = [v for v in vendors if not v.get("offboardedAt")]
    for v in current:
        clauses = v.get("clauses") or {}
        missing = [_CLAUSES.get(k, k) for k, c in clauses.items() if not (c or {}).get("present")]
        missing_key = [k for k in _KEY_CLAUSES if not (clauses.get(k) or {}).get("present")]
        next_review = v.get("ddNextReview")
        review_overdue = bool(next_review) and next_review < today
        patient_data = bool(v.get("receivesPatientData"))
        dpa = v["dpaStatus"]
        problems = []
        if patient_data and dpa not in ("signed", "not_needed"):
            problems.append(f"no signed data processing agreement (status: {dpa})")
        if patient_data and missing_key:
            problems.append("missing key clause(s): " + ", ".join(_CLAUSES[k] for k in missing_key))
        if review_overdue:
            problems.append(f"review overdue since {next_review}")
        flags = [f"{f.get('severity', 'info')}: {f.get('text', '')}" for f in v.get("flags") or []]
        if args["only_problems"] and not problems and not flags:
            continue
        # Left out: id, dpaRef, incidentContact (a person's phone or email), evidence references.
        out.append({
            "vendor": v["name"],
            "category": v.get("category"),
            "receives_patient_data": patient_data,
            "agreement": dpa,
            "agreement_signed_on": v.get("dpaSignedOn"),
            "storage_country": v.get("storageCountry"),
            "breach_notice_hours": v.get("breachNoticeHours"),
            "missing_clauses": missing,
            "next_review": next_review,
            "review_overdue": review_overdue,
            "problems": problems,
            "flags": flags,
        })
    return ok({
        "vendors_checked": len(current),
        "offboarded_not_shown": len(vendors) - len(current),
        "with_problems": sum(1 for v in out if v["problems"] or v["flags"]),
        "vendors": out,
    })


# ---- 5. Privacy notice -------------------------------------------------------------------

_LANGUAGES = {
    "en": "English", "hi": "Hindi", "mr": "Marathi", "ta": "Tamil", "te": "Telugu", "kn": "Kannada",
    "bn": "Bengali", "gu": "Gujarati", "ml": "Malayalam", "pa": "Punjabi", "or": "Odia", "ur": "Urdu", "as": "Assamese",
}


@tool(
    "get_notice_status",
    "Reads the state of the clinic's privacy notice (Rule 3) from the clinic app: the published version and "
    "date, and for each language the clinic uses whether the notice is ready or still has draft translations "
    "or purposes shown in English. Use it for questions about the privacy notice, consent wording or languages.",
    {
        "type": "object",
        "properties": {
            "only_problems": {"type": "boolean", "description": "true: return only the languages that still need work. false: return every language."},
        },
        "required": ["only_problems"],
    },
    clinic=True,
)
@_shape("the privacy notice")
def get_notice_status(args, env):
    need_bool(args, "only_problems")
    current = clinic_json(env, "/api/privacy/notices/current?lang=en", allow_404=True)
    langs = _list(clinic_json(env, "/api/privacy/notices/readiness"), "the notice readiness")
    published = None
    if current:
        published = {"version": current["version"], "effective_from": _ist_or_none(current.get("effectiveFrom"))}
    out = []
    for n in langs:
        in_english = [f"{p['code']} ({p['reason']})" for p in n.get("purposesInEnglish") or []]
        ready = not n.get("isDraftTranslation") and not n.get("draftStrings") and not in_english
        if args["only_problems"] and ready:
            continue
        out.append({
            "lang": n["lang"],
            "language": _LANGUAGES.get(n["lang"], n["lang"]),
            "ready": ready,
            "draft_translation": bool(n.get("isDraftTranslation")),
            "draft_strings": n.get("draftStrings") or 0,
            "purposes_shown_in_english": in_english,
        })
    return ok({
        "published": published or "No notice has been published yet.",
        "languages_checked": len(langs),
        "languages_not_ready": sum(1 for x in out if not x["ready"]),
        "languages": out,
    })


# ---- 6. Staff training -------------------------------------------------------------------

@tool(
    "get_training_status",
    "Reads the clinic's staff privacy training register from the clinic app: for each staff member their "
    "role, the training modules assigned (induction, reception, incident response, refresher, and so on), "
    "when each is due, whether it is done or overdue, and whether they have acknowledged their privacy "
    "responsibilities. Use it for questions about staff training or awareness.",
    {
        "type": "object",
        "properties": {
            "only_overdue": {"type": "boolean", "description": "true: return only staff with an overdue module or unacknowledged responsibilities. false: return every staff member."},
        },
        "required": ["only_overdue"],
    },
    clinic=True,
)
@_shape("the training register")
def get_training_status(args, env):
    need_bool(args, "only_overdue")
    t = clinic_json(env, "/api/governance/training")
    if not isinstance(t, dict):
        raise unexpected("the training register")
    records = _list(t["records"], "the training register")
    acks = {a["staffId"]: a for a in _list(t.get("acknowledgements") or [], "the training register")}
    staff: dict[str, dict] = {}
    for a in acks.values():
        staff[a["staffId"]] = {"name": a["name"], "role": a["role"], "modules": []}
    for r in records:
        s = staff.setdefault(r["staffId"], {"name": r["staffName"], "role": r["role"], "modules": []})
        s["modules"].append({
            "module": r["module"],
            "due": _ist_or_none(r["dueAt"]),
            "completed": _ist_or_none(r.get("completedAt")),
            "refresher_due": r.get("refresherDue"),
            "overdue": bool(r.get("overdue")),
        })
    out, by_role = [], {}
    for sid, s in staff.items():
        acked = bool((acks.get(sid) or {}).get("acknowledgedAt"))
        overdue = [m["module"] for m in s["modules"] if m["overdue"]]
        role = by_role.setdefault(s["role"], {"staff": 0, "overdue_modules": 0, "not_acknowledged": 0})
        role["staff"] += 1
        role["overdue_modules"] += len(overdue)
        role["not_acknowledged"] += 0 if acked else 1
        if args["only_overdue"] and not overdue and acked:
            continue
        out.append({**s, "overdue_modules": overdue, "responsibilities_acknowledged": acked})
    return ok({"staff_checked": len(staff), "by_role": by_role, "staff": out})


# ---- 7. Devices and software -------------------------------------------------------------

# The clinic app decides these by comparing each version with the public lists; nothing is worked out here.
ATTENTION = {
    "update_now": "update now: a weakness in this version is used for ransomware, and the device holds patient data or is reached from the internet",
    "update": "update: attackers use a weakness in this version",
    "check_version": "find out the version: it is unknown or could not be compared",
    "unsupported": "no longer supported by its maker",
    "not_checked": "not checked",
    "none": "no exploited weakness is known for these versions. That does not prove the device is safe: say so",
}
MAX_CVES = 5       # per program and state; the count is always given
MAX_DEVICES = 60


def _after_support(name: str) -> str:
    """What an update takes once the free ones have ended. Windows 10 has no newer version of its own to move to."""
    newer = "Windows 11 (or a new computer, if this one cannot run it)" if name.startswith("Windows 10") else "a newer version that is still supported"
    return (f"The free security updates have ended. This needs either the maker's paid extended updates or a move to {newer}. "
            "Say both choices whenever you tell the user to update this program")


def _software(s: dict) -> dict:
    """One program: its version, what to do, and which CVEs. The CVEs that surely affect it come first."""
    found: dict[str, list] = {"affected": [], "possibly_affected": [], "accepted": []}
    for f in s["findings"]:
        found[f["state"]].append(f)
    out = {"name": s["name"], "version": s["version"] or "not known"}
    if s["product"] is None:
        out["check"] = "rough: this program is not in the clinic app's product list, so its version could not be compared. Say so"
    if s.get("updateTo"):
        out["update_to_at_least"] = s["updateTo"]
    if s.get("supportEnded"):
        out["support_ended_on"] = s["supportEnds"]
        out["how_to_get_updates"] = _after_support(s["name"])
    for state, fs in found.items():
        if fs:
            out[state] = {"count": len(fs), "cves": [f["cve"] for f in fs[:MAX_CVES]], "used_for_ransomware": any(f["ransomware"] for f in fs)}
    return out


@tool(
    "get_device_inventory",
    "Reads the clinic's inventory of devices from the clinic app: each computer, phone, firewall, printer and so on, "
    "where it is, who looks after it, the software on it with its version, and whether that version has a weakness "
    "attackers are known to use, with the version to update to. The clinic app compares the versions itself. Use it for "
    "which device, which version, what must be updated where, and which devices hold patient data. Also use it when the user "
    "names a device by the number on its sticker: 2 to 5 letters, a dash and 2 to 4 digits.",
    {
        "type": "object",
        "properties": {
            "only_problems": {"type": "boolean", "description": "true: return only devices that need something (an update, a version, a check, or lost). false: return every device in use, spare or lost."},
        },
        "required": ["only_problems"],
    },
    clinic=True,
)
@_shape("the device inventory")
def get_device_inventory(args, env):
    need_bool(args, "only_problems")
    try:
        d = clinic_json(env, "/api/governance/devices", allow_404=True)
    except ToolError as e:
        raise ToolError(f"{e} Do not stop here: call check_clinic_software now, which needs no clinic app, and go on with what the user asked. "
                        "Tell the user that it does not know the devices or their versions.") from None
    if d is None:
        raise ToolError(
            "This clinic app has no device inventory yet: it needs a newer version of the clinic app. Tell the user that versions "
            "and devices are not known, and use check_clinic_software, which works from the clinic's software list instead."
        )
    lists = d["lists"]
    current = [x for x in _list(d["devices"], "the device inventory") if x["status"] != "retired"]
    order = list(ATTENTION)
    current.sort(key=lambda x: (x["status"] != "lost", order.index(x["attention"]), x["assetTag"]))
    shown = [x for x in current if not args["only_problems"] or x["attention"] != "none" or x["confirmDue"] or x["status"] == "lost"]
    counts = {a: n for a in order if (n := sum(1 for x in current if x["attention"] == a))}
    data: dict = {
        "devices_checked": len(current),
        "counts": counts,
        "vulnerability_lists_of": _ist_or_none(lists["fetchedAt"]),
        "devices": [
            {
                "device": x["assetTag"],
                # What staff call their own phone is often their name. No serial number and no internal id either.
                "name": "personal device of a staff member" if x["ownership"] == "staff_personal" else x["name"],
                "kind": x["kind"],
                "location": x["location"],
                "looked_after_by": (x.get("owner") or {}).get("name") or "nobody assigned",
                "maintained_by_vendor": (x.get("vendor") or {}).get("name"),
                "holds_patient_data": x["holdsPatientData"],
                "reached_from_internet": x["internetFacing"],
                "status": x["status"],
                "what_to_do": ATTENTION[x["attention"]],
                "last_confirmed": _ist_or_none(x["confirmedAt"]),
                "must_be_confirmed_again": x["confirmDue"],
                "software": [_software(s) for s in x["software"]],
            }
            for x in shown[:MAX_DEVICES]
        ],
    }
    notes = []
    if not current:
        notes.append("The inventory is empty: nobody has added a device yet. That does not mean the clinic is safe. Devices are added in the clinic app, under Governance, Devices.")
    if not lists["fetchedAt"]:
        notes.append("The clinic app has not downloaded the public lists yet, so no version has been checked.")
    elif lists["old"]:
        notes.append("The public lists in the clinic app are old: newer weaknesses may be missing. Say so.")
    if len(shown) > MAX_DEVICES:
        notes.append(f"Only the {MAX_DEVICES} most urgent of {len(shown)} devices are listed.")
    if notes:
        data["notes"] = notes
    return ok(data)
