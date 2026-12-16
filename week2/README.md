# Week 2: Records Sidebar "Next steps" with Gemini and Llama

The brief, the decisions and the schema are in [requirements.md](requirements.md). This page covers what was built and how to run it.

## What was built

All of it is in [`src/apps/ext-records-sidebar`](../../../src/apps/ext-records-sidebar).

| Part | File |
|---|---|
| What the model is sent (no name, mobile or IDs) | [`src/llm/input.ts`](../../../src/apps/ext-records-sidebar/src/llm/input.ts) |
| Output schema, JSON Schema and validator | [`src/llm/schema.ts`](../../../src/apps/ext-records-sidebar/src/llm/schema.ts) |
| Prompt, and the retry message with the errors | [`src/llm/prompt.ts`](../../../src/apps/ext-records-sidebar/src/llm/prompt.ts) |
| Streaming calls: Gemini (server-sent events), Ollama (NDJSON) | [`src/llm/providers.ts`](../../../src/apps/ext-records-sidebar/src/llm/providers.ts) |
| Stream, validate, retry once | [`src/llm/run.ts`](../../../src/apps/ext-records-sidebar/src/llm/run.ts) |
| Expected answers and scoring | [`src/llm/rules.ts`](../../../src/apps/ext-records-sidebar/src/llm/rules.ts) |
| Panel section and Settings | [`src/panel/next-steps.ts`](../../../src/apps/ext-records-sidebar/src/panel/next-steps.ts), [`entrypoints/sidepanel/main.ts`](../../../src/apps/ext-records-sidebar/entrypoints/sidepanel/main.ts) |
| Task set generator | [`scripts/make-tasks.ts`](../../../src/apps/ext-records-sidebar/scripts/make-tasks.ts) → [`tasks/tasks.json`](tasks/tasks.json) |
| Benchmark | [`scripts/bench.ts`](../../../src/apps/ext-records-sidebar/scripts/bench.ts) → [`results/`](results/) |
| Tests | [`test/llm.test.ts`](../../../src/apps/ext-records-sidebar/test/llm.test.ts) |

The panel and the benchmark share the same prompt, schema, validator and retry code, so the benchmark measures what the extension does.

## Running it

All commands run from `src/apps/ext-records-sidebar`.

**Tests**

```bash
npx vitest run
```

**Benchmark.** Put your key in the root `.env` (`GEMINI_API_KEY=`). The script reads only the `GEMINI_*` lines from that file.

```bash
npx tsx scripts/bench.ts                           # both models, native structured output
npx tsx scripts/bench.ts --models ollama           # Llama only
npx tsx scripts/bench.ts --structured prompt-only  # schema in the prompt only
```

The Gemini free tier allows only a few requests a minute, so the script waits 7 s between Gemini calls. If Gemini answers 429 (rate limit) or 503 (busy), it waits and calls again. That wait isn't the validation retry, and it isn't counted as one.

**In Chrome**

Detailed steps for the streaming demo, with screenshots and fixes for common problems: [demo-streaming.md](demo-streaming.md). A scene-by-scene voiceover script for recording it: [demo-script.md](demo-script.md). In short:

1. Build the extension: `npx wxt build`. Then load `.output/chrome-mv3` as an unpacked extension at `chrome://extensions`.
2. Start the demo records app from `src`: `npm run demo:records`. Then open `http://127.0.0.1:8766/t1/patients/SFC10001`.
3. Open the sidebar and choose **Try it with demo data**.
4. In **Settings → Next steps (AI)**, pick Gemini and paste your key, or pick Ollama. Chrome then asks for access to that model's address.
5. Back on the patient, press **Suggest next steps**. The JSON streams into the panel. The checked result follows, with a badge that says whether it matches the rules.

**Ollama in the browser.** Ollama refuses requests from extensions unless it is told to allow them; this machine's Ollama answers 403. It runs as a snap here:

```bash
sudo snap set ollama origins='*://localhost,chrome-extension://*'   # keeps the snap's default and adds extensions
sudo snap restart ollama
```

Without the snap, start it with `OLLAMA_ORIGINS='chrome-extension://*' ollama serve`. The benchmark script doesn't need this, because Node sends no browser origin.

## Results

The benchmark table is in [requirements.md](requirements.md#results). The full logs, including every raw reply, are in [`results/`](results/).
