# Week 4 video: voiceover script

The words to say while recording the week 4 demo: the Clinic Desk Agent, a Chrome side panel whose Python agent now uses our own MCP server. The setup steps and a one-line version of each scene are in [demo-script.md](../demo-script.md).

**Running time:** about 9 minutes, or about 8 without the scenes marked *optional*. This is spoken at a calm speed, with short waits for the tools.

The video uses the real clinic app, `dataprotection-onprem`, with its development clinic. The vulnerabilities are real and live. The tasks, devices and versions below are what the app and the agent gave in two rehearsals on 1 January 2027. If you update a device in the clinic app before recording, rehearse again.

**How to read this script**

- **Do** is what you click or type. **Say** is what you read aloud.
- The model writes its answers fresh each time, and the catalogue is live. If the answer names other software, say what you see.
- Text in [square brackets] is a choice: say the part that fits the screen.
- Pause while a tool runs. The steps filling the panel are the proof that the tools are really called.

## Before you press record

1. Do the steps in [demo-script.md → Before recording](../demo-script.md#before-recording). Start with an **empty register**, or the tasks won't be T-001 and T-002.
2. Show only test data. Keep the clinic app's pages with patients, privacy requests and incidents off the screen.
3. Reload the extension in `chrome://extensions`, so that it uses the newest code.
4. The panel says **connected**, **21 tools, loaded when needed** and **clinic app over MCP**. **Read only** is off.
5. [The architecture mapping](https://github.com/deephazar-eva-ai/eva_dec2026/blob/main/week4/docs/design/architecture-mapping.md#the-same-picture-for-this-project) is open in another tab, at the sequence diagram, for scene 5. Check that the diagram is drawn.
6. A terminal is open in `week4/`, cleared, with large text.
7. Close `.env` and Settings. **Never show them: they hold your key and the clinic app's token.**

---

## Scene 1: What this is (≈ 35 s)

**On screen:** the clinic app's tab, on a page without names of patients or staff, with the side panel open. Not **Governance → Devices**: it can show who looks after each device.

**Say:**
> This is the Clinic Desk Agent. Last week, it could tell a small clinic that it wasn't ready for the security rule of India's data protection law. But it could only tell. It couldn't help to fix anything.
>
> This week, I built an MCP server for it. Now it can find the weaknesses that attackers are using today, keep a list of what to fix, and show that list on a live dashboard.

---

## Scene 2: One prompt, three kinds of tool (≈ 70 s)

**Do:** under **Run an example…**, choose **1** (One prompt, all three kinds of tool).

**Say:**
> I'll start with one prompt. Check our software for weaknesses that attackers are using right now. Save the two most urgent as tasks. Then show me everything on the dashboard.
>
> For that, it needs all three kinds of tool: the internet, a file on this computer, and a user interface.

**Do:** wait for the `check_clinic_software` step, and open its result.

**Say:**
> The first tool goes to the internet. It reads the live catalogue of the American cyber security agency, CISA, and compares it with the software this clinic uses.
>
> But the catalogue doesn't know which versions we have. So the agent also reads the clinic's own device list, and puts what we're sure about at the top.

---

## Scene 3: It has to ask me (≈ 55 s)

**Do:** when the first approval card appears, point at the title and the CVE id. Don't press anything yet.

**Say:**
> Now it stops. It wants to save a task, and it isn't allowed to do that without asking me. That rule is in the code, not in the prompt, so the model can't talk its way around it.
>
> The first task is WinRAR, on a front desk computer. Its weakness is used for ransomware, so it's critical, and it's due in two days.
>
> I asked for an owner too, but there isn't one. The clinic app doesn't share staff names with this agent, because its token doesn't allow that. So the agent leaves the owner empty, and doesn't make up a name.

**Do:** press **Approve**. Wait for the second card and read it.

**Say:**
> And here's the second one: Windows 11, on three computers. One task covers all three.

**Do:** press **Approve**.

---

## Scene 4: The dashboard (≈ 60 s)

**On screen:** the dashboard opens in a new tab.

**Do:** the dashboard may open on the **Clinic** tab. Choose **Overview** first, and scroll slowly through it. Then open **Board**.

**Say:**
> And this is the third kind of tool: a dashboard, made with Prefab. It comes from the MCP server itself. The model only gets a short summary, and I get the whole page.
>
> It shows what's late, what's critical, and what still needs an owner.

**Do:** on **Board**, press **Start** on the WinRAR task. Then open **Threats**, and press **Create a task** on a product that has none, such as WhatsApp Business.

**Say:**
> It isn't just a picture. When I press Start, the task moves to In progress. And here, one click turns a live threat into a new task. These buttons use the same MCP tools as the agent, and they change the same file.

---

## Scene 5: A second MCP server, and how it all fits (≈ 80 s)

**Do:** open the **Clinic** tab. Point at WinRAR: the device, its versions, and **In the register: T-001**.

**Say:**
> This tab comes from a second MCP server, the one in the clinic's own app. It knows every device: this front desk computer has WinRAR 7.12, and it needs 7.13 or later. And the agent has matched that with my register: the task is already there, so nobody does the work twice.
>
> So one agent is connected to two servers: one over standard input and output, the other over HTTP, with a token.

**Do:** open the tab with the [sequence diagram](https://github.com/deephazar-eva-ai/eva_dec2026/blob/main/week4/docs/design/architecture-mapping.md#the-same-picture-for-this-project). Follow the arrows with the mouse, from top to bottom:

| When you say | Point at |
|---|---|
| "the agent asks each server which tools it has" | `tools/list + token` and the reply |
| "my question goes to the model" | `your question`, then `question + search_tools, call_tool` |
| "it only asks for a tool" | `call_tool(get_vendor_status)` |
| "The agent makes the call" | `tools/call get_vendor_status + token` |
| "gives the result back, and the model writes the answer" | `tool result`, `text, no tool call`, then `final answer` |
| "only the fields it's allowed to" | `allowed fields only` |

The diagram's example is a question about vendor contracts, not WinRAR: the steps are the same for every question to the clinic app.

**Say:**
> This is what happens with every question. When the panel opens, the agent asks each server which tools it has. Then my question goes to the model. The model can't reach the clinic app itself: it only asks for a tool. The agent makes the call, gives the result back, and the model writes the answer.
>
> The token stays in the agent. The model never sees it. And the clinic's server sends only the fields it's allowed to, and never patient data.

---

## Scene 6: The agent knows what I did (≈ 30 s)

**Do:** go back to the side panel. Type **What did I just change?** and press **Ask**.

**Say:**
> I made those changes on the page, not in the chat. Does the agent know?

**Do:** wait for the answer.

**Say:**
> It does. It names the task I started, and the one I created.

---

## Scene 7: Questions from the server (≈ 30 s, optional)

**Do:** under **Pick a question…**, choose **Explain a vulnerability**. Type `CVE-2024-21762` and press **Fill in the question**. Point at the text, then empty the box. Don't press **Ask**.

**Say:**
> An MCP server can offer more than tools. These are prompts: ready-made questions that I pick, not the model. I fill in one detail, and I can read the whole question before I send it.

---

## Scene 8: A failure (≈ 35 s)

**Do:** type **Mark task T-999 as done.** and press **Ask**.

**Say:**
> Now, what happens when something goes wrong? Task 999 doesn't exist.

**Do:** open the step with the error, then point at the answer.

**Say:**
> The tool doesn't just say "error". It tells the model what to do next: look at the list, and don't guess. So the agent tells me that there's no such task, and nothing has been changed.

---

## Scene 9: I say no (≈ 35 s)

**Do:** under **Run an example…**, choose **3** (Approval: you say no). When the red card appears, type **We still need it** as the reason, and press **Decline**.

**Say:**
> Next, I ask it to delete a task. The card shows me the real title from the file, so I can see exactly what would be lost.
>
> And I say no. The task is still there, and the agent accepts it.

---

## Scene 10: Read only (≈ 35 s)

**Do:** turn on **Read only** at the top of the panel. Under **Run an example…**, choose **2** (Permission).

**Say:**
> There's a second lock. With Read only on, the server itself has no permission to write. I ask for a new task anyway.

**Do:** wait for the refusal, and point at the error.

**Say:**
> And the server refuses. This time I'm not even asked, because no prompt and no approval can get past it.

**Do:** turn **Read only** off again.

---

## Scene 11: Every call is on record (≈ 30 s, optional)

**Do:** press **🖥 LLM console** and scroll slowly.

**Say:**
> This window shows every request to the model, and every response. Look at the start of a question: the model gets only two tools, one to search for tools and one to call them. It loads the others when it needs them, so each request stays small.

---

## Scene 12: The tests (≈ 35 s)

**On screen:** the terminal.

**Do:** run `uv run pytest tests/test_contract.py -v`.

**Say:**
> Last, the contract tests. They call the MCP server directly, with no language model and no key. They check the permissions, the error messages, and what the tools return, field by field.

**Do:** wait for the green line at the end.

**Say:**
> All of them pass, in a few seconds. The whole project has about a thousand tests, and their output is in the repository, with the logs of eight example runs.

---

## Scene 13: The end (≈ 10 s)

**On screen:** the dashboard, on **Overview**.

**Say:**
> So that's the Clinic Desk Agent. It finds what's dangerous, it asks before it changes anything, and it shows its work. The model, the agent and the servers each have one job, and that's the foundation I'll build on. Thank you for watching.

---

## What the assignment asks for, and where the video shows it

| Requirement | Scene |
|---|---|
| An internet tool, a local file and a Prefab interface, all from one prompt | 2, 3 and 4 |
| Permission or approval | 3, 9 and 10 |
| An error that tells the model what to do next | 8 |
| Contract tests without a model | 12 |
| The tool calls (the logs) | the steps in the panel in every scene, and 11 |

If you need a shorter video, leave out scene 7 first, then the diagram in scene 5. If you leave out scene 11, open one more step in the panel, so that the tool calls are clearly seen.

## If something goes wrong while recording

| What you see | What to do |
|---|---|
| "Trying again in 20 seconds" | The free limit per minute is reached. It can take a minute or more. Wait, it goes on by itself; cut the pause later |
| "first turn Read only off" under the examples | Turn **Read only** off, then choose the example again |
| WinRAR or Windows 11 isn't one of the two tasks | Either the register wasn't empty, or the devices in the clinic app have changed. Empty the register and start scene 2 again. If it is still different, say what you see |
| The answer names Windows 11 first, but T-001 is WinRAR | That is normal: the clinic app puts Windows 11 first. Both are critical |
| Scene 6 doesn't mention your changes | You pressed **New chat** in between. Change something on the board and ask again |
| The **Clinic** tab says it isn't connected | Read the message: it says what to change. For the video, **Clinic app address** in Settings must be `http://127.0.0.1:8790`, and `.env` must have the real app's address and token. See [Switch to the real clinic app](../real-clinic-app.md) |
| "The agent isn't installed" | Run `uv run python host/install_host.py`, then close and open the panel |
