"""Native messaging frames: round trip, the end of input, and the 1 MB limit."""

import io
import struct

from clinic_agent.messaging import FIT_BYTES, MAX_FROM_HOST, Channel, encode, fit, read_message


def test_round_trip_with_non_ascii():
    msg = {"type": "step", "step": {"kind": "answer", "text": "Up to ₹250 crore · नोटिस मराठी में नहीं है"}}
    frame = encode(msg)
    assert struct.unpack("=I", frame[:4])[0] == len(frame) - 4
    assert read_message(io.BytesIO(frame)) == msg


def test_several_messages_in_a_row():
    stream = io.BytesIO(encode({"a": 1}) + encode({"b": 2}))
    assert [read_message(stream), read_message(stream), read_message(stream)] == [{"a": 1}, {"b": 2}, None]


def test_the_end_of_input_or_a_short_read_means_closed():
    assert read_message(io.BytesIO(b"")) is None
    assert read_message(io.BytesIO(b"\x10\x00")) is None                       # half a header
    assert read_message(io.BytesIO(struct.pack("=I", 100) + b'{"a":')) is None  # half a body


class Trickle(io.RawIOBase):
    """Gives one byte per read, as a pipe may."""

    def __init__(self, data):
        self.data = data

    def readable(self):
        return True

    def read(self, n=-1):
        if not self.data:
            return b""
        b, self.data = self.data[:1], self.data[1:]
        return b


def test_a_message_split_across_many_reads():
    assert read_message(Trickle(encode({"type": "hello", "text": "x" * 50}))) == {"type": "hello", "text": "x" * 50}


def test_small_messages_are_untouched():
    msg = {"type": "step", "step": {"kind": "tool_result", "result": {"ok": True, "data": "x" * 1000}}}
    assert fit(msg) is msg


def test_a_big_step_is_cut_with_a_note():
    msg = {"type": "step", "step": {"kind": "tool_result", "name": "t", "result": {"ok": True, "data": "x" * (FIT_BYTES + 10)}}}
    out = fit(msg)
    assert len(encode(out)) < 10_000
    assert out["step"]["result"]["truncated"] is True
    assert "see the exported log" in out["step"]["result"]["note"]
    assert out["step"]["name"] == "t"


def test_a_big_trace_entry_points_to_its_line():
    msg = {"type": "llm_trace", "line": 42, "entry": {"phase": "request", "call": 3, "body": {"contents": ["y" * (FIT_BYTES + 1)]}}}
    out = fit(msg)
    assert out["entry"]["body"]["note"] == "full entry in llm-trace.jsonl, line 42"
    assert out["entry"]["call"] == 3
    assert len(encode(out)) < MAX_FROM_HOST


def test_an_unknown_big_message_is_replaced():
    out = fit({"type": "other", "x": "z" * (FIT_BYTES + 1)})
    assert out == {"type": "other", "truncated": True, "note": "This message was too large to show."}


def test_channel_sends_fitted_frames():
    out = io.BytesIO()
    Channel(io.BytesIO(), out).send({"type": "step", "step": {"kind": "answer", "text": "x" * (FIT_BYTES + 1)}})
    out.seek(0)
    assert read_message(out)["step"]["text"]["truncated"] is True
