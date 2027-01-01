# Permission and Error Behavior

## Two permission layers

The system has separate server and agent controls.

### MCP server scope

The MCP process receives a fixed scope at startup:

- `desk:read`: read tools only;
- `desk:read desk:write`: read and write tools.

The server enforces scope independently of the model prompt. A write tool calls `require_write` before touching the register.

Switching the Chrome **Read only** setting stops the existing server and starts a new read-only process. An already-open dashboard also sees `can_write=false` and server writes are refused.

### Agent approval

Before the model invokes `create_task`, `update_task`, or `delete_task`, `AgentTools` sends an approval request to the side panel.

- A create approval covers only that create call.
- An update or delete is checked against the current task before it is shown.
- The task as read is used for optimistic concurrency.
- An explicit approval is required; other values are refusals.
- “Approve all new tasks” lasts for one LLM answer and does not cover updates or deletes.
- If the task changes while approval is pending, the update is refused.

The prompt never grants permission. Untrusted text is described as data rather than instructions.

## Dashboard writes

A dashboard click is the user's own action and is not followed by an agent approval card. The MCP server still verifies its read/write scope and the dashboard still validates tool visibility.

## Error policy

Tool errors describe the next safe action:

- missing or invalid arguments: correct the arguments and call again;
- task not found: list tasks or use the real task id;
- stale task version: read the task again;
- read-only scope: turn off Read only;
- damaged register: stop changing data and restore or repair the file;
- unsafe URL: refuse it and do not follow redirects;
- no internet: use the cached catalogue or explain that no current evidence is available;
- MCP server crash during a write: do not repeat the write automatically.

The agent loop prevents repeated identical failing calls after three failures and stops after 16 model calls. Stop closes approval waits without making an unapproved change.
