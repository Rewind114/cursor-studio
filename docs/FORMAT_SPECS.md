# Cursor Studio Technical Format & Packaging Specifications

This document captures the exact binary formats and invariants implemented by Cursor Studio so any contributor can inspect, audit, or extend the packagers.

## 1. Windows Multi-Resolution `.ani` with `cuRs` PNG Ancillary Chunk Nesting
Windows `user32!LoadAniIcon` rejects `.ani` frames when any `ICONDIRENTRY.dwImageOffset` inside an embedded `.cur` reaches `>= 65536` (`0x10000`). A naïve 7-tier `32/48/64/80/96/128/256px` PNG-in-CUR layout exceeds `65536` bytes before reaching the `256×256` entry.

Cursor Studio solves this using valid PNG ancillary-chunk nesting:
- **Sizes embedded per frame**: `32, 48, 64, 80, 96, 128, 256` px (7 tiers; `bWidth=0, bHeight=0` denotes `256`).
- **Layout**:
  1. `ICONDIR` (6 bytes) + `7 × ICONDIRENTRY` (112 bytes) = **118 bytes**.
  2. At offset `118`, write the `256×256` PNG signature + `IHDR` (33 bytes).
  3. Immediately after `IHDR`, insert a valid CRC32-checked private ancillary PNG chunk named `cuRs` (lowercase `c` = ancillary, safely skipped by standard PNG decoders including Windows WIC/DWM and Pillow).
  4. The `cuRs` chunk payload concatenates the raw standalone PNG bytes for `32, 48, 64, 80, 96, 128` px, starting at offset `159` (`118 + 33 + 8`).
  5. Immediately after `cuRs` CRC32, append the `256×256` PNG's `IDAT...` and `IEND` chunks.
- **Directory entries**:
  - Entries `0..5` (`32..128px`) point to their exact offsets inside `cuRs` (`159 .. ~50,000 < 65,536`).
  - Entry `6` (`256px`) points directly to offset `118` (`< 65,536`) with the total length of the nested `256×256` PNG.
- **Result**: All 7 offsets remain strictly `< 65536`, every individual tier decodes as a valid standalone PNG, and Windows `LoadCursorFromFileW` loads 24-frame 256px `.ani` files natively.

## 2. Windows 17-Slot Scheme Order & `Install.inf`
Standard Windows 10/11 mouse pointer scheme order (comma-separated in `HKCU\Control Panel\Cursors\Schemes`):
1. `Arrow` (`Normal.ani`)
2. `Help` (`Help.ani`)
3. `AppStarting` (`Working.ani`)
4. `Wait` (`Busy.ani`)
5. `Crosshair` (`Precision.ani`)
6. `IBeam` (`Text.ani`)
7. `NWPen` (`HandWriting.ani`)
8. `No` (`Unavailable.ani`)
9. `SizeNS` (`Vertical.ani`)
10. `SizeWE` (`Horizontal.ani`)
11. `SizeNWSE` (`Diagonal1.ani`)
12. `SizeNESW` (`Diagonal2.ani`)
13. `SizeAll` (`Move.ani`)
14. `UpArrow` (`Alternate.ani`)
15. `Hand` (`Link.ani`)
16. `Pin` (`Pin.ani`)
17. `Person` (`Person.ani`)

## 3. A–E Five-Tier Proportion Geometry (256px Master Canvas)
| Preset | Pointer Box `P` | Center Hotspot (`P/2`) | Character Target Height | Character Anchor `(cx, bottom)` |
|---|---:|---|---:|---|
| **A** | `48 px` | `(24, 24)` | `228 px` | `(128, 248)` |
| **B** | `80 px` | `(40, 40)` | `206 px` | `(146, 244)` |
| **C** (Default) | `112 px` | `(56, 56)` | `182 px` | `(164, 244)` |
| **D** | `136 px` | `(68, 68)` | `154 px` | `(180, 248)` |
| **E** | `164 px` | `(82, 82)` | `126 px` | `(196, 250)` |

## 4. macOS Mousecape `.cape` Binary Plist Specification
- Encoded as Apple `bplist00` (`plistlib.FMT_BINARY`) for automatic byte-buffer deduplication across shared cursor IDs.
- The logical canvas measures 32 × 32 points. The exporter divides both hotspot coordinates from the 320 px master by 10 and rounds to four decimal places.
- Maps 15 of the 17 Windows states (`Pin` and `Person` have no native macOS equivalents) to **44 Apple cursor IDs**.
- Embeds **5 HiDPI PNG tiers**: `32, 64, 160, 256, 320` px. Animated cursors stack `FrameCount` frames vertically (`W × (W * FrameCount)`), with `FrameDuration = 1.0 / fps`.

## 5. Experimental SoftCursor Anti-Washout Mechanism (Windows Only, OFF by Default)
On Windows 10/11 systems with HDR, Auto Color Management (ACM), or certain GPU MPO drivers, GPU hardware cursor overlays can appear washed out ("泛白").
- `SPI_GETMOUSETRAILS (0x005E)` queries the current integer setting.
- `SPI_SETMOUSETRAILS (0x005D)` set to `-1` (`0xFFFFFFFF`) instructs DWM to render cursors in software **without drawing visible mouse trails** (visible trails only occur for values `>= 2`).
- Setting `0` restores standard GPU hardware cursor rendering.
- Cursor Studio keeps this experimental feature **disabled by default**, backs up the prior value to `softcursor_backup.json`, and requires explicit user confirmation before any change.

## 6. Exact GIF Loop Timing & Transparent Sticker Export
- GIF frame delays are stored in 10ms centisecond units. Cursor Studio computes exact per-frame durations using Bresenham centisecond error diffusion (`compute_gif_frame_durations_ms`), so 24 frames @ 12 FPS sums to an exact `2000 ms` loop (instead of `1920 ms`).
- Standalone chat stickers (`stickers_animated/*.gif`) default to transparent background export (`transparent_stickers=True`, palette index `255` + `disposal=2`), with an opaque fallback option (`--opaque-gif`).

## 7. Strict Three-Tier Verification Model
1. **Tier 1 — Generation (`generation`)**: Checks file inventory and non-zero byte sizes.
2. **Tier 2 — Structure (`structure`)**: Cross-platform binary validation of **EVERY frame** and **EVERY size tier** (RIFF `ACON`, `anih`, `rate`, `ICONDIR`, `cuRs` presence, **ALL PNG chunk CRC32 checksums**, full Pillow raster decompression `im.load()`, `dwImageOffset < 65536`, and macOS `plistlib` 44-ID + full PNG strip CRC32/decode checks).
3. **Tier 3 — OS Runtime (`os_runtime`)**: Platform-native execution check — calls `user32.LoadCursorFromFileW` on Windows; cleanly reports `skipped` on macOS/Linux.

## 8. Windows Installation Entry Points, Backup v2/v1 Scope & Recovery Limits

Cursor Studio exports three distinct Windows installation entry points. Their privileges, backup mechanisms, failure handling, and recovery boundaries differ and must not be conflated:

| Entry Point | Privileges & Target Scope | Backup Mechanism & Format | Failure Handling & Rollback | Known Recovery Limits & Real-Machine Verification |
|---|---|---|---|---|
| **Python CLI / Web (`win_applier.py`)** | Zero-admin (current user only): `%LOCALAPPDATA%\Microsoft\Windows\Cursors\CursorStudio\<subdir>` and `HKCU\Control Panel\Cursors` (+ `\Schemes`). | Shared strict validation (`validate_cursor_backup_file`) before any file/registry write; atomic write + read-back self-check to `<state_dir>/backup_previous_cursors.json` (`format_version: 2`, preserving existence, `REG_SZ`/`REG_EXPAND_SZ`/`REG_DWORD`, strict 32-bit unsigned DWORD `[0, 4294967295]` bounds, and absent-entry fallback consistency). Repeat applies preserve the initial backup. | Pre-flight Tier 2 + Tier 3 (`LoadCursorFromFileW` + `GetIconInfo`) check; snapshots target files, active scheme, and same-name saved scheme; restores files first (byte-verified), then active + same-name saved scheme + refresh + exact item-by-item read-back; reports `rollback_ok=False` on any mismatch or rollback error. | Does not roll back external third-party tools modifying the registry concurrently. Legacy v1 backups lack per-entry existence/type metadata (see below). Requires real-machine Windows install/switch/restore verification. |
| **Portable PowerShell (`install_cursors_static.ps1` / `install_cursors_animated.ps1`, plus compatibility `install_cursors.ps1`)** | Zero-admin (current user only): `%LOCALAPPDATA%\Microsoft\Windows\Cursors\<name>_<mode>\<preset>` and `HKCU\Control Panel\Cursors` (+ `\Schemes`). Mode-separated scripts prevent Static & Animated exports from overwriting each other and aggregate all up-to-date presets for that mode. | Independent script-directory backup (`<package_dir>/backup_previous_cursors.json`), strict validation matching v2/v1 schema and lossless 32-bit unsigned DWORD `[0, 4294967295]` conversion via `.NET RegistryKey` (`DoNotExpandEnvironmentNames`) + `BitConverter`. Repeat installs preserve initial backup. | Pre-flight reads all 17 `.ani` once into memory and validates RIFF/ACON chunk structure plus embedded per-preset byte length and SHA-256 (blocking truncation, swaps, 1-byte edits, or missing files before any write); writes only verified bytes and re-checks target file SHA-256 on disk; `try/catch` rolls back files (SHA-256 verified), active registry, and same-name saved scheme + refresh + read-back; throws non-zero on failure. | Does not run Python Tier 2 full PNG CRC32 or Tier 3 `GetIconInfo` hotspot checks; depends on Windows PowerShell 5.1+ / `.NET` `Microsoft.Win32.Registry` and keeping `backup_previous_cursors.json` in the package folder. Requires real-machine Windows verification. |
| **Portable Batch Wrapper (`install_cursors_static.bat` / `install_cursors_animated.bat`, plus `install_cursors.bat`)** | Same as its paired `.ps1` (invokes `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0<stem>.ps1" %*`). | Delegates entirely to its paired `.ps1`. | Captures `%ERRORLEVEL%`, prints an explicit failure notice on non-zero exit, pauses for inspection, and exits with `%CS_EXIT%`. | Subject to PowerShell execution / AppLocker / Defender policies on managed machines; inherits all PowerShell limits. Requires real-machine Windows verification. |
| **Classic INF (`Install.inf`)** | **Requires Administrator / UAC elevation**: copies files to `%SystemRoot%\Cursors\<slug>` and writes `HKLM\...\Runonce\Setup` in addition to `HKCU\Control Panel\Cursors`. | **None** — Windows INF installation does not create a backup file. | **None** — OS INF engine performs no automatic rollback if interrupted or partially applied. | Uninstalling or reverting requires manually switching back in Windows Mouse Properties (`main.cpl`) and manually deleting `%SystemRoot%\Cursors\<slug>`. Do not present INF as zero-admin or auto-rollback; keep restricted/documented until separately verified on a real Windows machine with approved elevation scope. |

### Backup Format v2 vs. Legacy v1 Recovery Scope
- **Format v2 (`format_version: 2`, with `Meta`)**: Records exact existence (`exists: true/false`), registry value type (`REG_SZ=1`, `REG_EXPAND_SZ=2`, `REG_DWORD=4`), and raw unexpanded value for `(Default)` scheme name, `Scheme Source`, and all 17 cursor slots. Normal restore and failure rollback remove entries that were originally absent (`DeleteValue`) and restore exact original value types and empty strings (`""` distinct from absent).
- **Legacy Format v1 (pre-RC2 backups without `Meta`)**: Remains readable and restorable for backward compatibility without mutating the backup file. Because v1 lacks per-entry existence and type metadata, restoration operates in **values-only** mode (`legacy_metadata_absent=True`): all 17 cursor slots are written as `REG_EXPAND_SZ` (originally absent slots become empty strings `""`), `(Default)` as `REG_SZ`, and `Scheme Source` as `REG_DWORD`.

