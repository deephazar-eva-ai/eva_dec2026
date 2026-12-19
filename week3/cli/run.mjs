// Runs the same agent as the extension (same loop, tools and LLM call) from the command line,
// and saves the log. Only the Chrome parts differ: the clinic API is fetched directly with a
// session cookie, and save_report writes to logs/reports/.
//
//   GEMINI_API_KEY=... node cli/run.mjs --log example-1 "First question" ["Follow-up question" ...]
//
// Options:
//   --clinic URL     the clinic app (default http://127.0.0.1:8795, the demo clinic)
//   --signed-out     don't sign in to the demo clinic (to show the error handling)
//   --log NAME       save logs/NAME.md and logs/NAME.json
//   --model NAME     Gemini model (default GEMINI_MODEL or gemini-2.5-flash)

import { writeFile, mkdir } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runAgent, stepsToMarkdown } from '../extension/agent.js';
import { geminiLLM } from '../extension/llm.js';
import { ToolError } from '../extension/tools.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(name);
  if (i === -1) return fallback;
  const [, v] = args.splice(i, 2);
  return v;
};
const flag = (name) => {
  const i = args.indexOf(name);
  if (i !== -1) args.splice(i, 1);
  return i !== -1;
};

const clinic = opt('--clinic', 'http://127.0.0.1:8795').replace(/\/+$/, '');
const logName = opt('--log', null);
const model = opt('--model', process.env.GEMINI_MODEL || 'gemini-2.5-flash');
const signedOut = flag('--signed-out');
const questions = args;
if (!questions.length) {
  console.error('Give at least one question.');
  process.exit(2);
}

// Sign in to the demo clinic the way the browser does, and keep the session cookie.
let sessionCookie = '';
if (!signedOut) {
  const r = await fetch(`${clinic}/signin`, { method: 'POST', redirect: 'manual' });
  sessionCookie = (r.headers.get('set-cookie') ?? '').split(';')[0];
}

const env = {
  now: () => new Date(),
  async clinicGet(path) {
    try {
      const r = await fetch(clinic + path, { headers: { accept: 'application/json', cookie: sessionCookie } });
      return { status: r.status, body: await r.text() };
    } catch {
      throw new ToolError(`The clinic app at ${clinic} didn't answer. Ask the user to check that it is running.`);
    }
  },
  async saveReport(filename, markdown) {
    await mkdir(join(root, 'logs/reports'), { recursive: true });
    await writeFile(join(root, 'logs/reports', filename), markdown);
    return `logs/reports/${filename}`;
  },
};

const steps = [];
const onStep = (s) => {
  steps.push({ ...s, at: new Date().toISOString() });
  const show = { question: '🧑', llm_call: '──', thought: '💭', reasoning: '🤖', tool_call: '🔧', tool_result: '📦', answer: '✅', stopped: '⚠️' }[s.kind];
  const body =
    s.kind === 'llm_call' ? `LLM call ${s.n} (history: ${s.historyItems} items)` :
    s.kind === 'tool_call' ? `${s.name} ${JSON.stringify(s.args)}` :
    s.kind === 'tool_result' ? `${s.name} → ${JSON.stringify(s.result).slice(0, 300)}` : s.text;
  console.log(`${show} ${body}\n`);
};

const llm = geminiLLM({ apiKey: process.env.GEMINI_API_KEY, model });
const contents = [];
for (const question of questions) await runAgent({ question, contents, llm, env, onStep });

if (logName) {
  await mkdir(join(root, 'logs'), { recursive: true });
  const meta = { title: `Log: ${logName}`, model, at: new Date().toString(), clinic: `${clinic}${signedOut ? ' (not signed in)' : ''}` };
  await writeFile(join(root, 'logs', `${logName}.md`), stepsToMarkdown(steps, meta));
  await writeFile(join(root, 'logs', `${logName}.json`), JSON.stringify({ ...meta, steps, contents }, null, 2) + '\n');
  console.log(`Saved logs/${logName}.md and logs/${logName}.json`);
}
