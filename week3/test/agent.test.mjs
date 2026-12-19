// The loop with a scripted LLM: every call gets the whole history, tool results go back, and it stops.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { runAgent } from '../extension/agent.js';
import { geminiLLM } from '../extension/llm.js';

const env = { now: () => new Date('2026-12-19T06:00:00Z'), clinicGet: async () => ({ status: 401, body: '{}' }), saveReport: async () => '' };

function scripted(replies) {
  const seen = [];
  const llm = async ({ contents }) => {
    seen.push(structuredClone(contents));
    const r = replies.shift();
    return { content: { role: 'model', parts: r.parts }, text: r.text ?? '', thoughts: [], calls: r.calls ?? [] };
  };
  return { llm, seen };
}

test('the loop sends the whole history on every call, across questions', async () => {
  const call = { name: 'deadline_calculator', args: { rule: 'cert_in_6h', start: '2026-12-19T09:40:00+05:30' } };
  const { llm, seen } = scripted([
    { text: 'Checking the CERT-In deadline.', calls: [call], parts: [{ text: 'Checking the CERT-In deadline.' }, { functionCall: call }] },
    { text: 'Due at 15:40 IST.', parts: [{ text: 'Due at 15:40 IST.' }] },
    { text: 'Still 15:40.', parts: [{ text: 'Still 15:40.' }] },
  ]);
  const contents = [];
  const steps = [];
  const r1 = await runAgent({ question: 'When is CERT-In due?', contents, llm, env, onStep: (s) => steps.push(s) });
  assert.equal(r1.answer, 'Due at 15:40 IST.');
  assert.equal(seen[0].length, 1); // question 1
  assert.equal(seen[1].length, 3); // question 1, LLM reply with tool call, tool result
  assert.equal(seen[1][2].parts[0].functionResponse.response.data.due, '2026-12-19T15:40:00+05:30');
  await runAgent({ question: 'And again?', contents, llm, env });
  assert.equal(seen[2].length, 5); // … the first answer, question 2
  assert.deepEqual(steps.map((s) => s.kind), ['question', 'llm_call', 'reasoning', 'tool_call', 'tool_result', 'llm_call', 'answer']);
});

test('a tool error goes back to the LLM instead of stopping the loop', async () => {
  const call = { name: 'get_readiness_gaps', args: { only_gaps: true } };
  const { llm, seen } = scripted([
    { calls: [call], parts: [{ functionCall: call }] },
    { text: 'Please sign in.', parts: [{ text: 'Please sign in.' }] },
  ]);
  const r = await runAgent({ question: 'Gaps?', contents: [], llm, env });
  assert.equal(r.answer, 'Please sign in.');
  assert.match(seen[1][2].parts[0].functionResponse.response.error, /Not signed in/);
});

test('the loop stops after the maximum number of calls', async () => {
  const call = { name: 'nope', args: {} };
  const llm = async () => ({ content: { role: 'model', parts: [{ functionCall: call }] }, text: '', thoughts: [], calls: [call] });
  const r = await runAgent({ question: 'Loop forever', contents: [], llm, env, maxCalls: 3 });
  assert.equal(r.llmCalls, 3);
  assert.match(r.answer, /Stopped after 3/);
});

test('Gemini request and reply handling', async () => {
  let sent;
  const fetchImpl = async (url, init) => {
    sent = { url, init: { ...init, body: JSON.parse(init.body) } };
    return new Response(JSON.stringify({ candidates: [{ content: { role: 'model', parts: [{ text: 'plan', thought: true }, { text: 'Checking.' }, { functionCall: { name: 'x', args: { a: 1 } }, thoughtSignature: 'sig' }] } }] }));
  };
  const llm = geminiLLM({ apiKey: 'k', model: 'm', fetchImpl });
  const r = await llm({ system: 'sys', contents: [{ role: 'user', parts: [{ text: 'q' }] }], tools: [{ name: 'x' }] });
  assert.match(sent.url, /models\/m:generateContent$/);
  assert.equal(sent.init.headers['x-goog-api-key'], 'k');
  assert.equal(sent.init.body.tools[0].functionDeclarations[0].name, 'x');
  assert.deepEqual([r.text, r.thoughts, r.calls], ['Checking.', ['plan'], [{ id: undefined, name: 'x', args: { a: 1 } }]]);
  assert.equal(r.content.parts[2].thoughtSignature, 'sig'); // kept for the next call
});

test('Gemini: busy answers are retried, other errors explained', async () => {
  let n = 0;
  const busy = async () => (++n < 3 ? new Response('{}', { status: 503 }) : new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: 'ok' }] } }] })));
  const r = await geminiLLM({ apiKey: 'k', fetchImpl: busy, wait: async () => {} })({ system: '', contents: [], tools: [] });
  assert.equal(r.text, 'ok');
  const bad = async () => new Response(JSON.stringify({ error: { message: 'API key not valid' } }), { status: 400 });
  await assert.rejects(geminiLLM({ apiKey: 'k', fetchImpl: bad })({ system: '', contents: [], tools: [] }), /HTTP 400: API key not valid/);
  assert.throws(() => geminiLLM({ apiKey: '' }), /No Gemini API key/);
});
