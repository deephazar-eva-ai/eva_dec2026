# Class notes of session 4, checked against the agent

Checked on 31 December 2026, at commit `16b0c3d`, against all 11 parts of the [session 4 notes](https://github.com/deephazar-eva-ai/eva_dec2026_classnotes/blob/main/week4/docs/session4-mcp-enterprise-integrations.md).

**Result:** the core lessons were in the agent. MCP prompts and data resources were not, and there were three smaller gaps. The assignment asks for none of them.

**Since then:** all five gaps were closed on the same day. The table and the gaps below say what was found at that commit; [what was done](#what-was-done-about-it) is at the end. What is left is in the [to-do list](todo.md).

## Part by part

| Part of the notes | In the agent? | Where, or what is missing |
|---|---|---|
| 1. Why MCP; tools, resources, prompts | **Partly** | Tools only: [gaps 1 and 2](#the-gaps) |
| 2. First server | Yes | Descriptions and schemas come from the code. No `print()` in the server |
| 3. Messages and transports | Yes | stdio to the patch desk, HTTP to the clinic app |
| 4. The 2026 version | Yes | The patch desk uses `2026-07-28`. The clinic app is stateless. The demo clinic's small server still uses `2025-06-18` |
| 5. Business system: secrets, permission, retries | Yes | The server never gets the LLM key. A read is tried again, a change never |
| 6. Agent and approval | Yes | Approval is in code. A tool without a hint needs approval |
| 7. Contract tests | **Mostly** | [Gap 3](#the-gaps). Results are not described: [gap 4](#the-gaps) |
| 8. Remote server and login | Yes, simpler | The clinic app's tokens expire, can be cancelled and name their tools. No OAuth or HTTPS: everything runs on one computer |
| 9. Loading tools when needed | Yes | Approval names the real tool, not `call_tool`. [Gap 5](#the-gaps) is about names |
| 10. Prefab dashboard | Yes | The LLM gets a summary and the user gets the page, also offline |
| 11. Another language | Yes, with Go | The clinic app's server is written in Go, not TypeScript |

## The gaps

**1. No prompts.** In MCP, a prompt is a template that the *person* picks from a menu. `patch_desk` offers none; the examples in the side panel are fixed in the agent (`clinic_agent/examples.py`). Another host that connects to the server would see no ready-made questions.

**2. No data resources.** A resource is data that the *application* decides to load. The only one is the dashboard's page. The patch rules (critical: 2 days, high: 7, medium: 30, low: 90) are a good candidate: today they are in the server's code and in a tool's description.

**3. Three breaks that no test notices.** See the next section.

**4. Tools don't describe their results.** The output schema of the patch desk's data tools says "an object", without its fields; the clinic app's tools, as the demo clinic copies them, have none. The notes use typed results (`-> Ticket`), so that a client knows what it will get.

**5. The same tool name on two servers.** The first one is used, and nothing says that the other is hidden. No names clash today. The notes suggest adding the server's name, such as `tickets.search`.

## Breaking it on purpose

Nine breaks, mostly from part 7 of the notes, were each made in a copy of the agent. The contract, register, agent and tool search tests were then run (112 tests).

| Break | Noticed? |
|---|---|
| A change is tried again after a lost answer | Yes |
| `update_task` marked as read only | Yes |
| No permission check in `create_task` | Yes |
| `get_task` renamed | Yes |
| The "not found" error without a next step | Yes |
| `due_date` missing from a task | Yes |
| Useless description of `fetch_advisory` | **No** |
| Useless description of `list_tasks` | **No** |
| The reason for `delete_task` made optional | **No** |

The notes say that contract tests can't judge a description. But since tools are loaded when needed, the search reads the descriptions too: a tool that it can't find does not exist for the LLM, unless it searches by the tool's exact name.

## Not checked

Whether the LLM picks the right tools. That needs an evaluation set, which is the subject of session 7.

## What was done about it

- **Gap 1:** the server offers three prompts, and the side panel lists what the server offers ([README](../README.md#what-the-person-and-the-program-pick)). The first wording of `plan_update` said "the newest advisory", and in a run with Gemini the task then missed the weakness that the firewall really had. It now starts from the devices; two runs after that were right.
- **Gap 2:** the resource `policy://patch-rules`, made from the numbers that `create_task` uses. The agent gives it to the LLM with every call.
- **Gap 3:** the three breaks now each make a test fail. The new test also found a real fault: a search for "what work is still open in the patch register" did not find `list_tasks`. Its description has better words now.
- **Gap 4:** the eight data tools of the patch desk describe every field of their answers (`patch_desk/results.py`). A test compares real answers with the descriptions: a missing field and an undescribed one both fail. **Correction:** the gap says that the clinic app's tools have no output schemas. That was only so for the demo clinic's copy. The real clinic app always had them, with types but without a word on what each field means; it now says that too. The demo clinic publishes a copy of them. That showed where the demo's answers differed, now fixed: three missing fields, one sent as `null` instead of left out, and other words for how urgent a backup problem is.
- **Gap 5:** when two tools have the same name, the second gets its server's name in front, such as `clinic_app__list_tasks`. The notes write `tickets.search`, but not every LLM allows a dot in a tool's name. This also covers `search_tools` and `call_tool`, which the agent uses itself. It showed a real fault: a clinic app tool named like one that only the dashboard uses would have been offered to the LLM, and every call to it would have failed.
