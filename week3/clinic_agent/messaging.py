"""Chrome native messaging: each message is UTF-8 JSON after a 4-byte length in native byte order.

Chrome refuses a message from the host over 1 MB, so anything over FIT_BYTES is cut down first
(the full version stays in the exported log or the trace file).
"""

from __future__ import annotations

import json
import struct
import threading
from typing import BinaryIO

MAX_FROM_HOST = 1024 * 1024
FIT_BYTES = 512 * 1024
_PREVIEW = 4000


def encode(message: dict) -> bytes:
    data = json.dumps(message, ensure_ascii=False).encode("utf-8")
    return struct.pack("=I", len(data)) + data


def _read_exactly(stream: BinaryIO, n: int) -> bytes | None:
    buf = b""
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def read_message(stream: BinaryIO) -> dict | None:
    """The next message, or None when Chrome has closed the connection (or the input ends mid-message)."""
    header = _read_exactly(stream, 4)
    if header is None:
        return None
    (length,) = struct.unpack("=I", header)
    body = _read_exactly(stream, length)
    if body is None:
        return None
    return json.loads(body.decode("utf-8"))


def _cut(value, note: str) -> dict:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return {"truncated": True, "characters": len(text), "preview": text[:_PREVIEW], "note": note}


def fit(message: dict, limit: int = FIT_BYTES) -> dict:
    """The message as it is if it is small enough; otherwise its big part cut down, with a note."""
    if len(json.dumps(message, ensure_ascii=False).encode("utf-8")) <= limit:
        return message
    kind = message.get("type")
    if kind == "step":
        step = dict(message["step"])
        for key in ("result", "args", "text"):
            if key in step:
                step[key] = _cut(step[key], "…truncated, see the exported log")
        return {**message, "step": step}
    if kind == "llm_trace":
        entry = dict(message["entry"])
        entry["body"] = _cut(entry.get("body"), f"full entry in llm-trace.jsonl, line {message.get('line', '?')}")
        return {**message, "entry": entry}
    return {"type": kind, "truncated": True, "note": "This message was too large to show."}


class Channel:
    """Both directions of the connection. send() may be called from several threads."""

    def __init__(self, inp: BinaryIO, out: BinaryIO):
        self.inp = inp
        self.out = out
        self._lock = threading.Lock()

    def receive(self) -> dict | None:
        return read_message(self.inp)

    def send(self, message: dict) -> None:
        frame = encode(fit(message))
        with self._lock:
            self.out.write(frame)
            self.out.flush()
