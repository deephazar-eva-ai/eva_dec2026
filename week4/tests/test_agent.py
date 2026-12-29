"""The loop with a scripted LLM: the whole history every call, tool results go back, errors are
recovered from, and it stops."""

from clinic_agent.agent import MAX_LLM_CALLS, run_agent, system_prompt
from clinic_agent.llm import Reply
from conftest import NOW, FakeEnv, ScriptedLLM, ok_json, reply

ENV = FakeEnv()
CERT = ("deadline_calculator", {"rule": "cert_in_6h", "start": "2026-12-19T09:40:00+05:30"})


def test_the_whole_history_is_sent_on_every_call_across_questions():
    llm = ScriptedLLM([reply("Checking the CERT-In deadline.", [CERT]), reply("Due at 15:40 IST."), reply("Still 15:40.")])
    contents, steps = [], []
    r1 = run_agent("When is CERT-In due?", contents, llm, ENV, on_step=steps.append)
    assert r1 == {"answer": "Due at 15:40 IST.", "llm_calls": 2}
    assert [len(s) for s in llm.seen] == [1, 3]   # question; question + model turn + tool results
    r2 = run_agent("And again?", contents, llm, ENV, on_step=steps.append)
    assert r2["answer"] == "Still 15:40."
    assert len(llm.seen[2]) == 5                   # everything from question 1, then question 2
    assert llm.seen[2][:4] == contents[:4]
    assert llm.calls == [1, 2, 1]                  # call numbers restart per question, as the console shows
    assert [s["kind"] for s in steps[:6]] == ["question", "llm_call", "reasoning", "tool_call", "tool_result", "llm_call"]


def test_the_tool_result_goes_back_as_a_function_response():
    llm = ScriptedLLM([reply("", [CERT]), reply("ok")])
    contents = []
    run_agent("q", contents, llm, ENV)
    fr = contents[2]["parts"][0]["functionResponse"]
    assert contents[2]["role"] == "user"
    assert fr["name"] == "deadline_calculator"
    assert fr["response"]["data"]["due"] == "2026-12-19T15:40:00+05:30"


def test_two_tool_calls_in_one_turn_both_run_and_return_together():
    two = [CERT, ("dpdp_penalty_lookup", {"obligation": "breach_notification"})]
    llm = ScriptedLLM([reply("Two checks.", two), reply("Done.")])
    contents, steps = [], []
    run_agent("q", contents, llm, ENV, on_step=steps.append)
    assert [s["name"] for s in steps if s["kind"] == "tool_result"] == ["deadline_calculator", "dpdp_penalty_lookup"]
    parts = contents[2]["parts"]
    assert [p["functionResponse"]["name"] for p in parts] == ["deadline_calculator", "dpdp_penalty_lookup"]
    assert len(llm.seen[1]) == 3   # one turn of results, not two


def test_a_tool_error_goes_back_and_the_llm_can_retry_with_corrected_input():
    bad = ("deadline_calculator", {"rule": "cert_in_6h", "start": "19 Dec 9:40"})
    llm = ScriptedLLM([reply("", [bad]), reply("Fixing the date.", [CERT]), reply("15:40 IST.")])
    contents, steps = [], []
    r = run_agent("q", contents, llm, ENV, on_step=steps.append)
    results = [s["result"] for s in steps if s["kind"] == "tool_result"]
    assert results[0]["ok"] is False and "ISO 8601" in results[0]["error"]
    assert results[1]["ok"] is True
    assert r == {"answer": "15:40 IST.", "llm_calls": 3}
    assert contents[2]["parts"][0]["functionResponse"]["response"]["ok"] is False


def test_a_clinic_error_reaches_the_llm_and_the_answer_relays_it():
    env = FakeEnv({"/api/governance/readiness": (401, "{}")})
    llm = ScriptedLLM([reply("", [("get_readiness_gaps", {"only_gaps": True})]), reply("Please sign in to the clinic app first.")])
    contents = []
    r = run_agent("gaps?", contents, llm, env)
    assert "Not signed in" in contents[2]["parts"][0]["functionResponse"]["response"]["error"]
    assert "sign in" in r["answer"]


def test_it_stops_after_the_maximum_number_of_calls():
    llm = ScriptedLLM([reply("again", [CERT])] * MAX_LLM_CALLS)
    steps = []
    r = run_agent("loop forever", [], llm, ENV, on_step=steps.append)
    assert r["llm_calls"] == MAX_LLM_CALLS == 16
    assert r["answer"].startswith("Stopped after 16 LLM calls")
    assert steps[-1]["kind"] == "stopped"
    assert llm.replies == []


def test_an_empty_reply_is_said_plainly():
    nothing = Reply(content={"role": "model", "parts": []}, finish_reason="SAFETY")
    contents = []
    assert run_agent("q", contents, ScriptedLLM([nothing, nothing]), ENV)["answer"] == "(The model gave no answer: SAFETY. Please ask again.)"
    assert all(c["parts"] for c in contents)   # an empty turn in the history would break every later question
    assert run_agent("q", contents, ScriptedLLM([nothing, reply("Here it is.")]), ENV)["answer"] == "Here it is."   # one more try


def test_the_same_failing_call_is_not_repeated_for_ever():
    bad = ("deadline_calculator", {"rule": "nope"})
    steps = []
    run_agent("q", [], ScriptedLLM([reply("", [bad])] * 4 + [reply("I can't.")]), ENV, on_step=steps.append)
    errors = [s["result"]["error"] for s in steps if s["kind"] == "tool_result"]
    assert "already failed 2 times" in errors[2] and "already failed" not in errors[1]


def test_stopping_half_way_leaves_a_valid_history():
    """Every call in the history needs its result, or the provider refuses the next question."""
    stop = []

    class Tools:
        def declarations(self):
            return []

        def run(self, name, args, env):
            stop.append(1)
            return {"ok": True, "data": 1}

    contents = []
    r = run_agent("q", contents, ScriptedLLM([reply("", [("a", {}), ("b", {})])]), ENV, tools=Tools(), stopped=lambda: bool(stop))
    assert r["answer"].startswith("Stopped by you")
    done = [p["functionResponse"]["response"]["ok"] for p in contents[-1]["parts"]]
    assert done == [True, False] and len(stop) == 1   # the second tool never ran


def test_thoughts_are_reported_as_steps():
    llm = ScriptedLLM([reply("Answer.", thoughts=["I should answer directly."])])
    steps = []
    run_agent("q", [], llm, ENV, on_step=steps.append)
    assert [s["kind"] for s in steps] == ["question", "llm_call", "thought", "answer"]


def test_a_multi_tool_run_against_a_fake_clinic():
    env = FakeEnv({"/api/governance/readiness": ok_json([{"rule": "rule6", "label": "Rule 6", "ready": False, "gaps": ["x"], "owner": None}]),
                   "/api/governance/security": ok_json([])})
    llm = ScriptedLLM([
        reply("Reading readiness.", [("get_readiness_gaps", {"only_gaps": True})]),
        reply("Reading security.", [("get_security_checklist", {"only_open": True})]),
        reply("Looking up the penalty.", [("dpdp_penalty_lookup", {"obligation": "security_safeguards"})]),
        reply("Rule 6 is open; up to ₹250 crore."),
    ])
    steps = []
    r = run_agent("Rule 6?", [], llm, env, on_step=steps.append)
    assert [s["name"] for s in steps if s["kind"] == "tool_call"] == ["get_readiness_gaps", "get_security_checklist", "dpdp_penalty_lookup"]
    assert all(s["result"]["ok"] for s in steps if s["kind"] == "tool_result")
    assert r["llm_calls"] == 4


def test_the_system_prompt_states_the_time_and_the_rules():
    p = system_prompt(NOW)
    assert "Sat 19 Dec 2026, 11:30 IST" in p and "2026-12-19T11:30:00+05:30" in p
    for must in ("never invent clinic data", "deadline_calculator", "breach_applicability before deadline_calculator",
                 "dpdp_penalty_lookup", "patient names"):
        assert must in p


def test_with_openrouter_the_history_is_in_openai_format():
    from clinic_agent.llm import Call, OpenRouterLLM

    class ScriptedOpenRouter(ScriptedLLM):
        user_turn = staticmethod(OpenRouterLLM.user_turn)
        tool_result_messages = staticmethod(OpenRouterLLM.tool_result_messages)

    two = [Call("deadline_calculator", CERT[1], id="call_a"), Call("dpdp_penalty_lookup", {"obligation": "other"}, id="call_b")]
    first = Reply(content={"role": "assistant", "content": "", "tool_calls": [{"id": "call_a"}, {"id": "call_b"}]}, calls=two)
    llm = ScriptedOpenRouter([first, Reply(content={"role": "assistant", "content": "Done."}, text="Done.")])
    contents, steps = [], []
    run_agent("q", contents, llm, ENV, on_step=steps.append)
    assert [m["role"] for m in contents] == ["user", "assistant", "tool", "tool", "assistant"]
    assert contents[0] == {"role": "user", "content": "q"}
    assert [m["tool_call_id"] for m in contents[2:4]] == ["call_a", "call_b"]
    assert [len(s) for s in llm.seen] == [1, 4]   # one tool message per call
    assert [s["history_items"] for s in steps if s["kind"] == "llm_call"] == [1, 4]
