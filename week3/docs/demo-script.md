# Week 3 video: what to show (about 5 minutes)

The words to say for each scene are in [voiceover-script.md](voiceover-script.md).

**Before recording**

1. `python3 host/install_host.py` (once), then load `week3/extension` unpacked in `chrome://extensions`.
2. `python3 demo_clinic/server.py` in a terminal: keep it visible. It prints every request, which shows the agent only reads.
3. Put your key in `week3/.env` (see `.env.example`). Open http://127.0.0.1:8795 and sign in as the owner. Open the side panel: the header shows the provider, the model and "key from .env".
4. Press **🖥 LLM console**. Arrange the screen: Chrome (clinic tab plus side panel) on the left two-thirds, the console on the right third. Press A+ in the console until it is readable in the recording. Press **Clear trace** so the console starts empty.
5. Optional: run `python3 -m pytest -m live` once beforehand, to check that the LLM picks the expected tools today.

| # | Show | Say |
|---|---|---|
| 1 | The clinic tab, the side panel, the console window | "A compliance agent for a small clinic. The panel shows each step; the console on the right shows the raw requests to the LLM and its responses, live." |
| 2 | `clinic_agent/tools/` and the README's tool table | "The agent is Python. Ten tools, each with a name, a described schema and error messages that tell the model what to do next. Chrome talks to the Python agent through native messaging." |
| 3 | **Run an example → 1. Readiness gaps** | "One LLM call picks `get_readiness_gaps`. In the console: Request #1 has one history item; the response is a `functionCall`. Request #2 sends the whole history again, with the tool result added." |
| 4 | **5. Rule 6 deep dive** | "A read from the clinic, then a legal fact." Pause on one call: point from the panel's 🔧 card to the `functionCall` in the console response, then to the `functionResponse` highlighted as new in the next request. "Three requests, and the history grows every call: Request #1 has 1 item, #2 has 3, #3 has 5." |
| 5 | **7. Stolen laptop** | "We don't know yet whether patient data was on it. `breach_applicability` says the Board clocks still apply, and `deadline_calculator` gives the exact times." Compare with what a plain chatbot guesses for "6 hours from 08:15 IST". |
| 6 | **8. Weekly report**, then open `Downloads/clinic-agent/weekly-report.md` | "Six tools in one run, and the report saved on this computer only." |
| 6b | **⏱ Deadline watch**: set the line just below the status line's "next" hours (e.g. 1.48 when it shows 1.49 h), every 15 s, **Start watch** | "An LLM can't watch a deadline, so code does: every check reads the clinic, with no LLM call. When the CERT-In clock crosses the line, I get a notification, and the agent is asked what to do." Point at the 🚨 card, the badge, then the agent's run. **Stop watch** afterwards. |
| 7 | Sign out in the clinic tab, then **4. Signed out** (or sign in as the receptionist and run **9**) | "The tool returns a helpful error, and the agent tells me what to do instead of making up an answer." |
| 8 | A terminal: `python3 cli/run.py --example 2` (optionally `--provider openrouter`) | "The same agent from the command line. The console window shows this run too: it follows one trace file." |
| 9 | **Export log**, the `logs/` folder, the README's table | "Each run is logged: Markdown, JSON with the exact history, and the raw trace. The README table is built from the logs." |
| 10 | `python3 -m pytest` | "610 tests: the deadline rules against the clinic app's own fixtures, every tool and error, a privacy test on every clinic tool, and the native messaging host end to end." |
