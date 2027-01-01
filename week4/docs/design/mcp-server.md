# MCP Server and Tools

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

## Internet tools

`check_clinic_software` compares the clinic software list with the CISA known-exploited-vulnerability catalogue and reports the latest entries first. `search_exploited_vulnerabilities` searches by product, vendor, or CVE. `fetch_advisory` reads a public advisory or, for NVD URLs, the NVD data service.

The catalogue does not identify the installed versions at the clinic. Results are therefore described as "possibly affected" rather than confirmed affected.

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
