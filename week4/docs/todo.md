# To do: Clinic Desk Agent

The clinic app has its own list, in `dataprotection-onprem`. Why each gap matters: [class notes check](class-notes-check.md).

## To submit week 4

- [ ] Record the video ([script](demo-script.md)) and add its YouTube link to the [README](../README.md).
- [ ] Submit both links on the LMS.

## Gaps against the class notes

- [x] **Prompts (gap 1):** `patch_desk` offers three questions, and the side panel lists them for the user to pick. A new one in the server needs no change to the panel.
- [x] **Patch rules as a resource (gap 2):** `policy://patch-rules`, which the agent loads at the start. It and the due dates come from the same numbers in the code.
- [x] **Three tests (gap 3):** a search with ordinary words finds `fetch_advisory` and `list_tasks` through their descriptions, and `delete_task` refuses a call without a reason. Each of the three breaks makes a test fail.
- [x] **Describe the results (gap 4):** the patch desk's tools publish every field of their answers.
- [x] **The clinic app's results:** its eight MCP tools already had output schemas; now each field also says what it means. The demo clinic publishes the same schemas, and its answers fit them.
- [x] **Tool names on two servers (gap 5):** the second one gets its server's name in front, so none is hidden.

## Later

- [ ] **Evaluation set:** does the LLM pick the right tools? With session 7.
