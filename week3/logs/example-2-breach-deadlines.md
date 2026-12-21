# Log: example-2-breach-deadlines (Breach deadlines, then a follow-up)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 21:59 IST  
Clinic app: http://127.0.0.1:8795 (signed in as the owner)  
Raw LLM requests and responses: [example-2-breach-deadlines.trace.jsonl](example-2-breach-deadlines.trace.jsonl)

## 🧑 Question

We found a ransomware attack at 09:40 today. Which clocks apply, when are they due, and how many hours are left?

### LLM call 1 (sent the whole history: 1 item)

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

🔧 **Tool call:** `deadline_calculator`

```json
{
  "rule": "cert_in_6h",
  "start": "2026-12-21T09:40:00+05:30"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "cert_in_6h",
    "label": "Report to CERT-In (6 hours)",
    "start": "2026-12-21T09:40:00+05:30",
    "due": "2026-12-21T15:40:00+05:30",
    "due_text": "Mon 21 Dec 2026, 15:40 IST",
    "now": "2026-12-21T21:59:39+05:30",
    "hours_left": -6.3,
    "overdue": true
  }
}
```

🔧 **Tool call:** `deadline_calculator`

```json
{
  "rule": "board_initial_24h",
  "start": "2026-12-21T09:40:00+05:30"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "board_initial_24h",
    "label": "Tell the Board and affected patients (target 24 hours)",
    "start": "2026-12-21T09:40:00+05:30",
    "due": "2026-12-22T09:40:00+05:30",
    "due_text": "Tue 22 Dec 2026, 09:40 IST",
    "now": "2026-12-21T21:59:39+05:30",
    "hours_left": 11.7,
    "overdue": false
  }
}
```

🔧 **Tool call:** `deadline_calculator`

```json
{
  "start": "2026-12-21T09:40:00+05:30",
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
    "start": "2026-12-21T09:40:00+05:30",
    "due": "2026-12-24T09:40:00+05:30",
    "due_text": "Thu 24 Dec 2026, 09:40 IST",
    "now": "2026-12-21T21:59:39+05:30",
    "hours_left": 59.7,
    "overdue": false
  }
}
```

### LLM call 3 (sent the whole history: 5 items)

### ✅ Final answer

Because this is a ransomware attack and personal data involvement is not yet ruled out, three compliance clocks apply. 

### Action required immediately:
* **CERT-In Cyber Incident Report (6 hours):** 
  * **Due:** Mon 21 Dec 2026, 15:40 IST
  * **Status:** Overdue by 6.3 hours (expired at 15:40 today). *Report immediately.*
* **Initial Notification to Data Protection Board and Affected Patients (24 hours):** 
  * **Due:** Tue 22 Dec 2026, 09:40 IST
  * **Time left:** 11.7 hours remaining.
* **Detailed Incident Report to Data Protection Board (72 hours):** 
  * **Due:** Thu 24 Dec 2026, 09:40 IST
  * **Time left:** 59.7 hours remaining.

## 🧑 Question

A patient also asked for a copy of their data at 10:15 today. By when must we acknowledge and answer it?

### LLM call 1 (sent the whole history: 7 items)

🔧 **Tool call:** `deadline_calculator`

```json
{
  "start": "2026-12-21T10:15:00+05:30",
  "rule": "rights_ack_2_working_days"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "rights_ack_2_working_days",
    "label": "Acknowledge the privacy request (2 working days)",
    "start": "2026-12-21T10:15:00+05:30",
    "due": "2026-12-23T10:15:00+05:30",
    "due_text": "Wed 23 Dec 2026, 10:15 IST",
    "now": "2026-12-21T21:59:46+05:30",
    "hours_left": 36.3,
    "overdue": false,
    "note": "Working days are Monday to Saturday: Sundays are skipped. Public holidays are not skipped (they count as working days), so check the calendar if one falls in between."
  }
}
```

🔧 **Tool call:** `deadline_calculator`

```json
{
  "start": "2026-12-21T10:15:00+05:30",
  "rule": "rights_target_30_days"
}
```

📦 **Tool result** (`deadline_calculator`, ok)

```json
{
  "ok": true,
  "data": {
    "rule": "rights_target_30_days",
    "label": "Answer the privacy request",
    "start": "2026-12-21T10:15:00+05:30",
    "due": "2027-01-20T10:15:00+05:30",
    "due_text": "Wed 20 Jan 2027, 10:15 IST",
    "now": "2026-12-21T21:59:46+05:30",
    "hours_left": 708.3,
    "overdue": false
  }
}
```

### LLM call 2 (sent the whole history: 9 items)

### ✅ Final answer

For the patient's data access request received at 10:15 today:

* **Acknowledgment (2 working days):**
  * **Due:** Wed 23 Dec 2026, 10:15 IST
  * **Time left:** 36.3 hours remaining (Sundays are skipped).
* **Full Response / Data Copy (30 days):**
  * **Due:** Wed 20 Jan 2027, 10:15 IST
  * **Time left:** 708.3 hours remaining.
