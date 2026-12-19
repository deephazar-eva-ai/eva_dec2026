# Log: example-1-readiness

Model: `gemini-2.5-flash`  
Run at: Sat Dec 19 2026 18:02:56 GMT+0530 (India Standard Time)  
Clinic app: http://127.0.0.1:8795

## 🧑 Question

Which DPDP rules are we not ready for, and who owns each?

### LLM call 1 (sent the whole history: 1 item)

🔧 **Tool call:** `get_readiness_gaps`

```json
{
  "only_gaps": true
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
        "rule": "rule8",
        "label": "Rule 8: erase when no longer needed; keep logs a year",
        "ready": false,
        "gaps": [
          "2 deletion proposal(s) waiting more than 14 days"
        ],
        "owner": "nobody assigned"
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

### LLM call 2 (sent the whole history: 3 items)

### ✅ Final answer

Here are the DPDP Rules the clinic is not ready for, along with the gaps and owners:

| Rule | Gaps | Owner |
|---|---|---|
| **Rule 3** (Notice) | No notice in Marathi | Ravi Kumar |
| **Rule 6** (Security) | 3 security checklist items unanswered; lab partner missing security clause | Dr Meera Rao |
| **Rule 8** (Erasure & retention) | 2 deletion proposals waiting > 14 days | *Nobody assigned* |
| **Rule 10** (Children's data) | 4 child records with unverified guardians | Ravi Kumar |
| **Rule 14** (Rights & nomination) | Missing procedure on how to nominate someone | Dr Meera Rao |

**Next action:** Assign an owner to Rule 8 (Erasure & retention), as it currently has no owner.
