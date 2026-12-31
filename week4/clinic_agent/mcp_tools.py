"""Connects the week 3 agent to its MCP servers.

McpToolbox   starts the patch desk (python -m patch_desk.server), keeps one connection open and calls its tools.
             ClinicMcp (clinic_mcp.py) is the same for the clinic app's server.
AgentTools   what the agent loop uses: the tools in this process and the MCP servers' tools, as one list.
             DeferredTools (tool_search.py) puts that list behind search_tools and call_tool.
             It asks the person before a tool changes something. That is code, not a line in the prompt:
             no text the LLM reads (a web page, a task's note) can switch it off.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from mcp import Client, StdioServerParameters
from mcp.shared.exceptions import MCPError

from . import tools as local
from .addresses import Addresses
from .facts import Facts
from .rules import with_weekdays

ROOT = Path(__file__).resolve().parent.parent
RULES = "policy://patch-rules"
READ, WRITE = "desk:read", "desk:read desk:write"
CALL_SECONDS = 45
START_SECONDS = 30


class Stopped(Exception):
    """The user pressed Stop."""


class ServerDown(Exception):
    """The MCP server can't be started or has stopped answering."""


class McpToolbox:
    """One MCP server over stdio. The connection lives in its own thread; every method may be called from any thread."""

    label = "The patch desk server"
    prefix = "patch_desk"   # goes in front of a tool's name when another tool already has that name
    start_seconds = START_SECONDS
    offers_more = True   # also ask for its prompts and its rules

    def __init__(self, *, read_only: bool = False, data_dir: Path | str | None = None, module: str = "patch_desk.server",
                 env: dict | None = None, timeout: float = CALL_SECONDS):
        self.read_only, self.data_dir, self.module, self.timeout = read_only, data_dir, module, timeout
        self.extra_env = env or {}
        self.stopped: Callable[[], bool] = lambda: False   # did the user press Stop, in the question this thread works on?
        self.tools: dict[str, Any] = {}
        self.prompts: dict[str, Any] = {}   # questions for the person to pick
        self.rules = ""                     # what this program always tells the LLM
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

    def _connection(self):
        """What to connect to: here a program to start, over stdio."""
        return self._parameters()

    def _why(self, error: BaseException) -> str:
        """Why there is no connection, for the user and the LLM."""
        return f"{self.label} did not start ({type(error).__name__})."

    async def _hold(self, ready: asyncio.Future) -> None:
        """Opens the connection, says so, and closes it in the same task (the SDK needs that)."""
        self._stop = asyncio.Event()
        try:
            async with Client(self._connection()) as client:
                self.tools = {t.name: t for t in (await client.list_tools()).tools}
                if self.offers_more:
                    await self._more(client)
                self._client = client
                if not ready.done():
                    ready.set_result(None)
                await self._stop.wait()
        except BaseException as e:  # noqa: BLE001
            if not ready.done():
                ready.set_exception(ServerDown(self._why(e)))
        finally:
            self._client = None

    async def _more(self, client: Client) -> None:
        """The tools work without these, so a server that has none is fine."""
        self.prompts, self.rules = {}, ""
        try:
            self.prompts = {p.name: p for p in (await client.list_prompts()).prompts}
            self.rules = (await client.read_resource(RULES)).contents[0].text
        except (MCPError, IndexError, AttributeError):
            pass

    def start(self) -> None:
        with self._lock:
            if self._client:
                return

            async def go():
                ready = self._loop.create_future()
                self._task = self._loop.create_task(self._hold(ready))
                await asyncio.wait_for(ready, self.start_seconds)

            try:
                asyncio.run_coroutine_threadsafe(go(), self._loop).result(self.start_seconds + 5)
            except ServerDown:
                raise
            except Exception as e:  # noqa: BLE001
                raise ServerDown(self._why(e)) from None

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

    def _ask(self, make: Callable[[Client], Any], *, read: bool = True):
        """Waits for one answer. Stop ends the wait for a read; a change is always waited for, or nobody would know whether it was made."""
        client = self._client
        if client is None:
            raise ServerDown("not connected")

        async def go():
            return await asyncio.wait_for(make(client), self.timeout)

        future = asyncio.run_coroutine_threadsafe(go(), self._loop)
        while True:
            try:
                return future.result(0.1)
            except concurrent.futures.TimeoutError:
                if future.done():   # it ended just now, or the answer itself was "too slow"
                    return future.result()
                if read and self.stopped():
                    future.cancel()
                    raise Stopped from None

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
                return self._ask(lambda c: c.call_tool(name, args or {}), read=self.is_read(name))
            except Stopped:
                raise
            except Exception as e:  # noqa: BLE001 — a dead process shows up as many kinds of exception
                self.stop()
                if not self.is_read(name):
                    raise ServerDown(f"The patch desk server stopped answering during {name}. The change may or may not have been made. "
                                     "Call list_tasks to check before you do anything else, and do not simply repeat it.") from None
                if attempt == 2:
                    slow = isinstance(e, (TimeoutError, asyncio.TimeoutError))
                    raise ServerDown(f"The patch desk server {'took too long' if slow else 'is not answering'}. Tell the user, and do not guess the answer.") from None

    def prompt(self, name: str, args: dict[str, str]) -> str:
        """A template, filled in by the server. Raises ValueError with what the person must correct."""
        self.start()
        if name not in self.prompts:
            raise ValueError("The patch desk no longer has this question.")
        try:
            found = self._ask(lambda c: c.get_prompt(name, args))
        except MCPError as e:
            raise ValueError(str(e)) from None
        return "\n\n".join(m.content.text for m in found.messages if getattr(m.content, "text", None))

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


def _first_things_first(name: str, result: dict) -> dict:
    """The model tends to answer with the action it was asked to work on, even when a legal deadline comes before it. So the first one is said apart."""
    actions = result["data"].get("actions") if name == "get_next_actions" and result["ok"] and isinstance(result["data"], dict) else None
    if not isinstance(actions, list) or not actions or not isinstance(actions[0], dict):
        return result
    return local.ok({"comes_first": actions[0].get("what"), "in_your_answer": "Name what comes_first as the first thing to do, even if the user also asked about something else.", **result["data"]})


# The clinic app's MCP server has no such tool: requests and incidents wait for a privacy review. It stays on the signed-in tab.
TAB_ONLY = {"list_open_deadlines"}
# Tool search puts these two in front of all others, so no server's tool may have their names.
RESERVED = {"search_tools", "call_tool"}


class AgentTools:
    """The clinic tools come from the clinic app's MCP server when `clinic` is given, and through the signed-in tab when not. Never
    from the tab because the server refused: the clinic's owner chooses what the agent may read.
    approve(request) → {"ok": bool, "all": bool, "reason": str}.  on_page(name, args, result) shows a tool's page to the user."""

    def __init__(self, mcp: McpToolbox, approve: Callable[[dict], dict], on_page: Callable[[str, dict, Any], None] | None = None, clinic=None):
        self.clinic = clinic   # a ClinicMcp, or None
        self.mcp, self.approve, self.on_page = mcp, approve, on_page
        self.changed = self.page_shown = False
        self._allow_new = False
        self.problem = ""
        self.addresses = Addresses()   # the web addresses this conversation may use
        self.facts = Facts()           # what the clinic app said in this conversation
        self._inventory_read = False

    def new_question(self, question: str) -> None:
        """"Allow all" lasts for one question. The addresses in it may be opened until the next chat."""
        self.changed = self.page_shown = self._allow_new = self._inventory_read = False
        self.addresses.from_user(question)
        self.facts.from_user(question)

    def new_chat(self) -> None:
        """The conversation starts again from nothing."""
        self.addresses.clear()
        self.facts.clear()

    def own_tools(self) -> list[dict]:
        """The tools in this process."""
        moved = local.CLINIC_TOOLS - TAB_ONLY if self.clinic else set()
        return [t for t in local.TOOLS if t["name"] not in moved]

    def catalogue(self) -> list[dict]:
        """Every tool there is now. If a server can't be reached, the others still work, and `problem` says so."""
        out, problems, up = self.own_tools(), [], []
        for server, rest in ((self.mcp, "The clinic tools still work."), (self.clinic, "The other tools still work.")):
            if server is None:
                continue
            try:
                server.start()
            except ServerDown as e:
                problems.append(f"{e} {rest}")
                continue
            up.append(server)
        for name, (server, real) in self._names().items():
            if server in up:
                t = server.tools[real]
                other = "" if name == real else f"This is {server.label[0].lower()}{server.label[1:]}'s own {real}; the tool named {real} is a different one. "
                out.append({"name": name, "description": other + (t.description or real), "input_schema": t.input_schema})
        self.problem = " ".join(problems)
        return out

    def _names(self) -> dict[str, tuple[McpToolbox, str]]:
        """The name the LLM uses → the server and the tool's name there. When two tools have the same name, one keeps it and the other gets
        its server's name in front, so none is hidden. This process comes first, then the clinic app for the tools it is known for, then the patch desk."""
        names: dict[str, tuple[McpToolbox, str]] = {}
        taken = RESERVED | {t["name"] for t in self.own_tools()}
        clinic = self.clinic.for_model() if self.clinic else []
        known = local.CLINIC_TOOLS - TAB_ONLY if self.clinic else set()
        if self.clinic:
            names = {n: (self.clinic, n) for n in clinic if n in known}
        for server, offered in ((self.mcp, self.mcp.for_model()), (self.clinic, [n for n in clinic if n not in known])):
            every = {*taken, *known, *names, *offered}   # a new name must not take one that a tool of this server has
            for real in offered:
                name = real
                if name in taken or name in known or name in names:
                    name = f"{server.prefix}__{real}"
                    while name in every:
                        name += "_"
                names[name] = (server, real)
        return names

    def declarations(self) -> list[dict]:
        """What the LLM is given."""
        return self.catalogue()

    def notes(self) -> list[str]:
        """What the LLM must know about these tools, for the system prompt."""
        try:
            self.mcp.start()
            rules = [f"The clinic's patch rules: {self.mcp.rules}"] if self.mcp.rules else []
        except ServerDown:
            rules = []   # catalogue() reports it
        if not self.clinic:
            return rules
        return [*rules, "get_next_actions gives what the clinic should fix first, in the clinic app's own order: use it first for broad questions such as what is urgent, and keep "
                "its order: the first action in it comes first in your answer, also when it is not about software and when the user asks for other things as well. get_backup_status is about backups. If an answer says that names were left out, do not say that nobody is assigned: say that the agent "
                "may not see names, and leave the owner of a task empty unless the user names one."]

    def _from_clinic(self, name: str) -> str | None:
        """The tool's name in the clinic app, if it is one of its tools."""
        if not self.clinic:
            return None
        if name in local.CLINIC_TOOLS - TAB_ONLY:
            return name
        if not self.clinic.tools and name not in self.mcp.for_model():
            try:
                self.clinic.start()
            except ServerDown:
                return None
        server, real = self._names().get(name, (None, ""))
        return real if server is self.clinic else None

    def run(self, name: str, args: dict | None, env) -> dict:
        """Never raises, except when the user stops the run or closes the panel."""
        out = self._run(name, args, env)
        if out["ok"]:
            self.facts.from_result(name, out["data"])
            if name == "check_clinic_software":
                out = self._most_urgent(out)
        return with_weekdays(out)

    def _read_inventory(self) -> None:
        """Once for each question, and only over MCP: the tab may be closed or signed out, and then nothing is known."""
        if self._inventory_read or not self.clinic:
            return
        self._inventory_read = True
        if self._from_clinic("get_device_inventory"):
            r = self.clinic.ask("get_device_inventory", {"only_problems": False})
            if r["ok"]:
                self.facts.from_result("get_device_inventory", r["data"])

    def _most_urgent(self, out: dict) -> dict:
        """The catalogue does not know the clinic's versions, so its order is not the clinic's. What the inventory is sure of goes on top."""
        self._read_inventory()
        rows = self.facts.update_first()
        if not rows or not isinstance(out["data"], dict):
            return out
        try:
            found = to_agent(self.mcp.call("list_tasks", {"status": "not_done"}))
            tasks = found["data"]["tasks"] if found["ok"] else []
        except ServerDown:
            tasks = []
        first = []
        for r in rows:
            saved = next((t["id"] for t in tasks if set(t["cves"]) & set(r["cves"])), None)
            first.append({"software": r["software"], "devices": r["where"], "version_now": r["versions"], "update_to_at_least": r["to"], "cve_ids": r["cves"], "used_for_ransomware": r["ransomware"],
                          **({"looked_after_by": r["owner"]} if r["owner"] != "Nobody" else {}), **({"already_in_register": saved} if saved else {})})
        first.sort(key=lambda r: "already_in_register" in r)
        return local.ok({"most_urgent": first[:5], "most_urgent_means": "The clinic app compared the versions: these devices have a weakness that attackers use. Each of these comes before "
                         "everything in `software`, which is only possibly affected. The most urgent tasks start with those here that are not in the register.", **out["data"]})

    def _owner(self, args: dict) -> tuple[dict, str]:
        """(the arguments to use, what to tell the LLM). A new task gets an owner whom the user named, or who looks after what it is about."""
        person = args.get("owner")
        if not isinstance(person, str) or not person.strip() or self.facts.may_own(person, args):
            return args, ""
        self._read_inventory()
        if self.facts.may_own(person, args):
            return args, ""
        return {**args, "owner": ""}, (f"{person.strip()[:60]} was left out as the owner: no tool says that they look after this, and the user did not name them. Say that this task has no owner yet. "
                                       "The user can name one, or assign the device in the clinic app, under Governance, Devices.")

    def _run(self, name: str, args: dict | None, env) -> dict:
        if any(t["name"] == name for t in self.own_tools()):
            return local.run_tool(name, args, env)
        if at_clinic := self._from_clinic(name):
            if not isinstance(args or {}, dict):
                return local.fail(f"The arguments of {name} must be an object. Correct them and call it again.")
            return _first_things_first(name, self.clinic.ask(at_clinic, args or {}))
        try:
            self.mcp.start()
            server, real = self._names().get(name, (None, ""))
            if server is not self.mcp:
                names = [t["name"] for t in self.catalogue()]
                return local.fail(f'There is no tool called "{name}". The tools are: {", ".join(names)}.' + (f" Not available now: {self.problem}" if self.problem else ""))
            if not isinstance(args or {}, dict):
                return local.fail(f"The arguments of {name} must be an object. Correct them and call it again.")
            args, name = args or {}, real   # from here on, every rule and the approval are about the server's own name
            if self.mcp.is_read(name) or not self.mcp.read_only:
                args, refused = self.addresses.check(name, args)
                if refused:
                    return local.fail(refused)
            no_owner = ""
            if name == "create_task" and not self.mcp.read_only:
                args, no_owner = self._owner(args)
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
        if out["ok"]:
            self.addresses.from_result(name, out["data"])
            if no_owner:
                out = local.ok({**out["data"], "owner_left_empty": no_owner})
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
