# To do: Clinic Desk Agent

The clinic app has its own list, in `dataprotection-onprem`. Why each gap matters: [class notes check](class-notes-check.md).

## To submit week 4

- [ ] Record the video ([script](demo-script.md)) and add its YouTube link to the [README](../README.md).
- [ ] Submit both links on the LMS.

## Gaps against the class notes

- [ ] **Prompts (gap 1):** `patch_desk` offers templates, such as "Weekly patch review", and the side panel lists them for the user to pick. Done when a prompt added to the server appears in the panel without a change to the panel.
- [ ] **Patch rules as a resource (gap 2):** the days to fix for each priority, at an address such as `policy://patch-rules`, which the agent loads at the start. Done when the resource and the due dates come from the same numbers in the code.
- [ ] **Three tests (gap 3):** a search with ordinary words must find `fetch_advisory` and `list_tasks` through their descriptions, and `delete_task` must refuse a call without a reason. Done when each of the three breaks makes a test fail.

## Later

- [ ] **Describe the results (gap 4):** output schemas with the fields, for the patch desk's tools first.
- [ ] **Tool names on two servers (gap 5):** report a clash, or add the server's name.
- [ ] **Evaluation set:** does the LLM pick the right tools? With session 7.
