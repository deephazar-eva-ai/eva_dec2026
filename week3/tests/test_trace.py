"""The LLM trace: what is written per call, the history counts, redaction, roll-over and following."""

import json
import os
import threading

from clinic_agent.agent import run_agent
from clinic_agent.llm import GeminiLLM
from clinic_agent.trace import Tracer, clear, default_path, follow, read_all, redact
from conftest import FakeEnv, wait_for

OK = {"candidates": [{"content": {"role": "model", "parts": [{"text": "Done."}]}, "finishReason": "STOP"}]}
CALL = {"candidates": [{"content": {"role": "model", "parts": [
    {"functionCall": {"name": "dpdp_penalty_lookup", "args": {"obligation": "other"}}}]}}]}


def post_with(*answers):
    answers = list(answers)

    def post(url, headers, body):
        return 200, json.dumps(answers.pop(0)).encode()

    return post


def test_one_request_and_one_response_per_call_matching_the_agent_steps(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl", "example-x")
    llm = GeminiLLM("AIzaKEY", post=post_with(CALL, OK, OK), tracer=tracer)
    contents, steps = [], []
    run_agent("first?", contents, llm, FakeEnv(), on_step=steps.append)
    run_agent("second?", contents, llm, FakeEnv(), on_step=steps.append)
    e = read_all(tmp_path / "t.jsonl")
    assert [x["phase"] for x in e] == ["question", "request", "response", "request", "response", "question", "request", "response"]
    reqs = [x for x in e if x["phase"] == "request"]
    assert [r["call"] for r in reqs] == [s["n"] for s in steps if s["kind"] == "llm_call"] == [1, 2, 1]
    assert [r["history_items"] for r in reqs] == [s["history_items"] for s in steps if s["kind"] == "llm_call"] == [1, 3, 5]
    # new since the last request: the question; the model turn + results; the answer + question 2
    assert [r["new_items"] for r in reqs] == [1, 2, 2]
    assert e[0]["question"] == "first?" and e[5]["question"] == "second?"
    assert all(x["run"] == "example-x" for x in e)
    assert tracer.entries == e   # kept in memory too, for the exported log


def test_the_raw_key_never_reaches_the_file(tmp_path):
    key = "AIzaSyD-THIS-IS-THE-WHOLE-SECRET-KEY"
    tracer = Tracer(tmp_path / "t.jsonl")
    GeminiLLM(key, post=post_with(OK), tracer=tracer)(system="", contents=[], tools=[], call=1)
    text = (tmp_path / "t.jsonl").read_text()
    assert key not in text and "THIS-IS-THE-WHOLE" not in text
    assert redact(key) == "AIza…redacted" and redact("") == ""


def test_a_key_in_the_url_is_redacted_too(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl")
    tracer.request(call=1, attempt=1, model="m", url="https://x/y?key=SECRET&alt=json", headers={}, body={})
    assert read_all(tmp_path / "t.jsonl")[0]["url"] == "https://x/y?key=redacted&alt=json"


def test_new_chat_restarts_the_counts(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl", "a")
    tracer.request(call=1, attempt=1, model="m", url="u", headers={}, body={"contents": [1, 2, 3]})
    tracer.new_chat("b")
    tracer.request(call=1, attempt=1, model="m", url="u", headers={}, body={"contents": [1]})
    last = read_all(tmp_path / "t.jsonl")[-1]
    assert (last["run"], last["new_items"]) == ("b", 1)
    assert len(tracer.entries) == 1


def test_a_retry_request_has_no_new_items(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl")
    tracer.request(call=1, attempt=1, model="m", url="u", headers={}, body={"contents": [1, 2]})
    tracer.request(call=1, attempt=2, model="m", url="u", headers={}, body={"contents": [1, 2]})
    assert [e["new_items"] for e in read_all(tmp_path / "t.jsonl")] == [2, 0]


def test_the_file_rolls_over_at_the_size_limit(tmp_path):
    p = tmp_path / "t.jsonl"
    tracer = Tracer(p, max_bytes=2000)
    for i in range(20):
        tracer.question("x" * 200)
    assert (tmp_path / "t.1.jsonl").exists()
    assert p.stat().st_size <= 2000
    clear(p)
    assert p.read_text() == "" and not (tmp_path / "t.1.jsonl").exists()


def test_the_file_is_private_to_the_user(tmp_path):
    Tracer(tmp_path / "t.jsonl").question("q")
    assert oct((tmp_path / "t.jsonl").stat().st_mode & 0o777) == "0o600"


def test_default_path(monkeypatch, tmp_path):
    monkeypatch.delenv("CLINIC_AGENT_TRACE", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert default_path() == tmp_path / "clinic-agent" / "llm-trace.jsonl"
    monkeypatch.setenv("CLINIC_AGENT_TRACE", "/x/y.jsonl")
    assert str(default_path()) == "/x/y.jsonl"


def _collect(path, **kw):
    got, stop = [], threading.Event()
    entries = follow(path, stop=stop, poll=0.01, **kw)   # the starting point is fixed here, as in the host
    t = threading.Thread(target=lambda: [got.append(x) for x in entries], daemon=True)
    t.start()
    return got, stop, t


def test_follow_replays_then_picks_up_new_lines(tmp_path):
    p = tmp_path / "t.jsonl"
    tracer = Tracer(p, "r")
    tracer.question("one")
    got, stop, t = _collect(p)
    assert wait_for(lambda: len(got) == 1)
    tracer.question("two")
    assert wait_for(lambda: len(got) == 2)
    stop.set()
    t.join(1)
    assert [(n, e["question"]) for n, e in got] == [(1, "one"), (2, "two")]


def test_follow_from_now_skips_old_lines_but_keeps_line_numbers(tmp_path):
    p = tmp_path / "t.jsonl"
    tracer = Tracer(p)
    tracer.question("old")
    got, stop, t = _collect(p, from_start=False)
    tracer.question("new")
    assert wait_for(lambda: len(got) == 1)
    stop.set()
    assert got[0][0] == 2 and got[0][1]["question"] == "new"


def test_follow_waits_for_a_half_written_line(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text("")
    got, stop, t = _collect(p)
    with open(p, "a") as f:
        f.write('{"phase": "question", "quest')
        f.flush()
        assert not wait_for(lambda: got, timeout=0.2)
        f.write('ion": "q"}\n')
    assert wait_for(lambda: len(got) == 1)
    stop.set()
    assert got[0][1] == {"phase": "question", "question": "q"}


def test_follow_waits_for_the_file_and_restarts_after_a_clear(tmp_path):
    p = tmp_path / "later.jsonl"
    got, stop, t = _collect(p, from_start=False)   # no file yet: everything written later is new
    tracer = Tracer(p)
    tracer.question("a")
    tracer.question("b")
    assert wait_for(lambda: len(got) == 2)
    clear(p)
    tracer.question("c")
    assert wait_for(lambda: len(got) == 3)
    stop.set()
    assert got[2] == (1, got[2][1]) and got[2][1]["question"] == "c"


def test_follow_skips_a_corrupt_line(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text('not json\n{"phase": "question", "question": "ok"}\n')
    got, stop, t = _collect(p)
    assert wait_for(lambda: len(got) == 1)
    stop.set()
    assert got[0] == (2, {"phase": "question", "question": "ok"})


def test_two_writers_never_interleave_lines(tmp_path):
    p = tmp_path / "t.jsonl"
    a, b = Tracer(p, "a"), Tracer(p, "b")
    threads = [threading.Thread(target=lambda t=t: [t.question("x" * 3000) for _ in range(50)]) for t in (a, b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = p.read_text().splitlines()
    assert len(lines) == 100 and all(json.loads(line)["question"] == "x" * 3000 for line in lines)
    assert os.path.getsize(p) > 0


def test_bearer_tokens_keep_their_prefix_only(tmp_path):
    assert redact("Bearer sk-or-v1-abcdef") == "Bearer sk-o…redacted"
    tracer = Tracer(tmp_path / "t.jsonl")
    tracer.request(call=1, attempt=1, model="m", url="u", headers={"Authorization": "Bearer sk-or-v1-abcdef"},
                   body={"messages": [{"role": "system"}, {"role": "user"}]}, history_items=1, provider="openrouter")
    e = read_all(tmp_path / "t.jsonl")[0]
    assert e["headers"]["Authorization"] == "Bearer sk-o…redacted"
    assert (e["history_items"], e["provider"]) == (1, "openrouter")
    assert "abcdef" not in (tmp_path / "t.jsonl").read_text()
