# Log: example-10-deadline-watch (Deadline watch: continuous monitoring)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 20:09 IST  
Clinic app: http://127.0.0.1:44605 (signed in as the owner)  
Raw LLM requests and responses: [example-10-deadline-watch.trace.jsonl](example-10-deadline-watch.trace.jsonl)

⏱ **Deadline watch** (no LLM call): check 1 at 20:08:53 IST: 9 open clocks (1 overdue), alert line 1.48 h. Next deadline: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:38 IST (1.49 hours left). Already below the line when the watch started (no alert): R-2026-0004: acknowledge the correction request, due Sat 19 Dec 2026, 17:08 IST (51.01 hours overdue).

⏱ **Deadline watch** (no LLM call): check 2 at 20:09:08 IST: 9 open clocks (1 overdue), alert line 1.48 h. Next deadline: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:38 IST (1.48 hours left). CROSSED: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:38 IST (1.48 hours left).

## 🧑 Question

Deadline watch alert: a clock has just gone below 1.48 hours left. INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:38 IST (1.48 hours left). What must we do now, and by when?

### LLM call 1 (sent the whole history: 1 item)

🔧 **Tool call:** `list_open_deadlines`

```json
{
  "kind": "incidents"
}
```

📦 **Tool result** (`list_open_deadlines`, ok)

```json
{
  "ok": true,
  "data": {
    "now": "2026-12-21T20:09:10+05:30",
    "incidents": [
      {
        "number": "INC-2026-0003",
        "scenario": "lost_device",
        "aware_at": "2026-12-21T15:38:00+05:30",
        "is_cyber": true,
        "personal_data": "yes",
        "clocks": [
          {
            "clock": "Report to CERT-In (6 hours)",
            "due": "2026-12-21T21:38:00+05:30",
            "state": "due_soon",
            "hours_left": 1.5
          },
          {
            "clock": "Tell the Board and affected patients (without delay)",
            "due": "2026-12-22T15:38:00+05:30",
            "state": "on_time",
            "hours_left": 19.5
          },
          {
            "clock": "Detailed report to the Board (72 hours)",
            "due": "2026-12-24T15:38:00+05:30",
            "state": "on_time",
            "hours_left": 67.5
          }
        ]
      },
      {
        "number": "INC-2026-0002",
        "scenario": "wrong_recipient",
        "aware_at": "2026-12-20T14:08:00+05:30",
        "is_cyber": false,
        "personal_data": "yes",
        "clocks": [
          {
            "clock": "Tell the Board and affected patients (without delay)",
            "due": "2026-12-21T14:08:00+05:30",
            "state": "done",
            "hours_left": null
          },
          {
            "clock": "Detailed report to the Board (72 hours)",
            "due": "2026-12-23T14:08:00+05:30",
            "state": "on_time",
            "hours_left": 42.0
          }
        ]
      }
    ]
  }
}
```

### LLM call 2 (sent the whole history: 3 items)

🤖 **LLM:** I am checking the penalty associated with a breach notification failure to understand the urgency of this CERT-In deadline.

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

### LLM call 3 (sent the whole history: 5 items)

### ✅ Final answer

For incident **INC-2026-0003** (lost device), the **CERT-In 6-hour clock** is running out. 

### What you must do right now:
1. **Submit the CERT-In incident report immediately** via the [CERT-In Incident Reporting Portal](https://www.cert-in.org.in/) or email/fax using their incident reporting form.
2. **Include all known technical details** regarding the lost device (hardware identifiers, time/location of loss, encryption status, and whether patient data was exposed).

### Deadlines:
* **CERT-In Report (6 hours):** Due **Mon 21 Dec 2026, 21:38 IST** (~1.48 hours left).
* **Data Protection Board & Patients (24 hours):** Due Tue 22 Dec 2026, 15:38 IST (~19.5 hours left).
* **Detailed Board Report (72 hours):** Due Wed 24 Dec 2026, 15:38 IST (~67.5 hours left).

*Note: Failing to notify a breach under the DPDP Act can attract penalties of up to ₹200 crore under the Schedule.*
