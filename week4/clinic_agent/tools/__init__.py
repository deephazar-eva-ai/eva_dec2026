"""The agent's tools: each has a name, a description and a JSON schema the LLM sees, and an
implementation that returns {"ok": True, "data": ...} or {"ok": False, "error": "..."}.
An error is written for the LLM: it says what went wrong and what to do next.

The clinic tools never change anything in the clinic app (GET requests only), and nothing that
identifies a patient leaves them. `env` supplies what differs between Chrome, the CLI and the
tests (see clinic_agent/env.py). The patch desk's tools are not here: they come from the MCP server (mcp_tools.py).

    env.now() -> aware datetime
    env.clinic_get(path) -> (status, body text)   raises ToolError if the clinic can't be reached
"""

from __future__ import annotations

import json
from typing import Any, Callable

TOOLS: list[dict] = []          # the declarations, in Gemini's functionDeclarations format
_IMPLEMENTATIONS: dict[str, Callable[[dict, Any], dict]] = {}
CLINIC_TOOLS: set[str] = set()   # the tools that read the clinic app (tests/test_privacy.py covers each)


class ToolError(Exception):
    """A problem to report to the LLM as it is: the message says what to do next."""


def tool(name: str, description: str, parameters: dict, *, clinic: bool = False):
    """Registers a tool: its declaration for the LLM and its implementation."""

    def register(fn: Callable[[dict, Any], dict]):
        if name in _IMPLEMENTATIONS:
            raise ValueError(f"two tools called {name}")
        TOOLS.append({"name": name, "description": description, "parameters": parameters})
        _IMPLEMENTATIONS[name] = fn
        if clinic:
            CLINIC_TOOLS.add(name)
        return fn

    return register


def ok(data: Any) -> dict:
    return {"ok": True, "data": data}


def fail(error: str) -> dict:
    return {"ok": False, "error": error}


def run_tool(name: str, args: dict | None, env) -> dict:
    """Runs one tool. Never raises: every problem comes back as {"ok": False, "error": ...}."""
    impl = _IMPLEMENTATIONS.get(name)
    if impl is None:
        return fail(f'There is no tool called "{name}". The tools are: {", ".join(t["name"] for t in TOOLS)}.')
    try:
        return impl(args or {}, env)
    except ToolError as e:
        return fail(str(e))
    except Exception as e:  # noqa: BLE001 — any other failure goes back to the LLM too
        return fail(f"The tool failed unexpectedly ({e}). Tell the user; don't guess the answer.")


def clinic_json(env, path: str, *, allow_404: bool = False) -> Any:
    """GETs a clinic API path and parses the JSON, turning HTTP problems into messages for the LLM.
    With allow_404, a 404 gives None (for "nothing published yet")."""
    status, body = env.clinic_get(path)
    if status == 401:
        raise ToolError(
            "Not signed in to the clinic app. Ask the user to sign in to the clinic app in its browser tab "
            "(as the owner or privacy contact), then try again."
        )
    if status == 403:
        raise ToolError(
            "The signed-in user may not see this: it needs the owner or the privacy contact. "
            "Ask the user to sign in with one of those roles."
        )
    if status == 404 and allow_404:
        return None
    if status != 200:
        raise ToolError(f"The clinic app answered HTTP {status} for {path}. Tell the user the clinic app had a problem; don't guess the data.")
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        raise ToolError(f"The clinic app returned something that isn't JSON for {path}. Check that the clinic address in Settings is the clinic app.") from None


def unexpected(what: str) -> ToolError:
    return ToolError(f"The clinic app returned an unexpected answer for {what}. Tell the user; don't guess the data.")


def need_bool(args: dict, key: str) -> None:
    if not isinstance(args.get(key), bool):
        raise ToolError(f"{key} must be true or false.")


# Register the tools (the order here is the order the LLM sees).
from . import clinic, calc  # noqa: E402,F401
