"""The native messaging host: Chrome starts it when the side panel (or the LLM console window)
connects, and stops it when that page closes.

Two modes, chosen by the first message:

  agent mode    hello {api_key, model, clinic_url} → ask / new_chat / export_log. Runs the agent and
                sends every step as it happens. A clinic tool sends clinic_get and waits for the
                panel's clinic_result. watch_start {threshold_hours} / watch_check / watch_stop run
                the deadline watch (clinic_agent/watch.py): each check answers watch_result, with
                no LLM call; the panel's timer sends watch_check.
  console mode  hello {mode: "console", from: "start"|"now"} → sends each line of the LLM trace
                as llm_trace, as it is written; clear_trace empties the trace.

stdout carries the protocol and nothing else: a stray print would corrupt it, so sys.stdout is
pointed at stderr and logging goes to a file.
"""

from __future__ import annotations

import logging
import os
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
from .config import KEY_NAMES, keys_available, llm_settings
from .llm import LLMError, make_llm
from .logs import write_logs
from .messaging import Channel
from .rules import IST
from .tools import ToolError
from .watch import DeadlineWatch, summary as watch_summary

log = logging.getLogger("clinic_agent.host")


class HostClosed(Exception):
    """Chrome closed the connection."""


def _run_name() -> str:
    return "chat-" + datetime.now(IST).strftime("%Y%m%d-%H%M%S")


class Host:
    def __init__(self, channel: Channel, *, llm_factory=make_llm, trace_path: Path | str | None = None,
                 reports_dir: Path | str | None = None, logs_dir: Path | str | None = None):
        self.channel = channel
        self.llm_factory = llm_factory
        self.trace_path = Path(trace_path) if trace_path else tracing.default_path()
        self.reports_dir = reports_dir
        self.logs_dir = Path(logs_dir) if logs_dir else downloads_dir() / "logs"
        self.settings: dict | None = None
        self.pending: deque[dict] = deque()
        self._next_id = 0
        self.tracer = tracing.Tracer(self.trace_path, _run_name())
        self.contents: list = []
        self.steps: list[dict] = []
        self.watch: DeadlineWatch | None = None

    # ---- the main loop -------------------------------------------------------------------

    def serve(self) -> None:
        try:
            while True:
                msg = self.pending.popleft() if self.pending else self.channel.receive()
                if msg is None:
                    return
                self.dispatch(msg)
        except (HostClosed, BrokenPipeError):
            return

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
            self.contents, self.steps = [], []
            self.tracer.new_chat(_run_name())
            self.channel.send({"type": "cleared", "run": self.tracer.run})
        elif kind == "export_log":
            self.export_log(msg.get("name"))
        elif kind in ("watch_start", "watch_check", "watch_stop"):
            self.watch_message(kind, msg)
        elif kind == "clinic_result":
            log.warning("clinic_result with no request waiting: %s", msg.get("id"))
        else:
            self.channel.send({"type": "error", "message": f"Unknown message type {kind!r}."})

    # ---- agent mode ----------------------------------------------------------------------

    def hello(self, msg: dict) -> None:
        """Settings from the panel. An empty key or model means: use week3/.env (or the environment)."""
        try:
            chosen = llm_settings(msg.get("provider") or None, msg.get("api_key") or None, msg.get("model") or None)
        except ValueError as e:
            self.channel.send({"type": "error", "message": str(e)})
            return
        old = self.settings
        self.settings = {"llm": chosen, "clinic_url": msg.get("clinic_url") or "",
                         "key_from": "Settings" if msg.get("api_key") else (".env" if chosen.api_key else None)}
        if old and old["llm"].provider != chosen.provider and self.contents:
            # The history is kept in the provider's own format: a new provider needs a new chat.
            self.contents, self.steps = [], []
            self.tracer.new_chat(_run_name())
            self.channel.send({"type": "cleared", "run": self.tracer.run, "why": f"Switched to {chosen.label}: new chat."})
        self.channel.send({
            "type": "ready", "version": __version__, "trace": str(self.trace_path), "run": self.tracer.run,
            "provider": chosen.provider, "provider_label": chosen.label, "model": chosen.model,
            "key_from": self.settings["key_from"], "keys_in_env": keys_available(),
            "examples": [
                {"number": e.number, "title": e.title, "questions": list(e.questions), "role": e.role, "shows": e.shows}
                for e in EXAMPLES
            ],
        })

    def ask(self, question: str) -> None:
        if not question:
            self.channel.send({"type": "error", "message": "The question is empty."})
            return
        if not self.settings:
            self.hello({})  # no settings from the panel yet: use week3/.env
        chosen = self.settings["llm"]
        if not chosen.api_key:
            self.channel.send({"type": "error", "message": f"Add your {chosen.label} key: {KEY_NAMES[chosen.provider]} in week3/.env, or in Settings. Then ask again."})
            return
        env = ChromeEnv(self.clinic_get, reports_dir=self.reports_dir)
        try:
            llm = self.llm_factory(chosen, tracer=self.tracer)
            result = run_agent(question, self.contents, llm, env, on_step=self.on_step)
        except HostClosed:
            raise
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
        self.channel.send({"type": "done", "answer": result["answer"], "llm_calls": result["llm_calls"], "run": self.tracer.run})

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
        while True:
            msg = self.channel.receive()
            if msg is None:
                raise HostClosed
            if msg.get("type") == "clinic_result" and msg.get("id") == rid:
                if msg.get("error"):
                    raise ToolError(str(msg["error"]))
                return int(msg.get("status") or 0), str(msg.get("body") or "")
            self.pending.append(msg)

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
        r = self.watch.check(ChromeEnv(self.clinic_get, reports_dir=self.reports_dir))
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
            "title": f"Clinic Compliance Agent: {safe}",
            "model": f"{self.settings['llm'].label}: {self.settings['llm'].model}" if self.settings else None,
            "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
            "clinic": (self.settings or {}).get("clinic_url"),
            "run": self.tracer.run,
        }
        paths = write_logs(self.logs_dir, safe, steps=self.steps, contents=self.contents, meta=meta,
                           trace_entries=self.tracer.entries)
        self.channel.send({"type": "saved", "paths": [f"Downloads/clinic-agent/logs/{p.name}" for p in paths]})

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
