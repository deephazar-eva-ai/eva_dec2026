#!/usr/bin/env python3
"""Installs the Python agent as a Chrome native messaging host, so the extension can start it.

    uv run python host/install_host.py              install (or update) for every Chrome-family browser found
    uv run python host/install_host.py --uninstall  remove it

It writes two things:
  1. host/clinic_desk_host: a launcher that runs clinic_agent.host with the Python that ran this
     script (an absolute path, so Chrome never picks a different python3);
  2. com.eva.clinic_desk.json in each browser's NativeMessagingHosts folder: the launcher's path
     and the one extension allowed to start it. The extension's ID comes from the "key" in
     extension/manifest.json, so it is the same on every computer.

Linux and macOS. (On Windows the manifest is registered in the registry instead; not covered here.)
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

NAME = "com.eva.clinic_desk"
ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "host" / "clinic_desk_host"

LINUX_BROWSERS = ["google-chrome", "google-chrome-beta", "google-chrome-unstable", "google-chrome-for-testing", "chromium", "BraveSoftware/Brave-Browser", "microsoft-edge"]
MAC_BROWSERS = ["Google/Chrome", "Google/Chrome Beta", "Google/Chrome for Testing", "Chromium", "BraveSoftware/Brave-Browser", "Microsoft Edge"]


def extension_id(manifest_path: Path = ROOT / "extension" / "manifest.json") -> str:
    """Chrome's ID for an extension with this public key: the first 32 hex digits of the key's
    SHA-256, with 0-f written as a-p."""
    key = json.loads(manifest_path.read_text())["key"]
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


def host_dirs(home: Path = Path.home(), platform: str = sys.platform, only_existing: bool = True) -> list[Path]:
    if platform == "darwin":
        base = home / "Library" / "Application Support"
        candidates = [base / b for b in MAC_BROWSERS]
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        candidates = [base / b for b in LINUX_BROWSERS]
    if only_existing:
        candidates = [c for c in candidates if c.is_dir()]
    return [c / "NativeMessagingHosts" for c in candidates]


def host_manifest(ext_id: str, launcher: Path = LAUNCHER) -> dict:
    return {
        "name": NAME,
        "description": "Clinic Desk Agent: the Python agent behind the Chrome side panel",
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ext_id}/"],
    }


def write_launcher(python: str = sys.executable, launcher: Path = LAUNCHER) -> None:
    launcher.write_text(
        f"#!{python}\n"
        "# Written by host/install_host.py: Chrome runs this to start the agent.\n"
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from clinic_agent.host import main\n"
        "main()\n"
    )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install the Python agent as Chrome's native messaging host.")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args(argv)

    if sys.version_info < (3, 11):
        print(f"Python 3.11 or later is needed (this is {sys.version.split()[0]}). Run this script with a newer python3.", file=sys.stderr)
        return 1
    try:
        import fastmcp, mcp, prefab_ui  # noqa: E401,F401
    except ImportError as e:
        print(f"This Python ({sys.executable}) does not have {e.name}, which the agent needs. In the week4 folder run:\n    uv sync\n    uv run python host/install_host.py", file=sys.stderr)
        return 1
    if sys.platform.startswith("win"):
        print("On Windows, register the manifest under HKCU\\Software\\Google\\Chrome\\NativeMessagingHosts\\" + NAME + " instead.", file=sys.stderr)
        return 1

    dirs = host_dirs()
    if a.uninstall:
        for d in host_dirs(only_existing=False):
            f = d / f"{NAME}.json"
            if f.exists():
                f.unlink()
                print(f"Removed {f}")
        LAUNCHER.unlink(missing_ok=True)
        return 0

    if not dirs:
        print("No Chrome, Chromium, Brave or Edge profile folder found. Start the browser once, then run this again.", file=sys.stderr)
        return 1
    ext_id = extension_id()
    write_launcher()
    manifest = json.dumps(host_manifest(ext_id), indent=2) + "\n"
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{NAME}.json").write_text(manifest)
        print(f"Wrote {d / (NAME + '.json')}")
    print(f"Launcher: {LAUNCHER} (Python {sys.version.split()[0]} at {sys.executable})")
    print(f"Allowed extension: {ext_id}")
    print("Now load (or reload) week4/extension in chrome://extensions and open the side panel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
