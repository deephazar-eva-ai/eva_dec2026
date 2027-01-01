# To do: Clinic Desk Agent

The clinic app has its own list, in `dataprotection-onprem`. Why each gap matters: [class notes check](class-notes-check.md).

## To submit week 4

- [x] Record the video ([script](demo-script.md)) and add its YouTube link to the [README](../README.md): https://youtu.be/hDwQox7Uuo0
- [ ] Submit both links on the LMS.

## Gaps against the class notes

- [x] **Prompts (gap 1):** `patch_desk` offers three questions, and the side panel lists them for the user to pick. A new one in the server needs no change to the panel.
- [x] **Patch rules as a resource (gap 2):** `policy://patch-rules`, which the agent loads at the start. It and the due dates come from the same numbers in the code.
- [x] **Three tests (gap 3):** a search with ordinary words finds `fetch_advisory` and `list_tasks` through their descriptions, and `delete_task` refuses a call without a reason. Each of the three breaks makes a test fail.
- [x] **Describe the results (gap 4):** the patch desk's tools publish every field of their answers.
- [x] **The clinic app's results:** its eight MCP tools already had output schemas; now each field also says what it means. The demo clinic publishes the same schemas, and its answers fit them.
- [x] **Tool names on two servers (gap 5):** the second one gets its server's name in front, so none is hidden.

## Later

- [ ] **Try the agent with the real clinic app:** since the latest changes, its questions were tested only against the demo clinic. [How to switch, and how far it is](real-clinic-app.md).
- [x] **Evaluation set, first version:** 30 cases that check the tools, the register and the answer, without a second LLM. [How it works](../evals/README.md).
- [ ] **Evaluation set, baseline:** run all cases three times and save the report. On 1 January 2027 only 8 of the 30 cases were run, once; all 8 passed. Extend it with session 7.

## Question: does the data of the MCP tools come from the on-prem application?

Asked on 31 December 2026. **Partly.** Only the clinic tools can read from it, and only when the settings point to it. On that day they pointed to the demo clinic, whose data is made up.

| Tools | Where the data comes from |
|---|---|
| 8 clinic tools: next actions, devices, backups, security checklist, readiness, vendors, privacy notice, training | The clinic app's own MCP server, over HTTP with a token |
| `list_open_deadlines` (privacy requests and incidents) | The clinic app, through the signed-in browser tab: it has no MCP tool for this yet |
| `check_clinic_software`, `search_exploited_vulnerabilities`, `fetch_advisory` | The internet: the CISA catalogue and public web pages. The first one compares the catalogue with `data/clinic_software.json`, and the agent adds the most urgent devices from the clinic app's inventory |
| Tasks and the dashboard (6 tools) | The file `data/patch_register.json` on this computer; patch tasks are not stored in the clinic app. The dashboard also shows the catalogue's threats, and its Clinic tab comes from the clinic app |
| 3 calculators: deadlines, breach reporting, penalties | Rules in the agent's own code |

**Which clinic app answers:** the address in the panel's Settings and `CLINIC_MCP_URL` in `.env` must be the same app, and `CLINIC_MCP_TOKEN` must be from it.

| | Settings | `CLINIC_MCP_URL` | Token |
|---|---|---|---|
| Demo clinic | `http://127.0.0.1:8795` | `http://127.0.0.1:8795/mcp` | The one that `uv run python -m demo_clinic.server` prints |
| Real clinic app, for the video | `http://127.0.0.1:8790` | `http://127.0.0.1:8790/mcp` | Made there under Governance, AI programs |

Over MCP the agent can only read from the clinic app, and never gets patient data.
