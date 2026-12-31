"""Shared helpers: a fake clinic environment, a scripted LLM and a demo clinic on a free port."""

from __future__ import annotations

import copy
import json
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clinic_agent.llm import Call, Reply  # noqa: E402

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)  # Sat 19 Dec 2026, 11:30 IST


def ok_json(value) -> tuple[int, str]:
    return 200, json.dumps(value)


class FakeEnv:
    """routes: path → (status, body). A path that isn't there answers 404."""

    def __init__(self, routes=None, *, now=NOW, clinic_get=None):
        self.routes = routes or {}
        self._now = now
        self.requested: list[str] = []
        if clinic_get:
            self.clinic_get = clinic_get

    def now(self):
        return self._now

    def clinic_get(self, path):
        self.requested.append(path)
        return self.routes.get(path, (404, "{}"))


class ScriptedLLM:
    """Plays back replies in order, and keeps a copy of what it was sent each time."""

    def __init__(self, replies, tracer=None):
        self.replies = list(replies)
        self.seen: list[list] = []
        self.calls: list[int] = []
        self.tracer = tracer

    def __call__(self, *, system, contents, tools, call=None):
        self.seen.append(copy.deepcopy(contents))
        self.calls.append(call)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def reply(text: str = "", calls=(), thoughts=()) -> Reply:
    parts = [{"text": t, "thought": True} for t in thoughts]
    if text:
        parts.append({"text": text})
    calls = [Call(name=c[0], args=c[1]) if isinstance(c, tuple) else c for c in calls]
    parts += [{"functionCall": {"name": c.name, "args": c.args}} for c in calls]
    return Reply(content={"role": "model", "parts": parts}, text=text, thoughts=list(thoughts), calls=calls)


def wait_for(predicate, timeout: float = 5.0, step: float = 0.02) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


PROVIDER_VARS = ["LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
                 "CLINIC_MCP_TOKEN", "CLINIC_MCP_URL", "TOOL_LOADING"]


@pytest.fixture(autouse=True)
def no_real_keys(request, monkeypatch, tmp_path):
    """Tests never see your week4/.env or the keys in your shell, except the live ones (pytest -m live)."""
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setenv("CLINIC_AGENT_ENV_FILE", str(tmp_path / "no.env"))
    for name in PROVIDER_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def demo_clinic():
    """A demo clinic on a free port; yields its URL."""
    from demo_clinic.server import make_server

    srv = make_server(0, quiet=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def trace_file(tmp_path, monkeypatch):
    p = tmp_path / "state" / "llm-trace.jsonl"
    monkeypatch.setenv("CLINIC_AGENT_TRACE", str(p))
    return p


# ---- The patch desk: a small catalogue on a local server, and an empty data folder ----------

def kev(cve, vendor, product, days_ago, ransomware=False, what="A bug that attackers use.", notes=""):
    return {"cveID": cve, "vendorProject": vendor, "product": product, "vulnerabilityName": f"{vendor} {product} Vulnerability", "shortDescription": what, "notes": notes,
            "dateAdded": (datetime.now(timezone.utc) - timedelta(days=days_ago)).date().isoformat(), "knownRansomwareCampaignUse": "Known" if ransomware else "Unknown"}


CATALOGUE = [
    kev("CVE-2026-1111", "Fortinet", "FortiOS", 10, True, "FortiOS lets an attacker in.", "https://fortiguard.example/psirt/1; https://nvd.nist.gov/vuln/detail/CVE-2026-1111"),
    kev("CVE-2026-2222", "Google", "Chromium V8", 3), kev("CVE-2026-2223", "Google", "Chromium V8", 20),
    kev("CVE-2019-3333", "Microsoft", "Windows", 2000), {"cveID": "broken"},
]


@pytest.fixture(scope="session")
def kev_url():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            raw = json.dumps({"vulnerabilities": CATALOGUE}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/kev.json"
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def desk(tmp_path, monkeypatch, kev_url):
    """The patch desk server in this process, with an empty register and the right to write. Returns call(tool, **args)."""
    import asyncio

    from fastmcp import Client

    from patch_desk import server

    monkeypatch.setenv("DESK_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    monkeypatch.setenv("DESK_SCOPES", "desk:read desk:write")

    def call(tool, **args):
        async def go():
            async with Client(server.mcp) as c:
                return await c.call_tool(tool, args, raise_on_error=False)

        return asyncio.run(go())

    return call


# ---- A fake Gemini and the real host as a subprocess ---------------------------------------

class FakeGemini:
    """An HTTP server with scripted replies, in order. It answers in Gemini's format, or in
    OpenRouter's (OpenAI's) when the request is to /chat/completions."""

    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.replies: list = []
        self.requests: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                fake.requests.append({"path": self.path, "key": self.headers.get("x-goog-api-key"),
                                      "authorization": self.headers.get("authorization"), "body": body})
                r = fake.replies.pop(0) if fake.replies else ("error", 500, "no scripted reply")
                status, payload = fake.render(r, openai=self.path.endswith("/chat/completions"))
                raw = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        root = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.base = f"{root}/v1beta"
        self.openrouter_base = f"{root}/api/v1"

    @staticmethod
    def render(r, openai: bool):
        kind = r[0]
        if kind == "error":
            return r[1], {"error": {"message": r[2]}}
        text = r[1] if kind == "text" else r[3]
        if openai:
            msg = {"role": "assistant", "content": text or None}
            if kind == "call":
                msg["tool_calls"] = [{"id": f"call_{r[1]}", "type": "function",
                                      "function": {"name": r[1], "arguments": json.dumps(r[2])}}]
            return 200, {"choices": [{"message": msg, "finish_reason": "tool_calls" if kind == "call" else "stop"}],
                         "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13}}
        parts = ([{"text": text}] if text else []) + ([{"functionCall": {"name": r[1], "args": r[2]}}] if kind == "call" else [])
        return 200, {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}],
                     "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "totalTokenCount": 13}}

    def text(self, text):
        self.replies.append(("text", text))

    def call(self, name, args, text=""):
        self.replies.append(("call", name, args, text))

    def error(self, status, message):
        self.replies.append(("error", status, message))


@pytest.fixture
def fake_gemini():
    g = FakeGemini()
    yield g
    g.server.shutdown()
    g.server.server_close()


class HostProcess:
    """The real native messaging host, started as Chrome starts it: frames on stdin and stdout."""

    def __init__(self, env: dict, code: str | None = None):
        import os
        import queue
        import subprocess

        from clinic_agent.messaging import encode, read_message

        self._encode = encode
        argv = [sys.executable, "-c", code] if code else [sys.executable, "-m", "clinic_agent.host", "chrome-extension://test/"]
        self.p = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env={**os.environ, **env})
        self.q: "queue.Queue" = queue.Queue()

        def pump():
            while True:
                m = read_message(self.p.stdout)
                self.q.put(m)
                if m is None:
                    return

        threading.Thread(target=pump, daemon=True).start()

    def send(self, msg: dict) -> None:
        self.p.stdin.write(self._encode(msg))
        self.p.stdin.flush()

    def recv(self, timeout: float = 10) -> dict:
        m = self.q.get(timeout=timeout)
        assert m is not None, "the host closed its output: " + self.p.stderr.read().decode()[-2000:]
        return m

    def until(self, kind: str, timeout: float = 10, answer=None, approve=None) -> list[dict]:
        """Messages up to and including the first of type `kind`. `answer(path)` replies to clinic_get, `approve(request)` to approval_request."""
        got = []
        while True:
            m = self.recv(timeout)
            got.append(m)
            if m["type"] == "clinic_get" and answer:
                self.send({"type": "clinic_result", "id": m["id"], **answer(m["path"])})
            if m["type"] == "approval_request" and approve:
                self.send({"type": "approval_result", "id": m["id"], **approve(m)})
            if m["type"] == kind:
                return got

    def close(self) -> tuple[bytes, bytes]:
        """Closes stdin as Chrome does; returns what was left on stdout, and stderr."""
        self.p.stdin.close()
        self.p.wait(timeout=10)
        rest = []
        while not self.q.empty():
            m = self.q.get()
            if m is not None:
                rest.append(m)
        return rest, self.p.stderr.read()


@pytest.fixture
def host_env(tmp_path, fake_gemini, kev_url):
    """Where a host subprocess keeps its files: all inside tmp_path."""
    return {
        "HOME": str(tmp_path / "home"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "CLINIC_AGENT_TRACE": str(tmp_path / "state" / "llm-trace.jsonl"),
        "CLINIC_AGENT_GEMINI_BASE": fake_gemini.base,
        "CLINIC_AGENT_OPENROUTER_BASE": fake_gemini.openrouter_base,
        "CLINIC_AGENT_ENV_FILE": str(tmp_path / "no.env"),   # never your real week4/.env
        **{name: "" for name in PROVIDER_VARS},
        "PYTHONPATH": str(ROOT),
        "DESK_DATA_DIR": str(tmp_path / "data"),             # never your real register
        "DESK_KEV_URL": kev_url,
    }


# ---- The clinic app's MCP server: the same guard and tools as clinicd's, with made-up answers ---

class FakeClinicMcp:
    """Real MCP over HTTP on a free port. `tokens`: token -> the tools the owner chose for it. `answers`: tool -> its answer."""

    TOKEN = "cmt_TESTTOKEN"

    def __init__(self):
        import socket

        import uvicorn
        from fastmcp import FastMCP

        self.answers = {
            "get_device_inventory": {"devices_checked": 1, "devices": [{"device": "PC-01"}]}, "get_backup_status": {"state": "problem"}, "get_next_actions": {"actions": []},
            "get_security_checklist": {"controls": []}, "get_readiness_gaps": {"rules": []}, "get_vendor_status": {"vendors": []}, "get_notice_status": {"languages": []},
            "get_training_status": {"by_role": {}},
        }
        self.tokens = {self.TOKEN: set(self.answers)}
        self.calls: list[tuple[str, dict]] = []
        self.requests: list[str] = []     # the authorization header of each
        self.broken = ""                  # a message: every call is refused with it
        fake, server = self, FastMCP("clinic")
        self.mcp = server                 # a test may add tools
        read = {"readOnlyHint": True}

        def answer(name, **args):
            if fake.broken:
                raise ValueError(fake.broken)
            fake.calls.append((name, args))
            return fake.answers[name]

        @server.tool(description="Reads the clinic's inventory of devices: which device, which version, what must be updated.", annotations=read)
        def get_device_inventory(only_problems: bool) -> dict:
            return answer("get_device_inventory", only_problems=only_problems)

        @server.tool(description="Reads whether the clinic's backups are in order, and when the last good backup was made.", annotations=read)
        def get_backup_status() -> dict:
            return answer("get_backup_status")

        @server.tool(description="Reads what the clinic should fix first: what is urgent or overdue.", annotations=read)
        def get_next_actions(level: str) -> dict:
            return answer("get_next_actions", level=level)

        @server.tool(description="Reads the Rule 6 security safeguards checklist.", annotations=read)
        def get_security_checklist(only_open: bool) -> dict:
            return answer("get_security_checklist", only_open=only_open)

        @server.tool(description="Reads the readiness checklist: is the clinic ready for each Rule.", annotations=read)
        def get_readiness_gaps(only_gaps: bool) -> dict:
            return answer("get_readiness_gaps", only_gaps=only_gaps)

        @server.tool(description="Reads the vendors: agreements, contract clauses and reviews.", annotations=read)
        def get_vendor_status(only_problems: bool) -> dict:
            return answer("get_vendor_status", only_problems=only_problems)

        @server.tool(description="Reads the state of the privacy notice and its languages.", annotations=read)
        def get_notice_status(only_problems: bool) -> dict:
            return answer("get_notice_status", only_problems=only_problems)

        @server.tool(description="Reads staff training as counts.", annotations=read)
        def get_training_status(only_overdue: bool) -> dict:
            return answer("get_training_status", only_overdue=only_overdue)

        @server.tool(description="Not marked as only reading, so the agent must never offer it.")
        def erase_everything() -> dict:
            return answer("erase_everything")

        self.tokens[self.TOKEN].add("erase_everything")
        inner = server.http_app(path="/mcp", stateless_http=True, json_response=True)

        async def app(scope, receive, send):
            if scope["type"] != "http":
                return await inner(scope, receive, send)
            auth = dict(scope["headers"]).get(b"authorization", b"").decode()
            fake.requests.append(auth)
            allowed = fake.tokens.get(auth.removeprefix("Bearer "))
            if allowed is None:
                raw = b'{"message": "This token is not valid."}'
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())]})
                return await send({"type": "http.response.body", "body": raw})
            parts = []

            async def keep(message):   # tools/list shows only the token's tools, as clinicd does
                if message["type"] == "http.response.start":
                    parts.append(message)
                    return
                parts.append(message)
                if message.get("more_body"):
                    return
                raw = b"".join(m.get("body", b"") for m in parts[1:])
                try:
                    j = json.loads(raw)
                    if "tools" in (j.get("result") or {}):
                        j["result"]["tools"] = [t for t in j["result"]["tools"] if t["name"] in allowed]
                        raw = json.dumps(j).encode()
                except (ValueError, AttributeError):
                    pass
                head = [(k, v) for k, v in parts[0]["headers"] if k.lower() != b"content-length"] + [(b"content-length", str(len(raw)).encode())]
                await send({**parts[0], "headers": head})
                await send({"type": "http.response.body", "body": raw})

            await inner(scope, receive, keep)

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.place = f"http://127.0.0.1:{sock.getsockname()[1]}"
        self.url = f"{self.place}/mcp"
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True)
        self.thread.start()
        assert wait_for(lambda: self.server.started, 15)

    def close(self):
        self.server.should_exit = True
        self.thread.join(10)


@pytest.fixture
def clinic_app():
    c = FakeClinicMcp()
    yield c
    c.close()
