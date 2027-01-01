# Permission and Error Behavior

## Three permission layers

The patch desk's scope, the clinic app's token and the agent's approval are separate. None of them depends on what the LLM says.

### Patch desk scope

The patch desk process receives a fixed scope at startup:

- `desk:read`: read tools only;
- `desk:read desk:write`: read and write tools.

The server enforces scope independently of the model prompt. A write tool calls `require_write` before touching the register.

Switching the Chrome **Read only** setting stops the existing server and starts a new read-only process. An already-open dashboard also sees `can_write=false` and server writes are refused.

### Clinic app token

The clinic's owner makes the token in the clinic app and chooses which tools it includes. Those tools only read. The clinic app checks the token on every call, and the owner can cancel it at any time.

If the clinic app refuses the token, or a tool is not included in it, the agent tells the user. It does not try the signed-in browser tab instead.

### Agent approval

Before the model invokes `create_task`, `update_task`, or `delete_task`, `AgentTools` sends an approval request to the side panel.

- A create approval covers only that create call.
- An update or delete is checked against the current task before it is shown.
- The task as read is used for optimistic concurrency.
- An explicit approval is required; other values are refusals.
- “Approve all new tasks” lasts for one LLM answer and does not cover updates or deletes.
- If the task changes while approval is pending, the update or delete is refused.
- In Read only mode nobody is asked: the server refuses the change.

The prompt never grants permission. Untrusted text is described as data rather than instructions.

## Checks on what the LLM writes

The agent checks two kinds of value before a call reaches the patch desk:

- **Web addresses:** the LLM may use only an address that the user wrote, that the catalogue or the register gave, or the NVD page of a CVE id. A link found on a web page does not count. This covers both `fetch_advisory` and the source of a new task.
- **Task owners:** a new task may get an owner whom the user named, or who looks after what the task is about according to a tool. Any other name is removed before the approval card appears, and the LLM is told to say so.

## Dashboard writes

A dashboard click is the user's own action and is not followed by an agent approval card. The MCP server still verifies its read/write scope and the dashboard still validates tool visibility.

## Error policy

Tool errors describe the next safe action:

- missing or invalid arguments: correct the arguments and call again;
- task not found: list tasks or use the real task id;
- stale task version: read the task again;
- read-only scope: turn off Read only;
- damaged register: stop changing data and restore or repair the file;
- unsafe URL: refuse it. `fetch_advisory` follows redirects, with at most five requests in all, and checks each address before it connects: an address on this computer or a private network is refused;
- clinic app token refused, or tool not included: tell the user, and do not look for another way;
- no internet: use the cached catalogue or explain that no current evidence is available;
- MCP server crash during a write: do not repeat the write automatically.

When an identical call has failed twice for the same question, the agent loop does not run it a third time. The loop stops after 16 model calls. Stop closes approval waits without making an unapproved change.
