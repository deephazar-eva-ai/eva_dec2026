"""What the tools need from where the agent runs: the time, the clinic app, and a reports folder."""

from __future__ import annotations

import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .tools import ToolError


def downloads_dir() -> Path:
    return Path.home() / "Downloads" / "clinic-agent"


class CliEnv:
    """The command line: the clinic API is fetched directly, with the demo clinic's session cookie."""

    def __init__(self, clinic_url: str, cookie: str = "", reports_dir: Path | str = "logs/reports",
                 reports_label: str = "logs/reports"):
        self.clinic_url = clinic_url.rstrip("/")
        self.cookie = cookie
        self.reports_dir = Path(reports_dir)
        self.reports_label = reports_label

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def clinic_get(self, path: str) -> tuple[int, str]:
        headers = {"accept": "application/json"}
        if self.cookie:
            headers["cookie"] = self.cookie
        req = urllib.request.Request(self.clinic_url + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except OSError:
            raise ToolError(f"The clinic app at {self.clinic_url} didn't answer. Ask the user to check that it is running.") from None


class ChromeEnv:
    """Inside Chrome: the side panel makes each request from the clinic tab, so the signed-in
    session cookie (HttpOnly, SameSite=Strict) is used as it is and Python never sees it.
    `fetch(path)` sends clinic_get to the panel and waits for its clinic_result."""

    def __init__(self, fetch: Callable[[str], tuple[int, str]], reports_dir: Path | str | None = None):
        self._fetch = fetch
        self.reports_dir = Path(reports_dir) if reports_dir else downloads_dir()
        self.reports_label = "Downloads/clinic-agent"

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def clinic_get(self, path: str) -> tuple[int, str]:
        return self._fetch(path)
