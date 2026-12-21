# Log: example-5-rule6-deep-dive (Rule 6 deep dive)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 17:06 IST  
Clinic app: http://127.0.0.1:36957 (signed in as the owner)  
Raw LLM requests and responses: [example-5-rule6-deep-dive.trace.jsonl](example-5-rule6-deep-dive.trace.jsonl)

## 🧑 Question

Why are we not ready for Rule 6, and how serious is that?

### LLM call 1 (sent the whole history: 1 item)

🤖 **LLM:** I am going to check the clinic's Rule 6 security safeguards checklist to see which controls are not yet ready.

🔧 **Tool call:** `get_security_checklist`

```json
{
  "only_open": true
}
```

📦 **Tool result** (`get_security_checklist`, ok)

```json
{
  "ok": true,
  "data": {
    "controls_checked": 12,
    "counts": {
      "done": 6,
      "partial": 1,
      "not_done": 1,
      "not_applicable": 1,
      "not_answered": 3
    },
    "review_overdue": 1,
    "controls": [
      {
        "control": "unique_logins",
        "label": "Everyone has their own login everywhere; passwords kept in a password manager",
        "status": "partial",
        "next_review": "2027-05-10",
        "review_overdue": false
      },
      {
        "control": "updates",
        "label": "Automatic updates for computers, phones and browsers",
        "status": "done",
        "next_review": "2026-12-01",
        "review_overdue": true
      },
      {
        "control": "device_encryption",
        "label": "Laptops encrypted; phones locked with a PIN",
        "status": "not_done",
        "next_review": "2027-05-10",
        "review_overdue": false
      },
      {
        "control": "remote_wipe",
        "label": "Remote wipe set up on phones and laptops used for work",
        "status": "not answered",
        "next_review": null,
        "review_overdue": false
      },
      {
        "control": "offline_backup",
        "label": "Offline backup of any files kept outside the app",
        "status": "not answered",
        "next_review": null,
        "review_overdue": false
      },
      {
        "control": "phishing_training",
        "label": "Staff know how to spot fake calls, messages and emails",
        "status": "not answered",
        "next_review": null,
        "review_overdue": false
      }
    ]
  }
}
```

### LLM call 2 (sent the whole history: 3 items)

🤖 **LLM:** I am now looking up the maximum statutory penalty under the DPDP Act for a failure of security safeguards (Rule 6).

🔧 **Tool call:** `dpdp_penalty_lookup`

```json
{
  "obligation": "security_safeguards"
}
```

📦 **Tool result** (`dpdp_penalty_lookup`, ok)

```json
{
  "ok": true,
  "data": {
    "obligation": "security_safeguards",
    "schedule_item": 1,
    "section": "Section 8(5)",
    "breach": "Failing to take reasonable security safeguards to prevent a personal data breach",
    "maximum_penalty": "up to ₹250 crore",
    "maximum_penalty_rupees": 2500000000,
    "note": "This is the maximum. The Board sets the amount case by case (section 33(2)): the nature, gravity and duration of the breach, the harm, whether it was repeated, and what the clinic did to limit it.",
    "source": "Digital Personal Data Protection Act, 2023, the Schedule (section 33)."
  }
}
```

### LLM call 3 (sent the whole history: 5 items)

### ✅ Final answer

### Why the Clinic Is Not Ready for Rule 6

The security safeguards check shows several gaps:
* **Laptops not encrypted & phone PINs missing:** Marked *not done*.
* **Unique logins & password manager:** Marked *partial* (not everyone has their own login everywhere yet).
* **Remote wipe, offline backups, & staff phishing training:** Marked *not answered* (unverified).
* **Automatic update reviews:** One review is overdue (since 1 Dec 2026).

---

### How Serious Is This?

* **Legal Exposure:** Under Section 8(5) of the DPDP Act, failing to take reasonable security safeguards carries a maximum penalty of **up to ₹250 crore**.
* **Practical Risk:** Without encryption, unique logins, and backups, a lost device or a cyber incident could trigger mandatory breach notifications to the Data Protection Board and affected patients within 24 hours.

### Next Actions
1. Encrypt all work laptops and enforce PIN locks on phones.
2. Ensure every staff member has a unique login.
3. Answer the remaining safeguard checks (remote wipe, offline backups, phishing awareness) and complete the overdue update review.
