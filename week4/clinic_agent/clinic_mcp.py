"""The clinic app's own MCP server (POST /mcp in clinicd, over HTTP on this computer).

The clinic's owner makes a token for this agent in the clinic app (Governance, AI programs) and chooses its tools there. The
clinic app decides what each answer may hold, and records every call. The token stays in this process: it is never sent
to the LLM, the panel, the logs or the patch desk server.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from . import tools as local
from .mcp_tools import McpToolbox, ServerDown, Stopped, to_agent

NEW_TOKEN = "The clinic's owner can make a new one in the clinic app, under Governance, AI programs; it goes into CLINIC_MCP_TOKEN in week4/.env"


class ClinicMcp(McpToolbox):
    """Same connection handling as the patch desk's, over HTTP and with a token. Every tool only reads."""

    label = "The clinic app"
    prefix = "clinic_app"
    start_seconds = 10
    offers_more = False   # only tools

    def __init__(self, url: str, token: str, *, timeout: float = 15):   # it is on this computer: slower than this means something is wrong
        super().__init__(timeout=timeout)
        self.url, self._token = url, token
        self._status, self._message = 0, ""   # the last HTTP answer: why it was refused

    def same(self, settings: tuple[str, str] | None) -> bool:
        return settings == (self.url, self._token)

    @asynccontextmanager
    async def _open(self):
        # trust_env=False: the token must not go through a proxy.
        async with httpx2.AsyncClient(headers={"authorization": f"Bearer {self._token}"}, trust_env=False, timeout=self.timeout + 5,
                                      event_hooks={"response": [self._seen]}) as http:
            async with streamable_http_client(self.url, http_client=http, terminate_on_close=False) as streams:
                yield streams

    def _connection(self):
        self._status, self._message = 0, ""
        return self._open()

    async def _seen(self, response) -> None:
        self._status, self._message = response.status_code, ""
        if response.status_code >= 400:
            try:
                self._message = str(json.loads(await response.aread()).get("message") or "")
            except (ValueError, AttributeError):
                pass

    def _why(self, error: BaseException) -> str:
        if self._status == 401:
            return f"The clinic app refused the agent's token: it was cancelled, has expired or is wrong. {NEW_TOKEN}."
        if self._status == 404:
            return f"There are no MCP tools at {self.url}: they are switched off there, or that clinic app is too old."
        if self._status >= 400:
            return f"The clinic app refused the agent (HTTP {self._status}). {self._message}".strip()
        if isinstance(error, TimeoutError):
            return f"The clinic app at {self.url} took too long to answer."
        if self._status:
            return f"The clinic app at {self.url} gave an answer that the agent does not understand ({type(error).__name__})."
        return f"The clinic app at {self.url} is not answering. Check that it is running."

    def for_model(self) -> list[str]:
        """This connection asks for no approvals, so a tool that is not marked as only reading is not offered at all."""
        return [n for n in super().for_model() if self.is_read(n)]

    def ask(self, name: str, args: dict) -> dict:
        """One tool's answer, in the shape of the agent's own tools. Raises only Stopped."""
        for attempt in (1, 2):
            try:
                self.start()
                if name not in self.for_model():
                    return local.fail(f"The clinic's owner did not include {name} in the agent's token, so the agent may not read this. "
                                      "Say so, and do not look for another way. The owner chooses the tools in the clinic app, under Governance, AI programs.")
                return to_agent(self._ask(lambda c: c.call_tool(name, args)))
            except Stopped:
                raise
            except ServerDown as e:
                return self._down(name, str(e))
            except Exception as e:  # noqa: BLE001
                if isinstance(e, MCPError) and self._status == 200:   # the connection is fine: the server said no to this call
                    return local.fail(f"The clinic app refused {name}: {e}. Tell the user; don't guess the answer.")
                why = self._why(e)
                refused = self._status >= 400 or isinstance(e, TimeoutError)   # asking again would only take as long again
                self.stop()
                if refused or attempt == 2:
                    return self._down(name, why)
        raise AssertionError("not reached")

    @staticmethod
    def _down(name: str, why: str) -> dict:
        more = (" Do not stop here: use check_clinic_software, which needs no clinic app, go on with what the user asked, and say that it does not know "
                "the devices or their versions.") if name == "get_device_inventory" else ""
        return local.fail(f"{why} Tell the user, and don't guess the answer.{more}")
