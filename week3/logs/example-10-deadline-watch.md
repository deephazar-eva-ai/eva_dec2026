# Log: example-10-deadline-watch (Deadline watch: continuous monitoring)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 20:21 IST  
Clinic app: http://127.0.0.1:35589 (signed in as the owner)  
Raw LLM requests and responses: [example-10-deadline-watch.trace.jsonl](example-10-deadline-watch.trace.jsonl)

⏱ **Deadline watch** (no LLM call): check 1 at 20:20:18 IST: 9 open clocks (1 overdue), alert line 1.48 h. Next deadline: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:50 IST (1.49 hours left). Already below the line when the watch started (no alert): R-2026-0004: acknowledge the correction request, due Sat 19 Dec 2026, 17:20 IST (51.01 hours overdue).

⏱ **Deadline watch** (no LLM call): check 4 at 20:21:03 IST: 9 open clocks (1 overdue), alert line 1.48 h. Next deadline: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:50 IST (1.48 hours left). CROSSED: INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:50 IST (1.48 hours left).

## 🧑 Question

Deadline watch alert: a clock has just gone below 1.48 hours left. INC-2026-0003: Report to CERT-In (6 hours), due Mon 21 Dec 2026, 21:50 IST (1.48 hours left). What must we do now, and by when?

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
    "now": "2026-12-21T20:21:13+05:30",
    "now_text": "Mon 21 Dec 2026, 20:21 IST",
    "incidents": [
      {
        "number": "INC-2026-0003",
        "scenario": "lost_device",
        "aware_at": "2026-12-21T15:50:00+05:30",
        "aware_at_text": "Mon 21 Dec 2026, 15:50 IST",
        "is_cyber": true,
        "personal_data": "yes",
        "clocks": [
          {
            "clock": "Report to CERT-In (6 hours)",
            "due": "2026-12-21T21:50:00+05:30",
            "due_text": "Mon 21 Dec 2026, 21:50 IST",
            "state": "due_soon",
            "hours_left": 1.5
          },
          {
            "clock": "Tell the Board and affected patients (without delay)",
            "due": "2026-12-22T15:50:00+05:30",
            "due_text": "Tue 22 Dec 2026, 15:50 IST",
            "state": "on_time",
            "hours_left": 19.5
          },
          {
            "clock": "Detailed report to the Board (72 hours)",
            "due": "2026-12-24T15:50:00+05:30",
            "due_text": "Thu 24 Dec 2026, 15:50 IST",
            "state": "on_time",
            "hours_left": 67.5
          }
        ]
      },
      {
        "number": "INC-2026-0002",
        "scenario": "wrong_recipient",
        "aware_at": "2026-12-20T14:20:00+05:30",
        "aware_at_text": "Sun 20 Dec 2026, 14:20 IST",
        "is_cyber": false,
        "personal_data": "yes",
        "clocks": [
          {
            "clock": "Tell the Board and affected patients (without delay)",
            "due": "2026-12-21T14:20:00+05:30",
            "due_text": "Mon 21 Dec 2026, 14:20 IST",
            "state": "done",
            "hours_left": null
          },
          {
            "clock": "Detailed report to the Board (72 hours)",
            "due": "2026-12-23T14:20:00+05:30",
            "due_text": "Wed 23 Dec 2026, 14:20 IST",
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

### ✅ Final answer

For **INC-2026-0003**, the CERT-In cyber incident report must be submitted immediately.

### Action Plan & Deadline
* **Action:** Submit the mandatory incident report to CERT-In (via their portal, email, or fax) detailing the cyber incident (lost device).
* **Deadline:** **Mon 21 Dec 2026, 21:50 IST** (approximately 1.5 hours remaining).

### Subsequent Clocks to Keep in Mind
* **Tell the Board and affected patients:** Due **Tue 22 Dec 2026, 15:50 IST** (19.5 hours left).
* **Detailed report to the Board (72 hours):** Due **Thu 24 Dec 2026, 15:50 IST** (67.5 hours left).
