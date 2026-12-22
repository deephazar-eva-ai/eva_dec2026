# Week 3: Clinic Compliance Agent, an agentic Chrome extension (Python agent)

A Chrome side panel that answers a small clinic's questions about its compliance with India's data protection law (the DPDP Act and Rules). It is an agent: an LLM (Gemini directly, or any tool-calling model through OpenRouter) is called in a loop, and each call carries the whole conversation so far. In between, it uses **ten custom tools** to read the clinic app, calculate legal deadlines and look up legal facts. The panel shows every LLM call, tool call and tool result. A separate **LLM console** window shows the raw JSON of every request sent to the LLM and every response, live. A **deadline watch** monitors the clinic's legal clocks continuously and asks the agent what to do as soon as one crosses an alert line.

**Demo video:** [watch the recording on YouTube](https://youtu.be/LopgtBwfXtA)

**The agent is Python.** The loop, the LLM call, the tools, the deadline rules and the logs are all Python 3.11+, using only the standard library. Chrome only runs JavaScript inside an extension, so a thin JavaScript shell draws the panel and passes messages. It talks to the Python agent through Chrome's [native messaging](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging): Chrome starts the Python program when the panel opens and stops it when the panel closes.

**Why an LLM can't do this alone**

- It can't see the clinic's data: which Rules are still open, which requests and incidents are due, which vendors lack a contract clause, who is behind on training.
- It gets deadline arithmetic wrong, even though a missed deadline is a legal problem: "6 hours from 09:40 IST", "2 working days, skipping Sundays", or a deadline counted from 4.5 hours ago.
- It guesses legal facts, such as which breach clocks apply, or the maximum penalty in the Act.
- It can't watch anything: it only answers when asked. The deadline watch does the watching in code, and calls the agent only when a clock crosses the line.

The deadline tool uses the clinic app's own rules, and it is tested against the app's golden fixtures (286 cases).

## How this meets the assignment

| Requirement | Where it is |
|---|---|
| Handles something an LLM can't do alone | **Calculations:** `deadline_calculator` gives exact legal deadlines (examples 2, 7). **External data:** the clinic tools read the clinic app's own data instead of answering from memory. **Continuous monitoring:** the [deadline watch](#continuous-monitoring-the-deadline-watch) (example 10). **Multi-step research:** the Rule 6 deep dive and the weekly report (examples 5, 8). |
| LLM called in a loop, sending the whole history every time | [How the agent loop works](#how-the-agent-loop-works). The [LLM console](#the-llm-console) shows it live: in example 5, Request #1 has 1 history item, #2 has 3, #3 has 5. The JSON logs hold the exact history of every call. |
| Each tool call and result shown, not only the answer | The side panel shows a card for every LLM call, tool call and tool result; the LLM console shows the raw requests and responses. |
| At least 3 custom tools | Ten, in [`clinic_agent/tools/`](clinic_agent/tools/): see [The tools](#the-tools). |
| Clear name, described schema, helpful errors | [The tools](#the-tools) lists each one's input and error messages. Examples 4 (signed out) and 9 (the wrong role) show the agent relaying an error instead of inventing an answer. |
| YouTube video | [The demo recording](https://youtu.be/LopgtBwfXtA). |
| LLM logs in the repository | [`logs/`](logs/): a Markdown and a JSON log for each of the 10 examples, and the raw LLM trace for all except 3 and 4. |
| Which tools the agent used for each example | [The table below](#which-tools-the-agent-used-in-each-example), built from the logs. |

## How it fits together

```
 Side panel (JavaScript: chat, step cards)          LLM console window (JavaScript)
   │  ▲  native messaging (JSON frames)                    ▲  llm_trace messages
   ▼  │                                                    │
 Python agent host ──► LLM API ────────► llm-trace.jsonl ──┴── its own host, in console mode
   ├─ the loop, ten tools, the rules   (Gemini or OpenRouter)
   └─ clinic tools ──clinic_get──► side panel ──► fetch inside the clinic tab (signed-in session)
                                                 │
 cli/run.py and the live tests write the same trace, so the console shows those runs too
```

Clinic requests go through the clinic tab on purpose. The clinic app's session cookie is `HttpOnly` and `SameSite=Strict`, so a fetch from inside the tab simply works, and neither the extension nor Python ever handles a password or a token.

## The tools

All ten are in [`clinic_agent/tools/`](clinic_agent/tools/). Each has a clear name, a JSON schema with every field described, and error messages written for the LLM: each error says what went wrong and what to do next. A tool never raises an exception: a problem comes back to the LLM as `{"ok": false, "error": "…"}`, so the agent can recover.

| Tool | What it does | Input | Example error messages |
|---|---|---|---|
| `get_readiness_gaps` | The DPDP Rules readiness checklist: for each Rule, whether the clinic is ready, what is missing and who owns it | `only_gaps: boolean` | "Not signed in to the clinic app. Ask the user to sign in…"; "…it needs the owner or the privacy contact" |
| `list_open_deadlines` | Open privacy requests and incidents, with each legal deadline, its state and the hours left. **Patient names and IDs are removed** | `kind: requests \| incidents \| both` | "kind must be one of: requests, incidents, both." |
| `get_security_checklist` | The Rule 6 security checklist: each control done, partly done, not done or not answered, and overdue reviews | `only_open: boolean` | "only_open must be true or false." |
| `get_vendor_status` | Vendors that handle patient data: agreement signed, missing contract clauses (security, 24-hour breach notice…), overdue reviews. Contact people's phones and emails are removed | `only_problems: boolean` | "The clinic app returned an unexpected answer for the vendor list…" |
| `get_notice_status` | The privacy notice: published version, and each language that is ready or still a draft | `only_problems: boolean` | (the shared clinic errors) |
| `get_training_status` | Staff privacy training: overdue modules and unacknowledged responsibilities, per person and per role | `only_overdue: boolean` | (the shared clinic errors) |
| `deadline_calculator` | A legal deadline, exactly, in Indian time, and the hours left: CERT-In 6 h, Board 24 h and 72 h, acknowledge a request in 2 working days (Sundays skipped), answer in 30 days | `rule` (5 choices), `start` (ISO date-time with offset), `response_days` (optional) | "start must be an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30"; "Unknown rule … Use one of: …" |
| `breach_applicability` | Which breach clocks apply: CERT-In for a cyber incident; the Board and the patients if personal data is affected **or not yet known**. Says which `deadline_calculator` rules to call next | `is_cyber: boolean`, `personal_data: yes \| no \| unknown`, `children_affected` (optional) | "personal_data must be yes, no or unknown: if the clinic doesn't know yet, use unknown (the Board clocks then apply)." |
| `dpdp_penalty_lookup` | The maximum penalty in the DPDP Act's Schedule for a kind of breach (₹250 crore, ₹200 crore, …), so no amount is ever guessed | `obligation` (7 choices) | "Unknown obligation … Map a Rule to an obligation first: Rule 6 → security_safeguards; Rule 7 → breach_notification; …" |
| `save_report` | Saves a Markdown report to a file on this computer (Downloads/clinic-agent/, or logs/reports/ from the CLI). Never overwrites | `filename` (`.md`, no folders), `markdown` | "filename must end in .md and use only letters, digits…"; "markdown is empty: write the report first" |

## Which tools the agent used in each example

Each example has a readable Markdown log, a JSON log with the exact history sent to the LLM, and the raw LLM trace: every request and response, with the key redacted. The table is built from the logs by `python3 cli/tools_table.py --write`.

<!-- tools-table:start -->
| Example | Question(s) | Tools the agent used | LLM calls | Log |
|---|---|---|---|---|
| 1. Readiness gaps | "Which DPDP rules are we not ready for, and who owns each?" | `get_readiness_gaps` | 2 | [md](logs/example-1-readiness.md) · [json](logs/example-1-readiness.json) · [raw LLM trace](logs/example-1-readiness.trace.jsonl) |
| 2. Breach deadlines, then a follow-up | "We found a ransomware attack at 09:40 today. Which clocks apply, when are they due, and how many hours are left?" then "A patient also asked for a copy of their data at 10:15 today. By when must we acknowledge and answer it?" | `breach_applicability`, `deadline_calculator` ×5 | 8 | [md](logs/example-2-breach-deadlines.md) · [json](logs/example-2-breach-deadlines.json) · [raw LLM trace](logs/example-2-breach-deadlines.trace.jsonl) |
| 3. To-do list | "Is any privacy request or incident close to a deadline? Make me a to-do list, most urgent first, and save it as dpdp-todo.md." | `list_open_deadlines`, `save_report` | 3 | [md](logs/example-3-todo-list.md) · [json](logs/example-3-todo-list.json) |
| 4. Error handling: signed out | "Which DPDP rules are we not ready for?" | `get_readiness_gaps` | 2 | [md](logs/example-4-signed-out.md) · [json](logs/example-4-signed-out.json) |
| 5. Rule 6 deep dive | "Why are we not ready for Rule 6, and how serious is that?" | `get_security_checklist`, `dpdp_penalty_lookup` | 3 | [md](logs/example-5-rule6-deep-dive.md) · [json](logs/example-5-rule6-deep-dive.json) · [raw LLM trace](logs/example-5-rule6-deep-dive.trace.jsonl) |
| 6. Privacy notice languages, then a follow-up | "Is our privacy notice ready in every language we need?" then "Who owns fixing that?" | `get_notice_status`, `get_readiness_gaps` | 4 | [md](logs/example-6-notice-languages.md) · [json](logs/example-6-notice-languages.json) · [raw LLM trace](logs/example-6-notice-languages.trace.jsonl) |
| 7. Stolen laptop, personal data unknown | "A staff laptop was stolen this morning at 08:15; we don't know yet whether patient files were on it. What do we do, and by when?" | `breach_applicability`, `deadline_calculator` ×3, `dpdp_penalty_lookup` | 6 | [md](logs/example-7-stolen-laptop.md) · [json](logs/example-7-stolen-laptop.json) · [raw LLM trace](logs/example-7-stolen-laptop.trace.jsonl) |
| 8. Weekly compliance report | "Write this week's DPDP compliance report: gaps, deadlines, security, vendors, training. Save it as weekly-report.md." | `get_readiness_gaps`, `list_open_deadlines`, `get_security_checklist`, `get_vendor_status`, `get_training_status`, `dpdp_penalty_lookup` ×2, `save_report` | 9 | [md](logs/example-8-weekly-report.md) · [json](logs/example-8-weekly-report.json) · [raw LLM trace](logs/example-8-weekly-report.trace.jsonl) |
| 9. Error handling: the wrong role | "Which vendors are missing a security clause?" | `get_vendor_status` | 2 | [md](logs/example-9-wrong-role.md) · [json](logs/example-9-wrong-role.json) · [raw LLM trace](logs/example-9-wrong-role.trace.jsonl) |
<!-- tools-table:end -->

**10. Deadline watch (continuous monitoring)**: not a question but a crossing. The watch checked the demo clinic every 15 seconds with no LLM call; at check 4, INC-2026-0003's CERT-In clock went below the 1.48-hour line, and the agent was asked what to do. Tools the agent used: `list_open_deadlines`; 2 LLM calls. Log: [md](logs/example-10-deadline-watch.md) · [json](logs/example-10-deadline-watch.json) · [raw LLM trace](logs/example-10-deadline-watch.trace.jsonl). Run with `python3 cli/watch.py --demo --threshold next --every 15 --log example-10-deadline-watch`.

What each example is meant to show, and the tools it is expected to use (from [`clinic_agent/examples.py`](clinic_agent/examples.py)):

| # | Shows | Expected tools |
|---|---|---|
| 1 | the simplest loop: one tool, then an answer | `get_readiness_gaps` |
| 2 | calculation; a follow-up carrying the whole history | `breach_applicability`, `deadline_calculator` |
| 3 | read, then write; patient names stripped | `list_open_deadlines`, `save_report` |
| 4 | an error (signed out): the agent relays the fix instead of inventing an answer | `get_readiness_gaps` |
| 5 | multi-step research: a clinic read, then a legal fact from a tool | `get_security_checklist`, `dpdp_penalty_lookup` (sometimes also `get_readiness_gaps` or `get_vendor_status`) |
| 6 | a follow-up that needs a second source | `get_notice_status`, then `get_readiness_gaps` |
| 7 | reasoning under uncertainty: "unknown" means the Board clocks apply | `breach_applicability`, `deadline_calculator` |
| 8 | the longest chain: six tools | `get_readiness_gaps`, `list_open_deadlines`, `get_security_checklist`, `get_vendor_status`, `get_training_status`, `save_report` |
| 9 | a second error path: the receptionist gets 403 | `get_vendor_status` |

## Continuous monitoring: the deadline watch

An LLM only answers when it is asked, so it can't watch a deadline. The watch ([`clinic_agent/watch.py`](clinic_agent/watch.py)) does that part in plain code, and brings the agent in only when something happens.

- In the side panel, under the chat: **⏱ Deadline watch: alert when a clock has less than *H* h left; check every *S* s**, then **Start watch**.
- Each check reads the open privacy requests and incidents with `list_open_deadlines` (so patient names are already removed), and works out the hours left on every running clock: acknowledging and answering each request, and each incident's CERT-In and Board clocks. **No LLM call.** The status line shows the check number, the number of open and overdue clocks, and the next deadline.
- A clock **crosses** when it was above the line at the last check and is at or below it now. Clocks already below the line when the watch starts are listed once, without an alert, so an old overdue item doesn't fire every time.
- On a crossing: a Chrome notification, a red badge on the toolbar icon, a 🚨 card in the chain, and the agent is asked *"Deadline watch alert: … What must we do now, and by when?"*. That is an ordinary agent run, with every LLM call and tool call shown, and in the LLM console.
- The start, each crossing and each failed check go into the exported log as ⏱ steps.
- The watch runs while the side panel is open (the panel holds the timer, and the Python agent lives as long as the panel). If the agent is busy answering, a check is skipped.

To see a crossing quickly with the demo clinic, set the line just below the "next" hours in the status line (e.g. 1.48 when it shows 1.49 h left): it crosses within a minute or two. `python3 cli/watch.py --threshold next` does that for you, from the command line.

## The LLM console

The console is the proof under the step cards: the exact JSON sent to the LLM and the exact JSON that came back, as a test case runs. Open it with **🖥 LLM console** in the side panel, or from the extension icon's right-click menu. It opens as its own window docked to the right of the screen, because Chrome shows only one side panel at a time.

- **➡️ Request #n**: the whole request, in the provider's own format (Gemini's `contents`, or OpenRouter's OpenAI-style `messages`). The history items new since the last call are highlighted, and the earlier ones are folded. That shows that the whole history is sent every time. The system prompt and the ten tool declarations are folded with "same as call 1". The API key shows as `AIza…redacted` or `Bearer sk-o…redacted`.
- **⬅️ Response #n**: status, time, tokens, and the reply's thoughts 💭, tool calls 🔧 and text 🤖, plus the raw JSON.
- **⏳ retries** (429/503) and **❌ failures** have their own lines.
- "Request #3" in the console is "LLM call 3" in the side panel and in the logs.
- Toolbar: Follow, Pause, this run / all runs, Expand/Collapse all, Copy JSON, text size A−/A+, Clear trace.

Every way of running the agent appends to the same trace file (`~/.local/state/clinic-agent/llm-trace.jsonl`), and the console follows it. So it shows runs from the side panel, from `cli/run.py` and from the live tests. Without Chrome, `python3 -m clinic_agent.console` shows the same in a terminal.

## How the agent loop works

[`clinic_agent/agent.py`](clinic_agent/agent.py), in short:

```
history = [question]
repeat (at most 10 LLM calls):
    reply = LLM(system prompt, history, tool definitions)      ← the whole history every time
    history += reply
    if reply has no tool calls → that is the final answer; stop
    for each tool call: result = run_tool(name, args); show the call and the result
    history += all the results, in one turn
```

A follow-up question is added to the same history, so it carries everything that came before it. **New chat** clears the history. The LLM call ([`clinic_agent/llm.py`](clinic_agent/llm.py)) uses native function calling at temperature 0, with one of two providers:

- **Gemini**: `generateContent` with `tools.functionDeclarations`;
- **OpenRouter**: the OpenAI-style `chat/completions` API with `tools`, for any OpenRouter model that supports tool calling.

Each provider keeps the history in its own format, and the loop is the same for both. If the provider answers 429, 502 or 503, the call waits 8, 16, then 24 seconds and sends the same request again.

The system prompt tells the model to:

- use the tools for any clinic data;
- never work out a date or a number of hours itself;
- call `breach_applicability` before `deadline_calculator` for an incident;
- never state a penalty without `dpdp_penalty_lookup`;
- say in one sentence what it is about to check before each tool call;
- follow a tool's error message rather than guess, and correct its own input when the error is about that;
- never repeat patient details.

## Privacy

The clinic app's whole point is that patient data stays in the clinic, and the agent keeps to that:

- **Read-only.** The clinic tools only send `GET` requests. The one write is `save_report`, to a file on this computer.
- **No patient data to the LLM.** The tools drop patient names and IDs, contact details and free-text notes before anything reaches the LLM. [`tests/test_privacy.py`](tests/test_privacy.py) seeds the fake clinic data with sentinel names, phone numbers and notes, and checks that none comes out of any clinic tool or into the LLM trace. A new clinic tool fails the tests until it has a privacy case.
- **Fictional data.** The demo clinic ([`demo_clinic/server.py`](demo_clinic/server.py)) holds only made-up records, and the logs and the video use it.
- **The sign-in stays in the browser.** Clinic requests run inside the clinic tab, with `chrome.scripting.executeScript`.
- **Your own API key.** Keys live in `week3/.env`, which is in `.gitignore` and readable only by you (a test checks that git ignores it). A key typed into Settings instead stays in `chrome.storage.local`. The Python agent holds the key in memory only; it is never in the code, the logs or the trace, and the panel is told only *where* the key came from, never the key.

## Running it

You need Python 3.11 or later, Chrome, and a key for Gemini (free at https://aistudio.google.com/apikey) or OpenRouter (https://openrouter.ai/keys). The agent needs nothing installed: it uses only Python's standard library. The tests need pytest.

**Your keys go in `week3/.env`** (never committed; `.env.example` shows every setting):

```bash
LLM_PROVIDER=gemini                    # or openrouter
GEMINI_API_KEY=your-gemini-key
GEMINI_MODEL=gemini-2.5-flash
OPENROUTER_API_KEY=your-openrouter-key
OPENROUTER_MODEL=google/gemini-2.5-flash   # any OpenRouter model with tool calling, e.g. openai/gpt-4o-mini
```

The side panel, the CLI and the live tests all read it. A non-empty environment variable wins over `.env`, and a provider, key or model typed into the panel's Settings wins over both.

```bash
cd week3
python3 -m pip install -r requirements-dev.txt   # pytest (or, with uv: uv run -m pytest)
python3 -m pytest                                # the tests: no network, no key; they never read your .env
python3 demo_clinic/server.py                    # the demo clinic, fictional data: http://127.0.0.1:8795
```

**In Chrome**

1. Install the Python agent as Chrome's native messaging host: `python3 host/install_host.py`. It writes a small manifest into Chrome's `NativeMessagingHosts` folder, naming the launcher and the one extension allowed to start it. The extension's ID is fixed by the key in its manifest: `cfdhmnpjolmoigljonhbjbplkhachklp`.
2. Go to `chrome://extensions`, turn on Developer mode, choose **Load unpacked** and pick `week3/extension`.
3. Open http://127.0.0.1:8795 and press **Sign in as the owner**.
4. Click the extension's toolbar icon to open the side panel. The header shows "connected", the provider and model, and where the key came from (`.env` or Settings). To switch provider or model for a session, use **Settings**; leave the key empty to use `.env`.
5. Press **🖥 LLM console** and put that window beside Chrome.
6. Pick an example from **Run an example…**, or type a question. **Export log** saves Markdown, JSON and the raw trace to Downloads/clinic-agent/logs/.

**From the command line**, the same agent; the console window or the terminal console shows it live:

```bash
python3 -m clinic_agent.console                       # in a second terminal: the LLM console
python3 cli/run.py --example 5                        # one example, saving logs/example-5-….md/.json/.trace.jsonl
python3 cli/run.py --example all                      # all nine
python3 cli/run.py --provider openrouter --model openai/gpt-4o-mini --example 5
python3 cli/run.py --log my-run "Which DPDP rules are we not ready for?" "Who owns Rule 8?"
python3 cli/tools_table.py --write                    # refresh the table above from the logs
python3 -m pytest -m live                             # check that the LLM picks the expected tools for all nine
```

`cli/run.py --demo` starts its own demo clinic for the run. `--role receptionist` and `--signed-out` change the sign-in.

The real clinic app answers the same API paths, in the same shapes, so the extension also works against it. Set the clinic address in Settings, e.g. `http://127.0.0.1:8790`, and sign in as the owner or the privacy contact. The clinic app itself is in a private repository.

## Tests

`python3 -m pytest` runs 610 tests in about 30 seconds, with no network and no key (they never read your `.env`):

| File | What it checks |
|---|---|
| [`test_rules.py`](tests/test_rules.py) | the deadline rules against the clinic app's golden fixtures, one test per case; JavaScript-style rounding of the hours left |
| [`test_tool_schemas.py`](tests/test_tool_schemas.py) | every tool's name, description and schema; that Gemini would accept it |
| [`test_tools_calc.py`](tests/test_tools_calc.py) | `deadline_calculator` (each rule, midnight and year end, every error), `breach_applicability` (all 12 combinations), `dpdp_penalty_lookup` (every Schedule item) |
| [`test_tools_clinic.py`](tests/test_tools_clinic.py) | the six clinic tools: results and filters; 401, 403, 500, not JSON, no clinic tab and an unexpected shape, each with its own message |
| [`test_privacy.py`](tests/test_privacy.py) | no sentinel patient detail leaves any clinic tool or reaches the trace |
| [`test_save_report.py`](tests/test_save_report.py), [`test_run_tool.py`](tests/test_run_tool.py) | file names, never overwriting; unknown tools and unexpected failures become error results |
| [`test_agent.py`](tests/test_agent.py) | the loop with a scripted LLM: the whole history on every call, two tool calls in one turn, recovery from a tool error, the 10-call stop |
| [`test_llm.py`](tests/test_llm.py), [`test_config.py`](tests/test_config.py) | both providers' requests and replies (Gemini; OpenRouter's tool calls, arguments and errors), retries, what is traced; reading `.env`, what wins over it, and that git ignores it |
| [`test_trace.py`](tests/test_trace.py), [`test_console.py`](tests/test_console.py) | the trace (redaction, history counts, roll-over, following the file); the console host and the terminal console |
| [`test_messaging.py`](tests/test_messaging.py), [`test_host.py`](tests/test_host.py) | native messaging frames and the 1 MB limit; the real host as a subprocess with a fake panel and a fake LLM server (both providers), including the `.env` key, including the clinic round trip and that nothing but frames reaches stdout |
| [`test_demo_clinic.py`](tests/test_demo_clinic.py), [`test_install_host.py`](tests/test_install_host.py), [`test_examples.py`](tests/test_examples.py) | the demo clinic's sign-in, roles and data; the installer; the nine examples and `cli/run.py` end to end |
| [`test_watch.py`](tests/test_watch.py) | the deadline watch: the first check, a crossing alerting once, overdue clocks, errors, no patient detail in an alert, the host's watch messages with no LLM call, `cli/watch.py` |
| [`test_tool_choice_live.py`](tests/test_tool_choice_live.py) | (`-m live`, uses the key in `.env`) the nine examples against the real LLM: the expected tools are called |

## Files

| File | What it is |
|---|---|
| [`clinic_agent/`](clinic_agent/) | The Python agent: [`host.py`](clinic_agent/host.py) (native messaging), [`agent.py`](clinic_agent/agent.py) (the loop), [`llm.py`](clinic_agent/llm.py) (Gemini and OpenRouter), [`config.py`](clinic_agent/config.py) (`.env`), [`tools/`](clinic_agent/tools/) (the ten tools), [`rules.py`](clinic_agent/rules.py) (deadline rules), [`trace.py`](clinic_agent/trace.py) and [`console.py`](clinic_agent/console.py) (the LLM console), [`logs.py`](clinic_agent/logs.py), [`examples.py`](clinic_agent/examples.py), [`watch.py`](clinic_agent/watch.py) (the deadline watch) |
| [`extension/`](extension/) | The JavaScript shell: [`manifest.json`](extension/manifest.json) (side panel, native messaging, host access to localhost only), [`sidepanel.*`](extension/sidepanel.js) (chat, step cards, the clinic-tab requests), [`console.*`](extension/console.js) (the LLM console window) |
| [`.env.example`](.env.example) | Every setting for `.env`: provider, keys, models |
| [`host/install_host.py`](host/install_host.py) | Installs the native messaging host for Chrome, Chromium, Brave or Edge |
| [`demo_clinic/server.py`](demo_clinic/server.py) | A stand-in clinic app with fictional data, a real sign-in cookie and two roles |
| [`cli/run.py`](cli/run.py), [`cli/watch.py`](cli/watch.py), [`cli/tools_table.py`](cli/tools_table.py) | The agent from the command line; the deadline watch from the command line; the README table from the logs |
| [`tests/`](tests/) | pytest |
| [`logs/`](logs/) | The example conversations |
| [`screenshots/`](screenshots/) | The side panel in Chrome |
| [`docs/demo-script.md`](docs/demo-script.md) | What to show in the video |
| [`docs/voiceover-script.md`](docs/voiceover-script.md) | What to say in the video, scene by scene |

## Screenshots

| Readiness gaps | To-do list (two tools) | Signed out (error handled) |
|---|---|---|
| ![](screenshots/panel-1-readiness-gaps.png) | ![](screenshots/panel-3-to-do-list.png) | ![](screenshots/panel-signed-out.png) |
