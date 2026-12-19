// The agent loop. The LLM is called again and again; every call carries the whole
// conversation so far: question 1, the LLM's reply, its tool calls, their results,
// question 2, … Each step is reported through onStep so the panel can show the
// reasoning chain, and so the log can be saved.

import { TOOLS, runTool } from './tools.js';
import { toolResultsTurn } from './llm.js';
import { toIst, istText } from './rules.js';

export const MAX_LLM_CALLS = 10;

export function systemPrompt(now) {
  return [
    "You are the clinic's DPDP compliance assistant. You help a small Indian clinic's owner or privacy contact check where the clinic stands under India's Digital Personal Data Protection Act and Rules.",
    `It is now ${istText(now)} (${toIst(now)}). Use Indian time (IST, +05:30) for every date and time.`,
    'Use the tools for anything about this clinic: never invent clinic data.',
    'Never work out a date or a number of hours yourself. For a deadline the user tells you about, use deadline_calculator. list_open_deadlines already gives each due time and the hours left: use those as they are, without calculating them again.',
    'Before each tool call, say in one short sentence what you are about to check and why.',
    'If a tool returns an error, follow what it says: tell the user what to do; do not guess the missing data.',
    'Never ask for, repeat or guess patient names or other patient details: refer to requests and incidents by their numbers.',
    'Keep the final answer short and practical: lists or a small table, with the next action first.',
  ].join('\n');
}

/**
 * Runs one question to its final answer.
 * contents: the conversation so far (Gemini format); it grows in place, so a follow-up question carries everything before it.
 */
export async function runAgent({ question, contents, llm, env, onStep = () => {}, maxCalls = MAX_LLM_CALLS }) {
  const system = systemPrompt(env.now());
  contents.push({ role: 'user', parts: [{ text: question }] });
  onStep({ kind: 'question', text: question });

  for (let n = 1; n <= maxCalls; n++) {
    onStep({ kind: 'llm_call', n, historyItems: contents.length });
    const reply = await llm({ system, contents, tools: TOOLS });
    contents.push(reply.content);
    for (const t of reply.thoughts) onStep({ kind: 'thought', n, text: t });

    if (reply.calls.length === 0) {
      const answer = reply.text || `(The model gave no answer${reply.finishReason ? `: ${reply.finishReason}` : ''}.)`;
      onStep({ kind: 'answer', n, text: answer, usage: reply.usage });
      return { answer, llmCalls: n };
    }
    if (reply.text) onStep({ kind: 'reasoning', n, text: reply.text });

    const results = [];
    for (const call of reply.calls) {
      onStep({ kind: 'tool_call', n, name: call.name, args: call.args });
      const result = await runTool(call.name, call.args, env);
      onStep({ kind: 'tool_result', n, name: call.name, result });
      results.push({ call, result });
    }
    contents.push(toolResultsTurn(results));
  }

  const answer = `Stopped after ${maxCalls} LLM calls without a final answer. Try a narrower question.`;
  onStep({ kind: 'stopped', text: answer });
  return { answer, llmCalls: maxCalls };
}

/** The steps of one or more runs as a Markdown log: every question, reasoning step, tool call and result. */
export function stepsToMarkdown(steps, meta = {}) {
  const out = [];
  if (meta.title) out.push(`# ${meta.title}`, '');
  if (meta.model) out.push(`Model: \`${meta.model}\`  `);
  if (meta.at) out.push(`Run at: ${meta.at}  `);
  if (meta.clinic) out.push(`Clinic app: ${meta.clinic}`);
  out.push('');
  const json = (v) => '```json\n' + JSON.stringify(v, null, 2) + '\n```';
  for (const s of steps) {
    if (s.kind === 'question') out.push(`## 🧑 Question`, '', s.text, '');
    else if (s.kind === 'llm_call') out.push(`### LLM call ${s.n} (sent the whole history: ${s.historyItems} ${s.historyItems === 1 ? 'item' : 'items'})`, '');
    else if (s.kind === 'thought') out.push(`💭 **Thinking:** ${s.text.replace(/\n+/g, ' ')}`, '');
    else if (s.kind === 'reasoning') out.push(`🤖 **LLM:** ${s.text}`, '');
    else if (s.kind === 'tool_call') out.push(`🔧 **Tool call:** \`${s.name}\``, '', json(s.args), '');
    else if (s.kind === 'tool_result') out.push(`📦 **Tool result** (\`${s.name}\`, ${s.result.ok ? 'ok' : 'error'})`, '', json(s.result), '');
    else if (s.kind === 'answer') out.push(`### ✅ Final answer`, '', s.text, '');
    else if (s.kind === 'stopped' || s.kind === 'error') out.push(`### ⚠️ ${s.text}`, '');
  }
  return out.join('\n');
}
