# System Architecture

## Components

```text
Chrome side panel
  | native messaging
  v
Python host and agent loop
  |-- calculators, and list_open_deadlines through the signed-in clinic tab
  |-- MCP client, stdio
  |     |
  |     v
  |   patch_desk MCP server
  |     |-- CISA catalogue and public advisories
  |     |-- patch_register.json
  |     v
  |   Prefab dashboard data and UI
  |-- MCP client, HTTP on this computer, with a token
  |     |
  |     v
  |   the clinic app's own MCP server (/mcp), read only
  v
Gemini or OpenRouter

Dashboard bridge
  | loopback HTTP + postMessage
  v
Sandboxed Prefab iframe
```

## Two MCP servers

| | Patch desk | Clinic app |
|---|---|---|
| Where | `patch_desk/` in this project | `dataprotection-onprem`, a separate program |
| Connection | stdio; the host starts it | HTTP to `CLINIC_MCP_URL`, which must be on this computer |
| Permission | Scopes, fixed when it starts | A token that the clinic's owner makes, with the tools they choose |
| Tools | Internet, patch register, dashboard | Up to eight, all read-only: next actions, devices, backups, security checklist, readiness, vendors, privacy notice, training |

- **The token stays in the agent's process.** It is never sent to the LLM, the side panel, the logs or the patch desk. It is used only when the address in Settings is the same place as `CLINIC_MCP_URL`.
- **Without a token,** the clinic tools of week 3 read through the signed-in clinic tab. If the clinic app refuses a token or a tool, the agent says so and does not try the tab instead, because the owner decides what it may read.
- **`list_open_deadlines` always uses the tab:** the clinic app has no MCP tool for it yet.
- **If two tools have the same name,** one of them gets its server's name in front, so neither is hidden.

## Loading tools when needed

Every tool declaration is sent again with each LLM call. So by default the LLM starts with two tools: `search_tools` returns the descriptions and input schemas of matching tools, and `call_tool` runs one. `TOOL_LOADING=all` sends every declaration instead.

`call_tool` is unwrapped before anything else happens, so approvals, Read only and the log are about the real tool. If the LLM guesses arguments that do not fit a tool it has not loaded, nothing runs and it gets the schema back.

## Request flow

1. Chrome sends a question to `clinic_agent.host.Host`.
2. `Host` constructs the provider-specific conversation and calls `run_agent`.
3. The agent loop gives the model `search_tools` and `call_tool`, which cover the agent's own tools and those of both MCP servers. The system prompt includes the patch rules, which the host reads from the patch desk.
4. For an MCP tool call, `AgentTools` validates the tool and asks for approval when it changes data.
5. `McpToolbox` sends the call to `patch_desk.server` over stdio, or `ClinicMcp` sends it to the clinic app over HTTP.
6. The server does the work and returns a result. Only the patch desk can change anything.
7. The host sends step-by-step progress and the final answer back to Chrome.

## Dashboard flow

`show_patch_dashboard` builds a Prefab app from a plain-data state. `UiHost` publishes it through a secret loopback HTTP URL. The dashboard bridge:

- validates Host and Origin;
- serves the bridge and Prefab resource;
- relays JSON-RPC calls from the iframe;
- polls for a newer dashboard view;
- forwards explicit dashboard messages to the agent side panel.

The patch desk leaves an empty place for the Clinic tab. `ClinicView`, in the agent, fills it from the clinic app on the way to the page, without the LLM.

A dashboard button calls a server tool directly. This is a separate, explicit user action; it does not invoke the agent's approval prompt. The server scope and the tool implementation remain authoritative.

## Lifecycle

- The host starts the patch desk, and connects to the clinic app, when the side panel connects. If a connection is lost, it is opened again at the next call.
- Each connection is kept open and reused. If one server cannot be reached, the other tools still work.
- Switching to read-only mode stops and restarts the patch desk with read-only scopes. The clinic app's tools only read in any case.
- Changing the clinic address or the token replaces the clinic app's connection.
- Closing the side panel closes the dashboard server and both connections, and stops the patch desk. The clinic app keeps running.
- If the server stops unexpectedly, a read may be retried on a new connection, while a write is never repeated automatically.
