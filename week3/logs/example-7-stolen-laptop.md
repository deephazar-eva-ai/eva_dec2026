# Log: example-7-stolen-laptop (Stolen laptop, personal data unknown)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 17:04 IST  
Clinic app: http://127.0.0.1:40823 (signed in as the owner)  
Raw LLM requests and responses: [example-7-stolen-laptop.trace.jsonl](example-7-stolen-laptop.trace.jsonl)

## 🧑 Question

A staff laptop was stolen this morning at 08:15; we don't know yet whether patient files were on it. What do we do, and by when?

### LLM call 1 (sent the whole history: 1 item)

🤖 **LLM:** I am going to check which breach notification clocks apply to this stolen laptop incident.

🔧 **Tool call:** `breach_applicability`

```json
{
  "is_cyber": true,
  "personal_data": "unknown"
}
```

📦 **Tool result** (`breach_applicability`, ok)

```json
{
  "ok": true,
  "data": {
    "applies": [
      "Report to CERT-In",
      "Tell the Data Protection Board and each affected patient",
      "Detailed report to the Board"
    ],
    "clocks": [
      {
        "clock": "Report to CERT-In",
        "applies": true,
        "why": "CERT-In's Directions of 28 April 2022: cyber incidents must be reported within 6 hours of noticing them.",
        "next": {
          "tool": "deadline_calculator",
          "rule": "cert_in_6h"
        }
      },
      {
        "clock": "Tell the Data Protection Board and each affected patient",
        "applies": true,
        "why": "DPDP Rule 7(1): a personal data breach must be intimated to the Board and to each affected patient without delay (the clinic's target is 24 hours). Personal data may be affected: until the clinic knows, treat it as a personal data breach. The clock runs from when the clinic became aware, not from when it is confirmed.",
        "next": {
          "tool": "deadline_calculator",
          "rule": "board_initial_24h"
        }
      },
      {
        "clock": "Detailed report to the Board",
        "applies": true,
        "why": "DPDP Rule 7(2): a detailed report to the Board within 72 hours of becoming aware (what happened, the likely impact, the remedial steps).",
        "next": {
          "tool": "deadline_calculator",
          "rule": "board_report_72h"
        }
      }
    ],
    "next_calls": [
      {
        "tool": "deadline_calculator",
        "rule": "cert_in_6h"
      },
      {
        "tool": "deadline_calculator",
        "rule": "board_initial_24h"
      },
      {
        "tool": "deadline_calculator",
        "rule": "board_report_72h"
      }
    ]
  }
}
```

### LLM call 2 (sent the whole history: 3 items)

🤖 **LLM:** I am going to calculate the exact CERT-In 6-hour reporting deadline.

🔧 **Tool call:** `deadline_calculator`

```json
{
  "rule": "cert_in_6h",
  "start": "2026-12-21T08:15:00+05:30"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "cert_in_6h",
    "label": "Report to CERT-In (6 hours)",
    "start": "2026-12-21T08:15:00+05:30",
    "due": "2026-12-21T14:15:00+05:30",
    "due_text": "Mon 21 Dec 2026, 14:15 IST",
    "now": "2026-12-21T17:03:43+05:30",
    "hours_left": -2.8,
    "overdue": true
  }
}
```

### LLM call 3 (sent the whole history: 5 items)

🤖 **LLM:** I am going to calculate the 24-hour intimation deadline for the Data Protection Board and affected patients.

🔧 **Tool call:** `deadline_calculator`

```json
{
  "start": "2026-12-21T08:15:00+05:30",
  "rule": "board_initial_24h"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "board_initial_24h",
    "label": "Tell the Board and affected patients (target 24 hours)",
    "start": "2026-12-21T08:15:00+05:30",
    "due": "2026-12-22T08:15:00+05:30",
    "due_text": "Tue 22 Dec 2026, 08:15 IST",
    "now": "2026-12-21T17:03:48+05:30",
    "hours_left": 15.2,
    "overdue": false
  }
}
```

### LLM call 4 (sent the whole history: 7 items)

🤖 **LLM:** I am going to calculate the 72-hour detailed report deadline for the Data Protection Board.

🔧 **Tool call:** `deadline_calculator`

```json
{
  "start": "2026-12-21T08:15:00+05:30",
  "rule": "board_report_72h"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "board_report_72h",
    "label": "Detailed report to the Board (72 hours)",
    "start": "2026-12-21T08:15:00+05:30",
    "due": "2026-12-24T08:15:00+05:30",
    "due_text": "Thu 24 Dec 2026, 08:15 IST",
    "now": "2026-12-21T17:03:54+05:30",
    "hours_left": 63.2,
    "overdue": false
  }
}
```

### LLM call 5 (sent the whole history: 9 items)

🤖 **LLM:** I am going to check the maximum penalty for a Rule 7 breach notification failure under the DPDP Act.

🔧 **Tool call:** `dpdp_penalty_lookup`

```json
{
  "obligation": "breach_notification"
}
```

📦 **Tool result** (`dpdp_penalty_lookup`, ok)

```json
{
  "ok": true,
  "data": {
    "obligation": "breach_notification",
    "schedule_item": 2,
    "section": "Section 8(6)",
    "breach": "Failing to tell the Board or the affected Data Principals about a personal data breach",
    "maximum_penalty": "up to ₹200 crore",
    "maximum_penalty_rupees": 2000000000,
    "note": "This is the maximum. The Board sets the amount case by case (section 33(2)): the nature, gravity and duration of the breach, the harm, whether it was repeated, and what the clinic did to limit it.",
    "source": "Digital Personal Data Protection Act, 2023, the Schedule (section 33)."
  }
}
```

### LLM call 6 (sent the whole history: 11 items)

### ✅ Final answer

### **Next Actions (Urgent)**

Since a staff laptop was stolen (a cyber incident), three mandatory clocks started at **08:15 IST today (21 Dec 2026)**:

| Deadline / Clock | Due Time | Status | Action Required |
| :--- | :--- | :--- | :--- |
| **CERT-In (6h)** | Mon 21 Dec, 14:15 IST | **OVERDUE** (by ~2.8 hours) | File a cyber incident report with CERT-In immediately. |
| **DPB & Patients (24h)** | Tue 22 Dec, 08:15 IST | **Due in 15.2 hours** | Notify the Data Protection Board and affected patients (treat as personal data breach until confirmed otherwise). |
| **Detailed Board Report (72h)** | Thu 24 Dec, 08:15 IST | **Due in 63.2 hours** | Submit full incident details, likely impact, and mitigation steps. |

---

### **What to Do Right Now**
1. **File CERT-In Report immediately**: The 6-hour window has passed. Submit via the [CERT-In incident reporting portal](https://www.cert-in.org.in/) right away.
2. **Audit the Laptop**: Remotely lock/wipe the laptop if an MDM (Mobile Device Management) tool is installed; check whether local patient files or unencrypted caches were present.
3. **Prepare Board & Patient Notices**: Draft notifications for the Data Protection Board and patients to be sent before **08:15 IST tomorrow (22 Dec)**.

*Note: Under Section 8(6) of the DPDP Act and Rule 7, failing to notify breaches can attract penalties of **up to ₹200 crore**.*
