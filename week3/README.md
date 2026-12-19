# Week 3: Clinic Compliance Agent, an agentic Chrome extension

A Chrome side panel that answers a small clinic's questions about its compliance with India's data protection law (the DPDP Act and Rules). It is an agent: Gemini is called in a loop, and each call carries the whole conversation so far. In between, it uses four custom tools to read the clinic app and to calculate legal deadlines. The panel shows every LLM call, tool call and tool result, not only the final answer.

**Why an LLM can't do this alone**

- It can't see the clinic's data: which Rules are still open, which requests and incidents are due.
- It gets deadline arithmetic wrong, even though a missed deadline is a legal problem: "6 hours from 09:40 IST", "2 working days, skipping Sundays", or a deadline counted from 4.5 hours ago.

The deadline tool uses the clinic app's own rules, and it is tested against the app's golden fixtures.

![The agent working out three breach deadlines with the deadline tool](screenshots/panel-2-breach-deadlines.png)

## The tools

All four are in [`extension/tools.js`](extension/tools.js). Each has a clear name, a JSON schema with every field described, and error messages written for the LLM. Each error says what went wrong and what to do next. A tool never throws an exception: a problem comes back to the LLM as `{ "ok": false, "error": "…" }`, so the agent can recover.

| Tool | What it does | Input | Example error messages |
|---|---|---|---|
| `get_readiness_gaps` | Reads the clinic's DPDP Rules readiness checklist: for each Rule, whether the clinic is ready, what is missing and who owns it | `only_gaps: boolean` | "Not signed in to the clinic app. Ask the user to sign in…"; "…it needs the owner or the privacy contact" |
| `list_open_deadlines` | Lists open privacy requests and incidents, with each legal deadline, its state and the hours left. **Patient names and IDs are removed** before anything reaches the LLM | `kind: requests \| incidents \| both` | "kind must be one of: requests, incidents, both."; "The clinic app isn't open. Ask the user to open … in a browser tab" |
| `deadline_calculator` | Works out a legal deadline exactly, in Indian time, and the hours left: CERT-In 6 h, Board 24 h and 72 h, acknowledge a request in 2 working days (Sundays skipped), answer in 30 days | `rule` (5 choices), `start` (ISO date-time with offset), `response_days` (optional) | "start must be an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30"; "Unknown rule … Use one of: …"; "response_days is only for rights_target_30_days" |
| `save_report` | Saves a Markdown report, such as a to-do list, to a file on this computer (Downloads/clinic-agent/) | `filename` (`.md`, no folders), `markdown` | "filename must end in .md and use only letters, digits…"; "markdown is empty: write the report first" |

## Which tools the agent used in each example

Full logs: every question, every LLM call (with the size of the history it was sent), the model's reasoning, each tool call and each result. Each log has a readable Markdown version and a raw JSON version that includes the exact `contents` sent to Gemini.

| Example | Question(s) | Tools the agent used | LLM calls | Log |
|---|---|---|---|---|
| 1. Readiness gaps | "Which DPDP rules are we not ready for, and who owns each?" | `get_readiness_gaps` | 2 | [md](logs/example-1-readiness.md) · [json](logs/example-1-readiness.json) |
| 2. Breach deadlines, then a follow-up | "We found a ransomware attack at 09:40 today. When are the CERT-In and Board deadlines…?" then "A patient also asked for a copy of their data at 10:15 today. By when must we acknowledge it…?" | `deadline_calculator` ×3 (CERT-In 6 h, Board 24 h, Board 72 h), then `deadline_calculator` ×2 (acknowledge in 2 working days, answer in 30 days) | 4 + 3 | [md](logs/example-2-breach-deadlines.md) · [json](logs/example-2-breach-deadlines.json) |
| 3. To-do list | "Is any privacy request or incident close to a deadline? Make me a to-do list, most urgent first, and save it as dpdp-todo.md." | `list_open_deadlines`, then `save_report` | 3 | [md](logs/example-3-todo-list.md) · [json](logs/example-3-todo-list.json) · [saved report](logs/reports/dpdp-todo.md) |
| 4. Error handling (signed out) | "Which DPDP rules are we not ready for?" | `get_readiness_gaps`, which returns "Not signed in…". The agent tells the user to sign in instead of inventing an answer | 2 | [md](logs/example-4-signed-out.md) · [json](logs/example-4-signed-out.json) |

Example 2 is the "Query 1 → … → Query 2" chain from the brief. The second question goes into the same history, so the first LLM call for it is sent 9 history items: the whole first exchange.

The logs were made with `cli/run.mjs`, which runs the extension's own `agent.js`, `tools.js` and `llm.js` from the command line, so the run can be repeated exactly. The same examples also ran in Chrome: see the screenshots below. The demo clinic's dates move with the clock, so times and hours differ from run to run.

## How the agent loop works

[`extension/agent.js`](extension/agent.js), in short:

```
history = [question]
repeat (at most 10 LLM calls):
    reply = Gemini(system prompt, history, tool definitions)   ← the whole history every time
    history += reply
    if reply has no tool calls → that is the final answer; stop
    for each tool call: result = runTool(name, args); show the call and the result
    history += all the results
```

A follow-up question is added to the same history, so it carries everything that came before it. **New chat** clears the history. The LLM call ([`extension/llm.js`](extension/llm.js)) uses Gemini's native function calling (`generateContent`, `tools.functionDeclarations`) at temperature 0. If Gemini answers 429 or 503, the call waits and sends the same request again.

The system prompt tells the model to:

- use the tools for any clinic data;
- never work out a date or a number of hours itself;
- say in one sentence what it is about to check before each tool call (that sentence is the 🤖 step in the chain);
- follow a tool's error message rather than guess;
- never repeat patient details.

## Privacy

The clinic app's whole point is that patient data stays in the clinic, and the agent keeps to that:

- **Read-only.** The tools only send `GET` requests, so the agent can't change anything in the clinic app.
- **No patient data to the LLM.** `list_open_deadlines` drops patient names and IDs, and a test checks this. The readiness checklist holds no patient data.
- **Fictional data.** The demo clinic ([`demo-clinic/server.mjs`](demo-clinic/server.mjs)) holds only made-up records, and all the logs and the video use it.
- **The extension never sees the clinic sign-in.** It sends each request from inside the clinic's own tab, with `chrome.scripting.executeScript`. That way the clinic's `HttpOnly`, `SameSite=Strict` session cookie is used as it is, and the extension handles no password or token.
- **Your own API key.** The Gemini key is entered in Settings and kept in `chrome.storage.local`. It is never in the code or the logs.

## Running it

You need Node 20 or later, Chrome and a Gemini API key (free at https://aistudio.google.com/apikey). There is nothing to install: the extension is plain JavaScript with no build step, and the scripts use only Node's built-in modules.

```bash
cd week3
npm test                          # 20 tests: rules against the app's fixtures, tools, errors, the loop
npm run demo-clinic               # the demo clinic, fictional data: http://127.0.0.1:8795
```

**In Chrome**

1. Go to `chrome://extensions`, turn on Developer mode, choose **Load unpacked** and pick `week3/extension`.
2. Open http://127.0.0.1:8795 and press **Sign in as the owner**.
3. Click the extension's toolbar icon to open the side panel. Paste your Gemini key in **Settings** and press Save.
4. Press an example button, or type a question. **Export log** saves the conversation as Markdown and JSON to Downloads/clinic-agent/.

**From the command line**, the same agent, saving a log:

```bash
GEMINI_API_KEY=... node cli/run.mjs --log my-run "Which DPDP rules are we not ready for?" "Who owns Rule 8?"
GEMINI_API_KEY=... node cli/run.mjs --signed-out --log signed-out "Which DPDP rules are we not ready for?"
```

The real clinic app answers the same three API paths, with the same shapes, so the extension also works against it. Set the clinic address in Settings, e.g. `http://127.0.0.1:8790`, and sign in as the owner or the privacy contact. The clinic app itself is in a private repository.

## Files

| File | What it is |
|---|---|
| [`extension/manifest.json`](extension/manifest.json) | Manifest V3: side panel, storage, scripting, downloads; host access to localhost and the Gemini API only |
| [`extension/sidepanel.html`](extension/sidepanel.html), [`.js`](extension/sidepanel.js), [`.css`](extension/sidepanel.css) | The panel: chat, the reasoning chain, Settings, Export log, and the Chrome side of the tools |
| [`extension/agent.js`](extension/agent.js) | The loop and the system prompt; the Markdown log format |
| [`extension/llm.js`](extension/llm.js) | One Gemini call with function calling |
| [`extension/tools.js`](extension/tools.js) | The four tools: schemas, implementations, error messages |
| [`extension/rules.js`](extension/rules.js) | The deadline rules, as pure functions |
| [`demo-clinic/server.mjs`](demo-clinic/server.mjs) | A stand-in clinic app with fictional data and a real sign-in cookie |
| [`cli/run.mjs`](cli/run.mjs) | Runs the same agent from the command line and saves logs |
| [`test/`](test/) | `node --test`: the rules against the app's golden fixtures, each tool and its errors, the loop with a scripted LLM, the Gemini request and reply |
| [`logs/`](logs/) | The example conversations |
| [`screenshots/`](screenshots/) | The side panel in Chrome |
| [`demo-script.md`](demo-script.md) | What to show in the video |

## Screenshots

From headless Chrome with the extension loaded, against the demo clinic.

| Readiness gaps | To-do list (two tools) | Signed out (error handled) |
|---|---|---|
| ![](screenshots/panel-1-readiness-gaps.png) | ![](screenshots/panel-3-to-do-list.png) | ![](screenshots/panel-signed-out.png) |
