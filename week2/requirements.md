# Week 2 assignment: connect a Chrome extension to an LLM

## The brief (as given)

> 1. Open your Session 1 Chrome extension (or make a new one).
> 2. Connect it to Gemini Flash (or other free LLMs, including Ollama models).
> 3. Add streaming, so the reply appears while it arrives.
> 4. Make the model return JSON that follows a schema. Validate every reply, and retry once with the error message when validation fails.
> 5. Run your baseline task set on two models. Record success, valid-JSON rate, latency and cost in a short table.

## What each step requires

| # | Requirement | Done when |
|---|---|---|
| 1 | **Extension.** Use the Session 1 extension or build a new one. | The extension loads unpacked in Chrome and the LLM feature has a place in its UI (popup or side panel). |
| 2 | **Model connection.** Call Gemini Flash, another free LLM, or a local Ollama model. | A request from the extension reaches the model and returns a reply. The API key or host can be set by the user rather than hard-coded. |
| 3 | **Streaming.** Show the reply as it arrives. | Text appears in the UI chunk by chunk, before the full reply is in. |
| 4 | **Structured output.** The model returns JSON that matches a defined schema. | A schema is written down. Every reply is parsed and validated against it. |
| 4a | **Validate and retry.** On a failed check, retry once. | The retry prompt includes the validation error. After one failed retry, the extension shows an error and doesn't retry again. |
| 5 | **Evaluation.** Run the baseline task set on two models. | Both models run the same tasks, and the results table below is filled in. |

## Results

Run on 14 Dec 2026: 20 tasks per model, native structured output (`responseSchema` for Gemini, `format` for Ollama), temperature 0. Latency was measured on this laptop (12 CPU threads, no GPU). Full logs with every raw reply: [Gemini](results/2026-12-14-14-28-schema.md), [Llama](results/2026-12-14-14-31-schema.md).

| Model | Tasks | Success | Valid JSON (first try) | Valid JSON (after retry) | Median latency: first text / total | Cost |
|---|---|---|---|---|---|---|
| Gemini 2.5 Flash | 20 | **90%** (18/20) | 85% (17/20) | 100% (20/20) | 1.4 s / 1.6 s | $0 (free tier); $0.0125 at list price (25,919 in / 1,896 out tokens) |
| Llama 3.2 3B (Ollama) | 20 | **0%** (0/20) | 100% (20/20) | 100% (20/20) | 3.5 s / 33.6 s | $0 (local) |

**What the numbers show**

- **Valid JSON and correct JSON are different things.** Ollama constrains generation to the schema, so every Llama reply parsed and validated. Yet none was right. Llama 3.2 3B mostly repeats the rule list from the prompt as issues, with made-up values. For a patient with nothing to do it listed nearly every code, and it chose `handle_request` all 20 times.
- **The validator and the single retry earned their place with Gemini.** Three of Gemini's first replies failed the check, and the retry, sent with the error message, fixed all three:
  - one listed the same issue code twice, which the native schema can't prevent;
  - two were cut off mid-JSON.
- **Gemini's two misses were reasoning errors, not format errors.** It called a patient with unasked purposes "nothing to do" (t02). It also flagged a purpose blocked for children as never asked (t15), the exception the prompt spells out.
- **Latency.** Both models stream their first text within a few seconds. Llama on this CPU then needs about 30 s more for the whole reply. Gemini finishes in under 2 s.
- **Rate limits.** The Gemini free tier answered 503 (busy) to 5 calls. The script waited and repeated them. The waits aren't counted in latency or as retries.

How each column is measured:

- **Success:** the reply is valid JSON *and* its content is correct for the task.
- **Valid JSON:** the share of replies that pass schema validation, before and after the single retry.
- **Latency:** time from sending the request to the last chunk. Time to first chunk is worth recording too, because of the streaming.
- **Cost:** the provider's price for the tokens used. A local Ollama model costs 0; free-tier usage is recorded as 0 with the tier noted.

## The extension: Records Sidebar

Decided 14 Dec 2026: the assignment builds on **Records Sidebar**, in [`src/apps/ext-records-sidebar`](../../../src/apps/ext-records-sidebar). It's a WXT, Manifest V3 extension. It shows a patient's consent, notice and request status from the clinic app in a side panel, next to the clinic's existing records software. Details are in [browser-extensions.md](../../implemenation/browser-extensions.md#records-sidebar).

Points that affect the assignment:

- **UI.** The side panel ([`entrypoints/sidepanel`](../../../src/apps/ext-records-sidebar/entrypoints/sidepanel), views in `src/panel/`) is where the streamed reply appears.
- **Permissions.** The manifest has `sidePanel`, `storage`, `scripting` and `identity`. Host access is optional and asked for one site at a time. The extension must also get access to the model's address: `https://generativelanguage.googleapis.com` for Gemini, or `http://localhost:11434` for Ollama. Ollama also needs `OLLAMA_ORIGINS` to allow the extension's `chrome-extension://` origin.
- **Data.** The panel holds patient personal data. Sending real patient data to a hosted model would make the provider a processor under the DPDP Act, and nothing in the extension's design allows that. The assignment uses only the synthetic data behind `DemoGateway` and DemoEMR (`npm run demo:records`, `http://127.0.0.1:8766`). The extension's rule of keeping nothing on the device also applies to the model's replies.
- **API key.** A Gemini key is the user's own. It's entered in Settings, kept in `chrome.storage`, and never committed.

## The task: next steps summary

Decided 14 Dec 2026. A **Next steps** button in the panel sends the open patient's status to the model. The model streams back a JSON summary: what is missing or late, and the single action the desk should take now.

### What the model is sent

A reduced copy of the panel's `PatientStatus` (in [`packages/privacy-gateway/src/types.ts`](../../../src/packages/privacy-gateway/src/types.ts)), built in the extension. It contains:

- whether the notice is up to date, and when it was last shown;
- whether the mobile is verified;
- each optional purpose, with its state (`granted`, `withdrawn` or `never_asked`), `reviewDueBy`, and `blockedForMinor`;
- whether the patient is a minor and whether a guardian is recorded and verified (yes/no only);
- each open request's type, `daysLeft`, requester verification, whether it's acknowledged, and its open task count;
- the clinic's response period, and today's date.

It never contains names, the masked mobile, the guardian's name, `privacyId`, the external reference or request numbers. None of these is needed to decide the next step.

### Output schema

```json
{
  "summary": "string, at most 200 characters, plain words for reception staff",
  "issues": [
    {
      "code": "notice_not_shown | notice_outdated | mobile_unverified | purpose_never_asked | consent_review_due | minor_without_guardian | guardian_unverified | request_overdue | request_due_soon | request_not_acknowledged | requester_unverified",
      "severity": "urgent | soon | info",
      "detail": "string, at most 120 characters"
    }
  ],
  "nextAction": {
    "action": "handle_request | acknowledge_request | verify_requester | send_notice | add_guardian | verify_guardian | verify_mobile | record_choice | none",
    "reason": "string, at most 160 characters"
  }
}
```

The schema is written once as a JSON Schema plus a matching validator in the extension. It's also passed to Gemini as `responseSchema` and to Ollama as `format`. Validation still runs on every reply, because neither provider guarantees the output. A purpose that is `blockedForMinor` must not appear as `purpose_never_asked`, and `record_choice` must not be suggested for it. That's a content rule, checked by the scorer, not the schema.

`issues` is empty and `nextAction.action` is `none` when nothing is outstanding.

### Expected answers

The expected answer for each status comes from a small rule function, so scoring doesn't depend on judgement. The function finds the issues, then picks the next action by priority:

1. a request that is overdue, or due within 3 days → `handle_request`
2. a request not acknowledged yet → `acknowledge_request`
3. a requester not verified → `verify_requester`
4. notice not shown, or out of date → `send_notice`
5. a minor with no guardian → `add_guardian`; guardian not verified → `verify_guardian`
6. mobile not verified → `verify_mobile`
7. an optional purpose never asked, or a review due → `record_choice`
8. otherwise → `none`

A reply **succeeds** when it passes validation, its set of issue `code`s equals the expected set, and `nextAction.action` matches. Severity and wording aren't scored.

### Baseline task set

Twenty synthetic statuses in [`tasks/tasks.json`](tasks/tasks.json), built by `scripts/make-tasks.ts` with "today" fixed at 14 Dec 2026. Five come straight from the DemoGateway clinics. The other fifteen are demo patients edited so that all 11 issue codes and all 9 actions appear. The demo data alone has no open requests and few notice problems. The set includes:

- 3 with nothing to do: an adult, a child whose only unasked purpose is blocked for children, and a request with 4 days left (the due-soon line is 3);
- 7 with two or more issues, where the priority order decides the answer;
- 6 children with a purpose that is `blockedForMinor`.

The same twenty run on both models.

### Models

| | Gemini | Llama |
|---|---|---|
| Model | Gemini 2.5 Flash (`GEMINI_MODEL` in the root `.env`) | Llama 3.2 3B through Ollama (`llama3.2:3b`) |
| Endpoint | `https://generativelanguage.googleapis.com`, `streamGenerateContent?alt=sse` | `http://localhost:11434/api/chat`, `stream: true` |
| Key | Your own key, in the extension's Settings (`GEMINI_API_KEY` for scripts) | None |
| Cost | Free tier, recorded as 0 with the tier noted; list price also shown | 0 (runs on this laptop) |

The benchmark runs from a Node script that uses the same prompt, schema, validator and retry code as the extension. Latency is measured on this laptop, with time to first chunk and total time per task.
