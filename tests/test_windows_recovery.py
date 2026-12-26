"""Windows apply, restore, backup-validation, and installer recovery tests (100% isolated in memory).

Only temporary directories, synthetic .ani files, an in-memory registry double, and simulated refresh
are used. Zero real Windows Registry writes and zero OS cursor refreshes are ever performed.
"""

from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from PIL import Image

from cursor_studio.core import win_applier
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.core.win_packager import (
    build_install_inf,
    encode_ani_from_frames,
    write_portable_windows_installer,
)
from cursor_studio.schema import ProjectManifest, load_default_states
from cursor_studio.services import StudioService


ACTIVE = r"Control Panel\Cursors"
SAVED = ACTIVE + r"\Schemes"
NAME = "V1 recovery test C"


class MemoryRegistry:
    """Keep registry types and missing values visible to the test oracle."""

    HKEY_CURRENT_USER = 1
    KEY_READ, KEY_WRITE = 0x20019, 0x20006
    REG_SZ, REG_EXPAND_SZ, REG_DWORD = 1, 2, 4

    def __init__(self, states):
        slots = {s["win_reg"]: ("old_" + s["file"], self.REG_EXPAND_SZ) for s in states}
        slots[""] = ("Previous theme", self.REG_SZ)
        slots["Scheme Source"] = (2, self.REG_DWORD)
        self.values = {ACTIVE: slots, SAVED: {}}
        self.writes = 0
        self.refreshes = 0
        self.fail_first_refresh = False
        self.fail_all_refreshes = False
        self.fail_refresh_numbers: set[int] = set()
        self.fail_on_write_number: int | None = None
        self.fail_writes_after: int | None = None

    def OpenKey(self, root, path, *args):
        if path not in self.values:
            raise FileNotFoundError(path)
        return nullcontext(path)

    def CreateKey(self, root, path, *args):
        self.values.setdefault(path, {})
        return nullcontext(path)

    def QueryValueEx(self, key, name):
        if name not in self.values[key]:
            raise FileNotFoundError(name)
        return self.values[key][name]

    def SetValueEx(self, key, name, reserved, kind, value):
        if kind == self.REG_DWORD:
            if type(value) is not int or not (0 <= value <= 0xFFFFFFFF):
                raise ValueError(f"REG_DWORD value out of 32-bit unsigned range [0, 4294967295]: {value!r}")
        self.writes += 1
        if self.fail_on_write_number is not None and self.writes == self.fail_on_write_number:
            raise OSError(f"Simulated registry SetValueEx failure at write #{self.writes}")
        if self.fail_writes_after is not None and self.writes > self.fail_writes_after:
            raise OSError(f"Simulated registry rollback SetValueEx failure at write #{self.writes}")
        self.values[key][name] = (value, kind)

    def DeleteValue(self, key, name):
        if name not in self.values[key]:
            raise FileNotFoundError(name)
        self.writes += 1
        if self.fail_writes_after is not None and self.writes > self.fail_writes_after:
            raise OSError(f"Simulated registry rollback DeleteValue failure at write #{self.writes}")
        del self.values[key][name]

    def refresh(self):
        self.refreshes += 1
        if self.fail_all_refreshes:
            return False
        if self.refreshes in self.fail_refresh_numbers:
            return False
        return not (self.fail_first_refresh and self.refreshes == 1)


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch):
    states = load_default_states()
    reg = MemoryRegistry(states)
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(win_applier, "ctypes", None)
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)
    backend = win_applier._WinRegBackend()
    monkeypatch.setattr(backend, "refresh_cursors", reg.refresh)
    src, dst = tmp_path / "source", tmp_path / "installed"
    src.mkdir()
    data = encode_ani_from_frames([Image.new("RGBA", (256, 256), "orange")], (20, 20))
    for state in states:
        (src / state["file"]).write_bytes(data)

    def apply(scheme_name: str = NAME, subdir: str = "test"):
        return win_applier.apply_windows_cursor_folder(
            src, scheme_name, subdir, states, backend=backend, install_root=dst,
            check_os_runtime=False, confirm_system=True,
        )

    def restore():
        return win_applier.restore_windows_cursors(backend=backend, confirm_system=True)

    return reg, apply, restore, dst


def vary_slots(reg):
    del reg.values[ACTIVE]["Person"]
    del reg.values[ACTIVE]["Scheme Source"]
    reg.values[ACTIVE]["Arrow"] = ("custom.ani", reg.REG_SZ)


# =====================================================================
# Original 7 Windows Recovery Checks (W1, W2, W3) — Assertions Preserved
# =====================================================================

@pytest.mark.parametrize("mixed", [False, True], ids=["standard", "missing-and-typed"])
def test_restore_original_slots(sandbox, mixed):
    reg, apply, restore, _ = sandbox
    if mixed:
        vary_slots(reg)
    original = deepcopy(reg.values[ACTIVE])
    assert apply()["post_verify"]["matched_slots"] == 17
    assert restore()["restored"]
    assert reg.values[ACTIVE] == original


@pytest.mark.parametrize("content", [b"{", b'{"Cursors":{}}'], ids=["truncated", "incomplete"])
def test_invalid_backup_prevents_apply(sandbox, content):
    reg, apply, _, dst = sandbox
    backup = win_applier._cursor_backup_path()
    backup.write_bytes(content)
    with pytest.raises((ValueError, RuntimeError)):
        apply()
    assert backup.read_bytes() == content
    assert reg.writes == 0 and reg.refreshes == 0
    assert not list(dst.rglob("*.ani"))


@pytest.mark.parametrize("case", ["new-name", "existing-name", "missing-and-typed"])
def test_refresh_failure_restores_every_written_value(sandbox, case):
    reg, apply, _, dst = sandbox
    if case == "existing-name":
        reg.values[SAVED][NAME] = ("previous saved paths", reg.REG_SZ)
    elif case == "missing-and-typed":
        vary_slots(reg)
    original = deepcopy(reg.values)
    reg.fail_first_refresh = True
    with pytest.raises(RuntimeError):
        apply()
    assert reg.refreshes >= 2
    assert not list(dst.rglob("*.ani"))
    assert reg.values[ACTIVE] == original[ACTIVE]
    assert reg.values[SAVED] == original[SAVED]


# =====================================================================
# RC2 Gap Tests: Corrupt v2 Metadata, Legacy v1 Backup, Repeat Apply,
# Empty vs Missing, 0/17 & 16/17 Readback, Same-Path File Restore,
# Mid-Write Interruption, Rollback-Itself-Fails, StudioService & PS1/BAT
# =====================================================================

def _make_valid_v2_backup_dict() -> dict:
    states = load_default_states()
    cursors = {str(s["win_reg"]): f"old_{s['file']}" for s in states}
    meta_cursors = {
        str(s["win_reg"]): {"exists": True, "type": 2, "value": f"old_{s['file']}"}
        for s in states
    }
    return {
        "format_version": 2,
        "backed_up_at": "2026-01-01T00:00:00Z",
        "SchemeName": "Orig",
        "SchemeSource": 2,
        "Cursors": cursors,
        "Meta": {
            "SchemeName": {"exists": True, "type": 1, "value": "Orig"},
            "SchemeSource": {"exists": True, "type": 4, "value": 2},
            "Cursors": meta_cursors,
        },
    }


@pytest.mark.parametrize(
    "mutator",
    [
        "bad-reg-type",
        "bool-scheme-source",
        "missing-meta-slot",
        "absent-with-extra-key",
        "meta-value-mismatch",
        "v2-without-meta",
        "v1-with-meta",
    ],
)
def test_corrupt_v2_metadata_blocks_apply_and_restore(sandbox, mutator):
    reg, apply, restore, dst = sandbox
    payload = _make_valid_v2_backup_dict()
    if mutator == "bad-reg-type":
        payload["Meta"]["Cursors"]["Arrow"]["type"] = 99
    elif mutator == "bool-scheme-source":
        payload["SchemeSource"] = True
        payload["Meta"]["SchemeSource"]["value"] = True
    elif mutator == "missing-meta-slot":
        del payload["Meta"]["Cursors"]["Person"]
    elif mutator == "absent-with-extra-key":
        payload["Cursors"]["Person"] = ""
        payload["Meta"]["Cursors"]["Person"] = {"exists": False, "type": 2, "value": ""}
    elif mutator == "meta-value-mismatch":
        payload["Meta"]["Cursors"]["Arrow"]["value"] = "DIFFERENT.ani"
    elif mutator == "v2-without-meta":
        del payload["Meta"]
    elif mutator == "v1-with-meta":
        payload["format_version"] = 1

    raw = json.dumps(payload).encode("utf-8")
    backup = win_applier._cursor_backup_path()
    backup.write_bytes(raw)

    with pytest.raises(ValueError):
        apply()
    with pytest.raises(ValueError):
        restore()

    assert backup.read_bytes() == raw
    assert reg.writes == 0 and reg.refreshes == 0
    assert not list(dst.rglob("*.ani"))


def test_legacy_v1_backup_readable_and_restorable_with_documented_scope(sandbox):
    reg, apply, restore, _ = sandbox
    states = load_default_states()
    legacy_v1 = {
        "backed_up_at": "2025-12-01T00:00:00Z",
        "SchemeName": "Legacy Windows Theme",
        "SchemeSource": 2,
        "Cursors": {str(s["win_reg"]): f"legacy_{s['file']}" for s in states},
    }
    raw_v1 = json.dumps(legacy_v1, indent=2).encode("utf-8")
    backup = win_applier._cursor_backup_path()
    backup.write_bytes(raw_v1)

    res_apply = apply()
    assert res_apply["applied"] is True
    # Valid legacy v1 backup MUST be preserved untouched on apply!
    assert backup.read_bytes() == raw_v1

    res_restore = restore()
    assert res_restore["restored"] is True
    assert res_restore["backup_format_version"] == 1
    assert res_restore["legacy_metadata_absent"] is True
    assert "values_only_legacy_v1_backup" in res_restore["recovery_scope"]
    assert reg.values[ACTIVE][""] == ("Legacy Windows Theme", reg.REG_SZ)
    assert reg.values[ACTIVE]["Scheme Source"] == (2, reg.REG_DWORD)
    for st in states:
        assert reg.values[ACTIVE][st["win_reg"]] == (f"legacy_{st['file']}", reg.REG_EXPAND_SZ)


def test_first_backup_atomic_and_repeat_apply_preserves_initial_backup(sandbox):
    reg, apply, restore, _ = sandbox
    vary_slots(reg)
    # Also test explicit empty string distinct from missing slot
    reg.values[ACTIVE]["Pin"] = ("", reg.REG_SZ)
    original_active = deepcopy(reg.values[ACTIVE])

    backup = win_applier._cursor_backup_path()
    assert not backup.exists()

    # First apply creates v2 backup atomically (zero leftover tmp files)
    r1 = apply(scheme_name="First Scheme C", subdir="first_c")
    assert r1["applied"] is True
    assert backup.is_file()
    assert not list(backup.parent.glob("*.tmp.*"))
    initial_backup_bytes = backup.read_bytes()
    parsed = json.loads(initial_backup_bytes.decode("utf-8"))
    assert parsed["format_version"] == 2
    assert parsed["Meta"]["Cursors"]["Person"] == {"exists": False}
    assert parsed["Meta"]["SchemeSource"] == {"exists": False}
    assert parsed["Meta"]["Cursors"]["Arrow"] == {"exists": True, "type": reg.REG_SZ, "value": "custom.ani"}
    assert parsed["Meta"]["Cursors"]["Pin"] == {"exists": True, "type": reg.REG_SZ, "value": ""}

    # Second (repeat) apply MUST preserve initial backup byte-for-byte!
    r2 = apply(scheme_name="Second Scheme E", subdir="second_e")
    assert r2["applied"] is True
    assert backup.read_bytes() == initial_backup_bytes

    # Restoring after repeat apply brings back the exact pre-first-apply state (missing keys & REG_SZ & empty string)!
    rs = restore()
    assert rs["restored"] is True
    assert rs["backup_format_version"] == 2
    assert rs["legacy_metadata_absent"] is False
    assert reg.values[ACTIVE] == original_active


def test_empty_string_vs_missing_and_other_saved_schemes_preserved_on_rollback(sandbox):
    reg, apply, _, dst = sandbox
    vary_slots(reg)
    reg.values[ACTIVE]["Pin"] = ("", reg.REG_SZ)
    reg.values[SAVED]["Unrelated Other Scheme"] = ("keep_these_paths", reg.REG_SZ)
    reg.values[SAVED][NAME] = ("old_same_name_paths", reg.REG_EXPAND_SZ)
    original = deepcopy(reg.values)

    reg.fail_first_refresh = True
    with pytest.raises(RuntimeError, match=r"rollback_ok=True"):
        apply()

    assert reg.values[ACTIVE] == original[ACTIVE]
    assert reg.values[SAVED] == original[SAVED]
    assert reg.values[SAVED]["Unrelated Other Scheme"] == ("keep_these_paths", reg.REG_SZ)
    assert reg.values[SAVED][NAME] == ("old_same_name_paths", reg.REG_EXPAND_SZ)
    assert not list(dst.rglob("*.ani"))


@pytest.mark.parametrize("matched_count", [0, 16], ids=["readback-0-of-17", "readback-16-of-17"])
def test_readback_mismatch_0_and_16_of_17_rolls_back_same_path_files_and_registry(tmp_path: Path, monkeypatch, matched_count):
    states = load_default_states()
    reg = MemoryRegistry(states)
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(win_applier, "ctypes", None)
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)

    src, dst_root = tmp_path / "source", tmp_path / "installed"
    src.mkdir()
    new_ani = encode_ani_from_frames([Image.new("RGBA", (256, 256), "cyan")], (24, 24))
    for st in states:
        (src / st["file"]).write_bytes(new_ani)

    # Pre-populate exact target paths with distinct original bytes & point active scheme to them (same-path overwrite!)
    dst_dir = dst_root / "same_slot"
    dst_dir.mkdir(parents=True)
    orig_files: dict[str, bytes] = {}
    for st in states:
        p = dst_dir / st["file"]
        payload = f"SAME_PATH_ORIGINAL_{st['id']:02d}_{st['file']}".encode("utf-8")
        p.write_bytes(payload)
        orig_files[st["file"]] = payload
        reg.values[ACTIVE][st["win_reg"]] = (str(p.resolve()), reg.REG_EXPAND_SZ)
    reg.values[ACTIVE]["Arrow"] = (str((dst_dir / "Normal.ani").resolve()), reg.REG_SZ)
    del reg.values[ACTIVE]["Person"]
    reg.values[SAVED]["OtherScheme"] = ("other_csv", reg.REG_SZ)
    original_reg = deepcopy(reg.values)

    # Verify files are ALREADY restored to original bytes BEFORE rollback calls refresh_cursors()!
    refresh_file_snapshots: list[dict[str, bytes]] = []

    class PartialReadbackBackend(win_applier._WinRegBackend):
        def __init__(self):
            self._sabotaged = False

        def refresh_cursors(self) -> bool:
            refresh_file_snapshots.append({fn: (dst_dir / fn).read_bytes() for fn in orig_files})
            ok = reg.refresh()
            if ok and not self._sabotaged:
                self._sabotaged = True
                # Sabotage post-apply readback: leave only matched_count slots matching!
                for st in states[matched_count:]:
                    reg.values[ACTIVE][st["win_reg"]] = ("C:\\WRONG\\stale.ani", reg.REG_EXPAND_SZ)
            return ok

    backend = PartialReadbackBackend()
    with pytest.raises(RuntimeError, match=rf"{matched_count}/17.*rollback_ok=True"):
        win_applier.apply_windows_cursor_folder(
            src, NAME, "same_slot", states, backend=backend, install_root=dst_root,
            check_os_runtime=False, confirm_system=True,
        )

    # Rollback refresh (2nd refresh call) MUST have seen every file already restored byte-for-byte!
    assert len(refresh_file_snapshots) == 2
    assert refresh_file_snapshots[1] == orig_files
    for fn, expected in orig_files.items():
        assert (dst_dir / fn).read_bytes() == expected
    assert reg.values == original_reg


def test_mid_write_registry_and_file_interruption_rollback(tmp_path: Path, monkeypatch):
    states = load_default_states()
    reg = MemoryRegistry(states)
    vary_slots(reg)
    reg.values[SAVED]["KeepMe"] = ("keep", reg.REG_SZ)
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(win_applier, "ctypes", None)
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)
    backend = win_applier._WinRegBackend()
    monkeypatch.setattr(backend, "refresh_cursors", reg.refresh)

    src, dst_root = tmp_path / "source", tmp_path / "installed"
    src.mkdir()
    ani = encode_ani_from_frames([Image.new("RGBA", (256, 256), "lime")], (16, 16))
    for st in states:
        (src / st["file"]).write_bytes(ani)

    # Case 1: Registry write interrupted on 5th SetValueEx
    orig_reg = deepcopy(reg.values)
    reg.fail_on_write_number = 5
    with pytest.raises(RuntimeError, match=r"Simulated registry SetValueEx failure.*rollback_ok=True"):
        win_applier.apply_windows_cursor_folder(
            src, NAME, "mid_reg", states, backend=backend, install_root=dst_root,
            check_os_runtime=False, confirm_system=True,
        )
    assert reg.values == orig_reg
    assert not (dst_root / "mid_reg").exists()

    # Case 2: File write interrupted on 5th .ani over pre-existing files
    reg.fail_on_write_number = None
    dst_dir = dst_root / "mid_file"
    dst_dir.mkdir(parents=True)
    orig_bytes = {}
    for st in states:
        b = f"PRE_{st['file']}".encode("utf-8")
        (dst_dir / st["file"]).write_bytes(b)
        orig_bytes[st["file"]] = b

    real_atomic = win_applier._atomic_write_file
    calls = {"n": 0}

    def flaky_atomic(target: Path, data: bytes):
        if target.parent == dst_dir:
            calls["n"] += 1
            if calls["n"] == 5:
                raise OSError("Simulated disk I/O error on 5th cursor file")
        return real_atomic(target, data)

    monkeypatch.setattr(win_applier, "_atomic_write_file", flaky_atomic)
    with pytest.raises(RuntimeError, match=r"Simulated disk I/O error.*rollback_ok=True"):
        win_applier.apply_windows_cursor_folder(
            src, NAME, "mid_file", states, backend=backend, install_root=dst_root,
            check_os_runtime=False, confirm_system=True,
        )
    assert reg.values == orig_reg
    for fn, exp in orig_bytes.items():
        assert (dst_dir / fn).read_bytes() == exp


@pytest.mark.parametrize("mode", ["double-refresh-fail", "rollback-write-fail", "file-rollback-fail"])
def test_rollback_itself_failing_reports_rollback_ok_false(tmp_path: Path, monkeypatch, mode):
    states = load_default_states()
    reg = MemoryRegistry(states)
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(win_applier, "ctypes", None)
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)
    backend = win_applier._WinRegBackend()
    monkeypatch.setattr(backend, "refresh_cursors", reg.refresh)

    src, dst_root = tmp_path / "source", tmp_path / "installed"
    src.mkdir()
    ani = encode_ani_from_frames([Image.new("RGBA", (256, 256), "purple")], (16, 16))
    for st in states:
        (src / st["file"]).write_bytes(ani)

    if mode == "double-refresh-fail":
        reg.fail_all_refreshes = True
        with pytest.raises(RuntimeError, match=r"rollback_ok=False, registry_rollback_ok=False, files_rollback_ok=True"):
            win_applier.apply_windows_cursor_folder(
                src, NAME, "rb_fail1", states, backend=backend, install_root=dst_root,
                check_os_runtime=False, confirm_system=True,
            )
    elif mode == "rollback-write-fail":
        reg.fail_first_refresh = True
        # Normal apply writes 17 slots + SchemeName + Scheme Source + SavedScheme = 20 writes.
        # Fail writes > 22 so rollback breaks midway!
        reg.fail_writes_after = 22
        with pytest.raises(RuntimeError, match=r"rollback_ok=False, registry_rollback_ok=False"):
            win_applier.apply_windows_cursor_folder(
                src, NAME, "rb_fail2", states, backend=backend, install_root=dst_root,
                check_os_runtime=False, confirm_system=True,
            )
    elif mode == "file-rollback-fail":
        dst_dir = dst_root / "rb_fail3"
        dst_dir.mkdir(parents=True)
        for st in states:
            (dst_dir / st["file"]).write_bytes(f"ORIG_{st['file']}".encode("utf-8"))
        reg.fail_first_refresh = True
        real_atomic = win_applier._atomic_write_file
        in_rollback = {"flag": False}

        def fail_on_restore(target: Path, data: bytes):
            if target.parent == dst_dir and in_rollback["flag"]:
                raise PermissionError("Simulated locked file during file rollback")
            return real_atomic(target, data)

        orig_refresh = reg.refresh

        def mark_rollback_refresh():
            ok = orig_refresh()
            if not ok:
                in_rollback["flag"] = True
            return ok

        monkeypatch.setattr(win_applier, "_atomic_write_file", fail_on_restore)
        monkeypatch.setattr(backend, "refresh_cursors", mark_rollback_refresh)
        with pytest.raises(RuntimeError, match=r"rollback_ok=False, registry_rollback_ok=True, files_rollback_ok=False"):
            win_applier.apply_windows_cursor_folder(
                src, NAME, "rb_fail3", states, backend=backend, install_root=dst_root,
                check_os_runtime=False, confirm_system=True,
            )


def test_restore_failure_rolls_back_exact_pre_restore_types_and_missing_keys(sandbox):
    reg, apply, restore, _ = sandbox
    vary_slots(reg)
    assert apply()["applied"] is True

    # Mutate current state before restore to include custom REG_SZ and a missing slot
    reg.values[ACTIVE]["Arrow"] = ("current_custom.ani", reg.REG_SZ)
    del reg.values[ACTIVE]["Pin"]
    pre_restore_active = deepcopy(reg.values[ACTIVE])

    # Fail the restore refresh (refreshes==2), allow the rollback refresh (refreshes==3)
    reg.fail_refresh_numbers = {reg.refreshes + 1}
    with pytest.raises(RuntimeError, match="previous scheme restored"):
        restore()
    assert reg.values[ACTIVE] == pre_restore_active


def test_studio_service_apply_failure_never_marks_project_applied(tmp_path: Path, monkeypatch, finish_static_quick):
    state_dir = tmp_path / "_state"
    local_app = tmp_path / "_localappdata"
    state_dir.mkdir()
    local_app.mkdir()

    svc = StudioService(projects_root=tmp_path)
    mascot = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(mascot, "svc_apply_guard", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    finish_static_quick(svc, "svc_apply_guard")

    states = load_default_states()
    reg = MemoryRegistry(states)
    vary_slots(reg)
    monkeypatch.setattr(win_applier, "sys", sys)
    monkeypatch.setattr(win_applier, "_require_windows", lambda op: None)
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: state_dir)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setattr(win_applier._WinRegBackend, "refresh_cursors", lambda self: reg.refresh())

    # 1. Corrupt backup blocks StudioService.apply_project -> stays "packaged", zero writes
    bpath = state_dir / "backup_previous_cursors.json"
    bpath.write_bytes(b"{")
    with pytest.raises(ValueError):
        svc.apply_project("svc_apply_guard", preset="C", mode="static", confirm_system=True)
    m1 = ProjectManifest.load(svc.project_dir("svc_apply_guard"))
    assert m1.stage == "packaged"
    assert not any(ev.get("stage") == "applied" for ev in m1.history)
    assert reg.writes == 0 and bpath.read_bytes() == b"{"

    # 2. Refresh failure rolls back & StudioService.apply_project NEVER transitions to "applied"
    bpath.unlink()
    orig_reg = deepcopy(reg.values)
    reg.fail_first_refresh = True
    with pytest.raises(RuntimeError, match="rollback_ok=True"):
        svc.apply_project("svc_apply_guard", preset="C", mode="static", confirm_system=True)
    m2 = ProjectManifest.load(svc.project_dir("svc_apply_guard"))
    assert m2.stage == "packaged"
    assert not any(ev.get("stage") == "applied" for ev in m2.history)
    assert reg.values == orig_reg

    # 3. Defense-in-depth: even if applier ever returned applied=False without raising, StudioService rejects!
    monkeypatch.setattr(
        "cursor_studio.services.studio_service.apply_windows_cursor_folder",
        lambda **kwargs: {"applied": False, "post_verify": {"ok": False}},
    )
    with pytest.raises(RuntimeError, match="verified read-back"):
        svc.apply_project("svc_apply_guard", preset="C", mode="static", confirm_system=True)
    m3 = ProjectManifest.load(svc.project_dir("svc_apply_guard"))
    assert m3.stage == "packaged"


def test_portable_windows_installer_static_ast_and_isolated_mock_execution(tmp_path: Path):
    states = load_default_states()
    pkg_root = tmp_path / "win_pkg"
    pkg_root.mkdir()
    ani_bytes = encode_ani_from_frames([Image.new("RGBA", (256, 256), "gold")], (20, 20))
    for preset in ("C", "E"):
        pdir = pkg_root / f"demo_Static_{preset}"
        pdir.mkdir()
        for st in states:
            (pdir / st["file"]).write_bytes(ani_bytes)
        (pdir / "Install.inf").write_text(
            build_install_inf("demo", f"demo Static {preset}", f"demo_Static_{preset}", states),
            encoding="utf-8",
        )

    ps1_path, bat_path = write_portable_windows_installer(
        out_dir=pkg_root,
        display_title="Demo's <Test> Cursor",
        ascii_name="demo",
        available_presets=["C", "E"],
        mode_label="Static",
        states=states,
    )

    # Cross-platform checks on generated BAT, PS1, and INF
    bat_raw = bat_path.read_bytes()
    assert b"\r\n" in bat_raw
    bat_txt = bat_raw.decode("utf-8")
    assert "%~dp0install_cursors.ps1" in bat_txt
    assert "%ERRORLEVEL%" in bat_txt
    assert "exit /b %CS_EXIT%" in bat_txt

    inf_txt = (pkg_root / "demo_Static_C" / "Install.inf").read_text(encoding="utf-8")
    assert "HKLM" in inf_txt and "does NOT create an automatic backup" in inf_txt

    ps1_txt = ps1_path.read_text(encoding="utf-8-sig")
    assert "Backup-Cursors" in ps1_txt and "Restore-CursorRegistrySnapshot" in ps1_txt

    # Full Windows PowerShell 5.1 AST static parse + pure in-memory isolated double execution (ZERO real registry/Win32!)
    ps_exe = shutil.which("powershell")
    if sys.platform != "win32" or not ps_exe:
        return

    harness = tmp_path / "ps1_isolated_harness.ps1"
    install_sandbox = tmp_path / "ps_installed"
    harness_code = r"""
param([string]$Ps1Path, [string]$InstallSandbox)
$ErrorActionPreference = "Stop"

# 1. Static PowerShell AST parse check (0 syntax errors)
$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($Ps1Path, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) {
    throw "PowerShell AST parse failed: $($parseErrors | ForEach-Object { $_.Message } | Out-String)"
}

# 2. Dot-source script with -LoadOnly (NEVER runs Add-Type or real registry/Win32 calls!)
. $Ps1Path -LoadOnly
$InstallRoot = $InstallSandbox

# Pure in-memory registry double preserving existence and RegistryValueKind (1=SZ, 2=EXPAND_SZ, 4=DWORD)
$script:MockReg = @{
    $ActiveSubKey  = @{}
    $SchemesSubKey = @{ "KeepOther" = @{ type = 1; value = "keep_other_paths" } }
}
foreach ($it in $CursorMap) {
    $script:MockReg[$ActiveSubKey][$it.Reg] = @{ type = 2; value = "old_$($it.File)" }
}
$script:MockReg[$ActiveSubKey][""] = @{ type = 1; value = "Previous Theme" }
$script:MockReg[$ActiveSubKey]["Arrow"] = @{ type = 1; value = "custom.ani" }
$script:MockReg[$ActiveSubKey]["Pin"] = @{ type = 1; value = "" }
$script:MockReg[$ActiveSubKey].Remove("Person")
# Scheme Source intentionally absent initially!

$script:RegWrites = 0
$script:Refreshes = 0
$script:Trails = 3
$script:SetTrailsCalls = 0
$script:FailNextRefresh = $false
$script:FailAllRefreshes = $false

function Get-CursorRegEntry([string]$SubKey, [string]$Name) {
    if (-not $script:MockReg.ContainsKey($SubKey)) { return [ordered]@{ exists = $false } }
    if (-not $script:MockReg[$SubKey].ContainsKey($Name)) { return [ordered]@{ exists = $false } }
    $it = $script:MockReg[$SubKey][$Name]
    return [ordered]@{ exists = $true; type = [int]$it.type; value = $it.value }
}
function Set-CursorRegEntry([string]$SubKey, [string]$Name, [int]$RegType, $Value) {
    $script:RegWrites++
    if (-not $script:MockReg.ContainsKey($SubKey)) { $script:MockReg[$SubKey] = @{} }
    $script:MockReg[$SubKey][$Name] = @{ type = $RegType; value = $Value }
}
function Remove-CursorRegEntry([string]$SubKey, [string]$Name) {
    $script:RegWrites++
    if ($script:MockReg.ContainsKey($SubKey) -and $script:MockReg[$SubKey].ContainsKey($Name)) {
        $script:MockReg[$SubKey].Remove($Name)
    }
}
function Invoke-RefreshCursors {
    $script:Refreshes++
    if ($script:FailAllRefreshes) { return $false }
    if ($script:FailNextRefresh) { $script:FailNextRefresh = $false; return $false }
    return $true
}
$ConfirmSystem = [System.Management.Automation.SwitchParameter]::Present

# Test A: Corrupt backup blocks Install-Preset without touching bytes/registry/files
[System.IO.File]::WriteAllText($BackupFile, "{", (New-Object System.Text.UTF8Encoding($false)))
$threw = $false
try { Install-Preset "C" } catch { $threw = $true }
if (-not $threw) { throw "Corrupt backup should have blocked Install-Preset" }
if ([System.IO.File]::ReadAllText($BackupFile) -cne "{") { throw "Corrupt backup bytes were modified" }
if ($script:RegWrites -ne 0 -or $script:Refreshes -ne 0) { throw "Corrupt backup allowed writes/refreshes" }
if (Test-Path -LiteralPath $InstallSandbox) { throw "Corrupt backup created install directory" }
Remove-Item -LiteralPath $BackupFile -Force

# Test B: Normal first install creates v2 backup, repeat install preserves initial backup, Restore recovers exact types & missing keys
Install-Preset "C"
if (-not (Test-Path -LiteralPath $BackupFile)) { throw "Backup was not created" }
$initialBackupText = [System.IO.File]::ReadAllText($BackupFile)
Install-Preset "E"
if ([System.IO.File]::ReadAllText($BackupFile) -cne $initialBackupText) { throw "Repeat install overwrote initial backup" }
Restore-Cursors
if ($script:MockReg[$ActiveSubKey].ContainsKey("Person")) { throw "Person should remain absent after restore" }
if ($script:MockReg[$ActiveSubKey].ContainsKey("Scheme Source")) { throw "Scheme Source should remain absent after restore" }
if ($script:MockReg[$ActiveSubKey]["Arrow"].type -ne 1 -or $script:MockReg[$ActiveSubKey]["Arrow"].value -cne "custom.ani") {
    throw "Arrow REG_SZ type or value lost after restore"
}
if ($script:MockReg[$ActiveSubKey]["Pin"].type -ne 1 -or $script:MockReg[$ActiveSubKey]["Pin"].value -cne "") {
    throw "Pin empty string lost after restore"
}
if ($script:MockReg[$SchemesSubKey]["KeepOther"].value -cne "keep_other_paths") {
    throw "Unrelated saved scheme modified"
}

# Test C: Refresh failure over existing destination files + existing same-name saved scheme rolls back byte-exact!
$dstC = Join-Path $InstallSandbox "C"
$origNormalBytes = [System.Text.Encoding]::UTF8.GetBytes("EXISTING_NORMAL_BYTES_V1")
[System.IO.File]::WriteAllBytes((Join-Path $dstC "Normal.ani"), $origNormalBytes)
$script:MockReg[$SchemesSubKey]["demo Static C"] = @{ type = 1; value = "prev_saved_c" }
$script:FailNextRefresh = $true
$errMsg = ""
try { Install-Preset "C" } catch { $errMsg = $_.Exception.Message }
if ($errMsg -notmatch "rollback_ok=True") { throw "Expected rollback_ok=True, got: $errMsg" }
$afterNormalBytes = [System.IO.File]::ReadAllBytes((Join-Path $dstC "Normal.ani"))
if ((Get-BytesSha256 $afterNormalBytes) -cne (Get-BytesSha256 $origNormalBytes)) { throw "Overwritten Normal.ani was not restored byte-for-byte" }
if ($script:MockReg[$SchemesSubKey]["demo Static C"].value -cne "prev_saved_c") { throw "Same-name saved scheme not restored" }
if ($script:MockReg[$SchemesSubKey]["KeepOther"].value -cne "keep_other_paths") { throw "KeepOther scheme altered on rollback" }
if ($script:MockReg[$ActiveSubKey].ContainsKey("Person") -or $script:MockReg[$ActiveSubKey].ContainsKey("Scheme Source")) {
    throw "Rollback re-created absent active keys"
}
if ($script:MockReg[$ActiveSubKey]["Arrow"].type -ne 1) { throw "Rollback changed Arrow REG_SZ type" }

# Test D: Rollback itself failing reports rollback_ok=False (never lies!)
$script:FailAllRefreshes = $true
$errMsg2 = ""
try { Install-Preset "C" } catch { $errMsg2 = $_.Exception.Message }
if ($errMsg2 -notmatch "rollback_ok=False") { throw "Expected rollback_ok=False when rollback refresh fails, got: $errMsg2" }
$script:FailAllRefreshes = $false

# Test E: Legacy v1 backup (without Meta) remains readable and restorable
$v1Cursors = [ordered]@{}
foreach ($it in $CursorMap) { $v1Cursors[$it.Reg] = "v1_$($it.File)" }
$v1Obj = [ordered]@{ SchemeName = "Legacy V1"; SchemeSource = 2; Cursors = $v1Cursors }
Write-AtomicUtf8File $BackupFile ($v1Obj | ConvertTo-Json -Depth 4)
Restore-Cursors
if ($script:MockReg[$ActiveSubKey][""].value -cne "Legacy V1") { throw "Legacy v1 restore failed" }

Write-Output "PS1_ISOLATED_OK"
"""
    harness.write_text(harness_code, encoding="utf-8-sig")
    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness), "-Ps1Path", str(ps1_path), "-InstallSandbox", str(install_sandbox)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, f"Isolated PS1 harness failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "PS1_ISOLATED_OK" in proc.stdout


# =====================================================================
# RC3 Regressions: Issue B (32-bit DWORD bounds & absent-meta fallback)
#                  and Issue A (PS1 per-file SHA-256/length integrity & BAT exit)
# =====================================================================

@pytest.mark.parametrize(
    ("fmt", "bad_val"),
    [
        ("v1", -1),
        ("v1", -2147483649),
        ("v1", 4294967296),
        ("v1", 10**20),
        ("v1", True),
        ("v1", False),
        ("v1", 2.0),
        ("v1", 2.5),
        ("v1", "2"),
        ("v1", None),
        ("v2", -1),
        ("v2", 4294967296),
        ("v2", True),
        ("v2", False),
        ("v2", 2.0),
        ("v2", "2"),
        ("v2-absent-bad-top", -1),
        ("v2-absent-bad-top", 0),
        ("v2-absent-bad-top", 1),
        ("v2-absent-bad-top", 4294967296),
        ("v2-absent-bad-top", True),
    ],
)
def test_backup_dword_invalid_values_block_apply_and_restore(sandbox, fmt, bad_val):
    reg, apply, restore, dst = sandbox
    states = load_default_states()
    if fmt == "v1":
        payload = {
            "backed_up_at": "2026-01-01T00:00:00Z",
            "SchemeName": "Orig",
            "SchemeSource": bad_val,
            "Cursors": {str(s["win_reg"]): f"old_{s['file']}" for s in states},
        }
    elif fmt == "v2":
        payload = _make_valid_v2_backup_dict()
        payload["SchemeSource"] = bad_val
        payload["Meta"]["SchemeSource"] = {"exists": True, "type": 4, "value": bad_val}
    else:
        payload = _make_valid_v2_backup_dict()
        payload["SchemeSource"] = bad_val
        payload["Meta"]["SchemeSource"] = {"exists": False}

    raw = json.dumps(payload).encode("utf-8")
    backup = win_applier._cursor_backup_path()
    backup.write_bytes(raw)
    original_reg = deepcopy(reg.values)

    with pytest.raises(ValueError):
        apply()
    with pytest.raises(ValueError):
        restore()

    assert backup.read_bytes() == raw
    assert reg.writes == 0 and reg.refreshes == 0
    assert reg.values == original_reg
    assert not list(dst.rglob("*.ani"))


@pytest.mark.parametrize(
    ("fmt", "valid_val"),
    [
        ("v1", 0),
        ("v1", 2147483647),
        ("v1", 2147483648),
        ("v1", 4294967295),
        ("v2", 0),
        ("v2", 2147483647),
        ("v2", 2147483648),
        ("v2", 4294967295),
        ("v2-absent", None),
    ],
)
def test_backup_dword_valid_boundaries_and_absent_roundtrip(sandbox, fmt, valid_val):
    reg, apply, restore, _ = sandbox
    states = load_default_states()
    if fmt == "v1":
        payload = {
            "backed_up_at": "2026-01-01T00:00:00Z",
            "SchemeName": "Boundary V1",
            "SchemeSource": valid_val,
            "Cursors": {str(s["win_reg"]): f"old_{s['file']}" for s in states},
        }
    elif fmt == "v2":
        payload = _make_valid_v2_backup_dict()
        payload["SchemeName"] = "Boundary V2"
        payload["Meta"]["SchemeName"]["value"] = "Boundary V2"
        payload["SchemeSource"] = valid_val
        payload["Meta"]["SchemeSource"] = {"exists": True, "type": 4, "value": valid_val}
    else:
        payload = _make_valid_v2_backup_dict()
        payload["SchemeSource"] = 2
        payload["Meta"]["SchemeSource"] = {"exists": False}

    raw = json.dumps(payload).encode("utf-8")
    backup = win_applier._cursor_backup_path()
    backup.write_bytes(raw)

    assert apply()["applied"] is True
    assert backup.read_bytes() == raw
    assert restore()["restored"] is True
    if fmt == "v2-absent":
        assert "Scheme Source" not in reg.values[ACTIVE]
    else:
        assert reg.values[ACTIVE]["Scheme Source"] == (valid_val, reg.REG_DWORD)


def test_portable_installer_file_integrity_dword_bounds_and_bat_exit_code(tmp_path: Path):
    import hashlib

    states = load_default_states()
    pkg_root = tmp_path / "win_pkg_rc3"
    pkg_root.mkdir()

    # Create 17 DISTINCT valid .ani files so full-file swaps (e.g., Normal.ani -> Help.ani) have distinct SHA-256!
    per_state_bytes: dict[str, bytes] = {}
    for idx, st in enumerate(states):
        color = ((idx * 37) % 256, (idx * 73 + 40) % 256, (idx * 19 + 120) % 256, 255)
        per_state_bytes[str(st["file"])] = encode_ani_from_frames(
            [Image.new("RGBA", (256, 256), color)], (16 + (idx % 8), 16 + (idx % 8))
        )

    for preset in ("C", "E"):
        pdir = pkg_root / f"demo_Static_{preset}"
        pdir.mkdir()
        for st in states:
            (pdir / st["file"]).write_bytes(per_state_bytes[str(st["file"])])
        (pdir / "Install.inf").write_text(
            build_install_inf("demo", f"demo Static {preset}", f"demo_Static_{preset}", states),
            encoding="utf-8",
        )

    ps1_path, bat_path = write_portable_windows_installer(
        out_dir=pkg_root,
        display_title="Demo RC3 Integrity",
        ascii_name="demo",
        available_presets=["C", "E"],
        mode_label="Static",
        states=states,
    )

    # Cross-platform verification of embedded length & SHA-256 table + DWORD validator
    ps1_txt = ps1_path.read_text(encoding="utf-8-sig")
    assert "$ExpectedFiles" in ps1_txt
    assert "Test-AniBytesValid" in ps1_txt
    assert "Test-IsValidDword" in ps1_txt
    for st in states:
        fn = str(st["file"])
        raw = per_state_bytes[fn]
        exp_sha = hashlib.sha256(raw).hexdigest().upper()
        assert f'"{fn}" = @{{ Length = {len(raw)}; Sha256 = "{exp_sha}" }}' in ps1_txt

    ps_exe = shutil.which("powershell")
    if sys.platform != "win32" or not ps_exe:
        return

    # 1. Pure in-memory PowerShell 5.1 harness testing Issue A (4 corruption cases + post-write tamper)
    #    AND Issue B (DWORD bounds & absent-meta consistency in PowerShell)!
    harness = tmp_path / "rc3_ps1_integrity_harness.ps1"
    install_sandbox = tmp_path / "ps_rc3_installed"
    harness_code = r"""
param([string]$Ps1Path, [string]$InstallSandbox)
$ErrorActionPreference = "Stop"

# AST parse check
$tokens = $null; $parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($Ps1Path, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) { throw "AST parse errors: $($parseErrors | Out-String)" }

. $Ps1Path -LoadOnly
$InstallRoot = $InstallSandbox

$script:MockReg = @{
    $ActiveSubKey  = @{}
    $SchemesSubKey = @{ "OtherScheme" = @{ type = 1; value = "keep_me" } }
}
foreach ($it in $CursorMap) { $script:MockReg[$ActiveSubKey][$it.Reg] = @{ type = 2; value = "old_$($it.File)" } }
$script:MockReg[$ActiveSubKey][""] = @{ type = 1; value = "Prev Theme" }
$script:MockReg[$ActiveSubKey]["Scheme Source"] = @{ type = 4; value = 2L }

$script:RegWrites = 0
$script:Refreshes = 0
$script:Trails = 3
$script:SetTrailsCalls = 0

function Get-CursorRegEntry([string]$SubKey, [string]$Name) {
    if (-not $script:MockReg.ContainsKey($SubKey) -or -not $script:MockReg[$SubKey].ContainsKey($Name)) {
        return [ordered]@{ exists = $false }
    }
    $it = $script:MockReg[$SubKey][$Name]
    return [ordered]@{ exists = $true; type = [int]$it.type; value = $it.value }
}
function Set-CursorRegEntry([string]$SubKey, [string]$Name, [int]$RegType, $Value) {
    if ($RegType -eq 4) {
        if (-not (Test-IsValidDword $Value)) { throw "Mock REG_DWORD out of range [0, 4294967295]: $Value" }
        # Exercise real .NET BitConverter lossless round-trip!
        $i32 = [System.BitConverter]::ToInt32([System.BitConverter]::GetBytes([uint32][int64]$Value), 0)
        $Value = [int64][System.BitConverter]::ToUInt32([System.BitConverter]::GetBytes([int]$i32), 0)
    }
    $script:RegWrites++
    if (-not $script:MockReg.ContainsKey($SubKey)) { $script:MockReg[$SubKey] = @{} }
    $script:MockReg[$SubKey][$Name] = @{ type = $RegType; value = $Value }
}
function Remove-CursorRegEntry([string]$SubKey, [string]$Name) {
    $script:RegWrites++
    if ($script:MockReg.ContainsKey($SubKey) -and $script:MockReg[$SubKey].ContainsKey($Name)) {
        $script:MockReg[$SubKey].Remove($Name)
    }
}
function Invoke-RefreshCursors { $script:Refreshes++; return $true }
function Invoke-GetTrails { return $script:Trails }
function Invoke-SetTrails([int]$v) { $script:SetTrailsCalls++; $script:Trails = $v; return $true }
$ConfirmSystem = [System.Management.Automation.SwitchParameter]::Present

# Pre-create valid initial backup and existing target Help.ani to confirm ZERO mutation on failed pre-flight!
Backup-Cursors
$origBackupText = [System.IO.File]::ReadAllText($BackupFile)
$dstC = Join-Path $InstallSandbox "C"
New-Item -ItemType Directory -Force -Path $dstC | Out-Null
$sentinelDstBytes = [System.Text.Encoding]::UTF8.GetBytes("EXISTING_TARGET_HELP_SENTINEL")
[System.IO.File]::WriteAllBytes((Join-Path $dstC "Help.ani"), $sentinelDstBytes)

$srcC = Join-Path $ScriptDir $Presets["C"]
$origHelpSrc = [System.IO.File]::ReadAllBytes((Join-Path $srcC "Help.ani"))
$origNormalSrc = [System.IO.File]::ReadAllBytes((Join-Path $srcC "Normal.ani"))

function Assert-PreflightBlocks([string]$CaseName) {
    $wBefore = $script:RegWrites
    $rBefore = $script:Refreshes
    $threw = $false
    try { Install-Preset "C" } catch { $threw = $true }
    if (-not $threw) { throw "Case '$CaseName' should have been rejected before install!" }
    if ($script:RegWrites -ne $wBefore -or $script:Refreshes -ne $rBefore) {
        throw "Case '$CaseName' caused registry writes or refresh!"
    }
    if ([System.IO.File]::ReadAllText($BackupFile) -cne $origBackupText) {
        throw "Case '$CaseName' mutated existing backup file!"
    }
    $curDst = [System.IO.File]::ReadAllBytes((Join-Path $dstC "Help.ani"))
    if ((Get-BytesSha256 $curDst) -cne (Get-BytesSha256 $sentinelDstBytes)) {
        throw "Case '$CaseName' mutated existing destination file!"
    }
}

# Issue A1: Truncated 12-byte Help.ani (keeping RIFF....ACON magic)
$trunc12 = New-Object byte[] 12
[Array]::Copy($origHelpSrc, 0, $trunc12, 0, 12)
[System.IO.File]::WriteAllBytes((Join-Path $srcC "Help.ani"), $trunc12)
Assert-PreflightBlocks "truncated-12-bytes"

# Issue A2: Full valid file swap (Normal.ani copied over Help.ani)
[System.IO.File]::WriteAllBytes((Join-Path $srcC "Help.ani"), $origNormalSrc)
Assert-PreflightBlocks "full-file-swap"

# Issue A3: Single-byte modification in Help.ani (same exact length!)
$flipped = [byte[]]$origHelpSrc.Clone()
$flipped[$flipped.Length - 10] = $flipped[$flipped.Length - 10] -bxor 0xFF
[System.IO.File]::WriteAllBytes((Join-Path $srcC "Help.ani"), $flipped)
Assert-PreflightBlocks "single-byte-change"

# Issue A4: Missing Help.ani
Remove-Item -LiteralPath (Join-Path $srcC "Help.ani") -Force
Assert-PreflightBlocks "missing-file"

# Restore valid Help.ani source
[System.IO.File]::WriteAllBytes((Join-Path $srcC "Help.ani"), $origHelpSrc)

# Issue A5: Post-write disk alteration caught by read-back SHA-256 check -> full rollback!
$script:CorruptOnce = $true
$origWriteAtomicSb = [scriptblock]::Create((Get-Item function:Write-AtomicBytes).Definition)
function Write-AtomicBytes([string]$TargetPath, [byte[]]$Bytes) {
    if ($script:CorruptOnce -and $TargetPath.EndsWith("Help.ani")) {
        $script:CorruptOnce = $false
        $bad = [byte[]]$Bytes.Clone()
        $bad[$bad.Length - 1] = $bad[$bad.Length - 1] -bxor 0x01
        & $origWriteAtomicSb $TargetPath $bad
        return
    }
    & $origWriteAtomicSb $TargetPath $Bytes
}
$tamperErr = ""
try { Install-Preset "C" } catch { $tamperErr = $_.Exception.Message }
Set-Item function:Write-AtomicBytes -Value $origWriteAtomicSb
if ($tamperErr -notmatch "rollback_ok=True") { throw "Post-write tamper should trigger verified rollback, got: $tamperErr" }
if ((Get-BytesSha256 ([System.IO.File]::ReadAllBytes((Join-Path $dstC "Help.ani")))) -cne (Get-BytesSha256 $sentinelDstBytes)) {
    throw "Post-write tamper rollback did not restore sentinel Help.ani"
}

# Issue B in PowerShell: Invalid DWORD values in v1 and v2 backups rejected BEFORE any write!
$v1Cur = [ordered]@{}
foreach ($it in $CursorMap) { $v1Cur[$it.Reg] = "old_$($it.File)" }
foreach ($badJsonVal in @("-1", "4294967296", "true", "false", "2.0", "2.5", '"2"', "null")) {
    # v1 invalid
    $v1Txt = '{"SchemeName":"Orig","SchemeSource":' + $badJsonVal + ',"Cursors":' + ($v1Cur | ConvertTo-Json -Compress) + '}'
    Write-AtomicUtf8File $BackupFile $v1Txt
    $wB = $script:RegWrites; $rB = $script:Refreshes
    $t1 = $false; try { Install-Preset "C" } catch { $t1 = $true }
    $t2 = $false; try { Restore-Cursors } catch { $t2 = $true }
    if (-not $t1 -or -not $t2) { throw "PS1 v1 invalid SchemeSource=$badJsonVal not blocked!" }
    if ($script:RegWrites -ne $wB -or $script:Refreshes -ne $rB) { throw "PS1 v1 invalid SchemeSource caused writes!" }
    if ([System.IO.File]::ReadAllText($BackupFile) -cne $v1Txt) { throw "PS1 v1 invalid backup bytes mutated!" }

    # v2 invalid (matching Meta)
    $metaCur = [ordered]@{}
    foreach ($it in $CursorMap) { $metaCur[$it.Reg] = [ordered]@{ exists = $true; type = 2; value = "old_$($it.File)" } }
    $v2Txt = '{"format_version":2,"SchemeName":"Orig","SchemeSource":' + $badJsonVal + ',"Cursors":' + ($v1Cur | ConvertTo-Json -Compress) + ',"Meta":{"SchemeName":{"exists":true,"type":1,"value":"Orig"},"SchemeSource":{"exists":true,"type":4,"value":' + $badJsonVal + '},"Cursors":' + ($metaCur | ConvertTo-Json -Depth 4 -Compress) + '}}'
    Write-AtomicUtf8File $BackupFile $v2Txt
    $wB = $script:RegWrites; $rB = $script:Refreshes
    $t1 = $false; try { Install-Preset "C" } catch { $t1 = $true }
    $t2 = $false; try { Restore-Cursors } catch { $t2 = $true }
    if (-not $t1 -or -not $t2) { throw "PS1 v2 invalid SchemeSource=$badJsonVal not blocked!" }
    if ($script:RegWrites -ne $wB -or $script:Refreshes -ne $rB) { throw "PS1 v2 invalid SchemeSource caused writes!" }
    if ([System.IO.File]::ReadAllText($BackupFile) -cne $v2Txt) { throw "PS1 v2 invalid backup bytes mutated!" }
}

# v2 absent Meta.SchemeSource with mismatched top-level SchemeSource (0 or 4294967296) rejected!
$metaCur2 = [ordered]@{}
foreach ($it in $CursorMap) { $metaCur2[$it.Reg] = [ordered]@{ exists = $true; type = 2; value = "old_$($it.File)" } }
foreach ($badTop in @("0", "-1", "4294967296")) {
    $v2AbsBad = '{"format_version":2,"SchemeName":"Orig","SchemeSource":' + $badTop + ',"Cursors":' + ($v1Cur | ConvertTo-Json -Compress) + ',"Meta":{"SchemeName":{"exists":true,"type":1,"value":"Orig"},"SchemeSource":{"exists":false},"Cursors":' + ($metaCur2 | ConvertTo-Json -Depth 4 -Compress) + '}}'
    Write-AtomicUtf8File $BackupFile $v2AbsBad
    $t1 = $false; try { Install-Preset "C" } catch { $t1 = $true }
    $t2 = $false; try { Restore-Cursors } catch { $t2 = $true }
    if (-not $t1 -or -not $t2) { throw "PS1 v2 absent SchemeSource with top=$badTop not blocked!" }
}

# Valid DWORD boundaries (0, 2147483647, 2147483648, 4294967295) round-trip cleanly in v1 and v2!
foreach ($goodVal in @(0L, 2147483647L, 2147483648L, 4294967295L)) {
    $v2Good = [ordered]@{
        format_version = 2
        SchemeName     = "Bound $goodVal"
        SchemeSource   = $goodVal
        Cursors        = $v1Cur
        Meta           = [ordered]@{
            SchemeName   = [ordered]@{ exists = $true; type = 1; value = "Bound $goodVal" }
            SchemeSource = [ordered]@{ exists = $true; type = 4; value = $goodVal }
            Cursors      = $metaCur2
        }
    }
    Write-AtomicUtf8File $BackupFile ($v2Good | ConvertTo-Json -Depth 6)
    Install-Preset "C"
    Restore-Cursors
    if ([int64]$script:MockReg[$ActiveSubKey]["Scheme Source"].value -ne $goodVal) {
        throw "PS1 DWORD boundary $goodVal did not round-trip!"
    }
}

# SoftCursor corrupt backup blocking & valid round-trip in PowerShell!
foreach ($badSoft in @("{", "{}", '{"previous_mouse_trails":true}', '{"previous_mouse_trails":"0"}', '{"previous_mouse_trails":2.0}', '{"previous_mouse_trails":2147483648}', '{"previous_mouse_trails":-2147483649}')) {
    Write-AtomicUtf8File $SoftBackupFile $badSoft
    $stBefore = $script:SetTrailsCalls
    $se1 = $false; try { Set-ExperimentalSoftCursor "enable" } catch { $se1 = $true }
    $se2 = $false; try { Set-ExperimentalSoftCursor "restore" } catch { $se2 = $true }
    if (-not $se1 -or -not $se2 -or $script:SetTrailsCalls -ne $stBefore) {
        throw "PS1 SoftCursor corrupt backup not blocked: $badSoft"
    }
    if ([System.IO.File]::ReadAllText($SoftBackupFile) -cne $badSoft) {
        throw "PS1 SoftCursor corrupt backup mutated: $badSoft"
    }
}
Remove-Item -LiteralPath $SoftBackupFile -Force
$script:Trails = 3
Set-ExperimentalSoftCursor "enable"
if ($script:Trails -ne -1) { throw "PS1 SoftCursor enable did not set -1" }
Set-ExperimentalSoftCursor "restore"
if ($script:Trails -ne 3) { throw "PS1 SoftCursor restore did not restore 3" }

Write-Output "RC3_PS1_INTEGRITY_AND_DWORD_OK"
"""
    harness.write_text(harness_code, encoding="utf-8-sig")
    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness), "-Ps1Path", str(ps1_path), "-InstallSandbox", str(install_sandbox)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, f"RC3 PS1 integrity/DWORD harness failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "RC3_PS1_INTEGRITY_AND_DWORD_OK" in proc.stdout

    # 2. Verify generated install_cursors.bat forwards non-zero exit code from install_cursors.ps1
    #    using an isolated stub PS1 (NEVER executes real installer or touches registry!)
    bat_sandbox = tmp_path / "bat_exit_check"
    bat_sandbox.mkdir()
    bat_copy = bat_sandbox / "install_cursors.bat"
    shutil.copy2(bat_path, bat_copy)
    (bat_sandbox / "install_cursors.ps1").write_text('throw "SIMULATED_PREFLIGHT_ERROR"\n', encoding="utf-8-sig")
    bat_proc = subprocess.run(
        ["cmd.exe", "/c", str(bat_copy), "-Preset", "C"],
        input="\r\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert bat_proc.returncode != 0, f"install_cursors.bat swallowed non-zero PS1 error! stdout={bat_proc.stdout}"
    assert "[Cursor Studio]" in bat_proc.stdout


@pytest.mark.parametrize(
    "corrupt_bytes",
    [
        b"{",
        b"{}",
        b'{"previous_mouse_trails": true}',
        b'{"previous_mouse_trails": "0"}',
        b'{"previous_mouse_trails": 2147483648}',
        b'{"previous_mouse_trails": -2147483649}',
    ],
    ids=["truncated", "missing-key", "bool-value", "string-value", "over-int32", "under-int32"],
)
def test_softcursor_corrupt_backup_blocks_enable_and_restore(tmp_path: Path, monkeypatch, corrupt_bytes: bytes):
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)
    bpath = win_applier._softcursor_backup_path()
    bpath.write_bytes(corrupt_bytes)
    calls: list[int] = []

    with pytest.raises(ValueError):
        win_applier.set_softcursor_mode(
            "enable",
            confirm_system=True,
            get_trails_fn=lambda: 0,
            set_trails_fn=lambda v: (calls.append(v) or True),
        )
    with pytest.raises(ValueError):
        win_applier.set_softcursor_mode(
            "restore",
            confirm_system=True,
            get_trails_fn=lambda: 0,
            set_trails_fn=lambda v: (calls.append(v) or True),
        )
    assert calls == []
    assert bpath.read_bytes() == corrupt_bytes

