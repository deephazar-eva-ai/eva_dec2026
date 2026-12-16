# Streaming JSON demo: setup and voiceover script

A recorded or live demo of the Week 2 work: the Records Sidebar's **Next steps (AI)** streaming a JSON reply from a model, validating it against a schema, retrying once on failure, and checking the answer against the rules. Part A gets everything ready, Part B is the script scene by scene, and Part C covers recovery if something breaks mid-demo.

**Running time:** about 7 minutes in full. Without the scenes marked *(optional)*, about 4½ minutes.

Everything shown is fictional: Sunrise Family Clinic, its patients and DemoEMR come from the synthetic data. Full setup steps and fixes for each error are in [demo-streaming.md](demo-streaming.md); this page assumes that setup works.

---

## Part A: Before you record

### A1. Once

1. Build and load the extension, and pin its icon ([demo-streaming.md §1.3](demo-streaming.md#13-build-and-load-the-extension)).
2. Check that Ollama accepts the extension. It must print `200`:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" -H "Origin: chrome-extension://test" http://localhost:11434/api/tags
   ```
3. Check that the model is pulled: `ollama list` shows `llama3.2:3b`.

### A2. Before every take

1. **Start DemoEMR** from `src` and leave it running: `npm run demo:records`. The clinic app, the API and the database are **not** needed: the demo uses the extension's built-in demo data.
2. **Warm up Ollama** off camera, so the first call doesn't also load the model:
   ```bash
   ollama run llama3.2:3b "ok" >/dev/null
   ```
3. **Open the patient:** `http://127.0.0.1:8766/t1/patients/SFC10003`. Click the Records Sidebar icon.
4. **Set the panel up in Settings:**
   - **Data source:** *Demo data (fictional)*; **Demo clinic:** Sunrise Family Clinic.
   - **Next steps (AI) → Model:** first choose **Gemini**, paste the key, and press **Tab** so it's saved. Then switch to **Ollama**. The key stays saved, so Scene 5 only has to change the model.
   - Click **Reset demo changes**, so the mobile is unverified again.
   - Click **Back**.
5. **Clear the last answer:** close the side panel and open it again. The panel keeps the last answer in memory while it stays open.
6. **Check the screen:** the panel shows **Matched: patient T1-PAT-0003 · Linked**, and under **NEXT STEPS (AI)** the button **Suggest next steps** with *Ollama · llama3.2:3b* below it.
7. **Have these ready** in other tabs or windows, for Scenes 6 and 8:
   - [requirements.md#results](requirements.md#results), rendered (on GitHub, or in the editor's Markdown preview);
   - the editor open at `src/llm/run.ts` *(optional)*.
8. **Clean screen:**
   - Zoom the browser to 110–125%, so the panel's grey JSON box is readable on video.
   - Hide the bookmarks bar and close unrelated tabs.
   - **Never show DevTools' Headers tab while Gemini is chosen:** it shows your API key.

### A3. Resetting between takes

- **Settings → Reset demo changes** puts the mobile back to unverified (needed after Scene 7).
- Set **Model** back to **Ollama**.
- Close and reopen the side panel to clear the last answer.

---

## Part B: Voiceover script

### Scene 1: What this is (≈ 30 s)

**On screen:** the DemoEMR patient page, with the Records Sidebar open beside it.

**Say:**
> This is the Records Sidebar. It's a Chrome extension that sits next to a clinic's existing records software and shows the patient's privacy status under India's DPDP Act: notice, consent, verified mobile, open requests.
>
> For this assignment I added **Next steps**. A model reads the patient's status and answers in JSON: what's missing or late, and the one thing the front desk should do now. The answer streams into the panel as it arrives. It's checked against a schema, sent back once if it fails, and then compared with a rule-based answer.

### Scene 2: What the model is sent (≈ 30 s)

**On screen:** point at the line under **Suggest next steps**: *"Sent: notice, mobile, consent and request status only, no name or number."*

**Say:**
> First, what leaves the browser. The model gets a reduced copy of the status: whether the notice is current, whether the mobile is verified, each optional purpose and its state, and any open requests with days left. No name, no phone number, no IDs. None of those is needed to decide the next step.
>
> And this only works with demo data. If the sidebar is connected to a real clinic app, the button isn't there. Sending real patient data to a hosted model would make the provider a processor under the DPDP Act.

### Scene 3: Streaming, with a local model (≈ 60 s)

**On screen:** click **Suggest next steps**. The status reads **Waiting for the model…** (about 10–15 s with the model warm). Then **Receiving…**, and the JSON grows in the grey box for about 30 s.

**Say** (while it waits):
> I'll start with Llama 3.2, three billion parameters, running in Ollama on this laptop's CPU. It's slow, which makes the streaming easy to see.
>
> The request goes to Ollama's chat endpoint with streaming on, and with the JSON Schema passed as the output format, so Ollama constrains what the model can write.

**Say** (once the JSON starts to appear):
> There it is. Each piece is appended to the box as soon as it arrives. Ollama sends one JSON line per piece, and the sidebar reads them off the response stream. You can see the shape of the answer: a summary, a list of issues, each with a code and a severity, and the next action.

### Scene 4: The checked result (≈ 45 s)

**On screen:** the grey box is replaced by the result card. Point, in order, at the summary, **Next:**, the issue badges, the **Differs from the rules** badge, and the meta line at the bottom.

**Say:**
> When the stream ends, the whole reply is parsed and validated against the schema. Then the card replaces the raw text: a summary, the next action, and a badge per issue.
>
> The meta line says *valid JSON on the first try*. But look at the amber badge: **Differs from the rules**. The rules say *verify the mobile number*. Llama listed nearly every issue code and suggested dealing with an open request, and this patient has none.
>
> That's the main finding of the assignment. A schema guarantees the shape of the answer, not that it's right. In the benchmark this model gave valid JSON twenty times out of twenty, and the right answer zero times.

*If Llama happens to get it right this time, say instead:* "This time it matches. In the benchmark it was right zero times out of twenty, so this is luck rather than the rule."

### Scene 5: Same patient, Gemini (≈ 45 s)

**On screen:**
1. Click **Settings**, change **Model** to **Gemini (Google, your API key)**, and click **Back**. The card still shows Llama's answer, labelled *Ollama · llama3.2:3b*.
2. Click **Suggest next steps**. The JSON flashes through in about 1–2 s.
3. The card shows **Next: Verify the mobile number** and **Matches the rules**.

**Say:**
> Now Gemini 2.5 Flash, same patient, same prompt, same schema. Gemini streams server-sent events. Here the schema goes in as the response schema.
>
> It's too quick to watch: first text in about a second and a half, done in under two. And it agrees with the rules: two issues, the mobile isn't verified and a purpose was never asked, and the next step is to verify the mobile. That comes first because the rules rank it above recording a choice.

### Scene 6: Validate, then retry once (≈ 45 s)

**On screen:** the results table in [requirements.md](requirements.md#results), then the benchmark log [results/2026-12-14-14-28-schema.md](results/2026-12-14-14-28-schema.md), row *t03 … pass (after retry)*. *(Optional:* the editor at `runNextSteps` in `src/llm/run.ts`.)

**Say:**
> The retry can't be shown on demand, because it only happens when the model gets the format wrong. But it happened in the benchmark, on this very patient.
>
> Gemini's first reply listed *purpose never asked* twice. The schema allows that; my validator doesn't. So the reply went back to the model once, with the exact error: *"appears more than once; list each code once"*. The second reply was correct.
>
> Two other first replies were cut off mid-JSON, and the retry fixed both. If the second reply fails too, the panel shows the errors and stops. There's no third try.
>
> In the panel, a retry shows up as a note with the errors, the box clears, and the status says *Receiving the retry*.

### Scene 7: Change the patient, the answer changes (≈ 50 s, *optional*)

**On screen:**
1. In the panel's **CONTACT** section, click **Verify mobile**. The demo shows the code; type it and click **Confirm**.
2. Scroll back up and click **Suggest next steps** (Gemini).
3. The answer is now **Next: Ask the patient and record their choice**, with **Matches the rules**.

**Say:**
> The answer comes from the live status, not a canned example. I'll verify this patient's mobile. In the demo the one-time code is shown on screen.
>
> Ask again. The mobile issue is gone, and the next action moves down the list: ask the patient about the purposes that were never asked, and record their choice.

### Scene 8: The results (≈ 40 s)

**On screen:** the results table in [requirements.md](requirements.md#results).

**Say:**
> Both models ran the same twenty synthetic patients, chosen so that every issue code and every action appears at least once.
>
> Gemini 2.5 Flash: 18 out of 20 correct, valid JSON after the retry on all 20, about 1.6 seconds each, and free on the free tier. It would cost about one cent for all twenty at list price.
>
> Llama 3.2 3B: valid JSON every time, correct none of the time, and about 34 seconds each on this CPU.
>
> Gemini's two misses were reasoning, not format. One said "nothing to do" when purposes were never asked. The other flagged a purpose that's blocked for children, which the prompt says to leave out.

### Scene 9: The raw stream in DevTools (≈ 40 s, *optional*, **Ollama only**)

**On screen:**
1. Switch **Model** back to **Ollama** in Settings.
2. Right-click inside the panel → **Inspect** → **Network**.
3. Click **Suggest next steps**, then click the `chat` request and open **Response**.

**Say:**
> For the curious, this is what actually comes over the wire: one JSON object per line, each carrying a few characters of the answer, and a final line with the token counts.

⚠ Don't do this scene with Gemini selected: the request's Headers tab shows the API key.

### Scene 10: Close (≈ 20 s)

**On screen:** the panel with Gemini's checked answer.

**Say:**
> To sum up: streaming from two providers, a written schema, validation on every reply, one retry with the error, and a check against rules, so a reply that's well-formed but wrong is visible as wrong.
>
> It runs on demo data only. Using it with real patients would first need the provider set up as a processor, or a local model good enough to trust, and this 3B one isn't.

---

## Part C: If something goes wrong mid-demo

| What happens | What to do on camera |
|---|---|
| **Suggest next steps** isn't there | **Settings → Data source** is on *Clinic app*. Switch it to *Demo data (fictional)*. If the section is missing entirely, **Model** is *Off*. |
| Ollama waits more than ~30 s with no text | The model was cold. Keep talking (Scene 3's second paragraph covers it), or cut, then warm it up (A2 step 2) and retake. |
| *"Ollama refused this extension…"* | Ollama's origins aren't set. Cut, see [demo-streaming.md §1.2](demo-streaming.md#12-let-ollama-answer-the-extension), and retake. |
| *"Can't reach Ollama…"* | Ollama stopped. Cut, check `ollama list`, and retake. |
| *"Gemini answered 429"* or *"…503"* | Free-tier limit or busy. Say "the free tier is rate-limited; I'll try again in a moment", wait about a minute, and press the button again. |
| *"Gemini answered 400"* or *"…403"* | The key or the model name is wrong. Cut and fix it in Settings. |
| A retry happens live (**Receiving the retry…**) | Good luck: narrate Scene 6 over it, then skip Scene 6. |
| The card shows the other model's answer | The panel shows the last answer until you ask again. Click **Suggest next steps**. |
| Scene 7: the mobile is already verified | Not reset after a previous take. Skip Scene 7, and **Reset demo changes** before the next take. |
| The panel says *"Open a patient's page in DemoEMR."* | The tab isn't the patient page. Go back to `/t1/patients/SFC10003`. |
