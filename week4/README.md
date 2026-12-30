# Week 4: Clinic Desk Agent, with its own MCP server and a live Prefab dashboard

The [week 3 agent](../week3/README.md) told a small clinic that it was not ready for Rule 6 of India's DPDP Rules (reasonable security). This week it does something about it. The agent is now the client of our own **MCP server, `patch_desk`**, which:

1. looks up, on the **internet**, which of the clinic's software attackers are exploiting right now (the live [CISA catalogue](https://www.cisa.gov/known-exploited-vulnerabilities-catalog), no key needed);
2. keeps the work in a **local file**, a register of update tasks;
3. shows it on an interactive **dashboard made with Prefab**, in a browser tab. Its buttons change the same file.

**One prompt uses all three:**

> Check the software our clinic uses for vulnerabilities that attackers are exploiting right now. Save the two most urgent ones as tasks in the patch register with an owner and a due date, then show me everything on the dashboard.

![The dashboard after that prompt](screenshots/dashboard.png)

**Demo video:** *add the YouTube link here.*

<img src="screenshots/approval.png" alt="The side panel asks before a task is saved" width="330"> <img src="screenshots/panel.png" alt="The answer in the side panel" width="330">

More pictures: [threats](screenshots/threats.png), [board](screenshots/board.png), [one task](screenshots/task.png).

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
| LLM logs | [`logs/`](logs/): Markdown to read, JSON with the exact history, and the raw requests and responses with the key removed |

## The tools of the MCP server

| Tool | Kind | What it does | May change data |
|---|---|---|---|
| `check_clinic_software` | internet | Checks the clinic's software list against the live catalogue: most urgent first, who looks after it, what already has a task | no |
| `search_exploited_vulnerabilities` | internet | Searches the catalogue for any product, vendor or CVE id | no |
| `fetch_advisory` | internet | Reads one public web page, such as a vendor's advisory. For a CVE page of NVD it reads NVD's data service: severity and affected versions | no |
| `create_task` | local file | Saves a task: title, software, priority, owner, due date, CVE ids, source | **yes** |
| `list_tasks` | local file | Lists tasks, with filters | no |
| `get_task` | local file | Reads one task with its notes and version | no |
| `update_task` | local file | Changes status, priority, owner, date or title, or adds a note | **yes** |
| `delete_task` | local file | Deletes one task; needs a reason, which stays in the history | **yes** |
| `show_patch_dashboard` | Prefab UI | Opens the dashboard | no |
| `refresh_dashboard` | Prefab UI | New data for the dashboard. Only the dashboard can call it; the LLM never sees it | no |

The nine clinic tools of week 3 are still there, so one question can use both ([example 7](logs/example-7-rule-6.md)). `save_report` was removed: the register does that job.

One was added since: `get_device_inventory` reads the clinic app's inventory of devices and software: which device has which version, and what must be updated where. The inventory is kept, and the versions are compared, in the clinic app (`dataprotection-onprem`); this agent only reads the result. [How it works](docs/softwarevulnerability/README.md).

## How it fits together

```
 Chrome side panel ──native messaging──► Python host: the week 3 agent loop ──► Gemini or OpenRouter
   │  approval cards, Stop, Read only        │
   │                                         ├─ week 3's clinic tools (through the clinic tab)
   │                                         └─ MCP client ──stdio──► patch_desk (our MCP server)
   │                                               ▲                    ├─ CISA catalogue, advisories
   ▼                                               │                    ├─ data/patch_register.json
 Browser tab: our page + sandboxed iframe ──► local page host           └─ Prefab dashboard
              (the Prefab dashboard; its buttons call the MCP tools)
```

The dashboard is a standard MCP App: a `ui://` page that talks to its host with JSON-RPC over `postMessage`. [`clinic_agent/ui_host.py`](clinic_agent/ui_host.py) is that host, about 200 lines.

**What the dashboard can do.** Five tabs (overview with charts, board, tasks, threats, history). Start, finish, edit, create and delete tasks. Turn a live threat into a task with one click. Open advisories. Send a question to the agent's question box. A change made there is written to the same file, appears in the side panel, and is told to the LLM with your next question.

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
2. Click the extension's icon. The panel should say "connected … 19 tools".
3. Choose example 1 under **Run an example…**, or type your own question.

Only example 7 needs the week 3 demo clinic: run `uv run python -m demo_clinic.server`, open http://127.0.0.1:8795 and sign in as the owner.

Without the extension: `uv run python cli/run.py --example 1 --open` asks for approval in the terminal and opens the dashboard in your browser. Add `--fresh` to use an empty register that is thrown away.

Your own software list: edit `data/clinic_software.json` (made from the example on first use). The example names nobody. With the clinic app connected you don't need to fill in `owner`: task owners come from **Looked after by** in the clinic app (Governance → Devices, also a step in Clinic setup). Without it, fill in `owner` in this file.

## Permission

There are two locks, and neither depends on the prompt.

- **In the server.** It gets its scopes when it starts: `desk:read`, or `desk:read desk:write`. Without `desk:write`, every change is refused. No scope given means read only. The **Read only** switch in the panel restarts the server with fewer rights, so an old dashboard tab is refused too.
- **In the agent.** Before `create_task`, `update_task` or `delete_task`, the panel shows what will happen and waits. For an update or delete it reads the task from the register first, so you see its real title and not what the LLM says. Only an explicit yes counts. "Approve all new tasks" lasts for one answer and never covers a change or a delete. If the task changes while you decide, the update is refused.

A click on the dashboard is your own decision, so it has no second question. A delete there asks for a reason.

## What happens when things go wrong

| Situation | What happens |
|---|---|
| No internet | The last copy of the catalogue is used, with a warning in the answer and on the dashboard. With no copy, the model is told not to name vulnerabilities from memory |
| The register is damaged | It is reported and never overwritten; the copy from before the last change is named |
| Two windows change it at once | A file lock; and each task has a version, so an outdated change is refused |
| Full disk, no permission, power cut during a write | The old file stays whole |
| The MCP server crashes | It is started again. A read is repeated; a change is not, and the model is told to check first |
| The MCP server can't start | The clinic tools still work, and the panel says why |
| The LLM is busy (429, 503) | The panel shows the wait and tries again; Stop ends it at once |
| The LLM repeats the same failing call, or never finishes | The third identical call is not run; a question ends after 16 LLM calls |
| Stop, or the panel is closed, while an approval waits | Nothing is changed, and the conversation can go on |
| The LLM asks for an address inside this computer or network | Refused, also after a redirect and for a name that points inside |
| A web page or a task contains instructions, `{{ }}` or `<script>` | The page is marked as information, not instructions; the dashboard shows it as plain text; changes still need your approval |
| Another website tries to use the dashboard's address | Refused: a secret in the address, and checks of Host and Origin. The dashboard itself runs in a sandbox with no network |

## Tests

```bash
uv run pytest tests/test_contract.py -v     # the contract tests, about 3 seconds
uv run python cli/run_tests.py              # everything, about a minute
```

No test needs an LLM, a key or the internet. The browser tests need Chrome: they load the real extension, approve and decline changes, and press the buttons of the dashboard. They are skipped if there is no Chrome. The result of the last run is in [`docs/test-output.txt`](docs/test-output.txt).

## Limits

- `check_clinic_software` works from a list without versions, so a product is "possibly affected until updated". A product that is not in it is not proven safe.
- `get_device_inventory` needs a clinic app with the device inventory, and is as good as what staff entered there. Its answer goes to the LLM: device numbers, names and places, staff names, versions and CVE ids; never serial numbers or what staff call their own phones.
- Many vendor pages need JavaScript and can't be read by `fetch_advisory`. It then points to the NVD page of the same CVE.
- The lock between programs needs Linux or macOS. The installer does not cover Windows.
- The dashboard works while the side panel is open. When the panel is closed, the page says so.
- Answers come from an LLM and can be wrong. Check the vendor's advisory before you act.

## Where things are

`patch_desk/` the MCP server · `clinic_agent/` the agent · `extension/` the Chrome side panel · `host/` the installer · `cli/` the command line and the test runner · `demo_clinic/` week 3's demo clinic (fictional data) · `tests/` · `logs/` · [`docs/demo-script.md`](docs/demo-script.md) what to show in the video
