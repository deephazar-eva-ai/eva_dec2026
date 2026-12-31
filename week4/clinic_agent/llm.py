"""One LLM call, with native function calling: Gemini (generateContent) or OpenRouter (the
OpenAI-style chat completions API, for any model OpenRouter serves).

The agent loop (agent.py) calls this again and again, each time with the whole conversation so
far. Each provider keeps the history in its own format: the agent only appends what the provider
gives it (user_turn, the reply's content, tool_result_messages). Every request and response is
handed to the tracer, for the LLM console.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from .config import DEFAULT_MODELS, KEY_NAMES, KEY_URLS, LABELS, LLMSettings

DEFAULT_MODEL = DEFAULT_MODELS["gemini"]
# Only the tests change these (a fake server on localhost).
BASE_URL = os.environ.get("CLINIC_AGENT_GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")
OPENROUTER_BASE_URL = os.environ.get("CLINIC_AGENT_OPENROUTER_BASE", "https://openrouter.ai/api/v1")
RETRY_STATUSES = (429, 502, 503)
MAX_WAIT = 65   # a limit per minute is over by then


def _limits(reply) -> tuple[float, bool]:
    """What Gemini says about a 429: (seconds to wait, is it the limit for the whole day)."""
    details = ((reply.get("error") or {}).get("details") if isinstance(reply, dict) and isinstance(reply.get("error"), dict) else None) or []
    seconds, day = 0.0, False
    for d in details if isinstance(details, list) else []:
        if not isinstance(d, dict):
            continue
        if m := re.fullmatch(r"(\d+(?:\.\d+)?)s", str(d.get("retryDelay") or "")):
            seconds = float(m[1])
        day = day or any("PerDay" in str(v.get("quotaId")) for v in d.get("violations") or [] if isinstance(v, dict))
    return seconds, day


class LLMError(Exception):
    """The LLM couldn't be used; the message says why, for the user."""


@dataclass
class Call:
    name: str
    args: dict
    id: str | None = None


@dataclass
class Reply:
    content: dict                       # the model's turn, to append to the history as the provider wants it back
    text: str = ""                      # what the model wrote
    thoughts: list[str] = field(default_factory=list)  # its thought summaries
    calls: list[Call] = field(default_factory=list)    # the tool calls it asked for
    finish_reason: str | None = None
    usage: dict | None = None


Post = Callable[[str, dict, bytes], tuple[int, bytes]]


def urllib_post(url: str, headers: dict, body: bytes, timeout: float = 120) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def gemini_declaration(t: dict) -> dict:
    """The week 3 tools use Gemini's own `parameters`. An MCP tool's input schema is full JSON Schema, which goes in parametersJsonSchema."""
    if "input_schema" not in t:
        return t
    return {"name": t["name"], "description": t["description"], "parametersJsonSchema": t["input_schema"]}


def openai_function(t: dict) -> dict:
    return {"name": t["name"], "description": t["description"], "parameters": t.get("input_schema") or t.get("parameters")}


class _HTTPLLM:
    """What both providers share: the key check, sending with retries, tracing and errors."""

    provider = ""

    def __init__(self, api_key: str, model: str | None = None, *, post: Post = urllib_post,
                 wait: Callable[[float], None] = time.sleep, tracer=None, max_attempts: int = 4,
                 base_url: str | None = None):
        if not api_key:
            raise LLMError(
                f"No {LABELS[self.provider]} API key. Put {KEY_NAMES[self.provider]} in week4/.env, or add it in "
                f"Settings (get one at {KEY_URLS[self.provider]})."
            )
        self.api_key = api_key
        self.model = model or DEFAULT_MODELS[self.provider]
        self.post = post
        self.wait = wait
        self.tracer = tracer
        self.max_attempts = max_attempts
        self.base_url = base_url

    def _send(self, *, call, headers: dict, body: dict, history_items: int) -> dict:
        """POSTs the body (again after 429/502/503) and returns the JSON reply, or raises LLMError."""
        data = json.dumps(body, ensure_ascii=False).encode()
        tr = self.tracer
        label = LABELS[self.provider]
        attempt = 0
        while True:
            attempt += 1
            if tr:
                # A copy: the history keeps growing after this call.
                tr.request(call=call, attempt=attempt, model=self.model, url=self.url, headers=headers,
                           body=json.loads(data), history_items=history_items, provider=self.provider)
            started = time.monotonic()
            try:
                status, raw = self.post(self.url, headers, data)
            except OSError as e:  # no network, DNS, timeout
                msg = f"Couldn't reach {label} ({e}). Check the internet connection and try again."
                if tr:
                    tr.failure(call=call, attempt=attempt, message=msg)
                raise LLMError(msg) from None
            ms = int((time.monotonic() - started) * 1000)
            try:
                reply = json.loads(raw)
            except ValueError:
                reply = None
            if tr:
                finish, usage = self._summary(reply)
                tr.response(call=call, attempt=attempt, status=status, ms=ms,
                            body=reply if reply is not None else raw.decode("utf-8", "replace")[:2000],
                            finish_reason=finish, usage=usage)
            # Free tiers answer 429 (rate limit), 502 or 503 (busy) at times: wait, then send the same request again.
            asked, day = _limits(reply)
            if status == 429 and day:
                raise LLMError(f"{label}'s limit for today is used up for {self.model}. Try again tomorrow, or choose another model or provider in Settings.")
            if status in RETRY_STATUSES and attempt < self.max_attempts:
                wait_s = max(attempt * 8, min(math.ceil(asked) + 1 if asked else 0, MAX_WAIT))
                if tr:
                    tr.retry(call=call, attempt=attempt, status=status, wait_s=wait_s)
                self.wait(wait_s)
                continue
            if status != 200 or not isinstance(reply, dict):
                detail = ((reply or {}).get("error") or {}).get("message") if isinstance(reply, dict) else None
                long = " If this chat has become long, start a new one." if status in (400, 413) and history_items > 20 else ""
                raise LLMError(f"{label} answered HTTP {status}: {detail or 'no details'}{long}")
            return reply

    def _summary(self, reply) -> tuple[str | None, dict | None]:
        return None, None


class GeminiLLM(_HTTPLLM):
    provider = "gemini"

    def __init__(self, api_key: str, model: str | None = None, **kw):
        super().__init__(api_key, model, **kw)
        self.url = f"{self.base_url or BASE_URL}/models/{urllib.parse.quote(self.model, safe='')}:generateContent"

    def __call__(self, *, system: str, contents: list, tools: list, call: int | None = None) -> Reply:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "tools": [{"functionDeclarations": [gemini_declaration(t) for t in tools]}],
            "generationConfig": {"temperature": 0, "thinkingConfig": {"includeThoughts": True}},
        }
        headers = {"content-type": "application/json", "x-goog-api-key": self.api_key}
        reply = self._send(call=call, headers=headers, body=body, history_items=len(contents))
        cand = (reply.get("candidates") or [{}])[0]
        return _parse(cand, reply)

    def _summary(self, reply):
        if not isinstance(reply, dict):
            return None, None
        cand = (reply.get("candidates") or [{}])[0]
        return cand.get("finishReason"), reply.get("usageMetadata")

    @staticmethod
    def user_turn(text: str) -> dict:
        return {"role": "user", "parts": [{"text": text}]}

    @staticmethod
    def tool_result_messages(results: list[tuple[Call, dict]]) -> list[dict]:
        return [tool_results_turn(results)]


class OpenRouterLLM(_HTTPLLM):
    """OpenRouter's chat completions API (OpenAI's format): any model on OpenRouter that supports tools."""

    provider = "openrouter"

    def __init__(self, api_key: str, model: str | None = None, **kw):
        super().__init__(api_key, model, **kw)
        self.url = f"{self.base_url or OPENROUTER_BASE_URL}/chat/completions"

    def __call__(self, *, system: str, contents: list, tools: list, call: int | None = None) -> Reply:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *contents],
            "tools": [{"type": "function", "function": openai_function(t)} for t in tools],
            "temperature": 0,
        }
        headers = {"content-type": "application/json", "authorization": f"Bearer {self.api_key}"}
        reply = self._send(call=call, headers=headers, body=body, history_items=len(contents))
        choices = reply.get("choices") or []
        if not choices:
            # OpenRouter can answer 200 with an error from the model's provider.
            message = (reply.get("error") or {}).get("message") or "no choices in the reply"
            raise LLMError(f"OpenRouter: {message}")
        choice = choices[0]
        msg = choice.get("message") or {}
        text = msg.get("content") or ""
        if isinstance(text, list):  # some models answer content as parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append(Call(name=fn.get("name", ""), args=args if isinstance(args, dict) else {}, id=tc.get("id")))
        # The turn to keep in the history, as OpenAI's format wants it back.
        content = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("tool_calls"):
            content["tool_calls"] = msg["tool_calls"]
        if msg.get("reasoning_details"):
            content["reasoning_details"] = msg["reasoning_details"]  # some models want their reasoning back
        thoughts = [msg["reasoning"].strip()] if isinstance(msg.get("reasoning"), str) and msg["reasoning"].strip() else []
        return Reply(content=content, text=text.strip(), thoughts=thoughts, calls=calls,
                     finish_reason=choice.get("finish_reason"), usage=reply.get("usage"))

    def _summary(self, reply):
        if not isinstance(reply, dict):
            return None, None
        choice = (reply.get("choices") or [{}])[0]
        return choice.get("finish_reason"), reply.get("usage")

    @staticmethod
    def user_turn(text: str) -> dict:
        return {"role": "user", "content": text}

    @staticmethod
    def tool_result_messages(results: list[tuple[Call, dict]]) -> list[dict]:
        """One "tool" message per call, each answering its call's id."""
        return [{"role": "tool", "tool_call_id": call.id or call.name, "name": call.name,
                 "content": json.dumps(result, ensure_ascii=False)} for call, result in results]


def make_llm(settings: LLMSettings, **kw) -> _HTTPLLM:
    """The LLM for these settings (provider, key, model)."""
    cls = {"gemini": GeminiLLM, "openrouter": OpenRouterLLM}[settings.provider]
    return cls(settings.api_key, settings.model, **kw)


def _parse(cand: dict, reply: dict) -> Reply:
    content = cand.get("content") or {}
    content.setdefault("role", "model")
    parts = content.setdefault("parts", [])
    text = "".join(p["text"] for p in parts if p.get("text") and not p.get("thought")).strip()
    thoughts = [p["text"].strip() for p in parts if p.get("text") and p.get("thought")]
    calls = [Call(name=p["functionCall"]["name"], args=p["functionCall"].get("args") or {}, id=p["functionCall"].get("id"))
             for p in parts if p.get("functionCall")]
    return Reply(content=content, text=text, thoughts=thoughts, calls=calls,
                 finish_reason=cand.get("finishReason"), usage=reply.get("usageMetadata"))


def tool_results_turn(results: list[tuple[Call, dict]]) -> dict:
    """The history entry that carries tool results back to Gemini: one turn for all the calls of a reply."""
    parts = []
    for call, result in results:
        fr = {"name": call.name, "response": result}
        if call.id:
            fr = {"id": call.id, **fr}
        parts.append({"functionResponse": fr})
    return {"role": "user", "parts": parts}
