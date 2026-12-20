# Log: example-1-readiness (Readiness gaps)

Model: `Gemini: gemini-2.5-flash`  
Run at: 2026-12-20 08:12 IST  
Clinic app: http://127.0.0.1:37453 (signed in as the owner)  
Raw LLM requests and responses: [example-1-readiness.trace.jsonl](example-1-readiness.trace.jsonl)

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

Here are the 5 DPDP Rules the clinic is not ready for, along with their current gaps and owners:

| Rule | Gaps | Owner |
| :--- | :--- | :--- |
| **Rule 3**: Notice before consent, in the patient’s language | No notice in Marathi | Ravi Kumar |
| **Rule 6**: Reasonable security safeguards | 3 security checklist items not answered; Lab partner missing security clause | Dr Meera Rao |
| **Rule 8**: Erase when no longer needed; keep logs a year | 2 deletion proposals waiting more than 14 days | *Nobody assigned* |
| **Rule 10**: Verifiable parental consent for children | 4 child records with a guardian not yet verified | Ravi Kumar |
| **Rule 14**: How to exercise rights, response period, nominee | How to nominate someone | Dr Meera Rao |

**Next Action:** Assign an owner for Rule 8 (currently unassigned) and address the unverified child records under Rule 10.
