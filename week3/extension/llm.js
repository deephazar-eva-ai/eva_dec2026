// One LLM call: Gemini's generateContent with function calling. The agent loop (agent.js)
// calls this again and again, each time with the whole conversation so far.
//
// Returns { content, text, thoughts, calls, usage }:
//   content  — the model's turn exactly as Gemini returned it, to append to the history
//              (it can carry thought signatures that Gemini wants back unchanged);
//   text     — what the model wrote; thoughts — its thought summaries;
//   calls    — the tool calls it asked for: [{ id, name, args }].

export function geminiLLM({ apiKey, model = 'gemini-2.5-flash', fetchImpl = fetch, wait = (ms) => new Promise((r) => setTimeout(r, ms)) }) {
  if (!apiKey) throw new Error('No Gemini API key. Add yours in Settings (get one at https://aistudio.google.com/apikey).');
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`;

  return async function callLLM({ system, contents, tools }) {
    const body = JSON.stringify({
      systemInstruction: { parts: [{ text: system }] },
      contents,
      tools: [{ functionDeclarations: tools }],
      generationConfig: { temperature: 0, thinkingConfig: { includeThoughts: true } },
    });
    // The free tier answers 429 (rate limit) or 503 (busy) at times: wait and send the same request again.
    for (let attempt = 1; ; attempt++) {
      const res = await fetchImpl(url, { method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': apiKey }, body });
      if ((res.status === 429 || res.status === 503) && attempt < 4) {
        await wait(attempt * 8000);
        continue;
      }
      const json = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(`Gemini answered HTTP ${res.status}: ${json.error?.message ?? 'no details'}`);
      const cand = json.candidates?.[0];
      const content = cand?.content ?? { role: 'model', parts: [] };
      if (!content.parts) content.parts = [];
      if (!content.role) content.role = 'model';
      const parts = content.parts;
      const text = parts.filter((p) => p.text && !p.thought).map((p) => p.text).join('').trim();
      const thoughts = parts.filter((p) => p.text && p.thought).map((p) => p.text.trim());
      const calls = parts.filter((p) => p.functionCall).map((p) => ({ id: p.functionCall.id, name: p.functionCall.name, args: p.functionCall.args ?? {} }));
      return { content, text, thoughts, calls, finishReason: cand?.finishReason, usage: json.usageMetadata };
    }
  };
}

/** The history entry that carries tool results back to Gemini. */
export function toolResultsTurn(results) {
  return {
    role: 'user',
    parts: results.map(({ call, result }) => ({ functionResponse: { ...(call.id && { id: call.id }), name: call.name, response: result } })),
  };
}
