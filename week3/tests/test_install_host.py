"""The native host installer: the extension ID, the host manifest and the launcher."""

import importlib.util
import json
import subprocess

from conftest import ROOT

spec = importlib.util.spec_from_file_location("install_host", ROOT / "host" / "install_host.py")
install_host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install_host)


def test_the_extension_id_comes_from_the_manifest_key():
    ext_id = install_host.extension_id()
    assert len(ext_id) == 32 and set(ext_id) <= set("abcdefghijklmnop")
    assert ext_id == "cfdhmnpjolmoigljonhbjbplkhachklp"   # stable: the README and the video can quote it


def test_the_host_manifest():
    m = install_host.host_manifest("abc", ROOT / "host" / "clinic_agent_host")
    assert m["name"] == "com.eva.clinic_agent" == install_host.NAME
    assert m["type"] == "stdio"
    assert m["allowed_origins"] == ["chrome-extension://abc/"]
    assert m["path"].startswith("/")   # Chrome on Linux needs an absolute path


def test_the_name_matches_the_extension():
    js = (ROOT / "extension" / "sidepanel.js").read_text() + (ROOT / "extension" / "console.js").read_text()
    assert js.count("'com.eva.clinic_agent'") == 2
    assert "nativeMessaging" in json.loads((ROOT / "extension" / "manifest.json").read_text())["permissions"]


def test_browser_folders(tmp_path):
    (tmp_path / ".config" / "google-chrome").mkdir(parents=True)
    (tmp_path / ".config" / "chromium").mkdir(parents=True)
    import os
    old = os.environ.pop("XDG_CONFIG_HOME", None)
    try:
        dirs = install_host.host_dirs(home=tmp_path, platform="linux")
    finally:
        if old is not None:
            os.environ["XDG_CONFIG_HOME"] = old
    assert dirs == [tmp_path / ".config" / "google-chrome" / "NativeMessagingHosts", tmp_path / ".config" / "chromium" / "NativeMessagingHosts"]
    mac = install_host.host_dirs(home=tmp_path, platform="darwin", only_existing=False)
    assert mac[0] == tmp_path / "Library" / "Application Support" / "Google" / "Chrome" / "NativeMessagingHosts"


def test_the_launcher_starts_the_host(tmp_path):
    launcher = tmp_path / "clinic_agent_host"
    install_host.write_launcher(launcher=launcher)
    text = launcher.read_text()
    assert text.startswith("#!/") and "from clinic_agent.host import main" in text
    # Chrome closes stdin at once: the host must start, then exit cleanly.
    r = subprocess.run([str(launcher), "chrome-extension://x/"], input=b"", capture_output=True, timeout=20,
                       env={"HOME": str(tmp_path), "CLINIC_AGENT_TRACE": str(tmp_path / "t.jsonl")})
    assert r.returncode == 0, r.stderr.decode()
    assert r.stdout == b""
