# Demo video: what to show (about 5 minutes)

The full text to read aloud, scene by scene and at a calmer speed (8 to 9 minutes): [voiceover script](demo/week4_voiceover-script.md).

## Before recording

1. `cd week4 && uv sync && uv run python host/install_host.py`
2. Load `week4/extension` in `chrome://extensions`, and pin it.
3. Start with an empty register: move `data/patch_register.json` somewhere else if it exists. Don't delete it: these are your real tasks.
4. Start the real clinic app, if it isn't running: `make dev-db`, then `make run` in `dataprotection-onprem`. Its address and token are in `.env` ([how](real-clinic-app.md)); the token made on 1 January 2027 works until 8 January. Open http://127.0.0.1:8790 and sign in as the owner. In the side panel's Settings, the clinic address is `http://127.0.0.1:8790`. Then open the panel again. It should say "connected … 21 tools, loaded when needed · clinic app over MCP". **Read only** is off.
5. Close Settings, `.env` and anything else that shows a key or a token. Keep the clinic app's pages with patients, privacy requests and incidents off the screen.
6. Rehearse example 1: the two tasks should be WinRAR and Windows 11, both without an owner. Then empty the register again. Wait a few minutes before you record, or the LLM's free limit makes you wait on camera.

## Scenes

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the side panel | "In week 3 my agent told a clinic that it was not ready for the security rule. This week I gave it my own MCP server, so it can do something about it." |
| 0:20 | Run example 1: the single prompt | "One prompt. The agent must use the internet, a local file and a dashboard." |
| 0:35 | Point at `check_clinic_software` and open its result | "This is live data: what attackers are exploiting now, compared with the software this clinic uses." |
| 0:55 | The approval card for WinRAR appears. Read it, press **Approve**. Do the same for Windows 11 | "It may not change my file without asking. This is in the code, not in the prompt. And there is no owner: the clinic app doesn't share names, so the agent doesn't make one up." |
| 1:20 | The dashboard opens, perhaps on the Clinic tab. Go through Overview, Board and Threats | "This page is made with Prefab, and it comes from the MCP server." |
| 1:45 | On Threats, press **Create a task**. On Board, press **Start** on WinRAR | "The buttons call the same MCP tools and change the same file." |
| 1:55 | Open the **Clinic** tab. Point at WinRAR on PC-01: 7.12 → 7.13, and **In the register: T-001** | "This comes from the clinic app's own MCP server, a second one: which device, which version, and what it must be updated to." |
| 2:05 | Show the sequence diagram in the [architecture mapping](design/architecture-mapping.md#the-same-picture-for-this-project) | "The model only asks for a tool. The agent makes the call, and the token stays there." |
| 2:30 | Go back to the panel: the changes are listed there. Ask: "What did I just change?" | "The agent knows what I did on the page." |
| 2:40 | Under **Pick a question…**, choose **Explain a vulnerability**, type `CVE-2024-21762`, press **Fill in the question**. Show the text; don't press Ask, and empty the box | "The server also offers questions. I pick these, not the model." |
| 2:50 | Ask: "Mark task T-999 as done." | "**A failure.** The error tells the model what to do next: look at the list, and don't guess." |
| 3:15 | Ask: "Delete task T-001, it was a mistake." Type a reason and press **Decline** | "The card shows the real title from the register. I say no, and nothing changes." |
| 3:35 | Turn on **Read only**. Run example 2 | "Now the server itself refuses. No prompt can get around that." |
| 3:55 | Press **LLM console** and scroll | "Every request to the model, and every response." |
| 4:10 | In a terminal: `uv run pytest tests/test_contract.py -v` | "The contract tests: no LLM, no key, a few seconds." |

## If something goes wrong while recording

- "Trying again in 20 seconds": the free limit per minute is reached. It can take a minute or more. Wait; it goes on by itself.
- The model chooses other software than in the rehearsal: that is fine, the catalogue is live.
- "The agent isn't installed": run the installer again, then close and open the panel.

## After recording

1. Put the YouTube link in `week4/README.md`, commit, push, and submit both links.
2. To get your own tasks back, move your `patch_register.json` back into `data/`. It replaces the tasks made for the video.
