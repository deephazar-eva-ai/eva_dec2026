# Demo: streaming JSON in the Records Sidebar

How to see the **Next steps (AI)** reply stream into the Records Sidebar in Chrome, chunk by chunk, followed by the checked result. Tried on 15 Dec 2026 with Ollama (`llama3.2:3b`) on this laptop. The screenshots below are from that run.

What happens when you press **Suggest next steps**:

1. The panel builds a reduced copy of the patient's status (no name, mobile or IDs) and sends it to the model with the JSON schema.
2. The reply streams into a grey box as raw JSON, piece by piece. Gemini sends server-sent events, Ollama sends NDJSON.
3. When the reply ends, it is validated against the schema. If it fails, it is sent back **once** with the errors.
4. The grey box is replaced by the result card. A badge says whether the answer matches the rules.

| Model | Best for | What you'll see |
|---|---|---|
| **Ollama, `llama3.2:3b`** | **Seeing the streaming.** It is slow on this CPU, so the JSON visibly grows. | ~14 s of "Waiting for the model…", then ~30 s of JSON arriving, then the result. The answer is usually **wrong** ("Differs from the rules"), as in the benchmark. |
| **Gemini 2.5 Flash** | A correct answer | First text in ~1.5 s and done in ~2 s: the streaming shows only as a brief flash. The answer usually matches the rules. |

For the demo or a recording, run Ollama first to show the streaming, then Gemini to show a correct answer.

---

## 1. One-time setup

### 1.1 Things you need

- Google Chrome.
- The repo's packages installed: `cd src && npm install` (once).
- At least one model:
  - **Ollama** running, with the model pulled: `ollama pull llama3.2:3b`. `llama3.1:8b` is also pulled here; it is slower still.
  - **Gemini**: your own API key from https://aistudio.google.com/apikey. The one in the root `.env` (`GEMINI_API_KEY`) works.

### 1.2 Let Ollama answer the extension

Ollama refuses requests from Chrome extensions unless told otherwise. Check:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Origin: chrome-extension://test" http://localhost:11434/api/tags
```

- `200`: fine, go on. (This laptop answered 200 on 15 Dec.)
- `403`: allow extensions, then check again:
  ```bash
  sudo snap set ollama origins='*://localhost,chrome-extension://*'
  sudo snap restart ollama
  ```
  Without the snap: `OLLAMA_ORIGINS='chrome-extension://*' ollama serve`.

### 1.3 Build and load the extension

```bash
cd src/apps/ext-records-sidebar
npx wxt build
```

This writes `src/apps/ext-records-sidebar/.output/chrome-mv3`.

1. Open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `.output/chrome-mv3` folder.
   *Already loaded?* Click the **reload** arrow on the Records Sidebar card instead. Do this after every build.
4. Pin it: puzzle-piece icon in the toolbar → pin **Records Sidebar (DPDP)**.

---

## 2. Start the demo records app

In a terminal you keep open:

```bash
cd src
npm run demo:records
```

This starts **DemoEMR**, a fictional records app, on http://127.0.0.1:8766. Every patient there is made up. Leave it running. If port 8766 is busy, an older copy is still running: stop it first.

---

## 3. Open a patient and the sidebar

1. In Chrome, open **http://127.0.0.1:8766/t1/patients/SFC10003**.
   Why this patient: the rules expect two issues (mobile not verified, a purpose never asked) and the action **Verify the mobile number**. That gives the model something to reason about.
2. Click the **Records Sidebar** icon. The side panel opens on the right.
3. **First time only:** the panel offers a choice. Click **Try it with demo data**. The extension's built-in demo data is used; no clinic app or database is needed.
   **Used the sidebar with the clinic app before?** It stays in clinic-app mode, and **Suggest next steps** won't appear, because clinic-app patient data is never sent to a model. Click **Settings**, set **Data source** to **Demo data (fictional)**, then click **Back**.
4. **First time only:** the panel says the sidebar needs access to DemoEMR. Click **Allow access to DemoEMR (fictional test app)**, then **Allow** in Chrome's prompt.
5. The panel shows **Matched: patient T1-PAT-0003 · Linked**, with the notice, contact, purposes and requests below.

---

## 4. Choose the model

1. Click **Settings** (top right of the panel).
2. Scroll to **Next steps (AI)** → **Model**:

   **Ollama:**
   - Choose **Ollama (a model on this computer)**.
   - Chrome asks to let the extension access `localhost`: click **Allow**.
   - Leave **Ollama address** `http://localhost:11434` and **Ollama model** `llama3.2:3b`.

   **Gemini:**
   - Choose **Gemini (Google, your API key)**.
   - Chrome asks to let the extension access `generativelanguage.googleapis.com`: click **Allow**.
   - Paste the key into **Gemini API key**, then press **Tab** (or click outside the field). Fields save when you leave them.
   - Leave **Gemini model** at `gemini-2.5-flash`.
3. Click **Back** (top right).

The key is kept in this browser's extension storage only and is sent only to Google. Switching model later works the same way.

---

## 5. Run it and watch the stream

1. In the panel, find **NEXT STEPS (AI)**, just under the patient card.
   The line under the button says which model is used and what is sent: *"Sent: notice, mobile, consent and request status only, no name or number."*
2. Click **Suggest next steps**. The button greys out while the model works.
3. Watch the box under the button:

   | Status line | What's happening |
   |---|---|
   | **Waiting for the model…** | Request sent, nothing back yet. With Ollama on this CPU: ~14 s. |
   | **Receiving…** | Chunks are arriving. The JSON grows in the grey box: `{"summary": …, "issues": [ … ], "nextAction": { … }}`. |
   | **Receiving the retry…** (only sometimes) | The first reply failed validation. A red-edged note lists the errors, and the box restarts with the second attempt. |

   ![JSON streaming into the panel](screenshots/ollama-streaming.png)

4. When the reply ends, the grey box is replaced by the **result card**:
   - the **summary**, in plain words for the desk;
   - **Next:** the one action to take, with the model's reason;
   - one coloured badge per **issue** (red = urgent, amber = soon, grey = info);
   - the **check badge**:
     - **Matches the rules**: the issues and the action equal what `src/llm/rules.ts` expects;
     - **Differs from the rules**: it says what the rules expect, and which issues were missed or wrongly added;
   - a **meta line**: model · *valid JSON on the first try* / *valid after one retry* · first text · total · tokens.

   ![The checked result](screenshots/ollama-result.png)

   In the 15 Dec run, Llama listed nearly every issue code and chose "Deal with the open request", for a patient with no open request. That is the 0% from the benchmark: the JSON was valid, the content was wrong. Gemini on the same patient should say **Next: Verify the mobile number** with **Matches the rules**.

---

## 6. Optional extras for the demo

**Change the patient, and the answer changes.**
1. In the panel's **CONTACT** section, click **Verify mobile**. The demo shows the code on screen (**Demo code: …**). Enter it and click **Confirm**.
2. Click **Suggest next steps** again. Mobile is now verified, so the rules expect **Ask the patient and record their choice** (a purpose never asked).
3. To undo: **Settings → Reset demo changes**.

**Other patients to try** (same clinic, so just change the address):

| Address | The rules expect |
|---|---|
| `/t1/patients/SFC10001` | Record choice (a purpose never asked) |
| `/t1/patients/SFC10003` | Verify the mobile (two issues) |
| `/t1/patients/SFC10005` | Nothing to do: a good check that the model doesn't invent issues |

For other clinics, change **Settings → Demo clinic** first (each clinic has its own record numbers, shown in the list). For example, `LSC10047` is in **Little Steps Children's Clinic** (`/t4/patients/LSC10047`, expects *Verify the guardian*), and `DRC10054` is in **Dr. Rao's Clinic** (`/t5/patients/DRC10054`, expects *Send the notice*).

**See the raw stream in DevTools.**
1. Right-click inside the side panel → **Inspect**.
2. **Network** tab, then click **Suggest next steps**.
3. Click the request: `api/chat` for Ollama, or `…:streamGenerateContent?alt=sse` for Gemini. The response shows the NDJSON lines or the `data:` events as they came.

   ⚠ For Gemini, the **Headers** tab shows your key (`x-goog-api-key`). Don't record or share that tab.

**Answer kept per patient.** The last answer stays on screen while the panel shows the same patient, in memory only. Nothing is saved.

---

## 7. If something goes wrong

| What you see | Fix |
|---|---|
| No **Next steps (AI)** section | **Settings → Next steps (AI) → Model** is **Off**. Choose a model. |
| *"Only available with demo data…"* | The panel is in clinic-app mode. **Settings → Data source → Demo data (fictional)**. By design, patient data from the clinic app is never sent to a model. |
| *"Add your Gemini API key in Settings to use this."* | The key field is empty, or wasn't saved. Paste it again and press **Tab**. |
| *"The sidebar needs access to … to ask the model."* | You clicked **Deny** in Chrome's prompt. Click **Suggest next steps** again and choose **Allow**. |
| *"Ollama refused this extension…"* (403) | Ollama refuses extensions. See §1.2. |
| *"Can't reach Ollama at http://localhost:11434…"* | Ollama isn't running: `ollama list` should answer. |
| *"Ollama answered 404: model … not found"* | The model isn't pulled: `ollama pull llama3.2:3b`. |
| *"Gemini answered 429"* or *"…503"* | Rate limit or busy (free tier). Wait a minute and press the button again. The panel doesn't wait and repeat the call itself; only the benchmark script does. |
| *"Gemini answered 400"* or *"…403"* | The key is wrong, or the model name is. Check both in Settings. |
| *"Open a patient's page in DemoEMR."* | The tab isn't a patient page. Open `/t1/patients/SFC10003`. |
| *"…belongs to another demo clinic"* | The record number is from another clinic. Change **Settings → Demo clinic**. |
| Panel unchanged after a rebuild | Reload the extension at `chrome://extensions`, then close and reopen the side panel. |

---

## 8. For the submission

- **Screenshots:** the two in [`screenshots/`](screenshots/) are from an automated Chrome run (Ollama, `SFC10003`). Take your own with Gemini the same way: one while the status says **Receiving…**, one of the result.
- **A short screen recording** shows the streaming best: use Ollama, start recording, click **Suggest next steps**, and stop once the result card appears (~45 s). Keep the DevTools **Headers** tab out of the recording if Gemini is used.
- Where the code is: [README.md](README.md#what-was-built). The results table: [requirements.md](requirements.md#results).
