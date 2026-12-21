# Log: example-6-notice-languages (Privacy notice languages, then a follow-up)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-21 17:03 IST  
Clinic app: http://127.0.0.1:41705 (signed in as the owner)  
Raw LLM requests and responses: [example-6-notice-languages.trace.jsonl](example-6-notice-languages.trace.jsonl)

## 🧑 Question

Is our privacy notice ready in every language we need?

### LLM call 1 (sent the whole history: 1 item)

🔧 **Tool call:** `get_notice_status`

```json
{
  "only_problems": false
}
```

📦 **Tool result** (`get_notice_status`, ok)

```json
{
  "ok": true,
  "data": {
    "published": {
      "version": "2026-11",
      "effective_from": "2026-11-21T17:03:00+05:30"
    },
    "languages_checked": 3,
    "languages_not_ready": 1,
    "languages": [
      {
        "lang": "en",
        "language": "English",
        "ready": true,
        "draft_translation": false,
        "draft_strings": 0,
        "purposes_shown_in_english": []
      },
      {
        "lang": "hi",
        "language": "Hindi",
        "ready": true,
        "draft_translation": false,
        "draft_strings": 0,
        "purposes_shown_in_english": []
      },
      {
        "lang": "mr",
        "language": "Marathi",
        "ready": false,
        "draft_translation": true,
        "draft_strings": 14,
        "purposes_shown_in_english": [
          "sms_reminders (no_translation)"
        ]
      }
    ]
  }
}
```

### LLM call 2 (sent the whole history: 3 items)

### ✅ Final answer

I am checking the privacy notice status across all clinic languages to see which ones are ready.

**Next Action:** 
- Finalize the Marathi translation (complete 14 draft strings and fix the untranslated `sms_reminders` purpose).

### Language Status Summary (Published: v2026-11, effective 21 Nov 2026)

| Language | Status | Issues |
| :--- | :--- | :--- |
| **English** (`en`) | **Ready** | None |
| **Hindi** (`hi`) | **Ready** | None |
| **Marathi** (`mr`) | **Not Ready** | 14 draft strings and 1 purpose (`sms_reminders`) currently shown in English |

## 🧑 Question

Who owns fixing that?

### LLM call 1 (sent the whole history: 5 items)

🔧 **Tool call:** `get_readiness_gaps`

```json
{
  "only_gaps": false
}
```

📦 **Tool result** (`get_readiness_gaps`, ok)

```json
{
  "ok": true,
  "data": {
    "rules_checked": 10,
    "not_ready": 5,
    "rules": [
      {
        "rule": "rule3",
        "label": "Rule 3: notice before consent, in the patient’s language",
        "ready": false,
        "gaps": [
          "No notice in Marathi"
        ],
        "owner": "Ravi Kumar"
      },
      {
        "rule": "rule6",
        "label": "Rule 6: reasonable security safeguards",
        "ready": false,
        "gaps": [
          "3 security checklist item(s) not answered",
          "Lab partner: no security clause"
        ],
        "owner": "Dr Meera Rao"
      },
      {
        "rule": "rule7",
        "label": "Rule 7: breach intimation (CERT-In, Board, patients)",
        "ready": true,
        "gaps": [],
        "owner": "Ravi Kumar"
      },
      {
        "rule": "rule8",
        "label": "Rule 8: erase when no longer needed; keep logs a year",
        "ready": false,
        "gaps": [
          "2 deletion proposal(s) waiting more than 14 days"
        ],
        "owner": "nobody assigned"
      },
      {
        "rule": "rule9",
        "label": "Rule 9: published privacy contact, in every response",
        "ready": true,
        "gaps": [],
        "owner": "Ravi Kumar"
      },
      {
        "rule": "rule10",
        "label": "Rule 10: verifiable parental consent for children",
        "ready": false,
        "gaps": [
          "4 child record(s) with a guardian not yet verified"
        ],
        "owner": "Ravi Kumar"
      },
      {
        "rule": "rule11",
        "label": "Rule 11: consent from the lawful guardian of a person with disability",
        "ready": true,
        "gaps": [],
        "owner": "nobody assigned"
      },
      {
        "rule": "rule12",
        "label": "Rule 12: children’s health-care exemption, and no promotion to children",
        "ready": true,
        "gaps": [],
        "owner": "Dr Meera Rao"
      },
      {
        "rule": "rule13",
        "label": "Rule 13: Significant Data Fiduciary duties (only if the clinic is notified)",
        "ready": true,
        "gaps": [],
        "owner": "nobody assigned"
      },
      {
        "rule": "rule14",
        "label": "Rule 14: how to exercise rights, response period, nominee",
        "ready": false,
        "gaps": [
          "How to nominate someone"
        ],
        "owner": "Dr Meera Rao"
      }
    ]
  }
}
```

### LLM call 2 (sent the whole history: 7 items)

### ✅ Final answer

I am checking the readiness gaps and ownership list to see who is responsible for Rule 3 (Privacy Notice).

**Next Action:**
- **Ravi Kumar** owns Rule 3 (Notice before consent, in the patient's language) and is responsible for getting the Marathi translation finalized.
