# Demo video: what to show (about 4 minutes)

The full text to read aloud, scene by scene and at a calmer speed (7 to 8 minutes): [voiceover script](demo/voiceover-script.md).

## Before recording

1. `cd week4 && uv sync && uv run python host/install_host.py`
2. Load `week4/extension` in `chrome://extensions`, and pin it.
3. Start with an empty register: move `data/patch_register.json` somewhere else if it exists.
4. Start the demo clinic: `uv run python -m demo_clinic.server`. Put the two lines it prints into `.env`, open http://127.0.0.1:8795 and sign in as the owner. Then open the side panel. It should say "connected … 21 tools, loaded when needed · clinic app over MCP". **Read only** is off.
5. Close Settings, `.env` and anything else that shows a key.
6. Run example 1 once as a rehearsal, then empty the register again.

## Scenes

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the side panel | "In week 3 my agent told a clinic that it was not ready for the security rule. This week I gave it my own MCP server, so it can do something about it." |
| 0:20 | Run example 1: the single prompt | "One prompt. The agent must use the internet, a local file and a dashboard." |
| 0:35 | Point at `check_clinic_software` and open its result | "This is live data: what attackers are exploiting now, compared with the software this clinic uses." |
| 0:55 | The approval card appears. Read it, press **Approve**. Do the same for the second task | "It may not change my file without asking. This is in the code, not in the prompt." |
| 1:20 | The dashboard opens. Go through Overview, Board and Threats | "This page is made with Prefab, and it comes from the MCP server." |
| 1:45 | On Threats, press **Create a task**. On Board, press **Start** | "The buttons call the same MCP tools and change the same file." |
| 1:55 | Open the **Clinic** tab. Point at the firewall: its versions, and **In the register: T-001** | "This comes from the clinic app's own MCP server, a second one: which device, which version, and who looks after it." |
| 2:05 | Go back to the panel: the changes are listed there. Ask: "What did I just change?" | "The agent knows what I did on the page." |
| 2:15 | Under **Pick a question…**, choose **Explain a vulnerability**, type `CVE-2024-21762`, press **Fill in the question**. Show the text; don't press Ask, and empty the box | "The server also offers questions. I pick these, not the model." |
| 2:25 | Ask: "Mark task T-999 as done." | "**A failure.** The error tells the model what to do next: look at the list, and don't guess." |
| 2:50 | Ask: "Delete task T-001, it was a mistake." Type a reason and press **Decline** | "The card shows the real title from the register. I say no, and nothing changes." |
| 3:10 | Turn on **Read only**. Run example 2 | "Now the server itself refuses. No prompt can get around that." |
| 3:30 | Press **LLM console** and scroll | "Every request to the model, and every response." |
| 3:45 | In a terminal: `uv run pytest tests/test_contract.py -v` | "The contract tests: no LLM, no key, a few seconds." |

## If something goes wrong while recording

- "Trying again in 8 seconds": the free limit per minute is reached. Wait; it goes on by itself.
- The model chooses other software than in the rehearsal: that is fine, the catalogue is live.
- "The agent isn't installed": run the installer again, then close and open the panel.

## After recording

Put the YouTube link in `week4/README.md`, commit, push, and submit both links.
