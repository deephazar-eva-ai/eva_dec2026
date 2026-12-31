"""What the clinic app said about devices in this chat, kept by the program: what to update first, and who looks after what.

The LLM reads the same answers, but does not always keep to them: it took the first line of a list that knows no versions, and gave
one person's name to software that nobody looks after. So these two are not left to it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .clinic_view import _updates as updates_of

_CVE = re.compile(r"CVE-\d{4}-\d{4,7}")
_TAG = re.compile(r"\b[A-Z]{2,5}-\d{2,4}\b")
# Makers and general words: "Microsoft Office" is not "Microsoft Windows", and every task is about some computer.
_ANY = set("microsoft google apple adobe fortinet the and for with update clinic app software program device devices computer computers phone phones business".split())


def _words(text) -> set[str]:
    return {w for w in re.findall(r"[^\W_]{3,}", str(text or "").casefold()) if w not in _ANY}


@dataclass
class _LooksAfter:
    person: str
    words: set[str] = field(default_factory=set)
    cves: set[str] = field(default_factory=set)
    tags: set[str] = field(default_factory=set)


class Facts:
    def __init__(self):
        self.clear()

    def clear(self) -> None:
        self.inventory: dict | None = None
        self._people: dict[str, list[_LooksAfter]] = {}   # tool → what its last answer said
        self._asked = ""                                  # everything the user wrote

    def from_user(self, question: str) -> None:
        self._asked += " " + question.casefold()

    def from_result(self, tool: str, data) -> None:
        try:
            if tool == "get_device_inventory":
                self._people[tool] = [
                    _LooksAfter(d["looked_after_by"], _words(" ".join([d.get("name") or "", *(s["name"] for s in d.get("software") or [])])),
                                {c for s in d.get("software") or [] for k in ("affected", "possibly_affected") for c in (s.get(k) or {}).get("cves") or []}, {d["device"].casefold()})
                    for d in data["devices"] if d.get("looked_after_by") not in (None, "", "nobody assigned")]
                self.inventory = data
            elif tool == "get_next_actions":
                self._people[tool] = [_LooksAfter(a["who"], _words(a["what"]), set(_CVE.findall(str(a))), {t.casefold() for t in _TAG.findall(a["what"])})
                                      for a in data["actions"] if a.get("who")]
            elif tool == "check_clinic_software":
                self._people[tool] = [_LooksAfter(r["suggested_owner"], _words(r["software"]), set(r["cve_ids_without_a_task"])) for r in data["software"] if r.get("suggested_owner")]
        except (KeyError, TypeError, AttributeError):
            pass   # an answer in another shape: then nothing is known from it

    def update_first(self) -> list[dict]:
        """The programs whose version was compared and has a weakness that attackers use. Ransomware first."""
        try:
            return [r for r in updates_of(self.inventory or {}) if r["sure"]]
        except (KeyError, TypeError, AttributeError):
            return []

    def may_own(self, person: str, task: dict) -> bool:
        """Did the user name this person, or does a tool say that they look after what the task is about?"""
        name = person.casefold().strip()
        if any(len(part) >= 3 and part in self._asked for part in name.split()):
            return True
        text = " ".join(str(task.get(k) or "") for k in ("title", "software", "note")).casefold()
        words, cves = _words(task.get("software")), {str(c).upper() for c in task.get("cve_ids") or []}
        for x in (x for rows in self._people.values() for x in rows):
            known = x.person.casefold()
            if (name in known or known in name) and (words & x.words or cves & x.cves or any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text) for t in x.tags)):
                return True
        return False
