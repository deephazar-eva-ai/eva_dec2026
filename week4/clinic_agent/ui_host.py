"""Shows an MCP tool's page (an MCP App, here made with Prefab) in a browser tab.

A page from an MCP server talks to its host with JSON-RPC over postMessage. This module is that host:

    the browser tab  =  our page (the bridge)  +  a sandboxed iframe with the server's page
    a button in the iframe → postMessage → the bridge → POST /call → McpToolbox → the MCP server

What keeps it safe:
  * it listens on 127.0.0.1 only, on a random port, and every address starts with a secret made for this run;
  * Host and Origin are checked, so another website can't use it, not even by DNS rebinding;
  * the iframe has no same-origin rights and no network, so the page can only ask the bridge;
  * a page may call only the tools that its server marked for pages.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from .mcp_tools import McpToolbox, ServerDown, text_of

log = logging.getLogger("clinic_agent.ui")
MAX_BODY = 256 * 1024
FRAME_POLICY = ("default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
                "connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")

BRIDGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Clinic patch desk</title>
<style>
  html, body { margin: 0; height: 100%; background: #f6f7f9; font: 14px system-ui, sans-serif; }
  body { display: flex; flex-direction: column; }
  iframe { flex: 1; border: 0; width: 100%; }
  #gone { padding: 10px 16px; background: #fdf3f2; color: #8a1f17; border-bottom: 1px solid #e3b3ae; }
  @media (prefers-color-scheme: dark) { html, body { background: #0b0f17; } }
</style></head><body>
<div id="gone" role="alert" hidden>The agent has stopped, so this page can no longer change or refresh anything. Open the side panel and ask for the dashboard again.</div>
<script>
const base = location.pathname, dark = matchMedia('(prefers-color-scheme: dark)');
let frame = null, view = null, started = false;
const post = (m) => frame?.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
const api = async (path, body) => {
  const r = await fetch(base + path, body === undefined ? {} : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || 'The agent refused this (HTTP ' + r.status + ').');
  return r.json();
};
const context = () => ({ theme: dark.matches ? 'dark' : 'light', displayMode: 'fullscreen', availableDisplayModes: ['fullscreen'], locale: 'en-IN', timeZone: 'Asia/Kolkata', platform: 'web' });

async function answer(m) {
  const p = m.params || {};
  switch (m.method) {
    case 'ui/initialize':
      return { protocolVersion: p.protocolVersion || '2025-11-21', hostInfo: { name: 'clinic-desk', version: '1' },
               hostCapabilities: { serverTools: {}, openLinks: {}, message: { text: {} } }, hostContext: context() };
    case 'tools/call': return api('call', { name: p.name, arguments: p.arguments || {} });
    case 'ui/message': return api('message', { text: (p.content || []).map((c) => c.text || '').join(' ') });
    case 'ui/open-link': {
      const url = new URL(p.url);
      if (!['https:', 'http:'].includes(url.protocol)) throw new Error('Only web addresses can be opened.');
      open(url.href, '_blank', 'noopener,noreferrer');
      return {};
    }
    case 'ui/request-display-mode': return { mode: 'fullscreen' };
    case 'ping': return {};
    default: { const e = new Error('Not supported: ' + m.method); e.code = -32601; throw e; }
  }
}

addEventListener('message', async (e) => {
  if (!frame || e.source !== frame.contentWindow || e.data?.jsonrpc !== '2.0' || !e.data.method) return;
  const m = e.data, from = frame;
  if (m.method === 'ui/notifications/initialized') {
    started = true;
    post({ method: 'ui/notifications/tool-input', params: { arguments: view.arguments } });
    post({ method: 'ui/notifications/tool-result', params: view.result });
    return;
  }
  if (m.id === undefined) return;
  let reply;
  try { reply = { id: m.id, result: await answer(m) }; }
  catch (err) { reply = { id: m.id, error: { code: err.code || -32000, message: err.message === 'Failed to fetch' ? 'The agent has stopped. Open the side panel again.' : err.message } }; }
  if (from === frame) post(reply);
});
dark.addEventListener('change', () => started && post({ method: 'ui/notifications/host-context-changed', params: context() }));

async function look() {
  try {
    const next = await api('view?have=' + (view?.id ?? 0));
    document.getElementById('gone').hidden = true;
    if (next.id && next.id !== view?.id) {
      view = next; started = false;
      frame?.remove();
      frame = document.createElement('iframe');         // the listener above is already there
      frame.title = 'Dashboard';
      frame.setAttribute('sandbox', 'allow-scripts allow-forms');
      frame.src = base + 'page?view=' + view.id;
      document.body.append(frame);
    }
  } catch { document.getElementById('gone').hidden = false; }
  setTimeout(look, 1200);
}
look();
</script></body></html>"""


class UiHost:
    def __init__(self, mcp: McpToolbox, *, on_change: Callable[[str, dict, bool, str], None] = lambda *a: None,
                 on_message: Callable[[str], None] = lambda t: None, fill: Callable[[dict], None] | None = None):
        self.fill = fill   # puts what only this program knows into the page's data (clinic_view.py)
        self.mcp, self.on_change, self.on_message = mcp, on_change, on_message
        self.view: dict | None = None
        self._html = ""
        self._server: ThreadingHTTPServer | None = None
        self._secret = secrets.token_urlsafe(24)
        self._lock = threading.Lock()

    @property
    def url(self) -> str:
        assert self._server, "nothing has been shown yet"
        return f"http://127.0.0.1:{self._server.server_address[1]}/{self._secret}/"

    def show(self, name: str, args: dict, result: Any) -> str:
        """Makes this result the page's content and returns the address. An open tab changes by itself."""
        wire = self._filled(result)
        with self._lock:
            if not self._html:
                # The renderer is a little wider than the window when there is a scroll bar.
                self._html = self.mcp.page_html(self.mcp.page_uri(name)).replace(
                    "<head>", "<head><style>html { overflow-x: hidden !important } body { overflow-x: clip !important }</style>", 1)
            self.view = {"id": (self.view or {}).get("id", 0) + 1, "tool": name, "arguments": args, "result": wire}
            if not self._server:
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
                self._server.daemon_threads = True
                threading.Thread(target=self._server.serve_forever, daemon=True, name="ui").start()
        return self.url

    def refresh(self) -> None:
        """Shows the same page again with today's data, for example after the agent changed something."""
        view = self.view
        if view:
            result = self.mcp.call(view["tool"], view["arguments"])
            if not result.is_error:
                self.show(view["tool"], view["arguments"], result)

    def close(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def call(self, name: Any, args: Any) -> dict:
        """A button on the page. The click is the person's decision, so there is no second question here; the server still checks the scope."""
        if not isinstance(name, str) or not isinstance(args, dict) or not self.mcp.for_page(name):
            raise PermissionError("This page may not use that tool.")
        result = self.mcp.call(name, args)
        if not self.mcp.is_read(name):
            self.on_change(name, args, not result.is_error, text_of(result))
        return self._filled(result)

    def _filled(self, result) -> dict:
        """The result for the page. Its data is under state.d when the page opens, and is the whole answer when it reloads. A server that
        wants to be helped leaves a place called "clinic" in it."""
        wire = _wire(result)
        data = wire.get("structuredContent")
        data = (data.get("state") or {}).get("d") or data if isinstance(data, dict) else None
        if self.fill and isinstance(data, dict) and "clinic" in data:
            try:
                self.fill(data)
            except Exception:  # noqa: BLE001 — the rest of the page must still work
                log.exception("the clinic app's part of the page could not be read")
        return wire

    def _handler(host):  # noqa: N805
        class Handler(BaseHTTPRequestHandler):
            timeout = 60

            def log_message(self, *a):
                pass

            def reply(self, status: int, body: str | bytes, kind: str = "application/json", **headers) -> None:
                raw = body.encode() if isinstance(body, str) else body
                self.send_response(status)
                for k, v in {"content-type": f"{kind}; charset=utf-8", "content-length": str(len(raw)), "cache-control": "no-store", "referrer-policy": "no-referrer",
                             "x-content-type-options": "nosniff", **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def path_here(self) -> str | None:
                """The path after the secret, or None when this request is not from our own tab."""
                me = f"127.0.0.1:{self.server.server_address[1]}"
                if self.headers.get("host") != me or self.headers.get("origin", f"http://{me}") != f"http://{me}":
                    return None
                path = self.path.partition("?")[0].split("/", 2)
                ok = len(path) == 3 and secrets.compare_digest(path[1].encode(), host._secret.encode())
                return path[2] if ok else None

            def do_GET(self):
                where = self.path_here()
                if where == "":
                    self.reply(200, BRIDGE, "text/html", x_frame_options="DENY")
                elif where == "page":
                    self.reply(200, host._html, "text/html", content_security_policy=FRAME_POLICY)
                elif where == "view":
                    view = host.view or {"id": 0}
                    self.reply(200, json.dumps({"id": view["id"]} if f"have={view['id']}" in self.path else view, ensure_ascii=False))
                else:
                    self.reply(404, '{"error": "Not found."}')

            def do_POST(self):
                where = self.path_here()
                if where not in ("call", "message"):
                    return self.reply(404, '{"error": "Not found."}')
                try:
                    size = int(self.headers.get("content-length") or 0)
                except ValueError:
                    size = -1
                if not 0 <= size <= MAX_BODY:
                    self.close_connection = True
                    return self.reply(413, '{"error": "That is too much text."}')
                try:
                    body = json.loads(self.rfile.read(size))
                    if where == "message":
                        host.on_message(str(body["text"])[:2000])
                        return self.reply(200, "{}")
                    return self.reply(200, json.dumps(host.call(body.get("name"), body.get("arguments") or {}), ensure_ascii=False))
                except (ValueError, KeyError, TypeError, AttributeError):
                    status, message = 400, "The request is not right."
                except PermissionError as e:
                    status, message = 403, str(e)
                except ServerDown as e:
                    status, message = 502, "The patch desk server stopped for a moment. Press Refresh to see what was saved." if "Call list_tasks" in str(e) else str(e)
                except Exception:  # noqa: BLE001
                    log.exception("a request from the page failed")
                    status, message = 500, "Something went wrong. Press Refresh."
                self.reply(status, json.dumps({"error": message}))

        return Handler


def _wire(result) -> dict:
    return result.model_dump(mode="json", by_alias=True, exclude_none=True)
