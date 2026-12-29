"""The local file: what can go wrong with it, and what must not get lost."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

from conftest import ROOT
from patch_desk.register import IST, MAX_NOTES, Register, RegisterError, clean

NOW = datetime(2026, 12, 29, 23, 30, tzinfo=IST)


@pytest.fixture
def reg(tmp_path):
    return Register(tmp_path / "data" / "reg.json", now=lambda: NOW)


def new(reg, title="Update Chrome", software="Chrome", **k):
    return reg.create(title=title, software=software, **k)


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"null", b"\xff\xfe\x00", b"[" * 100_000, b'{"schema": 2, "next": 1, "tasks": [], "history": []}',
                                     b'{"schema": 1, "next": 1, "tasks": [{"id": "T-001"}], "history": []}', b'{"schema": 1, "next": 1, "tasks": [], "history": ["x"]}'])
def test_a_damaged_file_is_reported_and_never_overwritten(reg, content):
    reg.path.parent.mkdir()
    reg.path.write_bytes(content)
    for action in (reg.all, reg.history, lambda: new(reg), lambda: reg.update("T-001", status="done"), lambda: reg.delete("T-001", "because")):
        with pytest.raises(RegisterError, match="damaged.*Tell the user"):
            action()
    assert reg.path.read_bytes() == content


def test_the_copy_from_before_the_last_change_is_offered(reg):
    new(reg)
    new(reg, "Update Windows", "Windows")
    reg.path.write_text("oops")
    with pytest.raises(RegisterError, match="reg.json.bak"):
        reg.all()
    os.replace(reg.backup, reg.path)
    assert [t["id"] for t in reg.all()] == ["T-001"]


def test_two_programs_at_once_lose_nothing(reg):
    code = ("import sys; from patch_desk.register import Register\n"
            "r = Register(sys.argv[1])\n"
            "for i in range(12): r.create(title=f'Task {sys.argv[2]}-{i}', software=f'Thing {sys.argv[2]}-{i}')")
    ps = [subprocess.Popen([sys.executable, "-c", code, str(reg.path), str(n)], cwd=ROOT) for n in range(4)]
    assert [p.wait(60) for p in ps] == [0] * 4
    ids = [t["id"] for t in reg.all()]
    assert len(ids) == len(set(ids)) == 48


def test_a_lock_that_is_never_released_gives_an_error_not_a_hang(reg, monkeypatch):
    import fcntl

    monkeypatch.setattr("patch_desk.register.LOCK_WAIT", 0.2)
    new(reg)
    with open(reg.path.with_name("reg.json.lock"), "a+") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        with pytest.raises(RegisterError, match="Another program is using"):
            new(reg, "Update Windows", "Windows")
    assert len(reg.all()) == 1


def test_a_full_disk_changes_nothing(reg, monkeypatch):
    new(reg)
    before = reg.path.read_bytes()

    def full(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(RegisterError, match="No space left.*Nothing was changed"):
        new(reg, "Update Windows", "Windows")
    assert reg.path.read_bytes() == before
    assert [p.name for p in reg.path.parent.iterdir() if p.name.startswith(".")] == []   # no half-written files left


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write everywhere")
def test_a_folder_without_write_permission(reg):
    new(reg)
    reg.path.parent.chmod(0o500)
    try:
        assert len(reg.all()) == 1
        with pytest.raises(RegisterError, match="could not be saved"):
            new(reg, "Update Windows", "Windows")
    finally:
        reg.path.parent.chmod(0o700)


@pytest.mark.parametrize("title", ["विंडोज़ अपडेट करें", "Обновить Chrome", "Update 🔥🔥 now", "\"quotes\" & <b>tags</b>", "{{ 1 + 1 }} test", "'; DROP TABLE tasks; --"])
def test_any_language_and_any_symbol_survives(reg, title):
    new(reg, title)
    assert reg.all()[0]["title"] == title


def test_invisible_characters_are_removed():
    assert clean("Update\u202e Chrome\x00\n now\u200b", "title") == "Update Chrome now"
    with pytest.raises(RegisterError, match="empty"):
        clean("\u200b\u202e \n", "title", least=5)
    with pytest.raises(RegisterError, match="must be text"):
        clean(5, "title")


def test_limits(reg, monkeypatch):
    with pytest.raises(RegisterError, match="121 characters long; the limit is 120"):
        new(reg, "x" * 121)
    monkeypatch.setattr("patch_desk.register.MAX_TASKS", 1)
    new(reg)
    with pytest.raises(RegisterError, match="register is full"):
        new(reg, "Update Windows", "Windows")
    for i in range(MAX_NOTES):
        reg.update("T-001", note=f"note {i}")
    with pytest.raises(RegisterError, match="already has 50 notes"):
        reg.update("T-001", note="one more")
    reg.update("T-001", status="done")   # but the task can still be finished


def test_dates_are_indian_dates(reg):
    assert new(reg, due_date="2026-12-29")["days_left"] == 0   # 23:30 IST: still today
    with pytest.raises(RegisterError, match="in the past"):
        new(reg, "Update Windows", "Windows", due_date="2026-12-28")
    with pytest.raises(RegisterError, match="more than two years"):
        new(reg, "Update Windows", "Windows", due_date="2036-01-01")
    late = Register(reg.path, now=lambda: NOW + timedelta(hours=1))
    assert late.all()[0]["overdue"] is True
    late.update("T-001", owner="Ravi", due_date="2026-12-29")   # an overdue task can be edited without moving its date
    late.update("T-001", status="done")
    assert late.all()[0]["overdue"] is False


def test_an_update_with_no_change_is_an_error_that_says_so(reg):
    new(reg)
    for args in ({}, {"status": "open"}, {"note": "  "}):
        with pytest.raises(RegisterError, match="Nothing to change"):
            reg.update("T-001", **args)
    assert reg.get("T-001")["version"] == 1


def test_a_finished_task_does_not_block_new_work(reg):
    new(reg, cve_ids=["cve-2026-1111 "])
    with pytest.raises(RegisterError, match="already covers"):
        new(reg, "Patch it", "chrome", cve_ids=["CVE-2026-1111"])
    reg.update("T-001", status="done")
    assert new(reg, cve_ids=["CVE-2026-1111"])["id"] == "T-002"


def test_the_file_is_plain_json_that_people_can_read(reg):
    new(reg, "विंडोज़ अपडेट करें")
    raw = reg.path.read_text(encoding="utf-8")
    assert "विंडोज़" in raw and json.loads(raw)["tasks"][0]["id"] == "T-001"
