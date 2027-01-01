# MCP Server and Tools

This page is about the patch desk, the MCP server in this project. The agent also uses the clinic app's own MCP server: see [System architecture](architecture.md#two-mcp-servers).

## Server entry point

`patch_desk.server` is a FastMCP stdio server named `clinic-patch-desk`. The client starts it as a Python module and passes:

- `DESK_SCOPES`: `desk:read` or `desk:read desk:write`;
- `DESK_DATA_DIR`: an optional isolated register directory; and
- `PREFAB_BUNDLED_RENDERER`: enables the Prefab UI renderer.

The server has no LLM key and does not contain the Chrome or agent protocol.

## Tool groups

| Group | Tools | Data effect |
|---|---|---|
| Internet | `check_clinic_software`, `search_exploited_vulnerabilities`, `fetch_advisory` | None |
| Register | `create_task`, `list_tasks`, `get_task`, `update_task`, `delete_task` | Reads or writes local JSON |
| Interface | `show_patch_dashboard`, `refresh_dashboard` | None directly; serves or refreshes UI state |

`refresh_dashboard` is only for the dashboard's buttons; the LLM does not see it.

## Patch rules: a resource

`policy://patch-rules` says how many days each priority gives, and how a priority is chosen when none is given. The host, not the LLM, reads it and puts it into the system prompt. Its numbers come from the same code that sets the due dates, so the two cannot differ.

## Questions to pick: prompts

The side panel lists the server's prompts under **Pick a question…**. The server fills in the text, and it goes into the question box: the person reads it and presses Ask.

| Prompt | Asks for | What it does |
|---|---|---|
| `weekly_patch_review` | Nothing | What is late, what is new and what to do this week. Asks the agent to change nothing |
| `plan_update` | The software or device | Steps to update one product safely, and one task for it |
| `explain_vulnerability` | A CVE id | One vulnerability in plain words, and whether it concerns the clinic. Asks the agent to change nothing |

A new prompt in the server appears in the panel without a change to the extension.

## Internet tools

`check_clinic_software` compares the clinic software list with the CISA known-exploited-vulnerability catalogue and returns one entry for each software, in the catalogue's order of urgency. `search_exploited_vulnerabilities` searches by product, vendor, or CVE. `fetch_advisory` reads a public advisory or, for NVD URLs, the NVD data service.

The catalogue does not identify the installed versions at the clinic. Results are therefore described as "possibly affected" rather than confirmed affected. When the clinic app is connected with a token that includes its device inventory, the agent adds the devices whose version is known to be weak on top, as `most_urgent`.

The agent opens only addresses that the user wrote, that the catalogue or the register gave, or the NVD page of a CVE id. This check is in the agent (`clinic_agent/addresses.py`), before the call reaches the server.

## Register tools

Each task belongs to one software or device and may contain multiple CVE ids. Tasks support:

- status: `open`, `in_progress`, `blocked`, or `done`;
- priority: `critical`, `high`, `medium`, or `low`;
- owner and due date;
- source URL and notes;
- monotonically increasing versions;
- immutable task ids.

`create_task` chooses a priority-based due date when none is supplied. `update_task` supports optimistic concurrency through `expected_version`. `delete_task` requires a reason and preserves that reason in history.

## Tool contracts

MCP tool annotations distinguish read, write, destructive, idempotent, and open-world behavior. Middleware converts validation and register failures into short, actionable MCP errors.

Read failures may be retried. Write failures are not retried without re-reading state because a call may have reached the server even if the connection later fails.
