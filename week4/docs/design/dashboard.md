# Dashboard and UI Security

## Prefab MCP App

`patch_desk.dashboard.build` creates a Prefab app with five tabs:

- Overview: metrics and charts;
- Board: tasks grouped by status;
- Tasks: search, details, edit, create, and delete;
- Threats: live CISA findings and one-click task creation;
- History: recent register changes.

The UI is driven from `dashboard_state`, a plain-data view assembled from the register and catalogue. Task titles, notes, software names, and advisory text remain state data and are not interpolated into UI templates.

## Refresh behavior

The `show_patch_dashboard` tool supplies the initial state. `refresh_dashboard` supplies new data and is visible only to the dashboard app, not to the LLM. The UI polls the local bridge and reloads the Prefab view after successful changes or errors.

Dashboard changes are written through the MCP tools. After a change, the agent conversation receives a short dashboard-news summary that may be used in the next answer.

## Loopback host

`UiHost` starts a `ThreadingHTTPServer` on `127.0.0.1` at a random port. The URL contains a 24-byte random secret. The handler checks:

- the exact loopback Host header;
- Origin on requests that provide it;
- the secret path; and
- whether the requested MCP tool is allowed for the dashboard.

This reduces exposure to another local process or a DNS-rebinding browser request.

## Iframe isolation

The Prefab UI runs in a sandboxed iframe with scripts enabled but no same-origin access or network access. The outer bridge is the only communication path.

The iframe receives a narrow JSON-RPC host contract:

- initialize and host context;
- tool calls;
- messages back to the side panel;
- open-link requests;
- display-mode requests.

Only public `https:` or `http:` links may be opened. Unsupported methods are rejected.

## Dashboard writes

A click on the dashboard is an explicit human decision. Therefore, it does not show the agent-side approval card again. It still passes through MCP server scope checks and optimistic-version checks.
