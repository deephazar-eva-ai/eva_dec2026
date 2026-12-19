// The side panel: settings, the chat, and the reasoning chain. The agent runs here.

import { runAgent, stepsToMarkdown } from './agent.js';
import { geminiLLM } from './llm.js';
import { ToolError } from './tools.js';

const $ = (id) => document.getElementById(id);
const DEFAULTS = { apiKey: '', model: 'gemini-2.5-flash', clinicUrl: 'http://127.0.0.1:8795' };

let settings = { ...DEFAULTS };
let contents = []; // the whole conversation, sent to the LLM on every call
let steps = []; // what the panel shows, and what Export log saves

// ---- What the tools need from Chrome ---------------------------------------------------

/** The tab where the clinic app is open, or a ToolError the LLM can act on. */
async function clinicTab() {
  const base = settings.clinicUrl.replace(/\/+$/, '');
  const tabs = await chrome.tabs.query({});
  const tab = tabs.find((t) => t.url && (t.url === base || t.url.startsWith(base + '/')));
  if (!tab) throw new ToolError(`The clinic app isn't open. Ask the user to open ${base} in a browser tab and sign in, then try again.`);
  return tab;
}

const env = {
  now: () => new Date(),

  // The request runs inside the clinic tab, so it is same-origin and carries the signed-in
  // session cookie (HttpOnly, SameSite=Strict). The extension never sees a password or a token.
  async clinicGet(path) {
    const tab = await clinicTab();
    let injected;
    try {
      [injected] = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: async (p) => {
          try {
            const r = await fetch(p, { credentials: 'same-origin', headers: { accept: 'application/json' } });
            return { status: r.status, body: await r.text() };
          } catch (e) {
            return { status: 0, body: String(e) };
          }
        },
        args: [path],
      });
    } catch (e) {
      throw new ToolError(`Couldn't read from the clinic tab (${e.message}). Ask the user to reload the clinic app tab.`);
    }
    const res = injected?.result;
    if (!res || res.status === 0) throw new ToolError(`The clinic app at ${settings.clinicUrl} didn't answer. Ask the user to check that it is running.`);
    return res;
  },

  async saveReport(filename, markdown) {
    await download(`clinic-agent/${filename}`, markdown, 'text/markdown');
    return `Downloads/clinic-agent/${filename}`;
  },
};

function download(filename, text, type) {
  const url = `data:${type};charset=utf-8,${encodeURIComponent(text)}`;
  return chrome.downloads.download({ url, filename, conflictAction: 'uniquify', saveAs: false });
}

// ---- Showing the reasoning chain -------------------------------------------------------

const LABEL = {
  question: '🧑 Question',
  thought: '💭 Thinking',
  reasoning: '🤖 LLM',
  tool_call: '🔧 Tool call',
  tool_result: '📦 Tool result',
  answer: '✅ Final answer',
  stopped: '⚠️ Stopped',
  error: '⚠️ Error',
};

function render(step) {
  const chain = $('chain');
  chain.querySelector('.empty')?.remove();
  const el = document.createElement('div');
  el.className = `step ${step.kind}`;
  if (step.kind === 'llm_call') {
    el.textContent = `LLM call ${step.n}: sending the whole history (${step.historyItems} ${step.historyItems === 1 ? 'item' : 'items'})…`;
  } else {
    const tag = document.createElement('div');
    tag.className = 'tag';
    tag.textContent = LABEL[step.kind];
    if (step.name) {
      const code = document.createElement('code');
      code.textContent = step.name;
      tag.append(' ', code);
    }
    el.append(tag);
    if (step.text) {
      const t = document.createElement('div');
      t.className = 'text';
      if (step.kind === 'answer') t.innerHTML = markdown(step.text);
      else t.textContent = step.text;
      el.append(t);
    }
    if (step.kind === 'tool_call') el.append(collapsible(step.args, 'input'));
    if (step.kind === 'tool_result') {
      if (!step.result.ok) el.classList.add('err');
      el.append(collapsible(step.result, step.result.ok ? 'ok' : 'error'));
    }
  }
  chain.append(el);
  el.scrollIntoView({ block: 'end' });
}

/** Short JSON in full; long JSON folded, with its size. */
function collapsible(value, what) {
  const json = JSON.stringify(value, null, 2);
  if (json.length <= 600) return pre(value);
  const d = document.createElement('details');
  const s = document.createElement('summary');
  s.textContent = `${what}: ${json.length} characters (open)`;
  d.append(s, pre(value));
  return d;
}

/** Just enough Markdown for the answers: tables, lists, headings, bold, italics and code. Text is escaped first. */
function markdown(src) {
  const esc = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*]+)\*/g, '$1<i>$2</i>').replace(/`([^`]+)`/g, '<code>$1</code>').replace(/&lt;br&gt;/g, '<br>');
  const cells = (row) => row.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  const out = [];
  const lines = src.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*\|/.test(line) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] ?? '')) {
      const head = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      i--;
      out.push(`<table><tr>${head.map((h) => `<th>${inline(h)}</th>`).join('')}</tr>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</table>`);
    } else if (/^#{1,6}\s/.test(line)) out.push(`<p class="h">${inline(line.replace(/^#+\s*/, ''))}</p>`);
    else if (/^\s*([-*]|\d+\.)\s+/.test(line)) out.push(`<div class="li">${inline(line.trim().replace(/^[-*]\s+/, '• '))}</div>`);
    else if (line.trim() === '' || /^-{3,}$/.test(line.trim())) out.push('<div class="gap"></div>');
    else out.push(`<div>${inline(line)}</div>`);
  }
  return out.join('');
}

function pre(value) {
  const p = document.createElement('pre');
  p.textContent = JSON.stringify(value, null, 2);
  return p;
}

function onStep(step) {
  steps.push({ ...step, at: new Date().toISOString() });
  render(step);
}

// ---- Asking ----------------------------------------------------------------------------

async function ask(question) {
  $('send').disabled = true;
  document.querySelectorAll('.examples button').forEach((b) => (b.disabled = true));
  try {
    const llm = geminiLLM({ apiKey: settings.apiKey, model: settings.model });
    await runAgent({ question, contents, llm, env, onStep });
  } catch (e) {
    onStep({ kind: 'error', text: e.message });
  } finally {
    $('send').disabled = false;
    document.querySelectorAll('.examples button').forEach((b) => (b.disabled = false));
  }
}

$('ask').addEventListener('submit', (e) => {
  e.preventDefault();
  const q = $('question').value.trim();
  if (!q) return;
  $('question').value = '';
  ask(q);
});
document.querySelectorAll('.examples button').forEach((b) => b.addEventListener('click', () => ask(b.dataset.q)));

$('new-chat').addEventListener('click', () => {
  contents = [];
  steps = [];
  $('chain').innerHTML = '<p class="empty">New chat: the history is empty.</p>';
});

$('export').addEventListener('click', async () => {
  if (!steps.length) return;
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
  const md = stepsToMarkdown(steps, { title: 'Clinic Compliance Agent: conversation log', model: settings.model, at: new Date().toString(), clinic: settings.clinicUrl });
  await download(`clinic-agent/log-${stamp}.md`, md, 'text/markdown');
  await download(`clinic-agent/log-${stamp}.json`, JSON.stringify({ model: settings.model, steps, contents }, null, 2), 'application/json');
});

// ---- Settings --------------------------------------------------------------------------

$('settings-toggle').addEventListener('click', () => ($('settings').hidden = !$('settings').hidden));

$('settings').addEventListener('submit', async (e) => {
  e.preventDefault();
  const clinicUrl = $('clinic-url').value.trim() || DEFAULTS.clinicUrl;
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(clinicUrl)) {
    alert('The clinic app address must be on this computer, e.g. http://127.0.0.1:8795.');
    return;
  }
  settings = { apiKey: $('api-key').value.trim(), model: $('model').value.trim() || DEFAULTS.model, clinicUrl: clinicUrl.replace(/\/+$/, '') };
  await chrome.storage.local.set(settings);
  $('settings').hidden = true;
});

(async () => {
  settings = { ...DEFAULTS, ...(await chrome.storage.local.get(Object.keys(DEFAULTS))) };
  $('api-key').value = settings.apiKey;
  $('model').value = settings.model;
  $('clinic-url').value = settings.clinicUrl;
  if (!settings.apiKey) $('settings').hidden = false;
})();
