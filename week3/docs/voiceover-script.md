# Week 3 video: voiceover script

The words to say while recording the Week 3 demo: the Clinic Compliance Agent, a Chrome side panel backed by a Python agent that calls Gemini with ten tools. The scenes follow [demo-script.md](demo-script.md), which has the setup steps and the short version of each scene.

**Running time:** about 6 minutes. Without the scenes marked *(optional)*, about 4½ minutes.

Everything shown is fictional: Sunrise Family Clinic, Dr Meera Rao, Lata Joshi, Ravi Kumar and all the patients come from the demo clinic's made-up data.

**How to read this script**

- **On screen** is what the viewer sees when the scene starts.
- **Do** is what you click or type. Do it in the gaps between the lines marked **Say**.
- The model writes its answers fresh each time, so they won't match this script word for word. Talk about which tools it called and where the numbers came from, not the exact wording.
- Speak slowly. While a call is running, a short pause is fine: the console filling up is the proof the viewer is there to see.

---

## Before you press record

Do the steps in [demo-script.md → Before recording](demo-script.md). In short:

1. The demo clinic is running in a visible terminal: `python3 demo_clinic/server.py`.
2. `week3/.env` has your key, and `GEMINI_MODEL=gemini-2.5-flash`.
3. Chrome: http://127.0.0.1:8795, signed in as the owner, with the side panel open. Its header says **connected · Gemini gemini-2.5-flash · key from .env**.
4. The **🖥 LLM console** window is on the right third of the screen. Press **Clear trace** and turn on **Follow**.
5. Two other things are ready: a terminal in `week3/` for Scenes 8 and 10, and the editor open at `clinic_agent/tools/`.
6. **Never show `.env`, and never open Settings with the key field showing.** The console hides the key; the file doesn't.

---

## Scene 1: What this is (≈ 30 s)

**On screen:** the clinic tab and the side panel on the left, the LLM console on the right.

**Say:**
> This is the Clinic Compliance Agent. It's a Chrome side panel for a small clinic that has to follow India's DPDP Act. You ask it a question in plain English, it decides which tools to call against the clinic's own app, and it answers from real data, not from memory.
>
> On the left is the agent's side panel. On the right is a separate console window, which shows every request sent to the model and every response, live. That's the proof that the agent really is calling tools, and that nothing is staged.

---

## Scene 2: How it's built (≈ 40 s)

**On screen:** the editor at `clinic_agent/tools/`, then the README's tool table.

**Do:** open `clinic_agent/tools/clinic.py` and scroll to one `@tool(...)` block, for example `get_vendor_status`.

**Say:**
> The agent itself is Python. Chrome talks to it through native messaging, so the browser extension is only a thin shell: it shows the chat and passes requests along.
>
> There are ten tools. Six read the clinic app: readiness gaps, open deadlines, the security checklist, vendors, the privacy notice and staff training. Three are calculators: deadlines, whether a breach must be reported, and DPDP penalties. The last one saves a report on this computer.

**Do:** point at the description and the parameters.

**Say:**
> Each tool has a description, a schema for its inputs, and error messages written for the model, so that when something fails the model knows what to do next.

**Do:** switch to the README table.

**Say:**
> This table is built from the logged runs, so it shows which tools were actually used, not which ones I hoped would be.

---

## Scene 3: One question, one tool (≈ 45 s)

**On screen:** the side panel, with the console empty.

**Do:** choose **Run an example… → 1. Readiness gaps**.

**Say:**
> The first question: "Which DPDP rules are we not ready for, and who owns each?"

**Do:** wait for the 🔧 card in the panel, then point at the console.

**Say:**
> In the console, Request 1 has one item in its history: my question. The model doesn't answer yet. Its response is a function call: `get_readiness_gaps`.
>
> The panel runs that tool inside the clinic tab, using my signed-in session, and the demo clinic's terminal shows the request arriving.

**Do:** point at Request 2.

**Say:**
> Request 2 sends the whole history back: my question, the model's function call, and the tool's result. Only now does the model write its answer.

**Do:** scroll the answer in the panel.

**Say:**
> Five rules aren't ready, each with the gap and its owner. And it noticed that one rule, Rule 8, has no owner at all.

---

## Scene 4: A clinic read, then a legal fact (≈ 80 s)

**Do:** **New chat**, then **5. Rule 6 deep dive**.

**Say:**
> A harder one: "Why are we not ready for Rule 6, and how serious is that?" Rule 6 is about security safeguards.

**Do:** let the cards appear one by one. Then pick one call: point at its 🔧 card in the panel, then the `functionCall` in that console response, then the `functionResponse` marked as new in the next request.

**Say:**
> First it reads the clinic's Rule 6 security checklist: which controls are done, partly done, or not answered yet. Here's the call in the panel, here it is in the model's response, and here's the result going back to the model in the next request.

**Do:** point at the `dpdp_penalty_lookup` card.

**Say:**
> For "how serious", it doesn't guess a fine. The instructions say never to state a penalty without looking it up, so it calls `dpdp_penalty_lookup` and quotes the Act's Schedule.

**Do:** in the console, scroll back to **Request #1** and point at its header ("1 history item"). Then **Request #2** ("3 history items (2 new)"), then **Request #3** ("5 history items (2 new)"). In Request #3, open the folded line "3 earlier items, sent again" to show the old turns really are in the request.

**Say:**
> Now look at what goes to the model each time. Request 1 sends just my question. The model asks for the security checklist.
>
> Request 2 sends my question again, plus the model's tool call and the checklist that came back: three items. The model asks for the penalty.
>
> Request 3 sends all three again, plus that tool call and its result: five items. Now it has everything, so it answers, and the loop stops.
>
> The model never remembers anything between calls. We send it the whole conversation every time.

---

## Scene 5: A stolen laptop (≈ 50 s)

**Do:** **New chat**, then **7. Stolen laptop**.

**Say:**
> Now an incident: "A staff laptop was stolen this morning at 08:15. We don't know yet whether patient files were on it. What do we do, and by when?"
>
> The hard part is that we don't know yet whether personal data was involved.

**Do:** point at the `breach_applicability` card, then at `deadline_calculator`.

**Say:**
> So first it calls `breach_applicability`, which decides which reporting clocks apply when the answer is still "unknown". Only then does it call `deadline_calculator` for the exact due times, in India time.
>
> A plain chatbot does that date arithmetic in its head, and that's where it gets things wrong. Here the times come from code, and the code is tested against the clinic app's own fixtures.

---

## Scene 6: The weekly report (≈ 45 s)

**Do:** **New chat**, then **8. Weekly report**. This is the longest run, so let the cards fill in while you talk.

**Say:**
> The last owner question: "Write this week's DPDP compliance report and save it as weekly-report.md."
>
> This one uses six tools in a single run: readiness gaps, open deadlines, security, vendors, training, and then `save_report`.

**Do:** when it finishes, open `Downloads/clinic-agent/weekly-report.md`.

**Say:**
> The report is saved on this computer only, in the Downloads folder. It never overwrites an older file, and nothing is sent anywhere except to the model.

---

## Scene 6b: Watching a deadline (≈ 60 s)

**On screen:** the side panel, with the **⏱ Deadline watch** bar under the chat.

**Do:** **New chat**. Set "every" to 15 s. Look at the status line after a first start, or use a value just below the demo's CERT-In clock: if it shows 1.49 h left, type 1.48. Press **Start watch**.

**Say:**
> The assignment's last idea is continuous monitoring. A language model can't do that: it only answers when asked. So the watching is plain code. Every fifteen seconds it reads the clinic's open requests and incidents, with no LLM call at all. You can see the console stays quiet.
>
> The first check lists what's already overdue, once, without an alert. Then it waits for a clock to cross the line: here, the CERT-In report for the lost laptop.

**Do:** wait for the crossing: the notification, the red badge on the toolbar icon, and the 🚨 card.

**Say:**
> There it is. The CERT-In clock just went below the line. I get a notification, and the agent is asked what to do now. From here it's an ordinary agent run: it reads the incident, looks up the penalty, and gives me the exact due times, all visible in the panel and in the console.

**Do:** when the answer is in, press **Stop watch**.

---

## Scene 7: When it can't get the data (≈ 35 s)

**Do:** in the clinic tab, press **Sign out**. Back in the panel: **New chat**, then **4. Signed out**.

**Say:**
> What happens when things fail? I've signed out of the clinic app.

**Do:** point at the 🔧 card with the error, then the answer.

**Say:**
> The tool doesn't crash. It returns an error written for the model: "Not signed in to the clinic app. Ask the user to sign in, then try again." The model passes that on and tells me to sign in again, instead of making up an answer.

*(Optional, ≈ 20 s.)* **Do:** sign in as the receptionist, then run **9. Wrong role**.

**Say:**
> Signed in as the receptionist, who can only see privacy requests. Asking about vendors gets an error saying this needs the owner or the privacy contact, and the agent tells me to sign in with one of those roles.

**Do:** sign in as the owner again.

---

## Scene 8: The same agent from the terminal *(optional, ≈ 30 s)*

**On screen:** the terminal beside the console window.

**Do:** run `python3 cli/run.py --example 2`.

**Say:**
> The same agent runs from the command line, with no browser. This is example 2: a ransomware attack and a patient's request for their data, two questions in one conversation.
>
> The console window shows this run too, because the side panel and the terminal both write to the same trace file.

---

## Scene 9: Logs (≈ 25 s)

**Do:** press **Export log** in the panel, then show the `logs/` folder.

**Say:**
> Every run is logged three ways: a readable Markdown file, a JSON file with the exact history sent to the model, and the raw trace of every request and response. The API key is never written to any of them.

---

## Scene 10: Tests (≈ 30 s)

**Do:** run `python3 -m pytest` in the terminal.

**Say:**
> And the tests: 610 of them. The deadline rules are tested against the clinic app's own fixtures. Every tool is tested, including every error. A privacy test checks that no clinic tool ever leaks contact details to the model. And the native messaging host is tested end to end.

**Do:** wait for the green summary line.

**Say:**
> That's the Clinic Compliance Agent: an agent that answers from the clinic's own data, with every step visible and every request to the model on record.

---

## If something goes wrong while recording

| What you see | What to do |
|---|---|
| The panel says **disconnected** or "native host not found" | Run `python3 host/install_host.py` again, then reload the extension in `chrome://extensions`. |
| The answer is "Gemini answered HTTP 429" | That's the rate limit. Wait a minute and run the scene again. The agent already retries 3 times. |
| The model skipped a tool the scene talks about | Press **New chat** and run the example again. To check beforehand, run `python3 -m pytest -m live`. |
| The console is empty | Check that **Follow** is on. If you want earlier runs too, switch **This run** to **All runs**. Then reopen it with **🖥 LLM console**. |
| Scene 4 gets "Sign in first." | You're still signed out from Scene 7. Sign in as the owner again. |
