"""Deferred tool loading: the LLM starts with two tools, and loads the others when it needs them.

    search_tools(query)          finds tools in the catalogue and returns their descriptions and input schemas
    call_tool(name, arguments)   runs one of them

Every declaration is sent again with each LLM call, so with all tools up front most of a request is tools nobody uses. The
servers see no difference. call_tool is unwrapped before anything else happens (resolve), so approvals, Read only, the
steps in the panel and the log are about the real tool.
"""

from __future__ import annotations

import json
import math
import re

from . import tools as local
from .mcp_tools import AgentTools

SEARCH, CALL = "search_tools", "call_tool"
MOST = 5
# Words that say nothing about which tool is meant.
STOP = set("a an and any are at be by can do does for from get has have how i in is it its me my of on or our please show that the their them this to use "
           "was we what when where which who with you your all tool tools clinic clinics app".split())


def _words(text: str) -> list[str]:
    """Lower case, without a plural s, so "vendors" finds vendor. Whole words: "a" must not match "create"."""
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if len(w) > 1 and w not in STOP:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def _same(a: str, b: str) -> bool:
    """"train" and "training" are the same word here; "back" and "backup" too."""
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def schema_of(declaration: dict) -> dict:
    return declaration.get("input_schema") or declaration.get("parameters") or {"type": "object", "properties": {}}


def search(catalogue: dict[str, dict], query: str, most: int = MOST) -> list[str]:
    """The best matching tools' names. A word in the name counts three times as much as in the description, and a word that few
    tools have counts more than one that many have. Tools named in full always come first."""
    asked = re.findall(r"[a-z0-9_]+", query.lower())
    exact = [n for n in catalogue if n in asked]
    words = list(dict.fromkeys(_words(re.sub("|".join(map(re.escape, exact)) or r"$^", " ", query.lower()))))
    index = {n: (_words(n.replace("_", " ")), set(_words(d["description"]))) for n, d in catalogue.items()}
    score = dict.fromkeys(catalogue, 0.0)
    for w in words:
        hits = {n: 3 if any(_same(w, x) for x in name) else 1 for n, (name, text) in index.items()
                if any(_same(w, x) for x in name) or any(_same(w, x) for x in text)}
        for n, points in hits.items():
            score[n] += points * math.log(1 + len(catalogue) / len(hits))
    rest = sorted((n for n in catalogue if score[n] and n not in exact), key=lambda n: (-score[n], n))
    return exact + rest[:max(0, most - len(exact))]


def meta_tools(names: list[str]) -> list[dict]:
    """What the LLM gets instead of every declaration. The names alone cost little, and a tool the LLM has never heard of is easily missed."""
    return [
        {"name": SEARCH,
         "description": "Loads tools: returns the description and input schema of those that match. Search with the exact names if you know them, several at once "
                        "(\"get_device_inventory create_task\"), or with words (\"vendor contracts\"). Search before you say that you cannot do something. "
                        f"The tools are: {', '.join(names)}.",
         "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "Tool names, or words for what you need."}}, "required": ["query"]}},
        {"name": CALL,
         "description": f"Runs one tool that {SEARCH} returned.",
         "parameters": {"type": "object",
                        "properties": {"name": {"type": "string", "description": "The tool's name."},
                                       "arguments": {"type": "object", "description": "The tool's arguments, as its input schema says. {} if it has none."}},
                        "required": ["name", "arguments"]}},
    ]


class DeferredTools(AgentTools):
    """AgentTools behind search_tools and call_tool."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._catalogue: dict[str, dict] = {}
        self._loaded: set[str] = set()   # whose schema is already in this conversation

    def new_chat(self) -> None:
        super().new_chat()
        self._loaded.clear()

    def declarations(self) -> list[dict]:
        self._catalogue = {d["name"]: d for d in self.catalogue()}
        return meta_tools(list(self._catalogue))

    def notes(self) -> list[str]:
        return [f"You start with two tools, {SEARCH} and {CALL}. Every other tool named in these instructions is run with {CALL}, after {SEARCH} has given you its input "
                "schema. Load all the tools you expect to need in one search. A schema that is already in this conversation need not be loaded again.",
                *super().notes()]

    def resolve(self, name: str, args) -> tuple[str, dict]:
        """call_tool(name, arguments) → the real tool and its arguments."""
        if name != CALL or not isinstance(args, dict) or not isinstance(args.get("name"), str) or not args["name"].strip():
            return name, args
        inner = args.get("arguments")
        if isinstance(inner, str):   # some models write the object as text
            try:
                inner = json.loads(inner or "{}")
            except ValueError:
                pass
        return args["name"].strip(), {} if inner is None else inner

    def run(self, name: str, args, env) -> dict:
        name, args = self.resolve(name, args)
        if name == SEARCH:
            return self._search(args)
        if name == CALL:
            return local.fail(f"{CALL} needs the name of another tool and its arguments, for example {{\"name\": \"list_tasks\", \"arguments\": {{}}}}.")
        if not self._catalogue:
            self.declarations()
        d = self._catalogue.get(name)
        if d and name not in self._loaded and (problem := self._misfit(d, args)):
            # The LLM guessed. Nothing runs and nobody is asked for approval until it has seen the schema.
            self._loaded.add(name)
            return local.fail(f"{name} was not run: {problem}. Its input schema is {json.dumps(schema_of(d), ensure_ascii=False)}. Correct the arguments and call it again.")
        return super().run(name, args, env)

    @staticmethod
    def _misfit(d: dict, args) -> str:
        if not isinstance(args, dict):
            return "arguments must be an object"
        schema = schema_of(d)
        missing = [k for k in schema.get("required", []) if k not in args]
        unknown = [k for k in args if k not in schema.get("properties", {})]
        return "; ".join([f"{k} is missing" for k in missing] + [f"{k} is not an argument" for k in unknown])

    def _search(self, args) -> dict:
        query = args.get("query") if isinstance(args, dict) else None
        if not isinstance(query, str) or not query.strip():
            return local.fail("query must be a few words, or the names of tools.")
        self.declarations()   # a server may have come back
        found = search(self._catalogue, query)
        self._loaded.update(found)
        data: dict = {"tools": [{"name": n, "description": self._catalogue[n]["description"], "input_schema": schema_of(self._catalogue[n])} for n in found]}
        if not found:
            data["hint"] = f"No tool matches these words. Search for the kind of thing, not for a name or a value in it. The tools are: {', '.join(self._catalogue)}."
        if self.problem:
            data["not_available_now"] = self.problem
        return local.ok(data)
