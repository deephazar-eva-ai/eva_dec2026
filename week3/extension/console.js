// The LLM console: every request sent to the LLM (Gemini or OpenRouter) and every response, live. It starts its own
// Python host in console mode, which follows the trace file (clinic_agent/trace.py). So it shows
// runs from the side panel, from cli/run.py and from the live tests alike.

const HOST = 'com.eva.clinic_agent';
const $ = (id) => document.getElementById(id);

let port = null;
let paused = false;
let waiting = []; // entries received while paused
let latestRun = null;
const firstOfRun = new Map(); // run → { system, tools } of its first request, for "same as call 1"
let size = 13;

// ---- Connection ------------------------------------------------------------------------

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener((msg) => {
    if (msg.type === 'console_ready') {
      setStatus('following the trace', 'ok');
      $('trace-path').textContent = `trace: ${msg.trace}`;
    } else if (msg.type === 'llm_trace') {
      if (paused) {
        waiting.push(msg);
        $('paused-count').textContent = String(waiting.length);
      } else show(msg);
    } else if (msg.type === 'trace_cleared') {
      clearView();
      note('The trace file was cleared.');
    }
  });
  port.onDisconnect.addListener(() => {
    const why = chrome.runtime.lastError?.message ?? 'the console host stopped';
    port = null;
    if (/not found|forbidden/i.test(why)) setStatus(`not connected: the Python host isn't installed (run python3 host/install_host.py)`, 'bad');
    else setStatus(`not connected (${why}); retrying…`, 'bad');
    setTimeout(connect, 3000);
  });
  port.postMessage({ type: 'hello', mode: 'console', from: 'start' });
}

function setStatus(text, kind) {
  $('status').textContent = text;
  $('status').className = `status ${kind ?? ''}`;
}

// ---- Drawing ---------------------------------------------------------------------------

function show({ entry, line }) {
  if (entry.run) latestRun = entry.run;
  const el = card(entry, line);
  if (!el) return;
  el.dataset.run = entry.run ?? '';
  applyFilter(el);
  const log = $('log');
  log.querySelector('.empty')?.remove();
  log.append(el);
  if ($('follow').checked) el.scrollIntoView({ block: 'end' });
  if ($('run-filter').value === 'this') document.querySelectorAll('#log > [data-run]').forEach(applyFilter);
}

function applyFilter(el) {
  el.hidden = $('run-filter').value === 'this' && latestRun !== null && el.dataset.run !== latestRun;
}

function card(e, line) {
  switch (e.phase) {
    case 'question': {
      const d = div('divider', `── ${e.run} · question ──`);
      d.append(div('q', e.question));
      return d;
    }
    case 'request':
      return requestCard(e, line);
    case 'response':
      return responseCard(e);
    case 'retry':
      return headOnly('card retry', `⏳ ${e.status} · waiting ${e.wait_s} s · attempt ${e.attempt}`, time(e));
    case 'failure':
      return headOnly('card failure', `❌ Failed · call ${e.call}`, e.message);
    default:
      return null;
  }
}

function requestCard(e, line) {
  const c = div('card request');
  const n = e.history_items;
  c.append(head(`➡️ Request #${e.call}`, `${time(e)} · ${n} history item${n === 1 ? '' : 's'} (${e.new_items} new) · ${(e.bytes / 1024).toFixed(1)} KB · ${e.provider ?? 'gemini'} · ${e.model}${e.attempt > 1 ? ` · attempt ${e.attempt}` : ''}`, e.body));
  const auth = e.headers?.['x-goog-api-key'] ? `x-goog-api-key: ${e.headers['x-goog-api-key']}` : `authorization: ${e.headers?.authorization ?? ''}`;
  c.append(div('sub', `POST ${e.url}  ·  ${auth}`));
  const b = e.body ?? {};
  if (b.truncated) {
    c.append(div('trunc', `Body cut for display (${b.characters} characters): ${b.note}`));
    c.append(lazy('preview', () => b.preview));
    return c;
  }
  // Gemini: systemInstruction + contents + tools[0].functionDeclarations.
  // OpenRouter (OpenAI format): messages (the first is the system prompt) + tools.
  const openai = Array.isArray(b.messages);
  const system = openai ? b.messages.find((m) => m.role === 'system') : b.systemInstruction;
  const contents = openai ? b.messages.filter((m) => m !== system) : (b.contents ?? []);
  const sys = JSON.stringify(system ?? null);
  const tools = JSON.stringify(b.tools ?? null);
  const first = firstOfRun.get(e.run);
  if (!first || e.call === 1) firstOfRun.set(e.run, { sys, tools });
  const same = (k, v) => first && e.call !== 1 && first[k] === v;
  const where = openai ? 'messages' : 'contents';
  c.append(lazy(`<b>${openai ? 'messages[0] (system)' : 'systemInstruction'}</b>${same('sys', sys) ? ' · same as call 1' : ''}`, () => system));
  const older = contents.length - e.new_items;
  const off = openai ? 1 : 0; // index in the request body
  if (older > 0) c.append(lazy(`<b>${where}[${off}…${off + older - 1}]</b> · ${older} earlier item${older === 1 ? '' : 's'}, sent again (the whole history, every call)`, () => contents.slice(0, older)));
  contents.slice(older).forEach((item, i) => {
    const box = div('new');
    box.append(div('label', `+ ${where}[${off + older + i}] · new since the last call · ${describe(item)}`));
    box.append(jsonPre(item));
    c.append(box);
  });
  const nTools = openai ? (b.tools?.length ?? 0) : (b.tools?.[0]?.functionDeclarations?.length ?? 0);
  c.append(lazy(`<b>tools</b> · ${nTools} function declarations${same('tools', tools) ? ' · same as call 1' : ''}`, () => b.tools));
  c.append(lazy(`<b>${openai ? 'model, temperature' : 'generationConfig'}</b>`, () => (openai ? { model: b.model, temperature: b.temperature } : b.generationConfig)));
  return c;
}

function responseCard(e) {
  const ok = e.status === 200;
  const c = div(`card response${ok ? '' : ' bad'}`);
  const u = e.usage ?? {};
  const tokens = u.total_tokens ?? Object.entries(u).filter(([k, v]) => k.endsWith('TokenCount') && k !== 'totalTokenCount' && typeof v === 'number').reduce((a, [, v]) => a + v, 0);
  c.append(head(`⬅️ Response #${e.call}`, `${e.status} · ${(e.ms / 1000).toFixed(1)} s${tokens ? ` · ${tokens.toLocaleString()} tokens` : ''}${e.finish_reason ? ` · ${e.finish_reason}` : ''}`, e.body));
  const b = e.body;
  if (b && b.truncated) {
    c.append(div('trunc', `Body cut for display (${b.characters} characters): ${b.note}`));
    c.append(lazy('preview', () => b.preview));
    return c;
  }
  let shown = 0;
  const msg = b?.choices?.[0]?.message;
  if (msg) {
    // OpenRouter (OpenAI format)
    if (typeof msg.reasoning === 'string' && msg.reasoning.trim()) c.append(div('part thought', `💭 ${msg.reasoning.trim()}`)), shown++;
    if (typeof msg.content === 'string' && msg.content.trim()) c.append(div('part text', `🤖 ${msg.content.trim()}`)), shown++;
    for (const tc of msg.tool_calls ?? []) c.append(div('part call', `🔧 tool_call ${tc.function?.name} ${tc.function?.arguments ?? ''}`)), shown++;
  }
  for (const p of b?.candidates?.[0]?.content?.parts ?? []) {
    // Gemini
    shown++;
    if (p.thought && p.text) c.append(div('part thought', `💭 ${p.text.trim()}`));
    else if (p.functionCall) c.append(div('part call', `🔧 functionCall ${p.functionCall.name} ${JSON.stringify(p.functionCall.args ?? {})}`));
    else if (p.text) c.append(div('part text', `🤖 ${p.text.trim()}`));
  }
  if (!shown && ok) c.append(div('sub', '(no parts)'));
  c.append(lazy('<b>raw response JSON</b>', () => b, !ok));
  return c;
}

/** What a history item is, in a few words. */
function describe(item) {
  // OpenRouter (OpenAI format)
  if (item?.role === 'tool') return `tool result (${item.name ?? item.tool_call_id})`;
  if (item?.role === 'assistant') return item.tool_calls?.length ? `assistant: tool call${item.tool_calls.length === 1 ? '' : 's'} (tool_calls)` : 'assistant: text';
  if (item?.role === 'user' && typeof item.content === 'string') return 'user: the question';
  // Gemini
  const parts = item?.parts ?? [];
  if (parts.some((p) => p.functionResponse)) return `${item.role}: ${parts.length} tool result${parts.length === 1 ? '' : 's'} (functionResponse)`;
  if (parts.some((p) => p.functionCall)) return `${item.role}: tool call${parts.filter((p) => p.functionCall).length === 1 ? '' : 's'} (functionCall)`;
  if (item?.role === 'user') return 'user: the question';
  return `${item?.role ?? '?'}: text`;
}

function head(title, meta, body) {
  const h = div('head');
  h.append(span('', title), span('meta', meta));
  const copy = document.createElement('button');
  copy.className = 'copy';
  copy.textContent = 'Copy JSON';
  copy.addEventListener('click', () => navigator.clipboard.writeText(JSON.stringify(body, null, 2)).then(() => (copy.textContent = 'Copied')));
  h.append(copy);
  return h;
}

function headOnly(cls, title, meta) {
  const c = div(cls);
  const h = div('head');
  h.append(span('', title), span('meta', meta ?? ''));
  c.append(h);
  return c;
}

/** A folded part whose JSON is drawn only when it is first opened (the history gets large). */
function lazy(summaryHtml, value, open = false) {
  const d = document.createElement('details');
  const s = document.createElement('summary');
  s.innerHTML = summaryHtml;
  d.append(s);
  let drawn = false;
  const draw = () => {
    if (drawn) return;
    drawn = true;
    const v = value();
    d.append(typeof v === 'string' ? Object.assign(document.createElement('pre'), { textContent: v }) : jsonPre(v));
  };
  d.addEventListener('toggle', () => d.open && draw());
  if (open) {
    d.open = true;
    draw();
  }
  return d;
}

function jsonPre(value) {
  const p = document.createElement('pre');
  p.innerHTML = highlight(JSON.stringify(value, null, 2) ?? 'null');
  return p;
}

function highlight(json) {
  const esc = json.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return esc.replace(/("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g, (m, str, colon, lit) => {
    if (str) return colon ? `<span class="j-key">${str}</span>${colon}` : `<span class="j-str">${str}</span>`;
    if (lit) return `<span class="j-lit">${m}</span>`;
    return `<span class="j-num">${m}</span>`;
  });
}

function div(cls, text) {
  const d = document.createElement('div');
  if (cls) d.className = cls;
  if (text !== undefined) d.textContent = text;
  return d;
}

function span(cls, text) {
  const s = document.createElement('span');
  if (cls) s.className = cls;
  s.textContent = text;
  return s;
}

function time(e) {
  return (e.at ?? '').slice(11, 19);
}

function note(text) {
  $('log').append(div('divider', text));
}

function clearView() {
  $('log').innerHTML = '';
  firstOfRun.clear();
}

// ---- Toolbar ---------------------------------------------------------------------------

$('pause').addEventListener('click', () => {
  paused = !paused;
  $('pause').textContent = paused ? 'Resume' : 'Pause';
  $('paused').hidden = !paused;
  if (!paused) resume();
});
$('resume').addEventListener('click', () => $('pause').click());

function resume() {
  const list = waiting;
  waiting = [];
  $('paused-count').textContent = '0';
  list.forEach(show);
}

$('run-filter').addEventListener('change', () => document.querySelectorAll('#log > [data-run]').forEach(applyFilter));
$('expand').addEventListener('click', () => document.querySelectorAll('#log details').forEach((d) => (d.open = true)));
$('collapse').addEventListener('click', () => document.querySelectorAll('#log details').forEach((d) => (d.open = false)));
$('clear-view').addEventListener('click', clearView);
$('clear-trace').addEventListener('click', () => {
  if (confirm('Delete every entry in the LLM trace file? The exported logs are not affected.')) port?.postMessage({ type: 'clear_trace' });
});

function setSize(px) {
  size = Math.min(24, Math.max(10, px));
  document.documentElement.style.setProperty('--size', `${size}px`);
  chrome.storage.local.set({ consoleFontSize: size });
}
$('smaller').addEventListener('click', () => setSize(size - 1));
$('bigger').addEventListener('click', () => setSize(size + 1));

// Remember where the window is, so it opens in the same place next time.
let saveTimer;
function saveBounds() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    chrome.storage.local.set({ consoleBounds: { left: window.screenX, top: window.screenY, width: window.outerWidth, height: window.outerHeight } });
  }, 300);
}
window.addEventListener('resize', saveBounds);
window.addEventListener('beforeunload', saveBounds);
setInterval(() => {
  // Moving a window fires no event: check now and then.
  chrome.storage.local.get('consoleBounds').then(({ consoleBounds: b }) => {
    if (!b || b.left !== window.screenX || b.top !== window.screenY) saveBounds();
  });
}, 2000);

(async () => {
  const { consoleFontSize } = await chrome.storage.local.get('consoleFontSize');
  if (consoleFontSize) setSize(consoleFontSize);
  connect();
})();
