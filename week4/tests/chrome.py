"""Drives a real Chrome over its debugging pipe (--remote-debugging-pipe), with a throwaway profile. Standard library only."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import threading
import time

CHROME = next((p for p in (os.environ.get("CHROME_BIN"), shutil.which("google-chrome"), shutil.which("chromium")) if p), None)


class Chrome:
    def __init__(self, profile, env: dict | None = None, *, extension: bool = False):
        to_r, self.to_w = os.pipe()
        self.from_r, from_w = os.pipe()
        flags = [CHROME, "--headless=new", f"--user-data-dir={profile}", "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check", "--disable-gpu",
                 "--disable-background-networking", "--window-size=1280,1000", "--password-store=basic"]
        if extension:
            flags.append("--enable-unsafe-extension-debugging")

        def wire():  # Chrome reads from 3 and writes to 4
            a, b = os.dup(to_r), os.dup(from_w)
            os.dup2(a, 3)
            os.dup2(b, 4)

        self.p = subprocess.Popen([*flags, "about:blank"], preexec_fn=wire, close_fds=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})})
        os.close(to_r)
        os.close(from_w)
        self.n, self.answers, self.events = 0, {}, []
        self.cond = threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        buf = b""
        while chunk := os.read(self.from_r, 1 << 16):
            *messages, buf = (buf + chunk).split(b"\0")
            with self.cond:
                for m in map(json.loads, messages):
                    if "id" in m:
                        self.answers[m["id"]] = m
                    else:
                        self.events.append(m)
                self.cond.notify_all()

    def send(self, method: str, params: dict | None = None, session: str | None = None, timeout: float = 20) -> dict:
        with self.cond:
            self.n += 1
            n = self.n
        os.write(self.to_w, json.dumps({"id": n, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}).encode() + b"\0")
        with self.cond:
            if not self.cond.wait_for(lambda: n in self.answers, timeout):
                raise TimeoutError(method)
            r = self.answers.pop(n)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]

    def open(self, url: str) -> "Page":
        return Page(self, self.send("Target.createTarget", {"url": url})["targetId"])

    def targets(self) -> list[dict]:
        return self.send("Target.getTargets")["targetInfos"]

    def close(self) -> None:
        try:
            self.send("Browser.close", timeout=5)
            self.p.wait(8)
        except Exception:  # noqa: BLE001
            self.p.kill()
            self.p.wait()


class Page:
    def __init__(self, chrome: Chrome, target: str):
        self.c, self.target = chrome, target
        self.frames: dict[str, str] = {}
        self.session = chrome.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.send("Runtime.enable")
        self.send("Page.enable")

    def send(self, method, params=None, **k):
        return self.c.send(method, params, self.session, **k)

    def _frame_session(self) -> str | None:
        """Chrome runs a sandboxed iframe in its own process: it is a target of its own."""
        here = self.js("location.href.split('?')[0]") + "page?view="   # other tabs have frames too
        views = {int(t["url"].removeprefix(here)): t["targetId"] for t in self.c.targets() if t["type"] == "iframe" and t["url"].startswith(here)}
        if not views:
            return None
        frames = [views[max(views)]]
        if frames[-1] not in self.frames:
            self.frames[frames[-1]] = self.c.send("Target.attachToTarget", {"targetId": frames[-1], "flatten": True})["sessionId"]
        return self.frames[frames[-1]]

    def js(self, code: str, frame: bool = False):
        params = {"expression": code, "awaitPromise": True, "returnByValue": True, "userGesture": True}
        session = self._frame_session() if frame else self.session
        if session is None:
            return None
        r = self.c.send("Runtime.evaluate", params, session)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description") or str(r["exceptionDetails"]))
        return r["result"].get("value")

    def wait(self, code: str, frame: bool = False, timeout: float = 15):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if v := self.js(code, frame):
                    return v
            except RuntimeError as e:
                if not any(w in str(e).lower() for w in ("context", "session", "of null")):  # the page is still loading, or being replaced
                    raise
            time.sleep(0.1)
        text = self.js("document.body.innerText", frame)
        raise AssertionError(f"never true: {code}\nThe page says:\n{str(text)[:2500]}")

    def close(self) -> None:
        self.c.send("Target.closeTarget", {"targetId": self.target})

    def click(self, label: str, frame: bool = False, near: str = "") -> None:
        """Clicks the first enabled button (or tab) with this text; `near`: inside the innermost block that also has this text."""
        code = """(() => { const [label, near] = %s;
          let all = [...document.querySelectorAll('button, [role=tab], [role=option]')].filter((b) => b.innerText.trim() === label && !b.disabled && b.offsetParent !== null);
          if (near) all = all.filter((b) => { let e = b; for (let i = 0; i < 6 && e; i++, e = e.parentElement) if (e.innerText.includes(near)) return true; return false; });
          if (!all.length) return false;
          const o = { bubbles: true, cancelable: true, button: 0, pointerType: 'mouse' };
          for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) all[0].dispatchEvent(new (t.startsWith('p') ? PointerEvent : MouseEvent)(t, o));
          all[0].click(); return true; })()""" % json.dumps([label, near])
        self.wait(code, frame)

    def type(self, selector: str, text: str, frame: bool = False) -> None:
        self.wait(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return false; e.focus(); e.select?.(); return true; }})()", frame)
        self.c.send("Input.insertText", {"text": text}, self._frame_session() if frame else self.session)

    def says(self, text: str, frame: bool = False, timeout: float = 15) -> None:
        self.wait(f"document.body.innerText.includes({json.dumps(text)})", frame, timeout)

    def picture(self, path, width: int = 1280, height: int = 1000) -> None:
        self.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.8)
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.send("Page.captureScreenshot", {"format": "png"})["data"]))
