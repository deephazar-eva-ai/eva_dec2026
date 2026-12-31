"""The patch register: tasks in a local JSON file, with create, read, update and delete.

No MCP and no LLM here. Every rule about the data lives in this class, so nothing can skip one: not the
agent, not the dashboard, not a test. Each RegisterError says what to do next, because the model reads it.

What can go wrong with a file, and what happens here:
  - two programs write at once (two Chrome windows): a lock file, held for the whole read-change-write;
  - the computer stops half-way through a write: write to a temporary file, then rename it into place;
  - the file is damaged by hand: refuse to touch it, and point to the copy from before the last change;
  - somebody else changed the task meanwhile: each task has a version, and an old version is refused.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

try:
    import fcntl
except ImportError:  # Windows: no lock between programs, everything else works
    fcntl = None

IST = timezone(timedelta(hours=5, minutes=30), "IST")
PRIORITIES = ("critical", "high", "medium", "low")
STATUSES = ("open", "in_progress", "blocked", "done")
DAYS_TO_FIX = {"critical": 2, "high": 7, "medium": 30, "low": 90}
MAX_TASKS = 500
MAX_NOTES = 50
MAX_HISTORY = 300
MAX_BYTES = 5 * 1024 * 1024
LOCK_WAIT = 5.0
_ID = re.compile(r"^T-(\d{1,6})$")
_CVE = re.compile(r"^CVE-\d{4}-\d{4,}$")
_TASK_FIELDS = {"id": str, "title": str, "software": str, "cves": list, "priority": str, "status": str, "owner": str,
                "due_date": str, "source_url": str, "notes": list, "version": int, "created_at": str, "updated_at": str}


class RegisterError(Exception):
    """A problem to report to the model as it is: the message says what to do next."""


def now_ist() -> datetime:
    return datetime.now(IST)


def clean(value, name: str, *, least: int = 0, most: int = 200) -> str:
    """One line of ordinary text: control and invisible direction characters removed, spaces tidied."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise RegisterError(f"{name} must be text. Correct it and call the tool again.")
    text = "".join(" " if c in "\n\r\t" else c for c in value)
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn") or c in "\u200c\u200d")
    text = " ".join(unicodedata.normalize("NFC", text).split())
    if len(text) < least:
        raise RegisterError(f"{name} is {'empty' if not text else 'too short'}: it needs at least {least} characters. "
                            "Write a clear one and call the tool again.")
    if len(text) > most:
        raise RegisterError(f"{name} is {len(text)} characters long; the limit is {most}. Shorten it and call the tool again.")
    return text


class Register:
    def __init__(self, path: Path | str, *, now=now_ist):
        self.path = Path(path)
        self.now = now

    # ---- the file ------------------------------------------------------------------------

    @property
    def backup(self) -> Path:
        return self.path.with_name(self.path.name + ".bak")

    def _damaged(self, why: str) -> RegisterError:
        copy = (f"A copy from before the last change is next to it, named {self.backup.name}: the user can rename that copy to "
                f"{self.path.name}." if self.backup.exists() else "There is no backup copy.")
        return RegisterError(f"The register file {self.path.name} is damaged ({why}). Nothing was changed. Do not try to create, "
                             f"update or delete tasks. Tell the user. {copy}")

    def _load(self) -> dict:
        try:
            if self.path.stat().st_size > MAX_BYTES:
                raise self._damaged("it is far too large")
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {"schema": 1, "next": 1, "tasks": [], "history": []}
        except UnicodeDecodeError:
            raise self._damaged("it is not text") from None
        except OSError as e:
            raise RegisterError(f"The register file can't be read ({e.strerror}). Tell the user to check the file {self.path.name}.") from None
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise self._damaged("it is not valid JSON") from None
        self._check_shape(data)
        return data

    def _check_shape(self, data) -> None:
        if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("tasks"), list) \
                or not isinstance(data.get("history"), list) or type(data.get("next")) is not int:
            raise self._damaged("it does not look like a patch register")
        seen = set()
        for t in data["tasks"]:
            if not isinstance(t, dict):
                raise self._damaged("a task is not an object")
            for field, kind in _TASK_FIELDS.items():
                if type(t.get(field)) is not kind:
                    raise self._damaged(f"task {t.get('id', '?')} has no valid {field}")
            m = _ID.match(t["id"])
            if not m or t["id"] in seen or t["priority"] not in PRIORITIES or t["status"] not in STATUSES:
                raise self._damaged(f"task {t['id']} has an invalid or repeated value")
            try:
                date.fromisoformat(t["due_date"])
            except ValueError:
                raise self._damaged(f"task {t['id']} has an invalid due_date") from None
            seen.add(t["id"])
            data["next"] = max(data["next"], int(m.group(1)) + 1)  # an id is never used twice
        if not all(isinstance(h, dict) for h in data["history"]):
            raise self._damaged("its history is not a list of events")

    @contextlib.contextmanager
    def _locked(self):
        """Holds the lock for one read-change-write, so two programs can't lose each other's change."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock = open(self.path.with_name(self.path.name + ".lock"), "a+")
        except OSError as e:
            raise self._cannot_write(e) from None
        with lock:
            if fcntl:
                end = time.monotonic() + LOCK_WAIT
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if time.monotonic() > end:
                            raise RegisterError("Another program is using the register. Nothing was changed. Wait a moment, then call the tool again once.") from None
                        time.sleep(0.05)
            yield

    def _cannot_write(self, e: OSError) -> RegisterError:
        return RegisterError(f"The register could not be saved ({e.strerror}). Nothing was changed. Tell the user to check the disk space "
                             "and the permissions of the data folder. Do not try again until they have.")

    def _save(self, data: dict) -> None:
        try:
            old = self.path.read_bytes() if self.path.exists() else None
            if old is not None:
                self._replace(self.backup, old)
            self._replace(self.path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError as e:
            raise self._cannot_write(e) from None

    @staticmethod
    def _replace(target: Path, content: bytes) -> None:
        """The whole new file or the whole old file, never half of one."""
        fd, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(name)
            raise

    def _record(self, data: dict, task: dict, action: str, detail: str) -> None:
        data["history"].append({"at": self._stamp(), "id": task["id"], "title": task["title"], "action": action, "detail": detail})
        del data["history"][:-MAX_HISTORY]

    def _stamp(self) -> str:
        return self.now().isoformat(timespec="seconds")

    # ---- checking values -----------------------------------------------------------------

    @staticmethod
    def _choice(value, name: str, allowed: tuple[str, ...]) -> str:
        if value not in allowed:
            raise RegisterError(f"{name} must be one of: {', '.join(allowed)}. Correct it and call the tool again.")
        return value

    def _due(self, value: str) -> str:
        today = self.now().date()
        try:
            if not re.fullmatch(r"\d{4}-\d\d-\d\d", value or ""):
                raise ValueError
            due = date.fromisoformat(value)
        except (ValueError, TypeError):
            raise RegisterError(f"due_date must be a real date written YYYY-MM-DD, such as {today + timedelta(days=7)}. Correct it and call the tool again.") from None
        if due < today:
            raise RegisterError(f"due_date {due} is in the past; today is {today}. Choose today or later and call the tool again.")
        if due > today + timedelta(days=730):
            raise RegisterError(f"due_date {due} is more than two years away; today is {today}. Choose an earlier date and call the tool again.")
        return due.isoformat()

    @staticmethod
    def _cves(values) -> list[str]:
        if not isinstance(values, list) or len(values) > 20:
            raise RegisterError("cve_ids must be a list of at most 20 ids. Correct it and call the tool again.")
        out = []
        for v in values:
            v = v.strip().upper() if isinstance(v, str) else ""
            if not _CVE.match(v):
                raise RegisterError("Each entry in cve_ids must look like CVE-2026-12345. Use the ids that check_clinic_software or "
                                    "search_exploited_vulnerabilities returned; never make one up.")
            if v not in out:
                out.append(v)
        return out

    @staticmethod
    def _url(value) -> str:
        value = clean(value, "source_url", most=500)
        if value:
            try:
                parts = urlsplit(value)
                good = parts.scheme in ("http", "https") and bool(parts.hostname) and " " not in value
            except ValueError:
                good = False
            if not good:
                raise RegisterError("source_url must be a full web address that starts with https://. Correct it, or leave it out.")
        return value

    @staticmethod
    def _find(data: dict, task_id) -> dict:
        task_id = task_id.strip().upper() if isinstance(task_id, str) else ""
        if not _ID.match(task_id):
            raise RegisterError("task_id must look like T-001. Call list_tasks to see the ids.")
        for t in data["tasks"]:
            if int(t["id"][2:]) == int(task_id[2:]):  # T-1 means T-001
                return t
        gone = next((h for h in reversed(data["history"]) if h.get("id") == task_id and h.get("action") == "deleted"), None)
        why = f" It was deleted on {str(gone.get('at'))[:10]}." if gone else ""
        raise RegisterError(f"There is no task {task_id}.{why} Call list_tasks to see the ids that exist. Do not guess one.")

    @staticmethod
    def _same_version(t: dict, expected: int | None) -> None:
        if expected is not None and expected != t["version"]:
            raise RegisterError(f"{t['id']} was changed by somebody else (it is now version {t['version']}, not {expected}). "
                                "Nothing was changed. Call get_task to read it again, then decide whether your change still makes sense.")

    # ---- read ----------------------------------------------------------------------------

    def view(self, t: dict) -> dict:
        """A task with what depends on today: is it overdue, and how many days are left."""
        days = (date.fromisoformat(t["due_date"]) - self.now().date()).days
        # Only a file changed by hand has other things in these two lists. A client refuses an answer with those in it, also after a change was saved.
        notes = [{"at": str(n.get("at") or ""), "text": str(n.get("text") or "")} if isinstance(n, dict) else {"at": "", "text": str(n)} for n in t["notes"]]
        return {**t, "cves": [c for c in t["cves"] if isinstance(c, str)], "notes": notes, "days_left": days, "overdue": t["status"] != "done" and days < 0}

    def all(self) -> list[dict]:
        tasks = [self.view(t) for t in self._load()["tasks"]]
        return sorted(tasks, key=lambda t: (t["status"] == "done", t["due_date"], PRIORITIES.index(t["priority"]), t["id"]))

    def get(self, task_id: str) -> dict:
        return self.view(self._find(self._load(), task_id))

    def history(self, limit: int = 50) -> list[dict]:
        return self._load()["history"][-limit:][::-1]

    # ---- create, update, delete ----------------------------------------------------------

    def create(self, *, title, software, priority="medium", owner="", due_date=None, cve_ids=(), source_url="", note="") -> dict:
        priority = self._choice(priority, "priority", PRIORITIES)
        title, software = clean(title, "title", least=5, most=120), clean(software, "software", least=2, most=80)
        owner, note = clean(owner, "owner", most=60), clean(note, "note", most=500)
        cves, url = self._cves(list(cve_ids or [])), self._url(source_url)
        due = self._due(due_date) if due_date else (self.now().date() + timedelta(days=DAYS_TO_FIX[priority])).isoformat()
        with self._locked():
            data = self._load()
            for t in data["tasks"]:
                if t["status"] == "done" or t["software"].casefold() != software.casefold():
                    continue
                same = sorted(set(cves) & set(t["cves"]))
                if same or t["title"].casefold() == title.casefold():
                    raise RegisterError(f"{t['id']} \"{t['title']}\" already covers this{' (' + ', '.join(same) + ')' if same else ''}. "
                                        f"Nothing was created. Call update_task on {t['id']} instead if something changed.")
            if len(data["tasks"]) >= MAX_TASKS:
                raise RegisterError(f"The register is full ({MAX_TASKS} tasks). Ask the user which finished tasks may be deleted.")
            at = self._stamp()
            task = {"id": f"T-{data['next']:03d}", "title": title, "software": software, "cves": cves, "priority": priority, "status": "open",
                    "owner": owner, "due_date": due, "source_url": url, "notes": [{"at": at, "text": note}] if note else [],
                    "version": 1, "created_at": at, "updated_at": at}
            data["next"] += 1
            data["tasks"].append(task)
            self._record(data, task, "created", f"{priority}, due {due}")
            self._save(data)
        return self.view(task)

    def update(self, task_id, *, expected_version: int | None = None, note: str | None = None, **changes) -> dict:
        checks = {
            "title": lambda v: clean(v, "title", least=5, most=120),
            "software": lambda v: clean(v, "software", least=2, most=80),
            "priority": lambda v: self._choice(v, "priority", PRIORITIES),
            "status": lambda v: self._choice(v, "status", STATUSES),
            "owner": lambda v: clean(v, "owner", most=60),
        }
        with self._locked():
            data = self._load()
            t = self._find(data, task_id)
            self._same_version(t, expected_version)
            new = {k: checks[k](v) for k, v in changes.items() if v is not None and k in checks}
            due = changes.get("due_date")
            if due is not None and due != t["due_date"]:  # keeping an old date is fine, choosing a past one is not
                new["due_date"] = self._due(due)
            new = {k: v for k, v in new.items() if v != t[k]}
            text = clean(note, "note", most=500)
            if not new and not text:
                raise RegisterError(f"Nothing to change: {t['id']} already has these values. If you wanted something else, name the field "
                                    "and its new value; otherwise tell the user that it is already so.")
            if text and len(t["notes"]) >= MAX_NOTES:
                raise RegisterError(f"{t['id']} already has {MAX_NOTES} notes. Change the task without a note, or create a new task.")
            detail = ", ".join(f"{k}: {t[k] or 'nobody'} → {v or 'nobody'}" for k, v in new.items())
            t.update(new)
            if text:
                t["notes"].append({"at": self._stamp(), "text": text})
            t["version"] += 1
            t["updated_at"] = self._stamp()
            self._record(data, t, "updated", "; ".join(x for x in (detail, f"note: {text}" if text else "") if x))
            self._save(data)
        return self.view(t)

    def delete(self, task_id, reason: str, *, expected_version: int | None = None) -> dict:
        reason = clean(reason, "reason", least=5, most=300)
        with self._locked():
            data = self._load()
            t = self._find(data, task_id)
            self._same_version(t, expected_version)
            data["tasks"].remove(t)
            self._record(data, t, "deleted", reason)
            self._save(data)
        return t
