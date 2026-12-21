"""The agent loop.

The LLM is called again and again; every call carries the whole conversation so far: question 1,
the LLM's reply, its tool calls, their results, question 2, ... Each step is reported through
on_step, so the panel can show the reasoning chain and the log can be saved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from .llm import GeminiLLM
from .rules import ist_text, to_ist
from .tools import TOOLS, run_tool

MAX_LLM_CALLS = 10


def system_prompt(now: datetime) -> str:
    return "\n".join([
        "You are the clinic's DPDP compliance assistant. You help a small Indian clinic's owner or privacy contact "
        "check where the clinic stands under India's Digital Personal Data Protection Act and Rules.",
        f"It is now {ist_text(now)} ({to_ist(now)}). Use Indian time (IST, +05:30) for every date and time.",
        "Use the tools for anything about this clinic: never invent clinic data.",
        "Never work out a date or a number of hours yourself. For a deadline the user tells you about, use "
        "deadline_calculator. list_open_deadlines already gives each due time and the hours left: use those as "
        "they are, without calculating them again.",
        "Never work out a weekday yourself either: when a tool gives a time as text (fields ending in _text, e.g. "
        "\"Thu 24 Dec 2026, 15:38 IST\"), quote that text as it is.",
        "For a breach or incident, call breach_applicability before deadline_calculator, and calculate only the "
        "clocks that apply.",
        "Never state a penalty amount without dpdp_penalty_lookup.",
        "Before each tool call, say in one short sentence what you are about to check and why.",
        "If a tool returns an error, follow what it says: tell the user what to do; do not guess the missing data. "
        "If the error is about your own input, correct it and call the tool again.",
        "Never ask for, repeat or guess patient names or other patient details: refer to requests and incidents "
        "by their numbers.",
        "Keep the final answer short and practical: lists or a small table, with the next action first.",
    ])


def run_agent(question: str, contents: list, llm, env, on_step: Callable[[dict], None] = lambda s: None,
              max_calls: int = MAX_LLM_CALLS) -> dict:
    """Runs one question to its final answer.

    `contents` is the conversation so far, in the LLM provider's format. It grows in place, so a follow-up
    question carries everything before it. Returns {"answer", "llm_calls"}.
    """
    system = system_prompt(env.now())
    tracer = getattr(llm, "tracer", None)
    if tracer:
        tracer.question(question)
    # Each provider keeps the history in its own format (Gemini's by default, e.g. for scripted test LLMs).
    user_turn = getattr(llm, "user_turn", GeminiLLM.user_turn)
    result_messages = getattr(llm, "tool_result_messages", GeminiLLM.tool_result_messages)
    contents.append(user_turn(question))
    on_step({"kind": "question", "text": question})

    for n in range(1, max_calls + 1):
        on_step({"kind": "llm_call", "n": n, "history_items": len(contents)})
        reply = llm(system=system, contents=contents, tools=TOOLS, call=n)   # the whole history, every time
        contents.append(reply.content)
        for t in reply.thoughts:
            on_step({"kind": "thought", "n": n, "text": t})

        if not reply.calls:
            answer = reply.text or f"(The model gave no answer{': ' + reply.finish_reason if reply.finish_reason else ''}.)"
            on_step({"kind": "answer", "n": n, "text": answer, "usage": reply.usage})
            return {"answer": answer, "llm_calls": n}
        if reply.text:
            on_step({"kind": "reasoning", "n": n, "text": reply.text})

        results = []
        for call in reply.calls:
            on_step({"kind": "tool_call", "n": n, "name": call.name, "args": call.args})
            result = run_tool(call.name, call.args, env)
            on_step({"kind": "tool_result", "n": n, "name": call.name, "result": result})
            results.append((call, result))
        contents.extend(result_messages(results))

    answer = f"Stopped after {max_calls} LLM calls without a final answer. Try a narrower question."
    on_step({"kind": "stopped", "text": answer})
    return {"answer": answer, "llm_calls": max_calls}
