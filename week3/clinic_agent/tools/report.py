"""save_report: the agent's one write, a Markdown file on this computer. Nothing is sent anywhere."""

from __future__ import annotations

import re
from pathlib import Path

from . import ToolError, ok, tool

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.md$")
MAX_CHARS = 50_000


@tool(
    "save_report",
    "Saves a Markdown report (for example a to-do list or a weekly compliance report) to a file on this computer; "
    "the result says where it was saved. Nothing is sent anywhere. Use it when the user asks to save, keep or "
    "download something.",
    {
        "type": "object",
        "properties": {
            "filename": {"type": "string", "description": "A file name ending in .md, letters, digits, dots, dashes and underscores only, e.g. dpdp-todo.md."},
            "markdown": {"type": "string", "description": "The whole report, in Markdown."},
        },
        "required": ["filename", "markdown"],
    },
)
def save_report(args, env):
    filename, markdown = args.get("filename"), args.get("markdown")
    if not isinstance(filename, str) or not _NAME.match(filename) or ".." in filename:
        raise ToolError("filename must end in .md and use only letters, digits, dots, dashes and underscores (no folders), e.g. dpdp-todo.md.")
    if not isinstance(markdown, str) or not markdown.strip():
        raise ToolError("markdown is empty: write the report first, then save it.")
    if len(markdown) > MAX_CHARS:
        raise ToolError(f"The report is over {MAX_CHARS:,} characters. Shorten it and save again.")
    folder = Path(env.reports_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    stem = filename[:-3]
    n = 1
    while path.exists():  # never overwrite: name-2.md, name-3.md, ...
        n += 1
        path = folder / f"{stem}-{n}.md"
    path.write_text(markdown, encoding="utf-8")
    # A short label rather than the absolute path, so the user's home folder never reaches the LLM.
    label = getattr(env, "reports_label", None) or folder.name
    data = {"saved_as": f"{label}/{path.name}", "characters": len(markdown)}
    if n > 1:
        data["note"] = f"{filename} already existed, so it was saved as {path.name}."
    return ok(data)
