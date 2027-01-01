# Week 4: Clinic Desk Agent, with its own MCP server and a live Prefab dashboard

The [week 3 agent](../week3/README.md) told a small clinic that it was not ready for Rule 6 of India's DPDP Rules (reasonable security). This week it does something about it. The agent is now the client of our own **MCP server, `patch_desk`**, which:

1. looks up, on the **internet**, which of the clinic's software attackers are exploiting right now (the live [CISA catalogue](https://www.cisa.gov/known-exploited-vulnerabilities-catalog), no key needed);
2. keeps the work in a **local file**, a register of update tasks;
3. shows it on an interactive **dashboard made with Prefab**, in a browser tab. Its buttons change the same file.

**One prompt uses all three:**

> Check the software our clinic uses for vulnerabilities that attackers are exploiting right now. Save the two most urgent ones as tasks in the patch register with an owner and a due date, then show me everything on the dashboard.

![The dashboard after that prompt](screenshots/dashboard.png)

**Demo video:** https://youtu.be/hDwQox7Uuo0

<img src="screenshots/approval.png" alt="The side panel asks before a task is saved" width="330"> <img src="screenshots/panel.png" alt="The answer in the side panel" width="330">

More pictures: [the clinic app's tab](screenshots/clinic.png), [threats](screenshots/threats.png), [board](screenshots/board.png), [one task](screenshots/task.png).

## The assignment, point by point

| Requirement | Where it is |
|---|---|
| Own MCP server, connected to the week 3 agent | [`patch_desk/server.py`](patch_desk/server.py), over stdio. The agent's side is [`clinic_agent/mcp_tools.py`](clinic_agent/mcp_tools.py) |
| 1a. Internet tool | `check_clinic_software`, `search_exploited_vulnerabilities`, `fetch_advisory` |
| 1b. Create, read, update, delete on a local file | `create_task`, `list_tasks`, `get_task`, `update_task`, `delete_task` on `data/patch_register.json` |
| 1c. A Prefab interface that answers back | `show_patch_dashboard`: [`patch_desk/dashboard.py`](patch_desk/dashboard.py) |
| 2. One prompt uses all of them | [Log of example 1](logs/example-1-one-prompt.md) |
| 3. Permission | **Both ways.** A read-only caller is refused by the server ([example 2](logs/example-2-read-only.md)). With write access, the agent asks you before every change ([example 3](logs/example-3-declined.md): declined) |
| 3. Errors tell the model what to do next | [Example 4](logs/example-4-wrong-id.md) (a task that does not exist), [example 6](logs/example-6-unsafe-address.md) (an unsafe address) |
| 3. Contract tests without an LLM | [`tests/test_contract.py`](tests/test_contract.py): permission, errors, all three kinds of tool. [Output of all tests](docs/test-output.txt) |
| Class notes, part 1 | [Tools, a resource and prompts](#what-the-person-and-the-program-pick): each is picked by somebody else |
| Class notes, part 9 | Tools are [loaded when needed](#tools-are-loaded-when-they-are-needed), and the agent uses [a second MCP server](#the-clinic-apps-mcp-tools), over HTTP with a token ([example 8](logs/example-8-clinic-app.md)) |
| LLM logs | [`logs/`](logs/): Markdown to read, JSON with the exact history, and the raw requests and responses with the key removed |

## The tools of the MCP server

| Tool | Kind | What it does | May change data |
|---|---|---|---|
| `check_clinic_software` | internet | Checks the clinic's software list against the live catalogue: most urgent first, who looks after it, what already has a task | no |
| `search_exploited_vulnerabilities` | internet | Searches the catalogue for any product, vendor or CVE id | no |
| `fetch_advisory` | internet | Reads one public web page, such as a vendor's advisory, but [only at an address it was given](#which-web-pages-it-can-open). For a CVE page of NVD it reads NVD's data service: severity and affected versions | no |
| `create_task` | local file | Saves a task: title, software, priority, owner, due date, CVE ids, source. Without a priority, the catalogue decides: critical if ransomware uses one of the CVEs, high if attackers use one | **yes** |
| `list_tasks` | local file | Lists tasks, with filters | no |
| `get_task` | local file | Reads one task with its notes and version | no |
| `update_task` | local file | Changes status, priority, owner, date or title, or adds a note | **yes** |
| `delete_task` | local file | Deletes one task, if it has not changed since it was read; needs a reason, which stays in the history | **yes** |
| `show_patch_dashboard` | Prefab UI | Opens the dashboard | no |
| `refresh_dashboard` | Prefab UI | New data for the dashboard. Only the dashboard can call it; the LLM never sees it | no |

**Each answer is described too** ([`patch_desk/results.py`](patch_desk/results.py)): the tools publish an output schema with every field, so a program that connects knows what it will get, and refuses an answer that doesn't fit. A test compares real answers with it, both ways. The two dashboard tools are the exception: their answer is a page.

### What the person and the program pick

The LLM picks tools. An MCP server can offer two more kinds of things, and `patch_desk` has both:

| Kind | Who picks it | Here |
|---|---|---|
| Prompt | **You**, under **Pick a question…** in the panel | `weekly_patch_review`, `plan_update` (which software?), `explain_vulnerability` (which CVE?) |
| Resource | **The program**, at the start | `policy://patch-rules`: the days to fix for each priority, and how a priority is chosen. Every LLM call has it |

The server fills in a prompt and the panel puts it into the question box. You read it, change it if you like, and press Ask. The panel knows none of these questions itself: a new one in the server appears there by itself. The patch rules are made from the numbers that `create_task` uses, so they can't disagree.

<img src="screenshots/prompts.png" alt="A question from the server is filled in before it is asked" width="330">

The clinic tools and calculators of week 3 are still there, so one question can use both ([example 7](logs/example-7-rule-6.md)). `save_report` was removed: the register does that job.

One was added since: `get_device_inventory` reads the clinic app's inventory of devices and software: which device has which version, and what must be updated where. The inventory is kept, and the versions are compared, in the clinic app (`dataprotection-onprem`); this agent only reads the result. [How it works](docs/softwarevulnerability/README.md).

## The clinic app's MCP tools

The clinic app (`dataprotection-onprem`) has its own MCP server, and this agent is its client: the clinic app is not opened to other AI programs. With a token, the clinic tools come from there and no longer through the browser tab. The clinic app picks the fields of each answer, never sends patient data, and records every call.

| | With a token | Without one (the demo clinic, for example) |
|---|---|---|
| Clinic tools | The ones the clinic's owner chose, out of eight. Two are new: `get_next_actions` (what to fix first) and `get_backup_status` | The seven of week 3 and since |
| How | HTTP on this computer, with the token | GET requests in the signed-in clinic tab |
| Names of staff and vendors | Only if the owner included them. Without them the agent leaves a task's owner empty | Yes |
| `list_open_deadlines` and the deadline watch | Through the signed-in tab: the clinic app has no MCP tool for them yet | Through the signed-in tab |

To connect it:

1. In the clinic app, the owner opens **Governance → AI programs**, names this agent, chooses the tools and makes a token.
2. Put it in `week4/.env` as `CLINIC_MCP_TOKEN=…`, and run `chmod 600 .env`: it is a secret.
3. In the panel's **Settings**, set the clinic address to `http://127.0.0.1:8790` and save. The panel should say "clinic app over MCP".

**To try it without the clinic app:** the demo clinic has the same eight tools at `/mcp`, with fictional data. `uv run python cli/run.py --example 8 --demo --fresh --open` needs no other setting. For Chrome, `uv run python -m demo_clinic.server` prints the two lines for `.env`.

**On the dashboard:** the Clinic tab shows what the clinic app says to do first and which devices need which version. One click makes a task of either, with the owner, the date and the CVE ids. The agent reads this itself, without the LLM, and puts it into the page: the patch desk never gets the token.

![The Clinic tab](screenshots/clinic.png)

**Two things are not left to the LLM** ([`clinic_agent/facts.py`](clinic_agent/facts.py)), because it got them wrong in some runs:

- **What comes first.** The CISA catalogue doesn't know the clinic's versions, so its newest entry is not the clinic's most urgent one. When the LLM checks the software list, the agent reads the inventory too and puts the devices with a sure weakness on top (`most_urgent`).
- **Who owns a new task.** It is somebody you named in this chat, or somebody who looks after what the task is about, by the clinic app's answers. Any other name is left out before you are asked to approve, and the LLM is told to say so. Without a token, only what the LLM has read in this chat is known.

The token is only used for the address in `CLINIC_MCP_URL`, which must be on this computer. If the clinic app refuses the token or a tool, the agent says so; it does not try the tab instead, because the owner decides what it may read.

## Tools are loaded when they are needed

Every tool's description is sent again with each LLM call. So the LLM starts with two tools ([class notes, part 9](https://github.com/deephazar-eva-ai/eva_dec2026_classnotes/tree/main/week4)): `search_tools` finds others and returns their input schemas, and `call_tool` runs one. The code is [`clinic_agent/tool_search.py`](clinic_agent/tool_search.py).

One run of each question with 21 tools, `gemini-2.5-flash` and a made-up clinic:

| Question | Input tokens, all tools up front | Loaded when needed |
|---|---|---|
| What should our clinic do first, and which device needs an update to which version? | 17,239 in 3 LLM calls | 8,905 in 4 |
| Are our vendor contracts in order? | 11,320 in 2 LLM calls | 6,821 in 4 |

It costs one or two more LLM calls, so the answer takes a little longer. `TOOL_LOADING=all` in `.env`, or `--all-tools` on the command line, sends every tool as before.

- **The rules are about the real tool.** `call_tool` is unwrapped first, so the approval card, Read only, the limit on repeated calls, the panel and the log all name `create_task`, not `call_tool`.
- **A guess is not run.** If the LLM calls a tool it has not loaded with arguments that don't fit, it gets the schema back, before you are asked to approve anything.
- **The LLM always sees the tools' names,** in the description of `search_tools`, so a tool can't be missed only because a search used other words.

## How it fits together

```
 Chrome side panel ──native messaging──► Python host: the week 3 agent loop ──► Gemini or OpenRouter
   │  approval cards, Stop, Read only        │
   │                                         ├─ calculators; clinic tools through the clinic tab if there is no token
   │                                         ├─ MCP client ──HTTP + token──► the clinic app (/mcp), read only
   │                                         └─ MCP client ──stdio──► patch_desk (our MCP server)
   │                                               ▲                    ├─ CISA catalogue, advisories
   ▼                                               │                    ├─ data/patch_register.json
 Browser tab: our page + sandboxed iframe ──► local page host           └─ Prefab dashboard
              (the Prefab dashboard; its buttons call the MCP tools)
```

The dashboard is a standard MCP App: a `ui://` page that talks to its host with JSON-RPC over `postMessage`. [`clinic_agent/ui_host.py`](clinic_agent/ui_host.py) is that host, about 200 lines.

**What the dashboard can do.** Six tabs (overview with charts, clinic, board, tasks, threats, history). Start, finish, edit, create and delete tasks. Turn a live threat into a task with one click. Open advisories. Send a question to the agent's question box. A change made there is written to the same file, appears in the side panel, and is told to the LLM with your next question.

## Run it

You need Linux or macOS, Chrome, Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
cd week4
uv sync
cp .env.example .env                     # then put your GEMINI_API_KEY (or OPENROUTER_API_KEY) in it
uv run python host/install_host.py       # lets Chrome start the Python agent
```

If week 4 has no `.env`, the one of week 3 is used. Then, in Chrome:

1. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked** and select `week4/extension`.
2. Click the extension's icon. The panel should say "connected … 19 tools, loaded when needed" (up to 21 with [the clinic app's token](#the-clinic-apps-mcp-tools)).
3. Choose example 1 under **Run an example…**, or type your own question.

Examples 7 and 8 need a clinic app. To use the demo clinic, run `uv run python -m demo_clinic.server`, open http://127.0.0.1:8795 and sign in as the owner.

Without the extension: `uv run python cli/run.py --example 1 --open` asks for approval in the terminal and opens the dashboard in your browser. Add `--fresh` to use an empty register that is thrown away.

Your own software list: edit `data/clinic_software.json` (made from the example on first use). The example names nobody. With the clinic app connected you don't need to fill in `owner`: task owners come from **Looked after by** in the clinic app (Governance → Devices, also a step in Clinic setup). Without it, fill in `owner` in this file.

## Permission

There are two locks, and neither depends on the prompt.

- **In the server.** It gets its scopes when it starts: `desk:read`, or `desk:read desk:write`. Without `desk:write`, every change is refused. No scope given means read only. The **Read only** switch in the panel restarts the server with fewer rights, so an old dashboard tab is refused too.
- **In the agent.** Before `create_task`, `update_task` or `delete_task`, the panel shows what will happen and waits. For an update or delete it reads the task from the register first, so you see its real title and not what the LLM says. Only an explicit yes counts. "Approve all new tasks" lasts for one answer and never covers a change or a delete. If the task changes while you decide, the update or delete is refused.

A click on the dashboard is your own decision, so it has no second question. A delete there asks for a reason.

## Which web pages it can open

A web address can carry text to whoever owns it, and a web page can try to trick the LLM into sending clinic facts that way. So the program, and not the prompt, decides which addresses may be used ([`clinic_agent/addresses.py`](clinic_agent/addresses.py)):

- an address you wrote in a question of this chat;
- the advisory address of an entry in the CISA catalogue, or the source of a task in the register;
- NVD's page of a CVE id.

It must be the same address: one with anything added is refused. A link on a page that the agent read doesn't count. To have it read, put the address in a question yourself. The source of a new task follows the same rule, because the dashboard makes it a button.

## What happens when things go wrong

| Situation | What happens |
|---|---|
| No internet | The last copy of the catalogue is used, with a warning in the answer and on the dashboard. With no copy, the model is told not to name vulnerabilities from memory |
| The register is damaged | It is reported and never overwritten; the copy from before the last change is named |
| Two windows change it at once | A file lock; and each task has a version, so an outdated change is refused |
| Full disk, no permission, power cut during a write | The old file stays whole |
| The MCP server crashes | It is started again. A read is repeated; a change is not, and the model is told to check first |
| The MCP server can't start | The clinic tools still work, and the panel says why |
| The clinic app is not running, or its token was cancelled or has expired | The other tools still work. The panel and the answer say why, and nothing is guessed |
| The LLM is busy (429, 503) | The panel shows the wait, as long as Gemini asks for, and tries again. If the limit for the day is used up, it says so at once |
| The LLM, a website or the clinic app does not answer | Stop ends the wait at once. A change that has already been sent is waited for, so its result is known |
| The LLM repeats the same failing call, or never finishes | The third identical call is not run; a question ends after 16 LLM calls |
| Stop, or the panel is closed, while an approval waits | Nothing is changed, and the conversation can go on |
| The LLM asks for an address inside this computer or network | Refused, also after a redirect and for a name that points inside |
| The LLM asks for an address that nobody gave it | Refused before anything is sent. The answer says how you can have it read |
| Two servers have a tool with the same name | Both can be used: one keeps its name, the other gets its server's name in front (`clinic_app__list_tasks`), and its description says whose it is. No names clash today |
| A tool gives a date without its weekday | The agent adds it (`due_date_text`: "Sat 2 Jan 2027"), because an LLM that adds one itself is often wrong |
| A web page or a task contains instructions, `{{ }}` or `<script>` | The page is marked as information, not instructions; the dashboard shows it as plain text; changes still need your approval |
| Another website tries to use the dashboard's address | Refused: a secret in the address, and checks of Host and Origin. The dashboard itself runs in a sandbox with no network |

## Tests

```bash
uv run pytest tests/test_contract.py -v     # the contract tests, about 3 seconds
uv run python cli/run_tests.py              # everything, about a minute
```

No test needs an LLM, a key or the internet. The browser tests need Chrome: they load the real extension, approve and decline changes, and press the buttons of the dashboard. They are skipped if there is no Chrome. The result of the last run is in [`docs/test-output.txt`](docs/test-output.txt).

**Does the LLM pick the right tools?** The [evaluation set](evals/README.md) asks it 30 questions and checks the tools, the register and the answer. This one does need an LLM and a key: `uv run python cli/run_evals.py`.

## Limits

- `check_clinic_software` works from a list without versions, so a product is "possibly affected until updated". A product that is not in it is not proven safe.
- `get_device_inventory` needs a clinic app with the device inventory, and is as good as what staff entered there. Its answer goes to the LLM: device numbers, names and places, staff names (over MCP only if the owner allowed names), versions and CVE ids; never serial numbers or what staff call their own phones.
- Many vendor pages need JavaScript and can't be read by `fetch_advisory`. It then points to the NVD page of the same CVE.
- The address limit covers what this agent opens. What the tools return still goes to the LLM provider you chose.
- The lock between programs needs Linux or macOS. The installer does not cover Windows.
- The dashboard works while the side panel is open. When the panel is closed, the page says so.
- Answers come from an LLM and can be wrong. Check the vendor's advisory before you act.

## Where things are

`patch_desk/` the MCP server · `clinic_agent/` the agent · `extension/` the Chrome side panel · `host/` the installer · `cli/` the command line and the test runner · `demo_clinic/` week 3's demo clinic (fictional data) · `tests/` · [`evals/`](evals/README.md) the evaluation set · `logs/` · [`docs/demo-script.md`](docs/demo-script.md) what to show in the video · [`docs/class-notes-check.md`](docs/class-notes-check.md) what the class notes teach, and what was missing · [`docs/todo.md`](docs/todo.md) the to-do list
