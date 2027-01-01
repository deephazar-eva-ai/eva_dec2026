# The reference diagram and this project

The reference is a sequence diagram, "Agent Run with MCP Tools". It follows one question through five participants, with a ticket system as the example. This page maps each participant and message to the Clinic Desk Agent, as it was on 1 January 2027.

**In short: the pattern is the same.** With `TOOL_LOADING=all`, the agent makes the diagram's exact sequence: one tool call and two LLM calls. By default one more LLM call comes first, in which the LLM loads the tool it needs. The largest differences are that we have two MCP servers, and that the clinic app's server is inside the app, so the token is checked one step earlier.

## Participants

| Diagram | Here | Match |
|---|---|---|
| You | The user, in the Chrome side panel (`extension/`) | Yes. The panel is an extra step: it talks to the agent over native messaging |
| Agent + MCP client | `clinic_agent/`: the loop in [agent.py](../../clinic_agent/agent.py), the MCP clients in [mcp_tools.py](../../clinic_agent/mcp_tools.py) and [clinic_mcp.py](../../clinic_agent/clinic_mcp.py) | Yes |
| LLM | Gemini or OpenRouter ([llm.py](../../clinic_agent/llm.py)) | Yes |
| MCP server | **Two:** the patch desk ([server.py](../../patch_desk/server.py), over stdio) and the clinic app's `/mcp` (over HTTP) | Yes, but two instead of one |
| Ticket system | Behind the patch desk: a local JSON file, the CISA catalogue and public web pages. Behind `/mcp`: the clinic app's own code and its Postgres database | Partly: see [Where the token is](#where-the-token-is) |

## Messages: "Read data"

Our example is "Are our vendor contracts in order?". It uses the clinic app's tool `get_vendor_status`.

| # | Diagram | Here | Match |
|---|---|---|---|
| 1 | your question | The panel sends it to `Host.ask` | Yes |
| 2 | `tools/list` | `client.list_tools()`, to both servers | Different time: when the panel connects, not for each question. The list is kept while the connection is open |
| 3 | 4 tools with schemas | Up to 8 from the clinic app and 9 for the LLM from the patch desk. With the agent's own 4, that is 21 | Yes |
| 4 | question + 4 tools | The question, the system prompt and only **two** tools: `search_tools` and `call_tool` | Different by default. `TOOL_LOADING=all` sends every tool, as in the diagram |
| – | *not in the diagram* | The LLM calls `search_tools` and gets the schema of `get_vendor_status`. The agent answers this itself; no server is asked | Extra |
| 5 | call `list_tickets(open)` | The LLM asks for `get_vendor_status` through `call_tool`, which the agent unwraps | Yes |
| 6 | `tools/call list_tickets` | `client.call_tool(...)` over HTTP, **with the clinic app's token** | Yes |
| 7 | GET tickets + API token | No HTTP call: `/mcp` calls the app's own code, which reads Postgres | Different |
| 8 | 3 open tickets | The app's records, inside the same program | Yes |
| 9 | result: T-101, T-102, T-105 | Only the allowed fields. No patient data, and no names unless the token includes them | Yes, and stricter |
| 10 | tool result | Added to the conversation, which is sent again in full | Yes |
| 11 | T-101, Rs 12,500 | The LLM's text, without a tool call: this ends the loop | Yes |
| 12 | final answer | Shown in the panel, below every step | Yes |

### Counted in real runs

The same question, with the demo clinic and `gemini-2.5-flash`, on 1 January 2027:

| | Tool calls to a server | LLM calls |
|---|---|---|
| The diagram | 1 | 2 |
| `TOOL_LOADING=all` | 1 | 2 |
| Default | 1, after one `search_tools` | 3 |

The LLM can decide differently in another run. The extra call saves tokens, because the other tools' schemas are not sent each time: see the [README](../../README.md#tools-are-loaded-when-they-are-needed).

## The same picture for this project

```mermaid
sequenceDiagram
    participant U as You (side panel)
    participant A as Agent + MCP clients
    participant L as LLM
    participant M as Clinic app /mcp
    participant D as Clinic app code + Postgres
    Note over A,M: When the panel connects
    A->>M: tools/list + token
    M-->>A: up to 8 tools with schemas
    Note over U,D: For each question
    U->>A: your question
    A->>L: question + search_tools, call_tool
    L-->>A: search_tools(get_vendor_status)
    A->>L: its schema (from the agent's own list)
    L-->>A: call_tool(get_vendor_status)
    A->>M: tools/call get_vendor_status + token
    M->>D: direct call, no second token
    D-->>M: vendor records
    M-->>A: allowed fields only
    A->>L: tool result
    L-->>A: text, no tool call
    A-->>U: final answer
```

The patch desk takes the place of the last two participants when the question is about tasks or vulnerabilities:

```mermaid
flowchart LR
  U[You: side panel] <-->|native messaging| A[Agent + MCP clients]
  A <-->|whole conversation| L[LLM]
  A <-->|stdio, scope| P[Patch desk MCP server]
  A <-->|HTTP, token| C[Clinic app /mcp]
  P --> F[(patch_register.json)]
  P --> W[CISA catalogue and public pages]
  C --> S[Clinic app code] --> DB[(Postgres)]
```

## Where the token is

| | Agent → MCP server | MCP server → data |
|---|---|---|
| Diagram | No token is shown | API token |
| Clinic app | **Token**, made by the clinic's owner for chosen tools | None needed: it is the same program |
| Patch desk | No token: the agent starts it, with a read or read-and-write scope | None: a local file and public websites |

In all three, the LLM never gets a token.

## The other two tabs of the diagram

The picture we compared shows only the first tab. Of the other two we know the titles, and that "in the third case, you make the decision". So this section says what our agent does, without a message-by-message comparison.

**Handle an error.** Saved run: [example 4](../../logs/example-4-wrong-id.md), "Mark task T-999 as done."

1. The LLM asks for a task that does not exist.
2. The patch desk answers with an error that says what to do next: "There is no task T-999. Call list_tasks to see the ids that exist. Do not guess one."
3. The LLM calls `list_tasks`, and then tells the user which ids exist.

**Change data.** Saved run: [example 3](../../logs/example-3-declined.md), "Delete task T-001".

1. The LLM asks for `delete_task`.
2. Before anything is sent, the agent reads the task and shows an approval card with its real title.
3. The user decides. If they decline, the server never gets the `delete_task` call, and the LLM is told so.
4. If they approve, the server still checks its own scope and that the task has not changed since.

Only the patch desk can change data. The clinic app's eight tools only read.

## What we have that the picture does not show

| Here | Why |
|---|---|
| A second MCP server | The clinic's data stays in the clinic app, and the patch work in ours |
| `search_tools` and `call_tool` | Fewer tokens for each LLM call |
| A resource and prompts | `policy://patch-rules` is in every system prompt, and the user can pick ready-made questions |
| A dashboard | `show_patch_dashboard` returns a page. Its buttons call the server's tools without the LLM |
| Checks in the agent's code | Web addresses, task owners, repeated failures, and at most 16 LLM calls |
| One tool without MCP | `list_open_deadlines` still reads through the signed-in clinic tab |

More detail: [System architecture](architecture.md) and [Permission and error behavior](permission-and-errors.md).
