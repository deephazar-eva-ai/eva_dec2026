"""The LLM trace: every request sent to Gemini and every response, one JSON line each.

Whatever runs the agent (the Chrome host, cli/run.py, the live pytest tests) appends to the same
file, and the LLM console follows it: the console window through its own host in console mode,
or `python -m clinic_agent.console` in a terminal.

The API key is never written: it is redacted before a line is made.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .rules import IST

MAX_BYTES = 20 * 1024 * 1024
_SECRET_HEADERS = {"x-goog-api-key", "authorization", "cookie"}


def default_path() -> Path:
    if os.environ.get("CLINIC_AGENT_TRACE"):
        return Path(os.environ["CLINIC_AGENT_TRACE"])
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state / "clinic-agent" / "llm-trace.jsonl"


def redact(secret: str | None) -> str:
    """Shows only the first 4 characters: enough to tell keys apart, useless to anyone else."""
    if not secret:
        return ""
    if secret.startswith("Bearer "):
        return "Bearer " + redact(secret[7:])
    return secret[:4] + "…redacted"


def _now_text() -> str:
    d = datetime.now(IST)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}+05:30"


class Tracer:
    """Appends trace entries for one conversation ("run") and keeps them for its logs."""

    def __init__(self, path: Path | str | None = None, run: str = "chat", *, max_bytes: int = MAX_BYTES):
        self.path = Path(path) if path else default_path()
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self.new_chat(run)

    def new_chat(self, run: str) -> None:
        """A new conversation: a new run name, and the history count starts again."""
        self.run = run
        self.entries: list[dict] = []
        self._last_items = 0

    # ---- what llm.py and agent.py report -------------------------------------------------

    def question(self, text: str) -> None:
        self._write({"phase": "question", "question": text})

    def request(self, *, call, attempt: int, model: str, url: str, headers: dict, body: dict,
                history_items: int | None = None, provider: str | None = None) -> None:
        # history_items: the conversation's length (OpenRouter's messages also hold the system prompt).
        items = len(body.get("contents") or []) if history_items is None else history_items
        new = items - self._last_items if attempt == 1 else 0
        if attempt == 1:
            self._last_items = items
        self._write({
            "phase": "request", "call": call, "attempt": attempt, "provider": provider or "gemini", "model": model,
            "url": re.sub(r"([?&]key=)[^&]+", r"\1redacted", url),
            "headers": {k: (redact(v) if k.lower() in _SECRET_HEADERS else v) for k, v in headers.items()},
            "history_items": items, "new_items": max(new, 0),
            "bytes": len(json.dumps(body, ensure_ascii=False).encode()),
            "body": body,
        })

    def response(self, *, call, attempt: int, status: int, ms: int, body, finish_reason=None, usage=None) -> None:
        self._write({
            "phase": "response", "call": call, "attempt": attempt, "status": status, "ms": ms,
            "finish_reason": finish_reason, "usage": usage, "body": body,
        })

    def retry(self, *, call, attempt: int, status: int, wait_s: float) -> None:
        self._write({"phase": "retry", "call": call, "attempt": attempt + 1, "status": status, "wait_s": wait_s})

    def failure(self, *, call, attempt: int, message: str) -> None:
        self._write({"phase": "failure", "call": call, "attempt": attempt, "message": message})

    # ---- the file ------------------------------------------------------------------------

    def _write(self, entry: dict) -> None:
        entry = {"run": self.run, "at": _now_text(), **entry}
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            self.entries.append(entry)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if self.path.stat().st_size + len(line) > self.max_bytes:
                    os.replace(self.path, self.path.with_name(self.path.stem + ".1.jsonl"))
            except FileNotFoundError:
                pass
            # One write of a whole line, in append mode: a reader never sees half of two lines.
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line.encode())
            finally:
                os.close(fd)


def clear(path: Path | str | None = None) -> None:
    """Empties the trace (and removes the rolled-over file)."""
    p = Path(path) if path else default_path()
    if p.exists():
        with open(p, "w"):
            pass
    p.with_name(p.stem + ".1.jsonl").unlink(missing_ok=True)


def follow(path: Path | str | None = None, *, from_start: bool = True, stop: threading.Event | None = None,
           poll: float = 0.2) -> Iterator[tuple[int, dict]]:
    """Yields (line number, entry) for each complete line, now and as lines are added, until `stop`
    is set. A half-written last line waits until it is complete. If the file is emptied or rolled
    over, it starts again from its first line.

    With from_start=False, what is in the file at the moment of this call is skipped (its lines
    still count, so the numbers stay right); anything written after the call is yielded."""
    p = Path(path) if path else default_path()
    offset, line_no, inode = 0, 0, None
    if not from_start:
        try:
            with open(p, "rb") as f:
                data = f.read()
                inode = os.fstat(f.fileno()).st_ino
            offset = data.rfind(b"\n") + 1   # a half-written last line is not skipped
            line_no = data[:offset].count(b"\n")
        except FileNotFoundError:
            pass
    return _follow(p, offset, line_no, inode, stop or threading.Event(), poll)


def _follow(p: Path, offset: int, line_no: int, start_inode, stop: threading.Event, poll: float):
    f = None
    inode = None
    buf = b""
    try:
        while not stop.is_set():
            if f is None:
                try:
                    f = open(p, "rb")
                except FileNotFoundError:
                    offset, line_no, start_inode = 0, 0, None
                    stop.wait(poll)
                    continue
                inode = os.fstat(f.fileno()).st_ino
                buf = b""
                if start_inode is not None and inode == start_inode and offset <= os.fstat(f.fileno()).st_size:
                    f.seek(offset)
                else:
                    line_no = 0
                start_inode = None  # only the first open skips
            chunk = f.readline()
            if chunk:
                buf += chunk
                if not buf.endswith(b"\n"):
                    continue
                line, buf = buf, b""
                line_no += 1
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                yield line_no, entry
                continue
            # Nothing new: was the file emptied, or replaced?
            try:
                st = os.stat(p)
                replaced = st.st_ino != inode or st.st_size < f.tell()
            except FileNotFoundError:
                replaced = True
            if replaced:
                f.close()
                f = None
                line_no = 0
                continue
            stop.wait(poll)
    finally:
        if f:
            f.close()


def read_all(path: Path | str | None = None) -> list[dict]:
    p = Path(path) if path else default_path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out

