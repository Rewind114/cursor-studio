"""
Windows zero-admin cursor applier with full transactional safety (P0-3 + RC2 W1-W3):
- Strict boolean confirmation (`confirm_system is True` — rejects truthy strings like "false")
- Shared strict backup validation across apply and restore (corrupt backups block before any write/copy)
- Backup format v2 preserving exact registry value existence and types (REG_SZ, REG_EXPAND_SZ, REG_DWORD)
  with backward-compatible reading of legacy v1 backups and documented recovery scope
- Pre-flight checks (all 17 .ani present, Tier 2 binary structure + Tier 3 LoadCursorFromFileW + hotspot, writable target)
- Transactional snapshot of active scheme, same-name saved scheme (Cursors\\Schemes\\<name>), and target files
- Post-apply read-back verification INCLUDED INSIDE the transaction (0/17 or partial match fails!)
- Automatic rollback of BOTH overwritten/new files (verified byte-for-byte) AND active + saved registry entries
  (verified item-by-item for existence, type, and value) on ANY failure
- Optional experimental SoftCursor anti-washout toggle (OFF by default, dedicated backup & restore)
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from cursor_studio.config import require_strict_bool_true
from cursor_studio.core.verifier import verify_ani_structure, verify_ani_windows_runtime
from cursor_studio.paths import get_user_state_dir
from cursor_studio.schema import load_default_states, utc_now_iso

SPI_SETCURSORS = 0x0057
SPI_SETMOUSETRAILS = 0x005D
SPI_GETMOUSETRAILS = 0x005E
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02

WIN_REG_SZ = 1
WIN_REG_EXPAND_SZ = 2
WIN_REG_DWORD = 4
WIN_REG_DWORD_MIN = 0
WIN_REG_DWORD_MAX = 0xFFFFFFFF  # 4294967295 (lossless 32-bit unsigned REG_DWORD across winreg and PowerShell)
DEFAULT_MISSING_SCHEME_SOURCE = 2
_STRING_REG_TYPES = {WIN_REG_SZ, WIN_REG_EXPAND_SZ}
_ALLOWED_REG_TYPES = {WIN_REG_SZ, WIN_REG_EXPAND_SZ, WIN_REG_DWORD}

_ACTIVE_KEY_PATH = r"Control Panel\Cursors"
_SCHEMES_KEY_PATH = r"Control Panel\Cursors\Schemes"

LEGACY_V1_RECOVERY_SCOPE = (
    "values_only_legacy_v1_backup: legacy v1 backups lack per-entry existence and registry type metadata; "
    "restore writes all 17 cursor slots as REG_EXPAND_SZ (empty string for originally absent slots), "
    "SchemeName as REG_SZ, and Scheme Source as REG_DWORD."
)


def _require_windows(op_name: str) -> None:
    if sys.platform != "win32":
        raise RuntimeError(f"Operation '{op_name}' is only supported on Windows (current platform: {sys.platform}).")


def _cursor_backup_path() -> Path:
    return get_user_state_dir() / "backup_previous_cursors.json"


def _softcursor_backup_path() -> Path:
    return get_user_state_dir() / "softcursor_backup.json"


def _atomic_write_file(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _is_valid_reg_dword(val: Any) -> bool:
    return type(val) is int and WIN_REG_DWORD_MIN <= val <= WIN_REG_DWORD_MAX


def _validate_meta_entry(entry: Any, *, field_name: str, expect_int: bool) -> None:
    if not isinstance(entry, dict):
        raise ValueError(f"Incomplete or invalid cursor backup metadata for '{field_name}': expected object.")
    exists = entry.get("exists")
    if type(exists) is not bool:
        raise ValueError(f"Incomplete or invalid cursor backup metadata for '{field_name}': 'exists' must be bool.")
    if not exists:
        if set(entry.keys()) != {"exists"}:
            raise ValueError(
                f"Incomplete or invalid cursor backup metadata for '{field_name}': absent entry cannot carry extra fields."
            )
        return
    if set(entry.keys()) != {"exists", "type", "value"}:
        raise ValueError(
            f"Incomplete or invalid cursor backup metadata for '{field_name}': present entry must contain exists, type, value."
        )
    reg_type = entry["type"]
    val = entry["value"]
    if type(reg_type) is not int or reg_type not in _ALLOWED_REG_TYPES:
        raise ValueError(
            f"Incomplete or invalid cursor backup metadata for '{field_name}': unsupported registry type {reg_type!r}."
        )
    if expect_int:
        if reg_type != WIN_REG_DWORD or not _is_valid_reg_dword(val):
            raise ValueError(
                f"Incomplete or invalid cursor backup metadata for '{field_name}': "
                f"expected REG_DWORD integer in [{WIN_REG_DWORD_MIN}, {WIN_REG_DWORD_MAX}]."
            )
    else:
        if reg_type not in _STRING_REG_TYPES or not isinstance(val, str):
            raise ValueError(
                f"Incomplete or invalid cursor backup metadata for '{field_name}': expected REG_SZ/REG_EXPAND_SZ string value."
            )


def validate_cursor_backup_data(data: Any, states: Optional[List[Dict[str, object]]] = None) -> Dict[str, Any]:
    """
    Strictly validate cursor backup JSON object (both legacy v1 and v2 with per-entry metadata).
    Enforces lossless 32-bit unsigned REG_DWORD bounds [0, 4294967295] and absent-entry fallback consistency.
    Raises ValueError on any truncation, missing field, wrong type, out-of-range integer, or inconsistent metadata.
    """
    st_list = states if states is not None else load_default_states()
    expected_regs = {str(s["win_reg"]) for s in st_list}

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("SchemeName"), str)
        or not _is_valid_reg_dword(data.get("SchemeSource"))
        or not isinstance(data.get("Cursors"), dict)
        or set(data["Cursors"].keys()) != expected_regs
        or not all(isinstance(v, str) for v in data["Cursors"].values())
    ):
        raise ValueError(
            "Incomplete or invalid cursor backup: missing, out-of-range, or malformed "
            f"SchemeName, SchemeSource (must be REG_DWORD in [{WIN_REG_DWORD_MIN}, {WIN_REG_DWORD_MAX}]), or 17 Cursors."
        )

    has_fmt_ver = "format_version" in data
    fmt_ver = data.get("format_version")
    if has_fmt_ver and (type(fmt_ver) is not int or fmt_ver not in (1, 2)):
        raise ValueError(f"Incomplete or invalid cursor backup: unsupported format_version={fmt_ver!r}.")

    has_meta = "Meta" in data
    if fmt_ver == 2 and not has_meta:
        raise ValueError("Incomplete or invalid cursor backup: format_version=2 requires 'Meta'.")
    if fmt_ver == 1 and has_meta:
        raise ValueError("Incomplete or invalid cursor backup: format_version=1 must not contain 'Meta'.")

    if has_meta:
        meta = data["Meta"]
        if not isinstance(meta, dict) or set(meta.keys()) != {"SchemeName", "SchemeSource", "Cursors"}:
            raise ValueError("Incomplete or invalid cursor backup: 'Meta' must contain SchemeName, SchemeSource, and Cursors.")

        _validate_meta_entry(meta["SchemeName"], field_name="SchemeName", expect_int=False)
        exp_scheme_name = meta["SchemeName"]["value"] if meta["SchemeName"]["exists"] else ""
        if data["SchemeName"] != exp_scheme_name:
            raise ValueError("Incomplete or invalid cursor backup: Meta.SchemeName disagrees with SchemeName.")

        _validate_meta_entry(meta["SchemeSource"], field_name="SchemeSource", expect_int=True)
        exp_scheme_source = (
            meta["SchemeSource"]["value"] if meta["SchemeSource"]["exists"] else DEFAULT_MISSING_SCHEME_SOURCE
        )
        if data["SchemeSource"] != exp_scheme_source:
            raise ValueError(
                "Incomplete or invalid cursor backup: Meta.SchemeSource disagrees with SchemeSource "
                f"(expected {exp_scheme_source} when exists={meta['SchemeSource']['exists']})."
            )

        meta_cursors = meta["Cursors"]
        if not isinstance(meta_cursors, dict) or set(meta_cursors.keys()) != expected_regs:
            raise ValueError("Incomplete or invalid cursor backup: Meta.Cursors does not match the 17 cursor slots.")
        for rn in expected_regs:
            ent = meta_cursors[rn]
            _validate_meta_entry(ent, field_name=f"Cursors.{rn}", expect_int=False)
            exp_val = ent["value"] if ent["exists"] else ""
            if data["Cursors"][rn] != exp_val:
                raise ValueError(f"Incomplete or invalid cursor backup: Meta.Cursors.{rn} disagrees with Cursors.{rn}.")

    return data


def validate_cursor_backup_file(bpath: Path, states: Optional[List[Dict[str, object]]] = None) -> Dict[str, Any]:
    """Read and strictly validate a cursor backup file without ever mutating its bytes."""
    try:
        raw_text = bpath.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Incomplete or corrupt cursor backup JSON ({bpath.name}): {exc}") from exc
    return validate_cursor_backup_data(data, states=states)


def _reg_entry_equal(a: Any, b: Any) -> bool:
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    ea, eb = a.get("exists"), b.get("exists")
    if type(ea) is not bool or type(eb) is not bool or ea is not eb:
        return False
    if not ea:
        return True
    ta, tb = a.get("type"), b.get("type")
    va, vb = a.get("value"), b.get("value")
    return type(ta) is int and type(tb) is int and ta == tb and type(va) is type(vb) and va == vb


def _snapshots_equal(actual: Dict[str, Any], expected: Dict[str, Any]) -> bool:
    ma = actual.get("Meta")
    me = expected.get("Meta")
    if not isinstance(ma, dict) or not isinstance(me, dict):
        return False
    if not _reg_entry_equal(ma.get("SchemeName"), me.get("SchemeName")):
        return False
    if not _reg_entry_equal(ma.get("SchemeSource"), me.get("SchemeSource")):
        return False
    ca = ma.get("Cursors")
    ce = me.get("Cursors")
    if not isinstance(ca, dict) or not isinstance(ce, dict) or set(ca.keys()) != set(ce.keys()):
        return False
    for rn, exp_ent in ce.items():
        if not _reg_entry_equal(ca.get(rn), exp_ent):
            return False
    if "SavedScheme" in expected and expected["SavedScheme"] is not None:
        sa = actual.get("SavedScheme")
        se = expected["SavedScheme"]
        if not isinstance(sa, dict) or not isinstance(se, dict):
            return False
        if sa.get("name") != se.get("name"):
            return False
        if not _reg_entry_equal(sa.get("entry"), se.get("entry")):
            return False
    return True


def _query_reg_entry(winreg_mod: Any, key: Any, name: str) -> Dict[str, Any]:
    try:
        val, reg_type = winreg_mod.QueryValueEx(key, name)
    except FileNotFoundError:
        return {"exists": False}
    reg_type_int = int(reg_type)
    if reg_type_int == getattr(winreg_mod, "REG_DWORD", WIN_REG_DWORD):
        norm_val: Any = int(val)
    else:
        norm_val = str(val)
    return {"exists": True, "type": reg_type_int, "value": norm_val}


def _apply_reg_entry(winreg_mod: Any, key: Any, name: str, entry: Dict[str, Any]) -> None:
    if entry["exists"]:
        reg_type = int(entry["type"])
        if reg_type == getattr(winreg_mod, "REG_DWORD", WIN_REG_DWORD):
            if not _is_valid_reg_dword(entry["value"]):
                raise ValueError(
                    f"REG_DWORD value for '{name}' out of 32-bit unsigned range "
                    f"[{WIN_REG_DWORD_MIN}, {WIN_REG_DWORD_MAX}]: {entry['value']!r}"
                )
            val: Any = entry["value"]
        else:
            val = str(entry["value"])
        winreg_mod.SetValueEx(key, name, 0, reg_type, val)
    else:
        try:
            winreg_mod.DeleteValue(key, name)
        except FileNotFoundError:
            pass


class _WinRegBackend:
    """Thin mockable wrapper over Windows HKCU cursor registry & SystemParametersInfoW."""

    def read_snapshot(
        self,
        states: List[Dict[str, object]],
        saved_scheme_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Read active HKCU cursor registry preserving existence, value type, and optional saved scheme."""
        import winreg

        meta_cursors: Dict[str, Dict[str, Any]] = {}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ACTIVE_KEY_PATH, 0, winreg.KEY_READ) as key:
            meta_scheme_name = _query_reg_entry(winreg, key, "")
            meta_scheme_source = _query_reg_entry(winreg, key, "Scheme Source")
            for st in states:
                rn = str(st["win_reg"])
                meta_cursors[rn] = _query_reg_entry(winreg, key, rn)

        scheme_name = str(meta_scheme_name["value"]) if meta_scheme_name["exists"] else ""
        scheme_source = int(meta_scheme_source["value"]) if meta_scheme_source["exists"] else DEFAULT_MISSING_SCHEME_SOURCE
        cursors = {rn: (str(ent["value"]) if ent["exists"] else "") for rn, ent in meta_cursors.items()}

        snap: Dict[str, Any] = {
            "format_version": 2,
            "SchemeName": scheme_name,
            "SchemeSource": scheme_source,
            "Cursors": cursors,
            "Meta": {
                "SchemeName": meta_scheme_name,
                "SchemeSource": meta_scheme_source,
                "Cursors": meta_cursors,
            },
        }

        if saved_scheme_name:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _SCHEMES_KEY_PATH, 0, winreg.KEY_READ) as skey:
                    saved_entry = _query_reg_entry(winreg, skey, saved_scheme_name)
            except FileNotFoundError:
                saved_entry = {"exists": False}
            snap["SavedScheme"] = {"name": saved_scheme_name, "entry": saved_entry}

        return snap

    def restore_snapshot(self, snapshot: Dict[str, Any], states: List[Dict[str, object]]) -> None:
        """Restore exact registry existence, types, and values (plus optional SavedScheme without touching other schemes)."""
        import winreg

        meta = snapshot["Meta"]
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _ACTIVE_KEY_PATH) as key:
            for st in states:
                rn = str(st["win_reg"])
                _apply_reg_entry(winreg, key, rn, meta["Cursors"][rn])
            _apply_reg_entry(winreg, key, "", meta["SchemeName"])
            _apply_reg_entry(winreg, key, "Scheme Source", meta["SchemeSource"])

        saved = snapshot.get("SavedScheme")
        if isinstance(saved, dict) and saved.get("name"):
            s_name = str(saved["name"])
            s_entry = saved["entry"]
            if s_entry["exists"]:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _SCHEMES_KEY_PATH) as skey:
                    _apply_reg_entry(winreg, skey, s_name, s_entry)
            else:
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _SCHEMES_KEY_PATH, 0, winreg.KEY_WRITE) as skey:
                        _apply_reg_entry(winreg, skey, s_name, s_entry)
                except FileNotFoundError:
                    pass

    def read_current(self, states: List[Dict[str, object]]) -> Dict[str, Any]:
        snap = self.read_snapshot(states)
        return {
            "SchemeName": snap["SchemeName"],
            "SchemeSource": snap["SchemeSource"],
            "Cursors": snap["Cursors"],
        }

    def write_scheme(
        self,
        scheme_name: str,
        scheme_source: int,
        cursors: Dict[str, str],
        ordered_paths: Optional[List[str]] = None,
    ) -> None:
        import winreg

        if not _is_valid_reg_dword(scheme_source):
            raise ValueError(
                f"REG_DWORD Scheme Source out of 32-bit unsigned range "
                f"[{WIN_REG_DWORD_MIN}, {WIN_REG_DWORD_MAX}]: {scheme_source!r}"
            )
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _ACTIVE_KEY_PATH) as key:
            for rn, val in cursors.items():
                winreg.SetValueEx(key, rn, 0, winreg.REG_EXPAND_SZ, str(val))
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(scheme_name))
            winreg.SetValueEx(key, "Scheme Source", 0, winreg.REG_DWORD, scheme_source)
        if ordered_paths is not None and scheme_name:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _SCHEMES_KEY_PATH) as skey:
                winreg.SetValueEx(skey, scheme_name, 0, winreg.REG_SZ, ",".join(ordered_paths))

    def refresh_cursors(self) -> bool:
        return bool(ctypes.windll.user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE))


def _supports_rich_registry(backend: Any) -> bool:
    """True for real _WinRegBackend (or subclasses that keep its read_current/write_scheme)."""
    return (
        isinstance(backend, _WinRegBackend)
        and type(backend).read_current is _WinRegBackend.read_current
        and type(backend).write_scheme is _WinRegBackend.write_scheme
    )


def preflight_windows_apply(
    source_folder: Path,
    states: List[Dict[str, object]],
    install_root: Optional[Path] = None,
    check_os_runtime: bool = True,
) -> Dict[str, Any]:
    """
    Pre-flight check before modifying ANY Windows file or registry key:
    1. All 17 .ani files exist
    2. All 17 pass full Tier 2 binary structure validation (all frames, PNGs, CRC32, offsets < 65536)
    3. On Windows (when check_os_runtime=True), all 17 pass LoadCursorFromFileW + in-memory GetIconInfo hotspot check
    4. Destination directory is creatable and writable
    """
    errors: List[str] = []
    if not source_folder.is_dir():
        return {"ok": False, "errors": [f"Source folder not found: {source_folder}"], "checked": 0}

    checked = 0
    for st in states:
        f = source_folder / str(st["file"])
        if not f.is_file():
            errors.append(f"Missing required cursor file: {f.name}")
            continue
        ok2, info2 = verify_ani_structure(f)
        if not ok2:
            errors.append(f"{f.name} failed Tier 2 structure check: {info2.get('error')}")
            continue
        if check_os_runtime and sys.platform == "win32":
            st3, msg3 = verify_ani_windows_runtime(f)
            if st3 != "passed":
                errors.append(f"{f.name} failed Tier 3 WinAPI check: {msg3}")
                continue
        checked += 1

    dst_base = install_root or (Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "Microsoft" / "Windows" / "Cursors" / "CursorStudio")
    try:
        dst_base.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dst_base) as probe:
            probe.write(b"ok")
    except OSError as exc:
        errors.append(f"Destination directory not writable ({dst_base}): {exc}")

    return {"ok": (len(errors) == 0 and checked == len(states)), "checked": checked, "expected": len(states), "errors": errors}


def backup_windows_cursors(force: bool = False, backend: Optional[Any] = None) -> Path:
    """
    Save current HKCU\\Control Panel\\Cursors values atomically and verify the written backup.
    If a backup already exists and force=False:
      - Strictly validate it first (corrupt/truncated/incomplete backups raise ValueError without modifying bytes!).
      - If valid (v1 or v2), preserve the existing initial backup untouched.
    """
    if backend is None:
        _require_windows("backup_windows_cursors")
        backend = _WinRegBackend()
    states = load_default_states()
    bpath = _cursor_backup_path()
    if bpath.exists() and not force:
        validate_cursor_backup_file(bpath, states=states)
        return bpath

    if _supports_rich_registry(backend):
        snap = backend.read_snapshot(states)
        payload: Dict[str, Any] = {"backed_up_at": utc_now_iso(), **snap}
    else:
        snap = backend.read_current(states)
        payload = {"backed_up_at": utc_now_iso(), **snap}

    validate_cursor_backup_data(payload, states=states)
    _atomic_write_file(bpath, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
    validate_cursor_backup_file(bpath, states=states)
    return bpath


def verify_applied_windows_cursors(
    expected_dir: Path,
    expected_scheme_name: str,
    states: List[Dict[str, object]],
    backend: Optional[Any] = None,
    check_os_runtime: bool = True,
    expected_saved_paths: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Post-apply read-back verification of registry slots, saved scheme, installed files, and WinAPI hotspot loading."""
    if backend is None:
        _require_windows("verify_applied_windows_cursors")
        backend = _WinRegBackend()

    rich_reg = _supports_rich_registry(backend)
    if rich_reg:
        cur = backend.read_snapshot(states, saved_scheme_name=expected_scheme_name)
    else:
        cur = backend.read_current(states)

    errors: List[str] = []
    if cur.get("SchemeName") != expected_scheme_name:
        errors.append(f"Active SchemeName '{cur.get('SchemeName')}' != expected '{expected_scheme_name}'")

    if rich_reg:
        meta_src = cur.get("Meta", {}).get("SchemeSource", {})
        if not meta_src.get("exists") or meta_src.get("type") != WIN_REG_DWORD or meta_src.get("value") != 1:
            errors.append(f"Active Scheme Source metadata invalid: {meta_src}")
        if expected_saved_paths is not None and expected_scheme_name:
            saved_ent = (cur.get("SavedScheme") or {}).get("entry", {})
            exp_csv = ",".join(expected_saved_paths)
            if not saved_ent.get("exists") or saved_ent.get("value") != exp_csv:
                errors.append(f"Saved scheme '{expected_scheme_name}' read-back mismatch")

    matched = 0
    for st in states:
        rn = str(st["win_reg"])
        exp_path = (expected_dir / str(st["file"])).resolve()
        reg_val = cur.get("Cursors", {}).get(rn, "")
        if not reg_val:
            errors.append(f"Registry slot {rn} is empty")
            continue
        actual_p = Path(os.path.expandvars(reg_val)).resolve()
        if actual_p != exp_path:
            errors.append(f"Registry slot {rn}='{actual_p}' != expected '{exp_path}'")
            continue
        if not actual_p.is_file():
            errors.append(f"Installed file missing on disk: {actual_p}")
            continue
        if check_os_runtime and sys.platform == "win32":
            st3, msg3 = verify_ani_windows_runtime(actual_p)
            if st3 != "passed":
                errors.append(f"Installed {actual_p.name} failed WinAPI load: {msg3}")
                continue
        matched += 1

    return {"ok": (len(errors) == 0 and matched == len(states)), "matched_slots": matched, "expected_slots": len(states), "errors": errors}


def apply_windows_cursor_folder(
    source_folder: Path,
    scheme_name: str,
    install_subdir: str,
    states: List[Dict[str, object]],
    confirm_system: Any = False,
    install_root: Optional[Path] = None,
    backend: Optional[Any] = None,
    check_os_runtime: bool = True,
) -> Dict[str, Any]:
    """
    Fully transactional Windows cursor installation (P0-3 + RC2 W1-W3):
      1. Strict `confirm_system is True` check
      2. Pre-flight check (all 17 .ani valid structure + WinAPI + writable destination)
      3. Strict backup creation/validation BEFORE creating destination subdir or mutating disk/registry
      4. Snapshot active scheme (existence + types + values), same-name saved scheme, and target files
      5. Copy files + write HKCU registry + SPI_SETCURSORS + post-apply read-back verification INSIDE transaction
      6. On ANY failure (including 0/17 or partial read-back), restore target files first (verified byte-for-byte),
         restore active registry + same-name saved scheme (leaving other saved schemes untouched), refresh,
         and read-back compare EVERY affected registry entry and file before reporting rollback status.
    Does NOT touch experimental SoftCursor settings.
    """
    require_strict_bool_true(confirm_system, "confirm_system", PermissionError)
    if backend is None:
        _require_windows("apply_windows_cursor_folder")
        backend = _WinRegBackend()

    base_root = install_root or (Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "Microsoft" / "Windows" / "Cursors" / "CursorStudio")
    preflight = preflight_windows_apply(source_folder, states, install_root=base_root, check_os_runtime=check_os_runtime)
    if not preflight["ok"]:
        raise RuntimeError("Pre-flight check failed before touching system settings: " + "; ".join(preflight["errors"]))

    # W1: Validate existing backup (or atomically create + verify first backup) BEFORE mutating dst_dir or registry!
    backup_p = backup_windows_cursors(force=False, backend=backend)
    validate_cursor_backup_file(backup_p, states=states)

    rich_reg = _supports_rich_registry(backend)
    if rich_reg:
        pre_snapshot = backend.read_snapshot(states, saved_scheme_name=scheme_name)
    else:
        pre_snapshot = backend.read_current(states)

    dst_dir = base_root / install_subdir
    dst_dir_existed = dst_dir.exists()

    # Snapshot every target destination file's exact original bytes before mutating disk!
    file_backups: Dict[Path, Optional[bytes]] = {}
    for st in states:
        dst_f = dst_dir / str(st["file"])
        file_backups[dst_f] = dst_f.read_bytes() if dst_f.is_file() else None

    new_cursors: Dict[str, str] = {}
    ordered_paths: List[str] = []
    try:
        dst_dir.mkdir(parents=True, exist_ok=True)
        for st in states:
            src_f = source_folder / str(st["file"])
            dst_f = dst_dir / str(st["file"])
            _atomic_write_file(dst_f, src_f.read_bytes())
            new_cursors[str(st["win_reg"])] = str(dst_f.resolve())
            ordered_paths.append(str(dst_f.resolve()))

        backend.write_scheme(scheme_name, 1, new_cursors, ordered_paths=ordered_paths)
        refreshed = backend.refresh_cursors()
        if not refreshed:
            raise RuntimeError("SystemParametersInfoW(SPI_SETCURSORS) returned False")

        # P0-3: Post-apply read-back verification is PART OF THE TRANSACTION!
        post_verify = verify_applied_windows_cursors(
            dst_dir,
            scheme_name,
            states,
            backend=backend,
            check_os_runtime=check_os_runtime,
            expected_saved_paths=ordered_paths if rich_reg else None,
        )
        if not post_verify["ok"]:
            raise RuntimeError(
                f"Post-apply read-back verification failed ({post_verify['matched_slots']}/{post_verify['expected_slots']}): "
                + "; ".join(post_verify["errors"])
            )
    except Exception as exc:
        # Automatic transactional rollback of BOTH overwritten/new files AND registry!
        # Restore target files BEFORE asking Windows to reload paths (handles same-path overwrite).
        files_rollback_ok = True
        for dst_f, old_bytes in file_backups.items():
            try:
                if old_bytes is None:
                    dst_f.unlink(missing_ok=True)
                    if dst_f.exists():
                        files_rollback_ok = False
                else:
                    _atomic_write_file(dst_f, old_bytes)
                    if not dst_f.is_file() or dst_f.read_bytes() != old_bytes:
                        files_rollback_ok = False
            except Exception:
                files_rollback_ok = False
        if not dst_dir_existed and dst_dir.exists():
            try:
                if not any(dst_dir.iterdir()):
                    dst_dir.rmdir()
            except OSError:
                pass

        try:
            if rich_reg:
                backend.restore_snapshot(pre_snapshot, states)
                rb_refreshed = bool(backend.refresh_cursors())
                post_rb = backend.read_snapshot(states, saved_scheme_name=scheme_name)
                reg_rollback_ok = rb_refreshed and _snapshots_equal(post_rb, pre_snapshot)
            else:
                backend.write_scheme(
                    str(pre_snapshot.get("SchemeName", "")),
                    int(pre_snapshot.get("SchemeSource", 2)),
                    dict(pre_snapshot.get("Cursors", {})),
                    ordered_paths=None,
                )
                reg_rollback_ok = bool(backend.refresh_cursors()) and backend.read_current(states) == pre_snapshot
        except Exception:
            reg_rollback_ok = False
        rollback_ok = reg_rollback_ok and files_rollback_ok
        raise RuntimeError(
            f"Apply failed ({exc}); automatic rollback executed "
            f"(rollback_ok={rollback_ok}, registry_rollback_ok={reg_rollback_ok}, files_rollback_ok={files_rollback_ok})."
        ) from exc

    return {
        "applied": True,
        "scheme_name": scheme_name,
        "installed_dir": str(dst_dir),
        "backup_file": str(backup_p),
        "preflight": preflight,
        "refreshed": refreshed,
        "post_verify": post_verify,
        "slots_written": len(ordered_paths),
    }


def restore_windows_cursors(confirm_system: Any = False, backend: Optional[Any] = None) -> Dict[str, Any]:
    """
    Restore previously backed-up Windows cursor registry settings with read-back verification and rollback.
    - Backup format v2 (with Meta): restores exact existence, registry value types (REG_SZ/REG_EXPAND_SZ/REG_DWORD), and values.
    - Legacy format v1 (without Meta): restores values using standard types and reports `legacy_metadata_absent=True`.
    """
    require_strict_bool_true(confirm_system, "confirm_system", PermissionError)
    if backend is None:
        _require_windows("restore_windows_cursors")
        backend = _WinRegBackend()

    bpath = _cursor_backup_path()
    if not bpath.exists():
        raise FileNotFoundError(f"No cursor backup found at {bpath}")

    states = load_default_states()
    data = validate_cursor_backup_file(bpath, states=states)
    has_meta = isinstance(data.get("Meta"), dict)
    rich_reg = _supports_rich_registry(backend)

    previous = backend.read_snapshot(states) if rich_reg else backend.read_current(states)

    def _rollback_previous() -> None:
        if rich_reg:
            backend.restore_snapshot(previous, states)
            if not backend.refresh_cursors() or not _snapshots_equal(backend.read_snapshot(states), previous):
                raise RuntimeError("Previous scheme refresh or exact read-back failed")
        else:
            backend.write_scheme(previous["SchemeName"], previous["SchemeSource"], previous["Cursors"], ordered_paths=None)
            if not backend.refresh_cursors() or backend.read_current(states) != previous:
                raise RuntimeError("Previous scheme refresh or read-back failed")

    try:
        if rich_reg and has_meta:
            target_snap = {
                "format_version": 2,
                "SchemeName": data["SchemeName"],
                "SchemeSource": data["SchemeSource"],
                "Cursors": data["Cursors"],
                "Meta": data["Meta"],
            }
            backend.restore_snapshot(target_snap, states)
            if not backend.refresh_cursors() or not _snapshots_equal(backend.read_snapshot(states), target_snap):
                raise RuntimeError("Cursor refresh or exact read-back failed")
        else:
            target_flat = {k: data[k] for k in ("SchemeName", "SchemeSource", "Cursors")}
            backend.write_scheme(target_flat["SchemeName"], target_flat["SchemeSource"], target_flat["Cursors"], ordered_paths=None)
            if not backend.refresh_cursors() or backend.read_current(states) != target_flat:
                raise RuntimeError("Cursor refresh or read-back failed")
    except Exception as exc:
        try:
            _rollback_previous()
        except Exception as rollback:
            raise RuntimeError(f"Restore failed ({exc}), rollback failed ({rollback})") from exc
        raise RuntimeError(f"Restore failed ({exc}), previous scheme restored") from exc

    return {
        "restored": True,
        "scheme_name": data["SchemeName"],
        "refreshed": True,
        "backup_format_version": 2 if has_meta else 1,
        "legacy_metadata_absent": not has_meta,
        "recovery_scope": "exact_existence_and_types" if (rich_reg and has_meta) else LEGACY_V1_RECOVERY_SCOPE,
    }


def inspect_windows_cursor_status() -> Dict[str, Any]:
    """Read-only inspection of current Windows active cursor registry state."""
    if sys.platform != "win32":
        return {"supported": False, "platform": sys.platform, "softcursor": get_softcursor_status()}
    import winreg

    states = load_default_states()
    slots: Dict[str, Dict[str, Any]] = {}
    scheme_name = ""
    base_size = 32
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ACTIVE_KEY_PATH, 0, winreg.KEY_READ) as key:
        try:
            scheme_name = str(winreg.QueryValueEx(key, "")[0])
        except FileNotFoundError:
            pass
        try:
            base_size = int(winreg.QueryValueEx(key, "CursorBaseSize")[0])
        except FileNotFoundError:
            pass
        for st in states:
            rn = str(st["win_reg"])
            try:
                val, reg_type = winreg.QueryValueEx(key, rn)
                val_s = str(val)
                slots[rn] = {
                    "path": val_s,
                    "exists": bool(val_s and Path(os.path.expandvars(val_s)).is_file()),
                    "reg_exists": True,
                    "reg_type": int(reg_type),
                }
            except FileNotFoundError:
                slots[rn] = {"path": "", "exists": False, "reg_exists": False, "reg_type": None}

    return {
        "supported": True,
        "scheme_name": scheme_name,
        "cursor_base_size": base_size,
        "slots": slots,
        "backup_exists": _cursor_backup_path().exists(),
        "softcursor": get_softcursor_status(),
    }


# =============================================================================
# Optional Experimental Feature: SoftCursor Anti-Washout (OFF by default!)
# =============================================================================

def get_softcursor_status(
    get_trails_fn: Optional[Callable[[], int]] = None,
) -> Dict[str, Any]:
    bpath = _softcursor_backup_path()
    if get_trails_fn is None and sys.platform != "win32":
        return {"supported": False, "experimental": True, "default_enabled": False, "platform": sys.platform, "backup_exists": bpath.exists()}

    if get_trails_fn is not None:
        raw = int(get_trails_fn())
    else:
        val = ctypes.c_int(0)
        ctypes.windll.user32.SystemParametersInfoW(SPI_GETMOUSETRAILS, 0, ctypes.byref(val), 0)
        raw = val.value

    mode = "software_cursor" if raw < 0 else ("hardware_cursor" if raw <= 1 else f"visible_trails({raw})")
    return {
        "supported": True,
        "experimental": True,
        "default_enabled": False,
        "mode": mode,
        "raw_mouse_trails": raw,
        "backup_exists": bpath.exists(),
    }


def validate_softcursor_backup_file(bpath: Path) -> int:
    """Strictly validate softcursor_backup.json without mutating bytes; returns int32 previous_mouse_trails."""
    try:
        data = json.loads(bpath.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Corrupt SoftCursor backup JSON ({bpath.name}): {exc}") from exc
    if not isinstance(data, dict) or "previous_mouse_trails" not in data:
        raise ValueError("Incomplete SoftCursor backup: missing 'previous_mouse_trails'.")
    val = data["previous_mouse_trails"]
    if type(val) is not int or not (-2147483648 <= val <= 2147483647):
        raise ValueError(
            f"Invalid SoftCursor backup 'previous_mouse_trails': expected 32-bit signed integer, got {val!r}."
        )
    return val


def set_softcursor_mode(
    action: str,
    confirm_system: Any = False,
    get_trails_fn: Optional[Callable[[], int]] = None,
    set_trails_fn: Optional[Callable[[int], bool]] = None,
) -> Dict[str, Any]:
    """
    Experimental opt-in SoftCursor toggle (`action` in {'enable', 'disable', 'restore'}):
    Requires strict `confirm_system is True`. Strictly validates existing backup before enable/restore;
    atomically backs up original value on first enable; restores exact backup on restore.
    """
    if action not in ("enable", "disable", "restore"):
        raise ValueError(f"Invalid softcursor action: {action}")
    require_strict_bool_true(confirm_system, "confirm_system", PermissionError)
    if set_trails_fn is None:
        _require_windows(f"softcursor:{action}")

    bpath = _softcursor_backup_path()

    def _do_set(v: int) -> bool:
        if set_trails_fn is not None:
            return bool(set_trails_fn(v))
        return bool(ctypes.windll.user32.SystemParametersInfoW(SPI_SETMOUSETRAILS, ctypes.c_uint(v & 0xFFFFFFFF), None, SPIF_UPDATEINIFILE))

    if action == "enable":
        if bpath.exists():
            validate_softcursor_backup_file(bpath)
        else:
            cur = get_softcursor_status(get_trails_fn=get_trails_fn)
            raw_trails = cur["raw_mouse_trails"]
            if type(raw_trails) is not int or not (-2147483648 <= raw_trails <= 2147483647):
                raise ValueError(f"Current MouseTrails value out of 32-bit signed int range: {raw_trails!r}")
            _atomic_write_file(
                bpath,
                json.dumps({"backed_up_at": utc_now_iso(), "previous_mouse_trails": raw_trails}, indent=2).encode("utf-8"),
            )
            validate_softcursor_backup_file(bpath)
        ok = _do_set(-1)
        return {"action": action, "ok": ok, "backup_file": str(bpath), "status": get_softcursor_status(get_trails_fn=get_trails_fn)}

    if action == "disable":
        ok = _do_set(0)
        return {"action": action, "ok": ok, "status": get_softcursor_status(get_trails_fn=get_trails_fn)}

    prev = validate_softcursor_backup_file(bpath) if bpath.exists() else 0
    ok = _do_set(prev)
    return {"action": action, "ok": ok, "restored_value": prev, "status": get_softcursor_status(get_trails_fn=get_trails_fn)}
