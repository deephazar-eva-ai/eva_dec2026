# System Architecture

## Components

```text
Chrome side panel
  | native messaging
  v
Python host and agent loop
  |-- week 3 clinic tools
  |-- MCP stdio client
  |     |
  |     v
  |   patch_desk MCP server
  |     |-- CISA catalogue and public advisories
  |     |-- patch_register.json
  |     v
  |   Prefab dashboard data and UI
  v
Gemini or OpenRouter

Dashboard bridge
  | loopback HTTP + postMessage
  v
Sandboxed Prefab iframe
```

## Request flow

1. Chrome sends a question to `clinic_agent.host.Host`.
2. `Host` constructs the provider-specific conversation and calls `run_agent`.
3. The agent loop gives the model the combined declarations of the week 3 clinic tools and the MCP tools.
4. For an MCP tool call, `AgentTools` validates the tool and asks for approval when it changes data.
5. `McpToolbox` sends the call to `patch_desk.server` over stdio.
6. The server performs read or write operations and returns a result.
7. The host sends step-by-step progress and the final answer back to Chrome.

## Dashboard flow

`show_patch_dashboard` builds a Prefab app from a plain-data state. `UiHost` publishes it through a secret loopback HTTP URL. The dashboard bridge:

- validates Host and Origin;
- serves the bridge and Prefab resource;
- relays JSON-RPC calls from the iframe;
- polls for a newer dashboard view;
- forwards explicit dashboard messages to the agent side panel.

A dashboard button calls a server tool directly. This is a separate, explicit user action; it does not invoke the agent's approval prompt. The server scope and the tool implementation remain authoritative.

## Lifecycle

- The MCP server is started lazily by the host.
- One stdio connection is kept for the lifetime of the host session.
- Switching to read-only mode stops and restarts the MCP server with read-only scopes.
- Closing the side panel closes the dashboard server and stops the MCP server.
- If the server stops unexpectedly, a read may be retried on a new connection, while a write is never repeated automatically.
