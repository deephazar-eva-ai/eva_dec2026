// The side panel: Settings, the chat, the approvals and the reasoning chain. The agent itself is Python
// (clinic_agent/host.py), reached through Chrome native messaging. This page only:
//   - sends the question and draws each step the agent reports;
//   - runs the clinic requests the agent asks for, inside the clinic tab (clinic_get);
//   - asks you before a tool changes something (approval_request), and opens the dashboard in a tab (ui);
//   - runs the deadline watch's timer: each tick sends watch_check, and a crossing asks the agent.

import { openConsole } from './open-console.js';

const HOST = 'com.eva.clinic_desk';
const $ = (id) => document.getElementById(id);
const DEFAULTS = { provider: '', apiKey: '', model: '', clinicUrl: 'http://127.0.0.1:8795', readOnly: false };

let settings = { ...DEFAULTS };
let port = null;
let busy = false;
let queue = []; // the rest of an example's questions
let examples = [];
let prompts = []; // the MCP server's own questions
let approval = null; // the card that waits for an answer
let dashboardTab = null;
const watch = { on: false, timer: null };

// ---- The connection to the Python agent ------------------------------------------------

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener(onMessage);
  port.onDisconnect.addListener(() => {
    const why = chrome.runtime.lastError?.message ?? 'the agent stopped';
    port = null;
    setStatus('not connected', 'bad');
    if (watch.on) stopWatch('Stopped: the agent disconnected. Start it again.');
    if (/not found|forbidden/i.test(why)) {
      showProblem(`The Python agent isn't installed for this browser (${why}). In a terminal, in the week4 folder, run:<br><code>uv run python host/install_host.py</code><br>then reload this panel.`);
    } else {
      showProblem(`The agent stopped (${escapeHtml(why)}). See ~/.local/state/clinic-desk/host.log. It restarts on the next question; the chat history was lost.`);
    }
    closeApproval('The agent stopped. Nothing was changed.');
    queue = [];
    if (busy) finish();
  });
  port.postMessage(helloMessage());
}

function helloMessage() {
  return { type: 'hello', provider: settings.provider, api_key: settings.apiKey, model: settings.model, clinic_url: settings.clinicUrl, read_only: settings.readOnly };
}

function send(message) {
  if (!port) {
    $('host-problem').hidden = true;
    connect();
  }
  port.postMessage(message);
}

async function onMessage(msg) {
  switch (msg.type) {
    case 'ready': {
      const key = msg.key_from ? `key from ${msg.key_from}` : 'no key';
      setStatus(`connected · ${msg.provider_label} ${msg.model} · ${key} · ${msg.tools} tools${msg.tool_loading === 'search' ? ', loaded when needed' : ''}${msg.clinic_via === 'mcp' ? ' · clinic app over MCP' : ''}${msg.read_only ? ' · read only' : ''}`, msg.key_from && !msg.problem ? 'ok' : 'bad');
      $('host-problem').hidden = true;
      if (msg.problem) showProblem(escapeHtml(msg.problem) + ' See ~/.local/state/clinic-desk/host.log.');
      if (msg.examples) fillExamples(msg.examples);
      fillPrompts(msg.prompts ?? []);
      if (!msg.key_from) {
        $('settings').hidden = false;
        $('key-hint').textContent = `No ${msg.provider_label} key yet: put it in week4/.env, or type it above. Keys found in .env: ${Object.entries(msg.keys_in_env).filter(([, v]) => v).map(([k]) => k).join(', ') || 'none'}.`;
      }
      break;
    }
    case 'step':
      render(msg.step);
      break;
    case 'clinic_get':
      port?.postMessage({ type: 'clinic_result', id: msg.id, ...(await clinicGet(msg.path)) });
      break;
    case 'approval_request':
      showApproval(msg);
      break;
    case 'approval_over':
      closeApproval('Stopped. Nothing was changed.');
      break;
    case 'ui':
      openDashboard(msg.url);
      break;
    case 'prefill':
      closePromptForm();
      $('question').value = msg.text;
      $('question').focus();
      break;
    case 'notice':
      render({ kind: 'error', text: msg.text });
      break;
    case 'done':
      finish();
      if (queue.length) ask(queue.shift());
      break;
    case 'error':
      render({ kind: 'error', text: msg.message });
      queue = [];
      finish();
      break;
    case 'cleared':
      if (msg.why) {
        $('chain').innerHTML = '';
        render({ kind: 'saved', text: msg.why });
      }
      break;
    case 'watch_result':
      onWatchResult(msg);
      break;
    case 'watch_stopped':
      break;
    case 'saved':
      render({ kind: 'saved', text: `Log exported: ${msg.paths.join(', ')}` });
      break;
  }
}

// ---- Approvals and the dashboard --------------------------------------------------------

/** What will happen, in full, with textContent only: the arguments come from the LLM. */
function showApproval(msg) {
  closeApproval('');
  const card = document.createElement('div');
  card.className = `step approval${msg.destructive ? ' destructive' : ''}`;
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', 'The agent asks for your approval');
  const add = (tag, className, text, to = card) => {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    to.append(el);
    return el;
  };
  const what = { create_task: 'save a new task', update_task: 'change a task', delete_task: 'delete a task for ever' }[msg.tool] ?? `run ${msg.tool}`;
  add('div', 'tag', '✋ Your approval is needed');
  add('div', 'text', `The agent wants to ${what}.`);
  if (msg.about) add('div', 'about', msg.about);
  const list = add('dl', 'args');
  for (const [k, v] of Object.entries(msg.args)) {
    if (v === null || v === '' || (Array.isArray(v) && !v.length)) continue;
    add('dt', '', k.replaceAll('_', ' '), list);
    add('dd', '', typeof v === 'string' ? v : Array.isArray(v) ? v.join(', ') : JSON.stringify(v), list);
  }
  const reason = add('input', 'reason');
  reason.placeholder = 'If you decline: why? (optional, the agent reads it)';
  reason.maxLength = 300;
  reason.setAttribute('aria-label', 'Reason for declining');
  const bar = add('div', 'bar');
  const answer = (ok, all) => {
    if (approval?.id !== msg.id) return;
    approval = null;
    port?.postMessage({ type: 'approval_result', id: msg.id, ok, all, reason: ok ? '' : reason.value.trim() });
    card.remove(); // the "approval" step that follows says what was decided
  };
  const button = (label, ok, all) => add('button', ok ? 'yes' : '', label, bar).addEventListener('click', () => answer(ok, all));
  button(msg.destructive && msg.tool === 'delete_task' ? 'Delete it' : 'Approve', true, false);
  if (!msg.destructive) button('Approve all new tasks in this answer', true, true);
  button('Decline', false, false);
  approval = { id: msg.id, card };
  $('chain').append(card);
  card.scrollIntoView({ block: 'end' });
}

function closeApproval(why) {
  if (!approval) return;
  approval.card.remove();
  approval = null;
  if (why) render({ kind: 'saved', text: why });
}

/** One dashboard tab, used again. An open one updates itself, so it is only brought to the front. */
async function openDashboard(url) {
  if (!/^http:\/\/127\.0\.0\.1:\d+\/[\w-]+\/$/.test(url)) return;
  try {
    const tab = dashboardTab === null ? null : await chrome.tabs.get(dashboardTab).catch(() => null);
    if (tab?.url === url) await chrome.tabs.update(tab.id, { active: true });
    else if (tab?.url?.startsWith('http://127.0.0.1:') && tab.title === 'Clinic patch desk') await chrome.tabs.update(tab.id, { url, active: true });
    else dashboardTab = (await chrome.tabs.create({ url })).id;
  } catch (e) {
    render({ kind: 'error', text: `Chrome could not open the dashboard (${e.message}). Press Dashboard to try again.` });
  }
}

$('dashboard').addEventListener('click', () => {
  if (busy) render({ kind: 'saved', text: 'The agent is working. The dashboard can be opened when it has finished.' });
  else send({ type: 'open_dashboard' });
});

$('read-only').addEventListener('change', async () => {
  if (busy) {
    $('read-only').checked = settings.readOnly;
    render({ kind: 'saved', text: 'The agent is working. Change Read only when it has finished.' });
    return;
  }
  settings.readOnly = $('read-only').checked;
  await chrome.storage.local.set({ readOnly: settings.readOnly });
  setStatus('starting the patch desk server again…');
  send(helloMessage());
});

$('stop').addEventListener('click', () => {
  queue = [];
  $('stop').disabled = true;
  $('stop').textContent = 'Stopping…';
  port?.postMessage({ type: 'stop' });
});

// ---- What the agent's clinic tools need from Chrome -------------------------------------

/** The request runs inside the clinic tab, so it is same-origin and carries the signed-in
 *  session cookie (HttpOnly, SameSite=Strict). Neither this page nor Python sees a password or a token. */
async function clinicGet(path) {
  const base = settings.clinicUrl.replace(/\/+$/, '');
  const tabs = await chrome.tabs.query({});
  const tab = tabs.find((t) => t.url && (t.url === base || t.url.startsWith(base + '/')));
  if (!tab) return { error: `The clinic app isn't open. Ask the user to open ${base} in a browser tab and sign in, then try again.` };
  try {
    const [injected] = await chrome.scripting.executeScript({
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
    const res = injected?.result;
    if (!res || res.status === 0) return { error: `The clinic app at ${base} didn't answer. Ask the user to check that it is running.` };
    return res;
  } catch (e) {
    return { error: `Couldn't read from the clinic tab (${e.message}). Ask the user to reload the clinic app tab.` };
  }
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
  saved: '💾 Note',
  watch: '⏱ Deadline watch (no LLM call)',
  alert: '🚨 Deadline watch alert',
  waiting: '⏳ Waiting',
  approval: '✋ Approval',
  ui: '📊 Dashboard',
  ui_change: '🖱 Changed on the dashboard (no LLM call)',
};

function render(step) {
  const chain = $('chain');
  chain.querySelector('.empty')?.remove();
  const el = document.createElement('div');
  el.className = step.kind === 'alert' ? 'step watch alert' : `step ${step.kind}`;
  if (step.kind === 'llm_call') {
    el.textContent = `📨 LLM call ${step.n}: sending the whole history (${step.history_items} ${step.history_items === 1 ? 'item' : 'items'})… · see Request #${step.n} in the LLM console`;
  } else {
    const tag = document.createElement('div');
    tag.className = 'tag';
    tag.textContent = LABEL[step.kind] ?? step.kind;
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
    if (step.kind === 'approval' || step.kind === 'ui_change') el.classList.add(step.ok ? 'yes' : 'no');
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
  if (json.length <= 600) return pre(json);
  const d = document.createElement('details');
  const s = document.createElement('summary');
  s.textContent = `${what}: ${json.length} characters (open)`;
  d.append(s, pre(json));
  return d;
}

function pre(text) {
  const p = document.createElement('pre');
  p.textContent = text;
  return p;
}

function escapeHtml(t) {
  return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Just enough Markdown for the answers: tables, lists, headings, bold, italics and code. Text is escaped first. */
function markdown(src) {
  const inline = (t) => escapeHtml(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*]+)\*/g, '$1<i>$2</i>').replace(/`([^`]+)`/g, '<code>$1</code>').replace(/&lt;br&gt;/g, '<br>');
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

function setStatus(text, kind) {
  $('status').textContent = text;
  $('status').className = `status ${kind ?? ''}`;
}

function showProblem(html) {
  $('host-problem').innerHTML = html;
  $('host-problem').hidden = false;
}

// ---- Asking ----------------------------------------------------------------------------

function ask(question) {
  busy = true;
  $('send').disabled = true;
  $('examples').disabled = $('prompts').disabled = true;
  closePromptForm();
  $('new-chat').disabled = true;
  $('stop').hidden = false;
  $('stop').disabled = false;
  $('stop').textContent = 'Stop';
  send({ type: 'ask', question });
}

function finish() {
  busy = false;
  $('send').disabled = false;
  $('examples').disabled = $('prompts').disabled = false;
  $('new-chat').disabled = false;
  $('stop').hidden = true;
  closeApproval('');
}

$('ask').addEventListener('submit', (e) => {
  e.preventDefault();
  const q = $('question').value.trim();
  if (!q || busy) return;
  $('question').value = '';
  ask(q);
});

function fillExamples(list) {
  examples = list;
  const sel = $('examples');
  sel.length = 1;
  for (const ex of list) {
    const o = document.createElement('option');
    o.value = String(ex.number);
    o.textContent = `${ex.number}. ${ex.title}`;
    sel.append(o);
  }
}

$('examples').addEventListener('change', () => {
  const ex = examples.find((e) => String(e.number) === $('examples').value);
  $('examples').value = '';
  if (!ex || busy) return;
  if (ex.read_only !== settings.readOnly && (ex.read_only || ex.number === 3 || ex.number === 5 || ex.number === 1)) {
    $('example-hint').textContent = `${ex.title}: first turn Read only ${ex.read_only ? 'on' : 'off'} (at the top), then choose this example again.`;
    return;
  }
  const before = ex.role === null ? 'Sign out in the clinic tab first.' : ex.role !== 'owner' ? `Sign in as the ${ex.role} in the clinic tab first.` : '';
  $('example-hint').textContent = `${ex.title}: ${ex.shows}. ${before}`;
  queue = ex.questions.slice(1);
  ask(ex.questions[0]);
});

// ---- The server's prompts: the person picks one, fills in the gaps, reads it and presses Ask ----

function fillPrompts(list) {
  prompts = list;
  closePromptForm();
  $('prompt-box').hidden = !list.length;
  const sel = $('prompts');
  sel.length = 1;
  for (const p of list) sel.append(new Option(p.title, p.name));
}

function closePromptForm() {
  $('prompt-form').replaceChildren();
  $('prompt-form').hidden = true;
}

$('prompts').addEventListener('change', () => {
  const p = prompts.find((x) => x.name === $('prompts').value);
  $('prompts').value = '';
  closePromptForm();
  if (!p || busy) return;
  $('prompt-hint').textContent = `${p.title}: ${p.description}`;
  if (!p.arguments.length) return send({ type: 'get_prompt', name: p.name, arguments: {} });
  const form = $('prompt-form');
  form.dataset.name = p.name;
  for (const a of p.arguments) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.name = a.name;
    input.required = a.required;
    label.append(a.description, input);
    form.append(label);
  }
  const button = document.createElement('button');
  button.textContent = 'Fill in the question';
  form.append(button);
  form.hidden = false;
  form.querySelector('input').focus();
});

$('prompt-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const filled = [...new FormData(e.target)].filter(([, v]) => v.trim());
  send({ type: 'get_prompt', name: e.target.dataset.name, arguments: Object.fromEntries(filled) });
});

$('new-chat').addEventListener('click', () => {
  queue = [];
  chrome.action.setBadgeText({ text: '' });
  send({ type: 'new_chat' });
  $('chain').innerHTML = '<p class="empty">New chat: the history is empty.</p>';
});

$('export').addEventListener('click', () => send({ type: 'export_log' }));
$('open-console').addEventListener('click', () => openConsole());

// ---- The deadline watch ----------------------------------------------------------------
// Continuous monitoring. The Python host does each check (clinic_agent/watch.py) by reading the
// clinic's open deadlines, with no LLM call. The timer lives here, so the watch runs while this
// panel is open. When a clock crosses the alert line: a notification, a badge on the toolbar
// icon, and the agent is asked what to do, as an ordinary run with every step shown.

function startWatch() {
  const hours = Number($('watch-hours').value);
  const every = Math.max(10, Math.round(Number($('watch-every').value) || 30));
  if (!(hours > 0)) {
    $('watch-status').textContent = 'The alert line must be a number of hours above 0, e.g. 1.5.';
    return;
  }
  watch.on = true;
  $('watch-toggle').textContent = 'Stop watch';
  $('watch-toggle').classList.add('on');
  $('watch-hours').disabled = $('watch-every').disabled = true;
  $('watch-status').className = 'hint';
  $('watch-status').textContent = 'Starting: the first check…';
  send({ type: 'watch_start', threshold_hours: hours });
  watch.timer = setInterval(watchTick, every * 1000);
}

function watchTick() {
  if (!port) return stopWatch('Stopped: the agent disconnected. Start it again.');
  if (busy) {
    $('watch-status').textContent = `${$('watch-status').textContent.replace(/ · skipped.*$/, '')} · skipped a check: the agent is busy`;
    return;
  }
  send({ type: 'watch_check' });
}

function stopWatch(why = 'Off.') {
  clearInterval(watch.timer);
  const was = watch.on;
  watch.on = false;
  watch.timer = null;
  $('watch-toggle').textContent = 'Start watch';
  $('watch-toggle').classList.remove('on');
  $('watch-hours').disabled = $('watch-every').disabled = false;
  $('watch-status').className = 'hint';
  $('watch-status').textContent = why;
  chrome.action.setBadgeText({ text: '' });
  if (was && port) port.postMessage({ type: 'watch_stop' });
}

function onWatchResult(r) {
  if (!watch.on) return;
  const status = $('watch-status');
  if (!r.ok) {
    status.className = 'hint alert';
    status.textContent = `Check ${r.check ?? ''} failed: ${r.error}`;
    if (r.check === 1 || r.stopped) render({ kind: 'watch', text: r.error });
    if (r.stopped) stopWatch(`Stopped: ${r.error}`);
    return;
  }
  const c = r.next;
  const next = c ? `next: ${c.item} ${c.clock}, ${c.hours_left.toFixed(2)} h left` : 'no clock still running';
  status.className = r.crossed.length ? 'hint alert' : 'hint';
  status.textContent = `On · check ${r.check} at ${r.checked_at.slice(11, 19)} IST · ${r.clocks} open clocks (${r.overdue} overdue) · ${next}`;
  if (r.check === 1) render({ kind: 'watch', text: r.summary });
  if (!r.crossed.length) return;

  render({ kind: 'alert', text: r.summary });
  chrome.action.setBadgeText({ text: String(r.crossed.length) });
  chrome.action.setBadgeBackgroundColor({ color: '#c8443b' });
  chrome.notifications.create(`watch-${Date.now()}`, {
    type: 'basic',
    iconUrl: 'icons/watch-128.png',
    title: 'Clinic deadline watch',
    message: r.crossed.map((x) => `${x.item}: ${x.clock}, ${x.hours_left.toFixed(2)} h left`).join('\n'),
    priority: 2,
  });
  if (busy) queue.push(r.question);
  else ask(r.question);
}

$('watch-toggle').addEventListener('click', () => (watch.on ? stopWatch() : startWatch()));

// ---- Settings --------------------------------------------------------------------------

$('settings-toggle').addEventListener('click', () => ($('settings').hidden = !$('settings').hidden));

$('settings').addEventListener('submit', async (e) => {
  e.preventDefault();
  const clinicUrl = $('clinic-url').value.trim() || DEFAULTS.clinicUrl;
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(clinicUrl)) {
    alert('The clinic app address must be on this computer, e.g. http://127.0.0.1:8795.');
    return;
  }
  settings = { provider: $('provider').value, apiKey: $('api-key').value.trim(), model: $('model').value.trim(), clinicUrl: clinicUrl.replace(/\/+$/, ''), readOnly: settings.readOnly };
  await chrome.storage.local.set(settings);
  $('settings').hidden = true;
  send(helloMessage());
});

(async () => {
  settings = { ...DEFAULTS, ...(await chrome.storage.local.get(Object.keys(DEFAULTS))) };
  $('provider').value = settings.provider;
  $('api-key').value = settings.apiKey;
  $('model').value = settings.model;
  $('clinic-url').value = settings.clinicUrl;
  $('read-only').checked = settings.readOnly;
  connect(); // the host's "ready" says whether a key was found; Settings opens if not
})();
