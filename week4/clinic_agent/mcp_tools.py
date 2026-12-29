"""Connects the week 3 agent to the MCP server.

McpToolbox   starts the server (python -m patch_desk.server), keeps one connection open and calls its tools.
AgentTools   what the agent loop uses: the clinic tools in this process and the MCP server's tools, as one list.
             It asks the person before a tool changes something. That is code, not a line in the prompt:
             no text the LLM reads (a web page, a task's note) can switch it off.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from mcp import Client, StdioServerParameters

from . import tools as local

ROOT = Path(__file__).resolve().parent.parent
READ, WRITE = "desk:read", "desk:read desk:write"
CALL_SECONDS = 45
START_SECONDS = 30


class Stopped(Exception):
    """The user pressed Stop."""


class ServerDown(Exception):
    """The MCP server can't be started or has stopped answering."""


class McpToolbox:
    """One MCP server over stdio. The connection lives in its own thread; every method may be called from any thread."""

    def __init__(self, *, read_only: bool = False, data_dir: Path | str | None = None, module: str = "patch_desk.server",
                 env: dict | None = None, timeout: float = CALL_SECONDS):
        self.read_only, self.data_dir, self.module, self.timeout = read_only, data_dir, module, timeout
        self.extra_env = env or {}
        self.tools: dict[str, Any] = {}
        self._client: Client | None = None
        self._stop: asyncio.Event | None = None
        self._task = None
        self._lock = threading.RLock()
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True, name="mcp").start()

    # ---- the connection --------------------------------------------------------------------

    def _parameters(self) -> StdioServerParameters:
        # The SDK passes on only a few basic variables, so what the server needs is named here. The LLM key is not.
        env = {"DESK_SCOPES": READ if self.read_only else WRITE, "PREFAB_BUNDLED_RENDERER": "1", "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1"}
        data = self.data_dir or os.environ.get("DESK_DATA_DIR")
        if data:
            env["DESK_DATA_DIR"] = str(Path(data).resolve())
        if os.environ.get("DESK_KEV_URL"):
            env["DESK_KEV_URL"] = os.environ["DESK_KEV_URL"]
        return StdioServerParameters(command=sys.executable, args=["-m", self.module], env={**env, **self.extra_env}, cwd=str(ROOT))

    async def _hold(self, ready: asyncio.Future) -> None:
        """Opens the connection, says so, and closes it in the same task (the SDK needs that)."""
        self._stop = asyncio.Event()
        try:
            async with Client(self._parameters()) as client:
                self.tools = {t.name: t for t in (await client.list_tools()).tools}
                self._client = client
                if not ready.done():
                    ready.set_result(None)
                await self._stop.wait()
        except BaseException as e:  # noqa: BLE001
            if not ready.done():
                ready.set_exception(ServerDown(f"The patch desk server did not start ({type(e).__name__})."))
        finally:
            self._client = None

    def start(self) -> None:
        with self._lock:
            if self._client:
                return

            async def go():
                ready = self._loop.create_future()
                self._task = self._loop.create_task(self._hold(ready))
                await asyncio.wait_for(ready, START_SECONDS)

            try:
                asyncio.run_coroutine_threadsafe(go(), self._loop).result(START_SECONDS + 5)
            except ServerDown:
                raise
            except Exception as e:  # noqa: BLE001
                raise ServerDown(f"The patch desk server did not start ({type(e).__name__}).") from None

    def stop(self) -> None:
        with self._lock:
            task, stop = self._task, self._stop
            self._task = self._client = None
            if not task or not stop:
                return

            async def go():
                stop.set()
                await asyncio.wait({task}, timeout=8)
                task.cancel()

            try:
                asyncio.run_coroutine_threadsafe(go(), self._loop).result(10)
            except Exception:  # noqa: BLE001 — it is going away anyway
                pass

    def set_read_only(self, value: bool) -> bool:
        """What the server may do is fixed when it starts, so a change means a new server. True if it changed."""
        with self._lock:
            if value == self.read_only:
                return False
            self.read_only = value
            self.stop()
            return True

    # ---- using it ----------------------------------------------------------------------------

    def _ask(self, make: Callable[[Client], Any]):
        client = self._client
        if client is None:
            raise ServerDown("not connected")

        async def go():
            return await asyncio.wait_for(make(client), self.timeout)

        return asyncio.run_coroutine_threadsafe(go(), self._loop).result(self.timeout + 5)

    def is_read(self, name: str) -> bool:
        hints = getattr(self.tools.get(name), "annotations", None)
        return bool(hints and hints.read_only_hint)

    def is_destructive(self, name: str) -> bool:
        hints = getattr(self.tools.get(name), "annotations", None)
        return not hints or hints.destructive_hint is not False

    def _ui(self, name: str) -> dict:
        return (getattr(self.tools.get(name), "meta", None) or {}).get("ui") or {}

    def for_model(self) -> list[str]:
        return [n for n in self.tools if "model" in self._ui(n).get("visibility", ["model"])]

    def for_page(self, name: str) -> bool:
        """May a dashboard button call it? Only what the server marked for its own page."""
        return "app" in self._ui(name).get("visibility", [])

    def page_uri(self, name: str) -> str | None:
        return self._ui(name).get("resourceUri")

    def call(self, name: str, args: dict | None = None):
        """The server's own result (CallToolResult). A read is tried once more on a new connection; a change never is,
        because nobody can know whether the first try was carried out."""
        self.start()
        if name not in self.tools:
            raise ServerDown(f"There is no tool named {name}.")
        for attempt in (1, 2):
            try:
                self.start()
                return self._ask(lambda c: c.call_tool(name, args or {}))
            except Exception as e:  # noqa: BLE001 — a dead process shows up as many kinds of exception
                self.stop()
                if not self.is_read(name):
                    raise ServerDown(f"The patch desk server stopped answering during {name}. The change may or may not have been made. "
                                     "Call list_tasks to check before you do anything else, and do not simply repeat it.") from None
                if attempt == 2:
                    slow = isinstance(e, (TimeoutError, asyncio.TimeoutError))
                    raise ServerDown(f"The patch desk server {'took too long' if slow else 'is not answering'}. Tell the user, and do not guess the answer.") from None

    def page_html(self, uri: str) -> str:
        self.start()
        return self._ask(lambda c: c.read_resource(uri)).contents[0].text


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


def to_agent(result) -> dict:
    """An MCP result in the shape of the week 3 tools. Only the content goes to the LLM: structured_content may be a whole page."""
    text = text_of(result)
    if result.is_error:
        return local.fail(text or "The tool failed without a message. Tell the user.")
    try:
        return local.ok(json.loads(text))
    except ValueError:
        return local.ok(text)


class AgentTools:
    """approve(request) → {"ok": bool, "all": bool, "reason": str}.  on_page(name, args, result) shows a tool's page to the user."""

    def __init__(self, mcp: McpToolbox, approve: Callable[[dict], dict], on_page: Callable[[str, dict, Any], None] | None = None):
        self.mcp, self.approve, self.on_page = mcp, approve, on_page
        self.changed = self.page_shown = False
        self._allow_new = False
        self.problem = ""

    def new_question(self) -> None:
        """"Allow all" lasts for one question."""
        self.changed = self.page_shown = self._allow_new = False

    def declarations(self) -> list[dict]:
        """Every tool, for the LLM. If the MCP server can't start, the clinic tools still work."""
        try:
            self.mcp.start()
            self.problem = ""
        except ServerDown as e:
            self.problem = str(e)
            return list(local.TOOLS)
        taken = {t["name"] for t in local.TOOLS}
        return list(local.TOOLS) + [{"name": n, "description": self.mcp.tools[n].description or n, "input_schema": self.mcp.tools[n].input_schema}
                                    for n in self.mcp.for_model() if n not in taken]

    def run(self, name: str, args: dict | None, env) -> dict:
        """Never raises, except when the user stops the run or closes the panel."""
        if any(t["name"] == name for t in local.TOOLS):
            return local.run_tool(name, args, env)
        try:
            self.mcp.start()
            if name not in self.mcp.for_model():
                names = [t["name"] for t in local.TOOLS] + self.mcp.for_model()
                return local.fail(f'There is no tool called "{name}". The tools are: {", ".join(names)}.')
            if not isinstance(args or {}, dict):
                return local.fail(f"The arguments of {name} must be an object. Correct them and call it again.")
            args = args or {}
            # Read only: ask the server anyway, it refuses. Asking the person about it would be pointless.
            if not self.mcp.is_read(name) and not self.mcp.read_only:
                refusal, version = self._ask_person(name, args)
                if refusal:
                    return refusal
                if version and "expected_version" in self.mcp.tools[name].input_schema.get("properties", {}):
                    args = {"expected_version": version, **args}  # the approval was for the task as it was shown
            result = self.mcp.call(name, args)
        except ServerDown as e:
            return local.fail(str(e))
        out = to_agent(result)
        if out["ok"] and not self.mcp.is_read(name):
            self.changed = True
        if out["ok"] and self.mcp.page_uri(name) and self.on_page:
            try:
                self.on_page(name, args, result)
                self.page_shown = True
            except Exception as e:  # noqa: BLE001
                return local.fail(f"The data is ready, but the page could not be opened ({type(e).__name__}). Tell the user, and give the main points in your answer.")
        return out

    def _ask_person(self, name: str, args: dict) -> tuple[dict | None, int | None]:
        """(None, version): go on. Otherwise (what the LLM is told, None)."""
        destructive = self.mcp.is_destructive(name)
        if self._allow_new and not destructive:
            return None, None
        version = None
        request = {"tool": name, "args": args, "destructive": destructive, "about": ""}
        if args.get("task_id"):
            # The person must see WHICH task, and in the register's words, not the LLM's. A wrong id is an error now, not a question.
            found = to_agent(self.mcp.call("get_task", {"task_id": args["task_id"]}))
            if not found["ok"]:
                return found, None
            t = found["data"]
            request["about"] = f"{t['id']}: {t['title']} ({t['priority']}, {t['status'].replace('_', ' ')}, owner {t['owner'] or 'nobody'}, due {t['due_date']})"
            version = t["version"]
        answer = self.approve(request)
        if not answer.get("ok"):
            why = str(answer.get("reason") or "").strip()[:300]
            return local.fail(f"The user did not approve {name}. Nothing was changed. " + (f'They said: "{why}". ' if why else "")
                              + "Do not call it again for this unless the user asks. Go on with the rest of the request, and say in your answer what was not done."), None
        if answer.get("all") and not destructive:
            self._allow_new = True
        return None, version
