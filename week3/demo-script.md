# Week 3 video: what to show (about 4 minutes)

**Before recording:** run `npm run demo-clinic` in `week3`. Load `week3/extension` unpacked, and put your Gemini key in Settings. Then sign in at http://127.0.0.1:8795. Put the clinic tab and the side panel side by side, and keep the demo clinic's terminal visible: it prints every request, which shows the agent only reads.

| # | Show | Say |
|---|---|---|
| 1 | The demo clinic tab, then the side panel | "This is a compliance agent for a small clinic. An LLM alone can't see the clinic's data, and it gets legal deadline arithmetic wrong, so the agent has four tools." |
| 2 | `extension/tools.js`: the four tool definitions | "Each tool has a name, a described schema and error messages that tell the model what to do next." |
| 3 | Press **Readiness gaps** | "One LLM call decides to use `get_readiness_gaps`. Here's the call, here's the result, and a second call writes the answer from it." |
| 4 | Press **Breach deadlines** | "The model doesn't calculate anything itself: it calls `deadline_calculator` three times. Each call sends the whole history: 1, 3, 5, 7 items." Point out that CERT-In is already overdue. |
| 5 | Type the follow-up: "A patient also asked for a copy of their data at the desk at 10:15 today. By when must we acknowledge it?" | "Same chat, so the history carries everything above. Two working days, skipping Sunday: the tool knows the rule." |
| 6 | **New chat**, then **To-do list** | "Two different tools: `list_open_deadlines` reads the clinic, with patient names removed, then `save_report` writes the file." Open the downloaded `dpdp-todo.md`. |
| 7 | Sign out in the clinic tab, then ask **Readiness gaps** again | "The tool returns a helpful error, and the agent tells me to sign in instead of making up an answer." |
| 8 | **Export log**, then the `logs/` folder and the README table | "Each run is logged with every tool call and result. The README lists which tools each example used." |
| 9 | `npm test` | "The deadline rules pass the clinic app's own golden fixtures, so the agent's arithmetic matches the app." |
