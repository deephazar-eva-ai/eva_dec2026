"""The native messaging host: Chrome starts it when the side panel (or the LLM console window)
connects, and stops it when that page closes.

Two modes, chosen by the first message:

  agent mode    hello {api_key, model, clinic_url, read_only} → ask / stop / new_chat / export_log. Runs the agent and
                sends every step as it happens. While it works, the host may ask the panel for something and wait:
                    clinic_get        → clinic_result      (a request inside the clinic tab)
                    approval_request  → approval_result    (may this tool change something?)
                ui {url} asks the panel to open the dashboard in a tab. prefill {text} is a question from the dashboard.
                watch_start / watch_check / watch_stop run week 3's deadline watch.
  console mode  hello {mode: "console", from: "start"|"now"} → sends each line of the LLM trace
                as llm_trace, as it is written; clear_trace empties the trace.

stdout carries the protocol and nothing else: a stray print would corrupt it, so sys.stdout is
pointed at stderr and logging goes to a file.
"""

from __future__ import annotations

import logging
import os
import queue
import sys
import threading
from collections import deque
from datetime import datetime
from pathlib import Path

from . import __version__
from . import trace as tracing
from .agent import run_agent
from .env import ChromeEnv, downloads_dir
from .examples import EXAMPLES
from .clinic_mcp import ClinicMcp
from .clinic_view import ClinicView
from .config import KEY_NAMES, clinic_mcp, keys_available, llm_settings, tool_loading, why_not_connected
from .llm import LLMError, make_llm
from .logs import write_logs
from .mcp_tools import AgentTools, McpToolbox, ServerDown, Stopped
from .messaging import Channel
from .rules import IST
from .tool_search import DeferredTools
from .tools import ToolError
from .ui_host import UiHost
from .watch import DeadlineWatch, summary as watch_summary

log = logging.getLogger("clinic_agent.host")


MAX_QUESTION = 20_000


class HostClosed(Exception):
    """Chrome closed the connection."""


def _run_name() -> str:
    return "chat-" + datetime.now(IST).strftime("%Y%m%d-%H%M%S")


class Host:
    def __init__(self, channel: Channel, *, llm_factory=make_llm, trace_path: Path | str | None = None,
                 logs_dir: Path | str | None = None, mcp: McpToolbox | None = None):
        self.channel = channel
        self.llm_factory = llm_factory
        self.trace_path = Path(trace_path) if trace_path else tracing.default_path()
        self.logs_dir = Path(logs_dir) if logs_dir else downloads_dir() / "logs"
        self.settings: dict | None = None
        self.pending: deque[dict] = deque()
        self._next_id = 0
        self.tracer = tracing.Tracer(self.trace_path, _run_name())
        self.contents: list = []
        self.steps: list[dict] = []
        self.watch: DeadlineWatch | None = None
        self.inbox: queue.Queue = queue.Queue()
        self.stopping = threading.Event()
        self.asking, self._asker = False, 0
        self.mcp = mcp or McpToolbox()
        self.loading = "search"
        self.tools: AgentTools = DeferredTools(self.mcp, self.approve, self.show_page)
        self.ui = UiHost(self.mcp, on_change=self.page_changed, on_message=lambda text: self.channel.send({"type": "prefill", "text": text}),
                         fill=ClinicView(lambda: self.tools.clinic, lambda: why_not_connected((self.settings or {}).get("clinic_url", ""))).fill)
        self.mcp.stopped = self.stop_pressed
        self.news: list[str] = []   # what the user changed on the dashboard since the last answer

    # ---- the main loop -------------------------------------------------------------------

    def serve(self) -> None:
        first = self.channel.receive()
        try:
            if first is None:
                return
            if first.get("type") == "hello" and first.get("mode") == "console":
                self.dispatch(first)
                return
            self.pending.append(first)
            threading.Thread(target=self._read, daemon=True, name="reader").start()
            while True:
                msg = self.pending.popleft() if self.pending else self.inbox.get()
                if msg is None:
                    return
                self.dispatch(msg)
        except (HostClosed, BrokenPipeError):
            return
        finally:
            self.ui.close()
            self.mcp.stop()
            if self.tools.clinic:
                self.tools.clinic.stop()

    def _read(self) -> None:
        """Reads in its own thread, so Stop works while the agent waits for the LLM."""
        while True:
            try:
                msg = self.channel.receive()
            except Exception:  # noqa: BLE001 — a broken frame: the connection can't be used any more
                log.exception("could not read from Chrome")
                msg = None
            if msg is None:
                self.stopping.set()
            elif msg.get("type") == "stop":
                if self.asking:
                    self.stopping.set()
            if msg is None or msg.get("type") != "stop" or self.asking:
                self.inbox.put(msg)
            if msg is None:
                return

    def wait_for(self, kind: str, rid: int) -> dict:
        """The panel's answer to a request. Other messages that arrive meanwhile are kept for later."""
        while True:
            if self.stopping.is_set() and self.inbox.empty():
                raise Stopped
            msg = self.inbox.get()
            if msg is None:
                raise HostClosed
            if msg.get("type") == "stop":
                raise Stopped
            if msg.get("type") == kind and msg.get("id") == rid:
                return msg
            self.pending.append(msg)

    def dispatch(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "hello" and msg.get("mode") == "console":
            self.console(msg)
            raise HostClosed
        if kind == "hello":
            self.hello(msg)
        elif kind == "ask":
            self.ask(str(msg.get("question") or "").strip())
        elif kind == "new_chat":
            self.contents, self.steps, self.news = [], [], []
            self.tools.new_chat()
            self.tracer.new_chat(_run_name())
            self.channel.send({"type": "cleared", "run": self.tracer.run})
        elif kind == "export_log":
            self.export_log(msg.get("name"))
        elif kind in ("watch_start", "watch_check", "watch_stop"):
            self.watch_message(kind, msg)
        elif kind in ("clinic_result", "approval_result", "stop"):
            log.warning("%s with nothing waiting for it: %s", kind, msg.get("id"))
        elif kind == "get_prompt":
            self.fill_prompt(msg)
        elif kind == "open_dashboard":
            self.open_dashboard()
        else:
            self.channel.send({"type": "error", "message": f"Unknown message type {kind!r}."})

    # ---- agent mode ----------------------------------------------------------------------

    def hello(self, msg: dict) -> None:
        """Settings from the panel. An empty key or model means: use week4/.env (or the environment)."""
        try:
            chosen = llm_settings(msg.get("provider") or None, msg.get("api_key") or None, msg.get("model") or None)
            loading = tool_loading()
        except ValueError as e:
            self.channel.send({"type": "error", "message": str(e)})
            return
        old = self.settings
        self.settings = {"llm": chosen, "clinic_url": msg.get("clinic_url") or "",
                         "key_from": "Settings" if msg.get("api_key") else (".env" if chosen.api_key else None)}
        if old and old["llm"].provider != chosen.provider and self.contents:
            # The history is kept in the provider's own format: a new provider needs a new chat.
            self.contents, self.steps = [], []
            self.tools.new_chat()
            self.tracer.new_chat(_run_name())
            self.channel.send({"type": "cleared", "run": self.tracer.run, "why": f"Switched to {chosen.label}: new chat."})
        if self.mcp.set_read_only(bool(msg.get("read_only"))):
            self.refresh_page()
        wrong = self.connect_clinic(msg.get("clinic_url") or "", loading)
        names = [t["name"] for t in self.tools.catalogue()]
        self.channel.send({
            "type": "ready", "read_only": self.mcp.read_only, "tools": len(names), "tool_loading": self.loading,
            "clinic_via": "mcp" if self.tools.clinic else "tab", "problem": " ".join(x for x in (wrong, self.tools.problem) if x), "version": __version__, "trace": str(self.trace_path), "run": self.tracer.run,
            "provider": chosen.provider, "provider_label": chosen.label, "model": chosen.model,
            "key_from": self.settings["key_from"], "keys_in_env": keys_available(),
            "prompts": [{"name": p.name, "title": p.title or p.name, "description": p.description or "",
                         "arguments": [{"name": x.name, "description": x.description or x.name, "required": bool(x.required)} for x in p.arguments or []]}
                        for p in self.mcp.prompts.values()],
            "examples": [
                {"number": e.number, "title": e.title, "questions": list(e.questions), "role": e.role, "shows": e.shows, "read_only": e.read_only}
                for e in EXAMPLES
            ],
        })

    def connect_clinic(self, clinic_url: str, loading: str) -> str:
        """The clinic app's MCP server if there is a token for it. Returns what is wrong with the settings, if anything."""
        wrong = ""
        try:
            wanted = clinic_mcp(clinic_url)
        except ValueError as e:
            wanted, wrong = None, f"{e} Until then the clinic tools use the clinic tab."
        clinic = self.tools.clinic
        if not (clinic.same(wanted) if clinic else wanted is None):
            if clinic:
                clinic.stop()
            self.tools.clinic = ClinicMcp(*wanted) if wanted else None
            if self.tools.clinic:
                self.tools.clinic.stopped = self.stop_pressed
            self.refresh_page()
        if loading != self.loading:
            self.loading = loading
            kind = DeferredTools if loading == "search" else AgentTools
            addresses, facts = self.tools.addresses, self.tools.facts   # the conversation goes on
            self.tools = kind(self.mcp, self.approve, self.show_page, clinic=self.tools.clinic)
            self.tools.addresses, self.tools.facts = addresses, facts
        return wrong

    def ask(self, question: str) -> None:
        if not question:
            self.channel.send({"type": "error", "message": "The question is empty."})
            return
        if len(question) > MAX_QUESTION:
            self.channel.send({"type": "error", "message": f"The question is {len(question):,} characters long; the limit is {MAX_QUESTION:,}. Shorten it and ask again."})
            return
        if not self.settings:
            self.hello({})  # no settings from the panel yet: use week4/.env
        chosen = self.settings["llm"]
        if not chosen.api_key:
            self.channel.send({"type": "error", "message": f"Add your {chosen.label} key: {KEY_NAMES[chosen.provider]} in week4/.env, or in Settings. Then ask again."})
            return
        env = ChromeEnv(self.clinic_get)
        self.stopping.clear()
        self.asking, self._asker = True, threading.get_ident()
        self.tools.new_question(question)
        news, self.news = self.news, []
        told = f"[Since the last answer, the user changed this on the dashboard: {'; '.join(news[-20:])}]" if news else ""
        try:
            llm = self.llm_factory(chosen, tracer=self.tracer, wait=self.wait_for_llm)
            if hasattr(llm, "post"):
                llm.post = self.until_stopped(llm.post)
            result = run_agent(question, self.contents, llm, env, on_step=self.on_step, tools=self.tools, stopped=self.stopping.is_set, news=told)
        except HostClosed:
            raise
        except Stopped:
            result = {"answer": "Stopped by you. What was already saved stays saved.", "llm_calls": 0}
            self.on_step({"kind": "stopped", "text": result["answer"]})
        except LLMError as e:
            self.on_step({"kind": "error", "text": str(e)})
            self.channel.send({"type": "error", "message": str(e)})
            return
        except Exception as e:  # noqa: BLE001 — report it and keep the host running
            log.exception("the agent failed")
            message = f"The agent failed unexpectedly ({e}). See host.log."
            self.on_step({"kind": "error", "text": message})
            self.channel.send({"type": "error", "message": message})
            return
        finally:
            self.asking = False
            if self.tools.changed and not self.tools.page_shown:
                self.refresh_page()
        self.channel.send({"type": "done", "answer": result["answer"], "llm_calls": result["llm_calls"], "run": self.tracer.run})

    def stop_pressed(self) -> bool:
        """For the servers' connections. The dashboard uses them too, from other threads: Stop is not about those."""
        return self.asking and self.stopping.is_set() and threading.get_ident() == self._asker

    def until_stopped(self, post):
        """An LLM can take a minute to answer. Stop must not: the request is left to end by itself, and its answer is dropped."""
        def run(*a, **k):
            answer: queue.Queue = queue.Queue()

            def go():
                try:
                    answer.put((post(*a, **k), None))
                except BaseException as e:  # noqa: BLE001 — raised again below, where the caller handles it
                    answer.put((None, e))

            threading.Thread(target=go, daemon=True, name="llm").start()
            while True:
                try:
                    value, error = answer.get(timeout=0.1)
                except queue.Empty:
                    if self.stopping.is_set():
                        raise Stopped from None
                    continue
                if error:
                    raise error
                return value
        return run

    def wait_for_llm(self, seconds: float) -> None:
        """The LLM is busy or its limit is reached. The panel says so, and Stop ends the wait."""
        self.on_step({"kind": "waiting", "text": f"The LLM is busy or its limit per minute is reached. Trying again in {seconds:.0f} seconds."})
        if self.stopping.wait(seconds):
            raise Stopped

    def on_step(self, step: dict) -> None:
        step = {**step, "at": datetime.now(IST).isoformat(timespec="seconds")}
        self.steps.append(step)
        self.channel.send({"type": "step", "step": step, "run": self.tracer.run})

    def clinic_get(self, path: str) -> tuple[int, str]:
        """Asks the panel to fetch `path` in the clinic tab, and waits for the answer. Other
        messages that arrive meanwhile are kept for later."""
        self._next_id += 1
        rid = self._next_id
        self.channel.send({"type": "clinic_get", "id": rid, "path": path})
        msg = self.wait_for("clinic_result", rid)
        if msg.get("error"):
            raise ToolError(str(msg["error"]))
        return int(msg.get("status") or 0), str(msg.get("body") or "")

    # ---- the patch desk: approvals and the dashboard ------------------------------------

    def approve(self, request: dict) -> dict:
        """Shows the change in the panel and waits. Only an explicit yes counts."""
        self._next_id += 1
        rid = self._next_id
        self.channel.send({"type": "approval_request", "id": rid, **request})
        try:
            msg = self.wait_for("approval_result", rid)
        except Stopped:
            self.channel.send({"type": "approval_over", "id": rid})
            raise
        answer = {"ok": msg.get("ok") is True, "all": msg.get("all") is True, "reason": str(msg.get("reason") or "")}
        said = "Approved" if answer["ok"] else "Declined"
        self.on_step({"kind": "approval", "ok": answer["ok"], "text": f"{said} by you: {request['tool']}" + (f" on {request['about']}" if request["about"] else "")
                      + (". New tasks are allowed for the rest of this answer." if answer["ok"] and answer["all"] else "") + (f" ({answer['reason']})" if answer["reason"] else "")})
        return answer

    def show_page(self, name: str, args: dict, result) -> None:
        self.channel.send({"type": "ui", "url": self.ui.show(name, args, result)})
        self.on_step({"kind": "ui", "text": "The dashboard is open in a browser tab."})

    def open_dashboard(self) -> None:
        """The panel's Dashboard button: no LLM call."""
        name = "show_patch_dashboard"
        try:
            result = self.mcp.call(name, {})
            if result.is_error:
                raise RuntimeError("the server refused")
            self.channel.send({"type": "ui", "url": self.ui.show(name, {}, result)})
        except Exception as e:  # noqa: BLE001
            log.exception("the dashboard could not be opened")
            self.channel.send({"type": "notice", "text": f"The dashboard could not be opened: {e}"})

    def fill_prompt(self, msg: dict) -> None:
        """The person picked one of the server's prompts. It goes into the question box: they read it, and press Ask."""
        args = msg.get("arguments")
        try:
            text = self.mcp.prompt(str(msg.get("name")), {str(k): str(v) for k, v in args.items()} if isinstance(args, dict) else {})
            self.channel.send({"type": "prefill", "text": text})
        except (ValueError, ServerDown) as e:
            self.channel.send({"type": "notice", "text": str(e)})
        except Exception as e:  # noqa: BLE001
            log.exception("the prompt could not be filled in")
            self.channel.send({"type": "notice", "text": f"The question could not be filled in ({type(e).__name__})."})

    def refresh_page(self) -> None:
        try:
            self.ui.refresh()
        except Exception:  # noqa: BLE001 — the page says itself that it could not refresh
            log.exception("the dashboard could not be refreshed")

    def page_changed(self, name: str, args: dict, ok: bool, text: str) -> None:
        """A button on the dashboard changed something: into the log, and the LLM hears it with the next question."""
        what = f"{name} {', '.join(f'{k}={v}' for k, v in args.items() if v not in (None, '', []))}"[:400]
        self.on_step({"kind": "ui_change", "ok": ok, "text": what + ("" if ok else f": refused. {text}")})
        if ok:
            self.news.append(what)

    # ---- the deadline watch --------------------------------------------------------------

    def watch_message(self, kind: str, msg: dict) -> None:
        if kind == "watch_stop":
            self.watch = None
            self.channel.send({"type": "watch_stopped"})
            return
        if kind == "watch_start":
            try:
                self.watch = DeadlineWatch(msg.get("threshold_hours"))
            except ValueError as e:
                self.channel.send({"type": "watch_result", "ok": False, "error": str(e), "stopped": True})
                return
        if not self.watch:
            self.channel.send({"type": "watch_result", "ok": False, "error": "The watch isn't running: start it first.", "stopped": True})
            return
        r = self.watch.check(ChromeEnv(self.clinic_get))
        if r["check"] == 1 or r["crossed"] or not r["ok"]:
            # The start, each crossing and each failure go into the log; quiet checks don't.
            self.steps.append({"kind": "watch", "text": watch_summary(r), "at": datetime.now(IST).isoformat(timespec="seconds")})
        self.channel.send({"type": "watch_result", **r, "summary": watch_summary(r)})

    def export_log(self, name: str | None) -> None:
        if not self.steps:
            self.channel.send({"type": "error", "message": "Nothing to export yet: ask a question first."})
            return
        safe = "".join(c for c in (name or self.tracer.run) if c.isalnum() or c in "-_.") or self.tracer.run
        meta = {
            "title": f"Clinic Desk Agent: {safe}",
            "model": f"{self.settings['llm'].label}: {self.settings['llm'].model}" if self.settings else None,
            "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
            "clinic": (self.settings or {}).get("clinic_url"),
            "run": self.tracer.run,
        }
        paths = write_logs(self.logs_dir, safe, steps=self.steps, contents=self.contents, meta=meta,
                           trace_entries=self.tracer.entries)
        self.channel.send({"type": "saved", "paths": [f"Downloads/clinic-desk/logs/{p.name}" for p in paths]})

    # ---- console mode --------------------------------------------------------------------

    def console(self, hello: dict) -> None:
        stop = threading.Event()

        # Where to start is fixed now, before console_ready, so nothing written after it is missed.
        entries = tracing.follow(self.trace_path, from_start=hello.get("from", "start") == "start", stop=stop)

        def pump():
            try:
                for line, entry in entries:
                    self.channel.send({"type": "llm_trace", "line": line, "entry": entry})
            except (BrokenPipeError, OSError):
                stop.set()

        self.channel.send({"type": "console_ready", "version": __version__, "trace": str(self.trace_path)})
        t = threading.Thread(target=pump, daemon=True)
        t.start()
        try:
            while not stop.is_set():
                msg = self.channel.receive()
                if msg is None:
                    break
                if msg.get("type") == "clear_trace":
                    tracing.clear(self.trace_path)
                    self.channel.send({"type": "trace_cleared"})
        finally:
            stop.set()
            t.join(timeout=2)


def _setup_logging() -> None:
    folder = tracing.default_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=folder / "host.log", level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def main() -> None:
    _setup_logging()
    # The protocol's own copy of stdout; anything printed by mistake goes to stderr instead.
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    log.info("host started by %s", sys.argv[1:2] or "?")
    try:
        Host(Channel(sys.stdin.buffer, out)).serve()
    except Exception:  # noqa: BLE001
        log.exception("host crashed")
        raise
    finally:
        log.info("host stopped")


if __name__ == "__main__":
    main()
