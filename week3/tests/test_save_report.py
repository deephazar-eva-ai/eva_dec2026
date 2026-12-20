"""save_report writes a Markdown file into the reports folder, never outside it, never over another."""

import pytest

from clinic_agent.tools import run_tool
from conftest import FakeEnv


@pytest.fixture
def env(tmp_path):
    return FakeEnv(reports_dir=tmp_path / "reports")


def test_saves_and_says_where_without_the_home_folder(env):
    r = run_tool("save_report", {"filename": "dpdp-todo.md", "markdown": "# To do\n- R-1"}, env)
    assert r == {"ok": True, "data": {"saved_as": "Downloads/clinic-agent/dpdp-todo.md", "characters": 13}}
    assert (env.reports_dir / "dpdp-todo.md").read_text() == "# To do\n- R-1"


def test_never_overwrites(env):
    for _ in range(3):
        r = run_tool("save_report", {"filename": "weekly.md", "markdown": "x"}, env)
    assert r["data"]["saved_as"].endswith("weekly-3.md")
    assert "already existed" in r["data"]["note"]
    assert sorted(p.name for p in env.reports_dir.iterdir()) == ["weekly-2.md", "weekly-3.md", "weekly.md"]


@pytest.mark.parametrize("filename", ["../x.md", "a/b.md", "todo.txt", ".md", "/etc/x.md", "x..md", "", None, "a" * 90 + ".md", "na me.md"])
def test_rejects_bad_names(env, filename):
    r = run_tool("save_report", {"filename": filename, "markdown": "x"}, env)
    assert r["ok"] is False and "end in .md" in r["error"]
    assert not env.reports_dir.exists()


@pytest.mark.parametrize("markdown, message", [("  ", "empty"), ("", "empty"), (None, "empty"), ("x" * 50_001, "over 50,000 characters")])
def test_rejects_empty_or_huge_text(env, markdown, message):
    r = run_tool("save_report", {"filename": "a.md", "markdown": markdown}, env)
    assert r["ok"] is False and message in r["error"]
