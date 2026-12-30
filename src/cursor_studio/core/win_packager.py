"""
Windows multi-resolution PNG-in-CUR (.ani) packager using PNG ancillary 'cuRs' chunk nesting,
plus Install.inf, ZIP bundler, and portable zero-admin PowerShell/BAT installer generator.
"""

from __future__ import annotations

import hashlib
import io
import os
import struct
import threading
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from PIL import Image

from cursor_studio.core.layout_engine import WIN_SIZES, build_win_hotspot_map


def encode_png_bytes(img: Image.Image, compress_level: int = 6) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=compress_level)
    return buf.getvalue()


def encode_cur_png_curs(frame_256: Image.Image, hs_map: Dict[int, Tuple[int, int]]) -> bytes:
    """
    Encode 7-tier PNG-in-CUR (32/48/64/80/96/128/256px) using PNG ancillary 'cuRs' chunk nesting
    so ALL 7 ICONDIRENTRY.dwImageOffset values stay strictly < 65536 for Windows LoadAniIcon.
    """
    small_sizes = [sz for sz in WIN_SIZES if sz < 256]
    small_pngs = []
    for sz in small_sizes:
        im = frame_256.resize((sz, sz), Image.Resampling.LANCZOS)
        small_pngs.append((sz, encode_png_bytes(im, compress_level=6)))

    png256 = encode_png_bytes(frame_256, compress_level=6)
    head256 = png256[:33]  # 8-byte PNG signature + 25-byte IHDR chunk
    tail256 = png256[33:]  # IDAT... + IEND

    curs_payload = b"".join(pb for _, pb in small_pngs)
    curs_crc = zlib.crc32(b"cuRs" + curs_payload) & 0xFFFFFFFF
    curs_chunk = struct.pack(">I", len(curs_payload)) + b"cuRs" + curs_payload + struct.pack(">I", curs_crc)
    nested_png256 = head256 + curs_chunk + tail256

    cnt = len(small_pngs) + 1
    base_off = 6 + cnt * 16  # 118
    cur_off = base_off + 33 + 8  # 159

    out = bytearray(struct.pack("<HHH", 0, 2, cnt))
    for sz, pb in small_pngs:
        hx, hy = hs_map.get(sz, (0, 0))
        out += struct.pack("<BBBBHHII", sz, sz, 0, 0, hx, hy, len(pb), cur_off)
        cur_off += len(pb)

    hx256, hy256 = hs_map[256]
    out += struct.pack("<BBBBHHII", 0, 0, 0, 0, hx256, hy256, len(nested_png256), base_off)
    out += nested_png256
    return bytes(out)


def _riff_chunk(fourcc: bytes, data: bytes) -> bytes:
    return fourcc + struct.pack("<I", len(data)) + data + (b"\x00" if (len(data) & 1) else b"")


def encode_ani_from_frames(
    frames_256: List[Image.Image],
    hs_256: Tuple[float, float],
    fps: int = 12,
    *,
    deduplicate: bool = True,
    step_jiffies: Optional[List[int]] = None,
) -> bytes:
    """
    Pack 1 or N frames (256x256 RGBA) into a 7-tier PNG-in-CUR RIFF ACON .ani binary.
    RC16 Task D3: When a long-cycle animation (>= 8 steps) reuses identical body/open-eye frames,
    deduplicates identical frames via SHA-256 and emits a standard Windows RIFF ACON `seq ` chunk
    (`AF_ICON | AF_SEQUENCE`, flags=3), keeping 3.6-4.8s (72-96 step) natural blink cursors compact!
    """
    hs_map = build_win_hotspot_map(hs_256)
    jiffies = max(1, int(round(60.0 / max(1, fps)))) if len(frames_256) > 1 else 6
    n_steps = len(frames_256)

    if step_jiffies is not None and len(step_jiffies) == n_steps:
        rates = [max(1, int(j)) for j in step_jiffies]
    else:
        # Round elapsed time instead of accumulating rounding drift at e.g. 24 FPS.
        ticks = [round(i * 60 / max(1, fps)) for i in range(n_steps + 1)]
        rates = [max(1, b - a) for a, b in zip(ticks, ticks[1:])] if n_steps > 1 else [jiffies]

    use_seq = False
    unique_frames: List[Image.Image] = []
    seq_indices: List[int] = []
    if deduplicate and n_steps >= 8:
        digest_to_idx: Dict[bytes, int] = {}
        for fr in frames_256:
            rgba = fr if fr.mode == "RGBA" else fr.convert("RGBA")
            dig = hashlib.sha256(rgba.tobytes()).digest()
            idx = digest_to_idx.get(dig)
            if idx is None:
                idx = len(unique_frames)
                digest_to_idx[dig] = idx
                unique_frames.append(rgba)
            seq_indices.append(idx)
        use_seq = len(unique_frames) < n_steps

    if use_seq:
        cur_frames = [encode_cur_png_curs(fr, hs_map) for fr in unique_frames]
        n_unique = len(cur_frames)
        # flags = 3 (AF_ICON=1 | AF_SEQUENCE=2)
        anih = struct.pack("<9I", 36, n_unique, n_steps, 0, 0, 0, 0, jiffies, 3)
        fram_body = bytearray(b"fram")
        for c in cur_frames:
            fram_body += _riff_chunk(b"icon", c)
        seq_bytes = struct.pack(f"<{n_steps}I", *seq_indices)
        rate_bytes = struct.pack(f"<{n_steps}I", *rates)
        payload = (
            b"ACON"
            + _riff_chunk(b"anih", anih)
            + _riff_chunk(b"seq ", seq_bytes)
            + _riff_chunk(b"rate", rate_bytes)
            + _riff_chunk(b"LIST", bytes(fram_body))
        )
        return b"RIFF" + struct.pack("<I", len(payload)) + payload

    cur_frames = [encode_cur_png_curs(fr, hs_map) for fr in frames_256]
    n = len(cur_frames)
    anih = struct.pack("<9I", 36, n, n, 0, 0, 0, 0, jiffies, 1)
    fram_body = bytearray(b"fram")
    for c in cur_frames:
        fram_body += _riff_chunk(b"icon", c)
    rate_bytes = struct.pack(f"<{n}I", *rates)
    payload = b"ACON" + _riff_chunk(b"anih", anih) + _riff_chunk(b"LIST", bytes(fram_body)) + _riff_chunk(b"rate", rate_bytes)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def build_install_inf(
    ascii_name: str,
    scheme_name: str,
    folder_slug: str,
    states: List[Dict[str, object]],
) -> str:
    disk_files = "\n".join(f"{st['file']}=1" for st in states)
    scheme_cur = "\n".join(f"\"{st['file']}\"" for st in states)
    csv_line = ",".join(f"%10%\\%CUR_DIR%\\%{st['inf_key']}%" for st in states)
    wreg_lines = "\n".join(
        f'HKCU,"Control Panel\\Cursors","{st["win_reg"]}",0x00020000,"%10%\\%CUR_DIR%\\%{st["inf_key"]}%"'
        for st in states
    )
    str_lines = "\n".join(f'{st["inf_key"]} = "{st["file"]}"' for st in states)

    return f"""; Generated by Cursor Studio (portable dual-platform cursor packager).
; Install: right-click this file in Windows Explorer and choose Install.
; Note: INF installs into %SystemRoot%\\Cursors and registers a HKLM RunOnce entry (requires administrator approval,
; does NOT create an automatic backup or automatic rollback). Use install_cursors.ps1 / CLI for zero-admin backup & rollback.

[Version]
Signature="$CHICAGO$"

[DefaultInstall]
CopyFiles=Scheme.Cur
AddReg=Scheme.Reg,Wreg

[DestinationDirs]
Scheme.Cur=10,"%CUR_DIR%"

[SourceDisksNames]
1="{scheme_name} cursor files",,,

[SourceDisksFiles]
{disk_files}

[Scheme.Cur]
{scheme_cur}

[Scheme.Reg]
HKCU,"Control Panel\\Cursors\\Schemes","%SCHEME_NAME%",,"{csv_line}"

[Wreg]
HKCU,"Control Panel\\Cursors",,0x00020000,"%SCHEME_NAME%"
{wreg_lines}
HKLM,"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Runonce\\Setup\\","",,"rundll32.exe shell32.dll,Control_RunDLL main.cpl @0,1"
HKCU,"Control Panel\\Cursors","Scheme Source",0x00010001,1

[Strings]
CUR_DIR="Cursors\\{folder_slug}"
SCHEME_NAME="{scheme_name}"
{str_lines}
"""


def write_portable_windows_installer(
    out_dir: Path,
    display_title: str,
    ascii_name: str,
    available_presets: List[str],
    mode_label: str,
    states: List[Dict[str, object]],
    script_stem: str = "install_cursors",
) -> Tuple[Path, Path]:
    """
    Generate a zero-admin, portable PowerShell + BAT installer right inside the exported
    Windows package folder with:
    - Strict backup validation (corrupt backups block before writing files or registry)
    - Format v2 backup preserving registry entry existence and RegistryValueKind (REG_SZ/REG_EXPAND_SZ/REG_DWORD)
    - Atomic backup & file writes, pre-apply snapshotting of files + active scheme + same-name saved scheme
    - Automatic rollback of files, active registry, and same-name saved scheme with read-back verification on failure
    - Optional experimental SoftCursor anti-washout (strictly opt-in, OFF by default)
    """
    map_lines = ",\n".join(f'    @{{ Reg = "{st["win_reg"]}"; File = "{st["file"]}" }}' for st in states)
    preset_lines = "\n".join(
        f'    "{p}" = "{ascii_name}_{mode_label}_{p}"' for p in available_presets
    )
    expected_blocks: List[str] = []
    for p in available_presets:
        preset_dir = out_dir / f"{ascii_name}_{mode_label}_{p}"
        file_entries: List[str] = []
        for st in states:
            fname = str(st["file"])
            fpath = preset_dir / fname
            if not fpath.is_file():
                raise FileNotFoundError(f"Cannot generate portable installer: missing cursor file {fpath}")
            raw_ani = fpath.read_bytes()
            sha_hex = hashlib.sha256(raw_ani).hexdigest().upper()
            file_entries.append(f'        "{fname}" = @{{ Length = {len(raw_ani)}; Sha256 = "{sha_hex}" }}')
        expected_blocks.append(f'    "{p}" = @{{\n' + "\n".join(file_entries) + "\n    }")
    expected_files_ps = "\n".join(expected_blocks)
    default_preset = "C" if "C" in available_presets else available_presets[0]
    # Keep the user-supplied title out of comments and expandable PowerShell strings.
    title = " ".join(display_title.splitlines()).translate(str.maketrans("‘’‚‛", "''''")).replace("'", "''")

    ps1 = f"""<#
.SYNOPSIS
    {ascii_name} ({mode_label}) — Windows Portable Zero-Admin Cursor Installer
    No hardcoded paths. Embedded per-file length/SHA-256 verification, strict backup validation,
    registry type/existence preservation (32-bit unsigned REG_DWORD), and transactional rollback.
    Optional experimental SoftCursor (OFF by default).
#>
param(
    [string]$Preset = "",
    [switch]$Restore,
    [switch]$ConfirmSystem,
    [switch]$LoadOnly
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ActiveSubKey = "Control Panel\\Cursors"
$SchemesSubKey = "Control Panel\\Cursors\\Schemes"
$BackupFile = Join-Path $ScriptDir "backup_previous_cursors.json"
$SoftBackupFile = Join-Path $ScriptDir "softcursor_backup.json"
$InstallRoot = Join-Path $env:LOCALAPPDATA "Microsoft\\Windows\\Cursors\\{ascii_name}_{mode_label}"

$Presets = @{{
{preset_lines}
}}

$ExpectedFiles = @{{
{expected_files_ps}
}}

$CursorMap = @(
{map_lines}
)

if (-not $LoadOnly -and -not ([System.Management.Automation.PSTypeName]"CursorStudioWin32").Type) {{
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class CursorStudioWin32 {{
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, ref int pvParam, uint fWinIni);
    public static bool RefreshCursors() {{ return SystemParametersInfo(0x0057, 0, IntPtr.Zero, 0x03); }}
    public static int GetTrails() {{ int v = 0; SystemParametersInfo(0x005E, 0, ref v, 0); return v; }}
    public static bool SetTrails(int v) {{ return SystemParametersInfo(0x005D, unchecked((uint)v), IntPtr.Zero, 0x01); }}
}}
"@
}}

function Confirm-Action([string]$PromptText) {{
    if ($ConfirmSystem) {{ return $true }}
    $ans = (Read-Host "$PromptText (输入 Y 确认 / 其余取消)").Trim().ToUpper()
    return ($ans -eq "Y")
}}

function Test-IsIntValue($Val) {{
    return ($Val -is [int] -or $Val -is [long] -or $Val -is [int32] -or $Val -is [int64])
}}

function Test-IsValidDword($Val) {{
    if (-not (Test-IsIntValue $Val)) {{ return $false }}
    $n = [int64]$Val
    return ($n -ge 0L -and $n -le 4294967295L)
}}

function Get-BytesSha256([byte[]]$Bytes) {{
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {{
        return [System.BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace("-", "")
    }} finally {{
        $sha.Dispose()
    }}
}}

function Write-AtomicBytes([string]$TargetPath, [byte[]]$Bytes) {{
    $parent = Split-Path -Parent $TargetPath
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {{
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }}
    $tmp = "$TargetPath.tmp.$PID.$([guid]::NewGuid().ToString('N'))"
    try {{
        [System.IO.File]::WriteAllBytes($tmp, $Bytes)
        if (Test-Path -LiteralPath $TargetPath) {{
            [System.IO.File]::Replace($tmp, $TargetPath, [NullString]::Value)
        }} else {{
            [System.IO.File]::Move($tmp, $TargetPath)
        }}
    }} catch {{
        if (Test-Path -LiteralPath $tmp) {{ Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }}
        throw
    }}
}}

function Write-AtomicUtf8File([string]$TargetPath, [string]$Text) {{
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    Write-AtomicBytes $TargetPath $utf8NoBom.GetBytes($Text)
}}

function Get-CursorRegEntry([string]$SubKey, [string]$Name) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($SubKey, $false)
    if ($null -eq $key) {{ return [ordered]@{{ exists = $false }} }}
    try {{
        $names = $key.GetValueNames()
        if ($names -notcontains $Name) {{ return [ordered]@{{ exists = $false }} }}
        $rawVal = $key.GetValue($Name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        $kind = $key.GetValueKind($Name)
        if ($kind -eq [Microsoft.Win32.RegistryValueKind]::DWord) {{
            $u32 = [int64][System.BitConverter]::ToUInt32([System.BitConverter]::GetBytes([int]$rawVal), 0)
            return [ordered]@{{ exists = $true; type = 4; value = $u32 }}
        }} elseif ($kind -eq [Microsoft.Win32.RegistryValueKind]::ExpandString) {{
            return [ordered]@{{ exists = $true; type = 2; value = [string]$rawVal }}
        }} else {{
            return [ordered]@{{ exists = $true; type = 1; value = [string]$rawVal }}
        }}
    }} finally {{
        $key.Dispose()
    }}
}}

function Set-CursorRegEntry([string]$SubKey, [string]$Name, [int]$RegType, $Value) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($SubKey)
    if ($null -eq $key) {{ throw "无法打开或创建注册表键 HKCU\\$SubKey" }}
    try {{
        if ($RegType -eq 4) {{
            if (-not (Test-IsValidDword $Value)) {{ throw "REG_DWORD 数值超出 32 位无符号范围 [0, 4294967295]: $Value" }}
            $i32 = [System.BitConverter]::ToInt32([System.BitConverter]::GetBytes([uint32][int64]$Value), 0)
            $key.SetValue($Name, $i32, [Microsoft.Win32.RegistryValueKind]::DWord)
        }} elseif ($RegType -eq 2) {{
            $key.SetValue($Name, [string]$Value, [Microsoft.Win32.RegistryValueKind]::ExpandString)
        }} elseif ($RegType -eq 1) {{
            $key.SetValue($Name, [string]$Value, [Microsoft.Win32.RegistryValueKind]::String)
        }} else {{
            throw "不支持的注册表值类型: $RegType"
        }}
    }} finally {{
        $key.Dispose()
    }}
}}

function Remove-CursorRegEntry([string]$SubKey, [string]$Name) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($SubKey, $true)
    if ($null -eq $key) {{ return }}
    try {{
        $key.DeleteValue($Name, $false)
    }} finally {{
        $key.Dispose()
    }}
}}

function Invoke-RefreshCursors {{
    return [bool][CursorStudioWin32]::RefreshCursors()
}}

function Invoke-GetTrails {{
    return [int][CursorStudioWin32]::GetTrails()
}}

function Invoke-SetTrails([int]$Value) {{
    return [bool][CursorStudioWin32]::SetTrails($Value)
}}

function Apply-CursorRegEntry([string]$SubKey, [string]$Name, $Entry) {{
    if ($Entry.exists -eq $true) {{
        Set-CursorRegEntry $SubKey $Name ([int]$Entry.type) $Entry.value
    }} else {{
        Remove-CursorRegEntry $SubKey $Name
    }}
}}

function Test-RegEntryEqual($A, $B) {{
    if ($null -eq $A -or $null -eq $B) {{ return $false }}
    if (($A.exists -isnot [bool]) -or ($B.exists -isnot [bool]) -or ($A.exists -ne $B.exists)) {{ return $false }}
    if (-not $A.exists) {{ return $true }}
    if ((-not (Test-IsIntValue $A.type)) -or (-not (Test-IsIntValue $B.type)) -or ([int]$A.type -ne [int]$B.type)) {{ return $false }}
    if ([int]$A.type -eq 4) {{
        return ((Test-IsValidDword $A.value) -and (Test-IsValidDword $B.value) -and ([int64]$A.value -eq [int64]$B.value))
    }}
    return (($A.value -is [string]) -and ($B.value -is [string]) -and ($A.value -ceq $B.value))
}}

function Get-CursorRegistrySnapshot([string]$SavedSchemeName = "") {{
    $metaScheme = Get-CursorRegEntry $ActiveSubKey ""
    $metaSource = Get-CursorRegEntry $ActiveSubKey "Scheme Source"
    $metaCursors = [ordered]@{{}}
    $flatCursors = [ordered]@{{}}
    foreach ($it in $CursorMap) {{
        $ent = Get-CursorRegEntry $ActiveSubKey $it.Reg
        $metaCursors[$it.Reg] = $ent
        $flatCursors[$it.Reg] = if ($ent.exists) {{ [string]$ent.value }} else {{ "" }}
    }}
    $snap = [ordered]@{{
        format_version = 2
        SchemeName     = if ($metaScheme.exists) {{ [string]$metaScheme.value }} else {{ "" }}
        SchemeSource   = if ($metaSource.exists) {{ [int64]$metaSource.value }} else {{ 2L }}
        Cursors        = $flatCursors
        Meta           = [ordered]@{{
            SchemeName   = $metaScheme
            SchemeSource = $metaSource
            Cursors      = $metaCursors
        }}
    }}
    if ($SavedSchemeName -ne "") {{
        $snap["SavedScheme"] = [ordered]@{{
            name  = $SavedSchemeName
            entry = Get-CursorRegEntry $SchemesSubKey $SavedSchemeName
        }}
    }}
    return $snap
}}

function Restore-CursorRegistrySnapshot($Snapshot) {{
    foreach ($it in $CursorMap) {{
        Apply-CursorRegEntry $ActiveSubKey $it.Reg $Snapshot.Meta.Cursors.($it.Reg)
    }}
    Apply-CursorRegEntry $ActiveSubKey "" $Snapshot.Meta.SchemeName
    Apply-CursorRegEntry $ActiveSubKey "Scheme Source" $Snapshot.Meta.SchemeSource
    $hasSaved = ($Snapshot -is [System.Collections.IDictionary] -and $Snapshot.Contains("SavedScheme") -and $null -ne $Snapshot["SavedScheme"]) `
        -or (($Snapshot -isnot [System.Collections.IDictionary]) -and ($Snapshot.PSObject.Properties.Name -contains "SavedScheme") -and $null -ne $Snapshot.SavedScheme)
    if ($hasSaved) {{
        $saved = $Snapshot.SavedScheme
        if ($saved.name) {{
            Apply-CursorRegEntry $SchemesSubKey ([string]$saved.name) $saved.entry
        }}
    }}
}}

function Test-RegistrySnapshotEqual($Actual, $Expected) {{
    if (-not (Test-RegEntryEqual $Actual.Meta.SchemeName $Expected.Meta.SchemeName)) {{ return $false }}
    if (-not (Test-RegEntryEqual $Actual.Meta.SchemeSource $Expected.Meta.SchemeSource)) {{ return $false }}
    foreach ($it in $CursorMap) {{
        if (-not (Test-RegEntryEqual $Actual.Meta.Cursors.($it.Reg) $Expected.Meta.Cursors.($it.Reg))) {{ return $false }}
    }}
    $hasSaved = ($Expected -is [System.Collections.IDictionary] -and $Expected.Contains("SavedScheme") -and $null -ne $Expected["SavedScheme"]) `
        -or (($Expected -isnot [System.Collections.IDictionary]) -and ($Expected.PSObject.Properties.Name -contains "SavedScheme") -and $null -ne $Expected.SavedScheme)
    if ($hasSaved) {{
        if ($Actual.SavedScheme.name -cne $Expected.SavedScheme.name) {{ return $false }}
        if (-not (Test-RegEntryEqual $Actual.SavedScheme.entry $Expected.SavedScheme.entry)) {{ return $false }}
    }}
    return $true
}}

function Test-MetaEntryValid($Entry, [string]$FieldName, [bool]$ExpectInt) {{
    if ($null -eq $Entry) {{ throw "光标备份元数据缺失: $FieldName" }}
    $propNames = @($Entry.PSObject.Properties.Name)
    if ($propNames -notcontains "exists" -or $Entry.exists -isnot [bool]) {{
        throw "光标备份元数据 exists 字段无效: $FieldName"
    }}
    if (-not $Entry.exists) {{
        if ($propNames.Count -ne 1) {{ throw "光标备份元数据缺项不应包含额外字段: $FieldName" }}
        return
    }}
    if ($propNames.Count -ne 3 -or ($propNames -notcontains "type") -or ($propNames -notcontains "value")) {{
        throw "光标备份元数据缺少 type 或 value: $FieldName"
    }}
    if (-not (Test-IsIntValue $Entry.type)) {{ throw "光标备份元数据 type 类型无效: $FieldName" }}
    $rt = [int]$Entry.type
    if ($ExpectInt) {{
        if ($rt -ne 4 -or -not (Test-IsValidDword $Entry.value)) {{ throw "光标备份元数据期望 32 位无符号 REG_DWORD 整数 [0, 4294967295]: $FieldName" }}
    }} else {{
        if (($rt -ne 1 -and $rt -ne 2) -or ($Entry.value -isnot [string])) {{ throw "光标备份元数据期望 REG_SZ/REG_EXPAND_SZ 字符串: $FieldName" }}
    }}
}}

function Read-CursorBackup([string]$Path = $BackupFile) {{
    if (-not (Test-Path -LiteralPath $Path)) {{ throw "未找到光标备份文件: $Path" }}
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($raw)) {{ throw "光标备份为空或已截断，无法继续" }}
    try {{
        $data = $raw | ConvertFrom-Json
    }} catch {{
        throw "光标备份 JSON 已损坏，无法继续: $($_.Exception.Message)"
    }}
    if ($null -eq $data) {{ throw "光标备份对象为空，无法继续" }}
    $topProps = @($data.PSObject.Properties.Name)
    if (($topProps -notcontains "SchemeName") -or ($data.SchemeName -isnot [string])) {{
        throw "光标备份缺少有效的 SchemeName，无法继续"
    }}
    if (($topProps -notcontains "SchemeSource") -or (-not (Test-IsValidDword $data.SchemeSource))) {{
        throw "光标备份缺少有效的 32 位无符号 REG_DWORD SchemeSource [0, 4294967295]，无法继续"
    }}
    if (($topProps -notcontains "Cursors") -or ($null -eq $data.Cursors)) {{
        throw "光标备份缺少 Cursors 字段，无法继续"
    }}
    $curProps = @($data.Cursors.PSObject.Properties.Name)
    if ($curProps.Count -ne $CursorMap.Count) {{
        throw "光标备份槽位数量不匹配 ($($curProps.Count)/$($CursorMap.Count))，无法继续"
    }}
    foreach ($it in $CursorMap) {{
        if (($curProps -notcontains $it.Reg) -or ($data.Cursors.($it.Reg) -isnot [string])) {{
            throw "光标备份不完整或类型错误 ($($it.Reg))，无法继续"
        }}
    }}

    $hasFmt = ($topProps -contains "format_version")
    $hasMeta = ($topProps -contains "Meta")
    if ($hasFmt) {{
        if (-not (Test-IsIntValue $data.format_version) -or ([int64]$data.format_version -ne 1L -and [int64]$data.format_version -ne 2L)) {{
            throw "光标备份 format_version 不受支持，无法继续"
        }}
        if ([int64]$data.format_version -eq 2L -and -not $hasMeta) {{ throw "v2 光标备份缺少 Meta 元数据，无法继续" }}
        if ([int64]$data.format_version -eq 1L -and $hasMeta) {{ throw "v1 光标备份不应包含 Meta 元数据，无法继续" }}
    }}

    if ($hasMeta) {{
        $meta = $data.Meta
        if ($null -eq $meta) {{ throw "光标备份 Meta 为空，无法继续" }}
        $metaProps = @($meta.PSObject.Properties.Name)
        if ($metaProps.Count -ne 3 -or ($metaProps -notcontains "SchemeName") -or ($metaProps -notcontains "SchemeSource") -or ($metaProps -notcontains "Cursors")) {{
            throw "光标备份 Meta 结构不完整，无法继续"
        }}
        Test-MetaEntryValid $meta.SchemeName "SchemeName" $false
        $expName = if ($meta.SchemeName.exists) {{ [string]$meta.SchemeName.value }} else {{ "" }}
        if ($data.SchemeName -cne $expName) {{ throw "光标备份 Meta.SchemeName 与顶层字段不一致" }}

        Test-MetaEntryValid $meta.SchemeSource "SchemeSource" $true
        $expSrc = if ($meta.SchemeSource.exists) {{ [int64]$meta.SchemeSource.value }} else {{ 2L }}
        if ([int64]$data.SchemeSource -ne $expSrc) {{
            throw "光标备份 Meta.SchemeSource 与顶层字段不一致 (期望 $expSrc)"
        }}

        $mcProps = @($meta.Cursors.PSObject.Properties.Name)
        if ($mcProps.Count -ne $CursorMap.Count) {{ throw "光标备份 Meta.Cursors 槽位数量不匹配" }}
        foreach ($it in $CursorMap) {{
            if ($mcProps -notcontains $it.Reg) {{ throw "光标备份 Meta.Cursors 缺少 $($it.Reg)" }}
            $ent = $meta.Cursors.($it.Reg)
            Test-MetaEntryValid $ent ("Cursors." + $it.Reg) $false
            $expVal = if ($ent.exists) {{ [string]$ent.value }} else {{ "" }}
            if ($data.Cursors.($it.Reg) -cne $expVal) {{ throw "光标备份 Meta.Cursors.$($it.Reg) 与顶层字段不一致" }}
        }}
    }}
    return $data
}}

function Backup-Cursors {{
    if (Test-Path -LiteralPath $BackupFile) {{
        [void](Read-CursorBackup $BackupFile)
        return
    }}
    $snap = Get-CursorRegistrySnapshot
    $payload = [ordered]@{{
        format_version = 2
        backed_up_at   = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        SchemeName     = $snap.SchemeName
        SchemeSource   = $snap.SchemeSource
        Cursors        = $snap.Cursors
        Meta           = $snap.Meta
    }}
    $jsonText = $payload | ConvertTo-Json -Depth 6
    Write-AtomicUtf8File $BackupFile $jsonText
    [void](Read-CursorBackup $BackupFile)
}}

function Test-AniBytesValid([byte[]]$Bytes) {{
    if ($null -eq $Bytes -or $Bytes.Length -lt 64) {{ return $false }}
    if ([System.Text.Encoding]::ASCII.GetString($Bytes, 0, 4) -cne "RIFF") {{ return $false }}
    if ([System.Text.Encoding]::ASCII.GetString($Bytes, 8, 4) -cne "ACON") {{ return $false }}
    $riffSize = [int64][System.BitConverter]::ToUInt32($Bytes, 4)
    if (($riffSize + 8L) -ne [int64]$Bytes.Length) {{ return $false }}
    $pos = 12L
    $hasAnih = $false
    $hasIcon = $false
    while ($pos + 8L -le [int64]$Bytes.Length) {{
        $fourcc = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$pos, 4)
        $ckSize = [int64][System.BitConverter]::ToUInt32($Bytes, [int]($pos + 4L))
        $dataStart = $pos + 8L
        $dataEnd = $dataStart + $ckSize
        if ($dataEnd -gt [int64]$Bytes.Length) {{ return $false }}
        if ($fourcc -ceq "anih" -and $ckSize -ge 36L) {{ $hasAnih = $true }}
        if ($fourcc -ceq "LIST" -and $ckSize -ge 12L) {{
            $listType = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$dataStart, 4)
            if ($listType -ceq "fram") {{
                $subPos = $dataStart + 4L
                while ($subPos + 8L -le $dataEnd) {{
                    $subCc = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$subPos, 4)
                    $subSize = [int64][System.BitConverter]::ToUInt32($Bytes, [int]($subPos + 4L))
                    $subEnd = $subPos + 8L + $subSize
                    if ($subEnd -gt $dataEnd) {{ return $false }}
                    if ($subCc -ceq "icon" -and $subSize -ge 22L) {{ $hasIcon = $true }}
                    $subPos = $subEnd + ($subSize % 2L)
                }}
            }}
        }}
        $pos = $dataEnd + ($ckSize % 2L)
    }}
    return ($hasAnih -and $hasIcon)
}}

function Test-AniHeaderValid([string]$FilePath) {{
    $item = Get-Item -LiteralPath $FilePath -ErrorAction Stop
    if ($item.PSIsContainer -or $item.Length -lt 64) {{ return $false }}
    return (Test-AniBytesValid ([System.IO.File]::ReadAllBytes($item.FullName)))
}}

function Install-Preset([string]$Letter) {{
    if (-not $Presets.ContainsKey($Letter)) {{ throw "不可用的档位: $Letter" }}
    if (-not $ExpectedFiles.ContainsKey($Letter)) {{ throw "安装器缺少档位 $Letter 的完整性校验清单，无法继续" }}
    if (-not (Confirm-Action "确认修改当前用户的 Windows 鼠标方案为 {ascii_name} {mode_label} $Letter 吗？")) {{
        Write-Host "已取消。" -ForegroundColor Yellow; return
    }}
    $srcDir = Join-Path $ScriptDir $Presets[$Letter]
    $expectedMap = $ExpectedFiles[$Letter]
    $stagedBytes = @{{}}
    foreach ($it in $CursorMap) {{
        if (-not $expectedMap.ContainsKey($it.File)) {{ throw "完整性清单缺少 $($it.File)，无法继续" }}
        $exp = $expectedMap[$it.File]
        $srcFile = Join-Path $srcDir $it.File
        if (-not (Test-Path -LiteralPath $srcFile -PathType Leaf)) {{
            throw "缺失光标文件 $($it.File)"
        }}
        $rawBytes = [System.IO.File]::ReadAllBytes($srcFile)
        if ([int64]$rawBytes.Length -ne [int64]$exp.Length) {{
            throw "光标文件 $($it.File) 大小不匹配（实际 $($rawBytes.Length) 字节，期望 $($exp.Length) 字节）"
        }}
        $actualSha = Get-BytesSha256 $rawBytes
        if ($actualSha -cne [string]$exp.Sha256) {{
            throw "光标文件 $($it.File) SHA-256 校验失败，可能已被篡改、损坏或错放"
        }}
        if (-not (Test-AniBytesValid $rawBytes)) {{
            throw "无效的 ANI 光标结构 $($it.File)"
        }}
        $stagedBytes[$it.File] = $rawBytes
    }}

    # 先验证/原子创建初始备份；若现有备份损坏则直接阻断，保留损坏备份原字节且不写文件/注册表
    Backup-Cursors

    $schemeName = "{ascii_name} {mode_label} $Letter"
    $preSnap = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName

    $dstDir = Join-Path $InstallRoot $Letter
    $dstDirExisted = Test-Path -LiteralPath $dstDir
    $fileBackups = @{{}}
    foreach ($it in $CursorMap) {{
        $dst = Join-Path $dstDir $it.File
        if (Test-Path -LiteralPath $dst) {{
            $fileBackups[$dst] = [System.IO.File]::ReadAllBytes($dst)
        }} else {{
            $fileBackups[$dst] = $null
        }}
    }}

    $entries = @()
    try {{
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
        foreach ($it in $CursorMap) {{
            $dst = Join-Path $dstDir $it.File
            # 直接写入已校验的内存字节，避免检查与写入之间的文件变化（TOCTOU）
            Write-AtomicBytes $dst $stagedBytes[$it.File]
            Set-CursorRegEntry $ActiveSubKey $it.Reg 2 $dst
            $entries += $dst
        }}
        Set-CursorRegEntry $ActiveSubKey "" 1 $schemeName
        Set-CursorRegEntry $ActiveSubKey "Scheme Source" 4 1
        $csv = $entries -join ","
        Set-CursorRegEntry $SchemesSubKey $schemeName 1 $csv
        if (-not (Invoke-RefreshCursors)) {{ throw "安装后刷新光标失败" }}

        # 写入后读回核验（注册表 + 目标磁盘文件长度与 SHA-256 全部纳入事务）
        $postSnap = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName
        if ($postSnap.SchemeName -cne $schemeName) {{ throw "读回校验失败: 活动方案名不匹配" }}
        if (-not $postSnap.Meta.SchemeSource.exists -or [int64]$postSnap.Meta.SchemeSource.value -ne 1L) {{
            throw "读回校验失败: Scheme Source 不匹配"
        }}
        if (-not $postSnap.SavedScheme.entry.exists -or ($postSnap.SavedScheme.entry.value -cne $csv)) {{
            throw "读回校验失败: 保存方案条目不匹配"
        }}
        for ($i = 0; $i -lt $CursorMap.Count; $i++) {{
            $rn = $CursorMap[$i].Reg
            $fn = $CursorMap[$i].File
            $expDst = $entries[$i]
            $expMeta = $expectedMap[$fn]
            if (($postSnap.Cursors[$rn] -cne $expDst) -or (-not (Test-Path -LiteralPath $expDst -PathType Leaf))) {{
                throw "读回校验失败: 槽位 $rn 路径或文件不匹配"
            }}
            $writtenBytes = [System.IO.File]::ReadAllBytes($expDst)
            if ([int64]$writtenBytes.Length -ne [int64]$expMeta.Length -or (Get-BytesSha256 $writtenBytes) -cne [string]$expMeta.Sha256) {{
                throw "读回校验失败: 目标文件 $fn 实际写入字节与预期摘要不一致"
            }}
        }}
    }} catch {{
        $origErr = $_.Exception.Message
        $filesRollbackOk = $true
        foreach ($dstPath in $fileBackups.Keys) {{
            try {{
                $oldBytes = $fileBackups[$dstPath]
                if ($null -eq $oldBytes) {{
                    if (Test-Path -LiteralPath $dstPath) {{ Remove-Item -LiteralPath $dstPath -Force }}
                    if (Test-Path -LiteralPath $dstPath) {{ $filesRollbackOk = $false }}
                }} else {{
                    Write-AtomicBytes $dstPath $oldBytes
                    if (-not (Test-Path -LiteralPath $dstPath)) {{
                        $filesRollbackOk = $false
                    }} elseif ((Get-BytesSha256 ([System.IO.File]::ReadAllBytes($dstPath))) -cne (Get-BytesSha256 $oldBytes)) {{
                        $filesRollbackOk = $false
                    }}
                }}
            }} catch {{
                $filesRollbackOk = $false
            }}
        }}
        if (-not $dstDirExisted -and (Test-Path -LiteralPath $dstDir)) {{
            try {{
                if (@(Get-ChildItem -LiteralPath $dstDir -Force).Count -eq 0) {{
                    Remove-Item -LiteralPath $dstDir -Force
                }}
            }} catch {{}}
        }}

        $regRollbackOk = $false
        try {{
            Restore-CursorRegistrySnapshot $preSnap
            $rbRefreshed = Invoke-RefreshCursors
            $afterRb = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName
            $regRollbackOk = ($rbRefreshed -and (Test-RegistrySnapshotEqual $afterRb $preSnap))
        }} catch {{
            $regRollbackOk = $false
        }}
        $rollbackOk = ($filesRollbackOk -and $regRollbackOk)
        throw "安装失败 ($origErr)；已执行自动回滚 (rollback_ok=$rollbackOk, registry_rollback_ok=$regRollbackOk, files_rollback_ok=$filesRollbackOk)。"
    }}
    Write-Host "安装完成并已立即生效：$schemeName" -ForegroundColor Green
}}

function Restore-Cursors {{
    if (-not (Test-Path -LiteralPath $BackupFile)) {{ throw "未找到原方案备份文件: $BackupFile" }}
    if (-not (Confirm-Action "确认还原备份的 Windows 鼠标方案吗？")) {{ Write-Host "已取消。"; return }}
    $data = Read-CursorBackup $BackupFile
    $hasMeta = ($data.PSObject.Properties.Name -contains "Meta")
    $prevSnap = Get-CursorRegistrySnapshot
    try {{
        if ($hasMeta) {{
            Restore-CursorRegistrySnapshot $data
            if (-not (Invoke-RefreshCursors)) {{ throw "还原后刷新光标失败" }}
            $after = Get-CursorRegistrySnapshot
            if (-not (Test-RegistrySnapshotEqual $after $data)) {{ throw "还原后逐项读回校验失败" }}
        }} else {{
            foreach ($it in $CursorMap) {{
                Set-CursorRegEntry $ActiveSubKey $it.Reg 2 ([string]$data.Cursors.($it.Reg))
            }}
            Set-CursorRegEntry $ActiveSubKey "" 1 ([string]$data.SchemeName)
            Set-CursorRegEntry $ActiveSubKey "Scheme Source" 4 ([int64]$data.SchemeSource)
            if (-not (Invoke-RefreshCursors)) {{ throw "还原后刷新光标失败" }}
            $after = Get-CursorRegistrySnapshot
            if ($after.SchemeName -cne [string]$data.SchemeName -or [int64]$after.SchemeSource -ne [int64]$data.SchemeSource) {{
                throw "旧版 v1 备份还原后读回校验失败"
            }}
            foreach ($it in $CursorMap) {{
                if ($after.Cursors[$it.Reg] -cne [string]$data.Cursors.($it.Reg)) {{
                    throw "旧版 v1 备份槽位 $($it.Reg) 读回校验失败"
                }}
            }}
        }}
    }} catch {{
        $restoreErr = $_.Exception.Message
        $rbOk = $false
        try {{
            Restore-CursorRegistrySnapshot $prevSnap
            $rbRef = Invoke-RefreshCursors
            $rbAfter = Get-CursorRegistrySnapshot
            $rbOk = ($rbRef -and (Test-RegistrySnapshotEqual $rbAfter $prevSnap))
        }} catch {{
            $rbOk = $false
        }}
        throw "还原失败 ($restoreErr)；已尝试恢复还原前方案 (rollback_ok=$rbOk)。"
    }}
    if ($hasMeta) {{
        Write-Host "已还原原鼠标方案（含注册表存在性与值类型）。" -ForegroundColor Green
    }} else {{
        Write-Host "已还原旧版 v1 备份鼠标方案（旧备份不含缺项与值类型元数据，槽位按标准类型写入）。" -ForegroundColor Green
    }}
}}

function Read-SoftCursorBackup([string]$Path = $SoftBackupFile) {{
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($raw)) {{ throw "SoftCursor 备份为空或已截断，无法继续" }}
    try {{
        $obj = $raw | ConvertFrom-Json
    }} catch {{
        throw "SoftCursor 备份 JSON 已损坏，无法继续: $($_.Exception.Message)"
    }}
    if ($null -eq $obj -or (@($obj.PSObject.Properties.Name) -notcontains "previous_mouse_trails")) {{
        throw "SoftCursor 备份缺少 previous_mouse_trails 字段，无法继续"
    }}
    $v = $obj.previous_mouse_trails
    if (-not (Test-IsIntValue $v) -or ([int64]$v -lt -2147483648L) -or ([int64]$v -gt 2147483647L)) {{
        throw "SoftCursor 备份 previous_mouse_trails 必须为 32 位有符号整数"
    }}
    return [int]$v
}}

function Set-ExperimentalSoftCursor([string]$Action) {{
    if ($Action -eq "enable") {{
        if (-not (Confirm-Action "[实验性功能] 确认启用软件光标 (SPI_SETMOUSETRAILS=-1) 以缓解 HDR 鼠标泛白吗？")) {{ return }}
        if (Test-Path -LiteralPath $SoftBackupFile) {{
            [void](Read-SoftCursorBackup $SoftBackupFile)
        }} else {{
            $softJson = (@{{ previous_mouse_trails = (Invoke-GetTrails) }} | ConvertTo-Json)
            Write-AtomicUtf8File $SoftBackupFile $softJson
            [void](Read-SoftCursorBackup $SoftBackupFile)
        }}
        if (-not (Invoke-SetTrails -1)) {{ throw "启用软件光标失败" }}
        Write-Host "已启用实验性软件光标（已备份原值）。" -ForegroundColor Green
    }} elseif ($Action -eq "restore") {{
        if (-not (Confirm-Action "确认恢复软件光标设置至备份值/默认硬件光标吗？")) {{ return }}
        $prev = 0
        if (Test-Path -LiteralPath $SoftBackupFile) {{ $prev = Read-SoftCursorBackup $SoftBackupFile }}
        if (-not (Invoke-SetTrails $prev)) {{ throw "恢复光标设置失败" }}
        Write-Host "已恢复鼠标光标合成设置 (MouseTrails=$prev)。" -ForegroundColor Green
    }}
}}

if ($LoadOnly) {{ return }}
if ($Restore) {{ Restore-Cursors; exit 0 }}
if ($Preset -ne "") {{ Install-Preset $Preset.ToUpper(); exit 0 }}

Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host '  {title} ({mode_label}) — 一键安装器' -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host ("  可用比例档位: " + (($Presets.Keys | Sort-Object) -join ", ") + " (推荐: {default_preset})")
Write-Host "  [R] 还原安装前备份的系统鼠标"
Write-Host "  [S] [实验性/默认关闭] 开启软件光标防泛白"
Write-Host "  [H] [实验性] 恢复原硬件光标设置"
Write-Host "  [0] 退出"
$ch = (Read-Host "请输入档位字母或选项").Trim().ToUpper()
if ($Presets.ContainsKey($ch)) {{ Install-Preset $ch }}
elseif ($ch -eq "R") {{ Restore-Cursors }}
elseif ($ch -eq "S") {{ Set-ExperimentalSoftCursor "enable" }}
elseif ($ch -eq "H") {{ Set-ExperimentalSoftCursor "restore" }}
"""

    bat = f"""@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0{script_stem}.ps1" %*
set "CS_EXIT=%ERRORLEVEL%"
echo.
if not "%CS_EXIT%"=="0" (
    echo [Cursor Studio] 安装/还原未完成，退出码: %CS_EXIT%
)
pause
exit /b %CS_EXIT%
"""
    ps1_path = out_dir / f"{script_stem}.ps1"
    bat_path = out_dir / f"{script_stem}.bat"
    _atomic_write_artifact(ps1_path, ps1.encode("utf-8-sig"))
    _atomic_write_artifact(bat_path, bat.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
    return ps1_path, bat_path


def build_complete_windows_theme_pack_files(
    display_title: str,
    ascii_name: str,
    schemes: List[Dict[str, object]],
    states: List[Dict[str, object]],
) -> Dict[str, bytes]:
    """
    Generate the self-contained one-click Windows Cursor Theme Pack launcher files:
    - `scripts/installer.ps1`: multi-scheme portable zero-admin installer with:
        * Relative `$PackRoot/cursors/<SubDir>` lookup (no manual path assembly)
        * ONLY fresh, validated schemes bundled inside the pack
        * Persistent backup under `%LOCALAPPDATA%\\CursorStudio\\backup_previous_cursors.json`
          (survives deleting the extracted folder; supports `-BackupPath` override and legacy
          fallback to `$PackRoot\\backup_previous_cursors.json` / `$ScriptDir\\backup_previous_cursors.json`)
        * Never silently overwrites an existing valid initial backup on repeat installs
        * Embedded per-file byte-length + SHA-256 verification & full RIFF/ACON/anih/icon structure check
        * Explicit user confirmation before modifying Windows settings (`-ConfirmSystem` for scripted tests)
        * Transactional file + registry write + read-back verification + atomic rollback on failure
        * `-LoadOnly`, `-Scheme`, `-Restore`, and accurate non-zero exit codes
    - `Install.bat` & `Restore.bat` (UTF-8, accurate `%ERRORLEVEL%` exit codes)
    - `README.txt` (bilingual ZH + EN installation, backup location, restore, and INF caveat guide)
    """
    if not schemes:
        raise ValueError("Cannot build Windows theme pack installer with zero valid schemes.")

    map_lines = ",\n".join(f'    @{{ Reg = "{st["win_reg"]}"; File = "{st["file"]}" }}' for st in states)
    title_safe = " ".join(str(display_title).splitlines()).translate(str.maketrans("‘’‚‛", "''''")).replace("'", "''")

    scheme_entries_ps: List[str] = []
    expected_blocks: List[str] = []
    menu_lines_readme: List[str] = []

    for sc in schemes:
        sc_id = str(sc["id"])
        sc_folder = str(sc["folder_name"])
        sc_label = str(sc["label"]).replace("'", "''")
        sc_scheme_name = str(sc["scheme_name"])
        sc_install_subdir = str(sc["install_subdir"])
        sc_dir = Path(sc["source_dir"])

        scheme_entries_ps.append(
            f"    [ordered]@{{ Id = '{sc_id}'; Folder = '{sc_folder}'; Label = '{sc_label}'; "
            f"SchemeName = '{sc_scheme_name}'; InstallSubDir = '{sc_install_subdir}' }}"
        )
        menu_lines_readme.append(f"  - cursors/{sc_folder}/  ({sc['label']})")

        file_entries: List[str] = []
        for st in states:
            fname = str(st["file"])
            fpath = sc_dir / fname
            if not fpath.is_file():
                raise FileNotFoundError(f"Missing cursor file for theme pack: {fpath}")
            raw_ani = fpath.read_bytes()
            sha_hex = hashlib.sha256(raw_ani).hexdigest().upper()
            file_entries.append(f'        "{fname}" = @{{ Length = {len(raw_ani)}; Sha256 = "{sha_hex}" }}')
        expected_blocks.append(f'    "{sc_id}" = @{{\n' + "\n".join(file_entries) + "\n    }")

    schemes_ps = ",\n".join(scheme_entries_ps)
    expected_files_ps = "\n".join(expected_blocks)
    default_id = next((str(sc["id"]) for sc in schemes if sc.get("is_default")), str(schemes[0]["id"]))

    ps1 = f"""<#
.SYNOPSIS
    {ascii_name} — Cursor Studio Complete Windows Theme Pack Installer (Zero-Admin)
    Self-contained pack installer: validates embedded SHA-256 & ANI structure, persists
    initial cursor backup to %LOCALAPPDATA%\\CursorStudio\\backup_previous_cursors.json,
    and performs transactional apply with automatic rollback on failure.
#>
param(
    [string]$Scheme = "",
    [switch]$Restore,
    [switch]$ConfirmSystem,
    [switch]$LoadOnly,
    [string]$BackupPath = "",
    [string]$InstallBase = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PackRoot = Split-Path -Parent $ScriptDir
$CursorsRoot = Join-Path $PackRoot "cursors"
$ActiveSubKey = "Control Panel\\Cursors"
$SchemesSubKey = "Control Panel\\Cursors\\Schemes"

$DefaultStateDir = Join-Path $env:LOCALAPPDATA "CursorStudio"
if ([string]::IsNullOrWhiteSpace($BackupPath)) {{
    $BackupFile = Join-Path $DefaultStateDir "backup_previous_cursors.json"
}} else {{
    $BackupFile = $BackupPath
}}
$LegacyBackupCandidates = @(
    (Join-Path $PackRoot "backup_previous_cursors.json"),
    (Join-Path $ScriptDir "backup_previous_cursors.json")
)
if ([string]::IsNullOrWhiteSpace($InstallBase)) {{
    $InstallRoot = Join-Path $env:LOCALAPPDATA "Microsoft\\Windows\\Cursors\\{ascii_name}_Pack"
}} else {{
    $InstallRoot = $InstallBase
}}

$Schemes = @(
{schemes_ps}
)

$ExpectedFiles = @{{
{expected_files_ps}
}}

$CursorMap = @(
{map_lines}
)

if (-not $LoadOnly -and -not ([System.Management.Automation.PSTypeName]"CursorStudioPackWin32").Type) {{
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class CursorStudioPackWin32 {{
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);
    public static bool RefreshCursors() {{ return SystemParametersInfo(0x0057, 0, IntPtr.Zero, 0x03); }}
}}
"@
}}

function Confirm-Action([string]$PromptText) {{
    if ($ConfirmSystem) {{ return $true }}
    $ans = (Read-Host "$PromptText (Y = 确认/Confirm, 其他/Other = 取消/Cancel)").Trim().ToUpper()
    return ($ans -eq "Y")
}}

function Test-IsIntValue($Val) {{
    return ($Val -is [int] -or $Val -is [long] -or $Val -is [int32] -or $Val -is [int64])
}}

function Test-IsValidDword($Val) {{
    if (-not (Test-IsIntValue $Val)) {{ return $false }}
    $n = [int64]$Val
    return ($n -ge 0L -and $n -le 4294967295L)
}}

function Get-BytesSha256([byte[]]$Bytes) {{
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {{
        return [System.BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace("-", "")
    }} finally {{
        $sha.Dispose()
    }}
}}

function Write-AtomicBytes([string]$TargetPath, [byte[]]$Bytes) {{
    $parent = Split-Path -Parent $TargetPath
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {{
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }}
    $tmp = "$TargetPath.tmp.$PID.$([guid]::NewGuid().ToString('N'))"
    try {{
        [System.IO.File]::WriteAllBytes($tmp, $Bytes)
        if (Test-Path -LiteralPath $TargetPath) {{
            [System.IO.File]::Replace($tmp, $TargetPath, [NullString]::Value)
        }} else {{
            [System.IO.File]::Move($tmp, $TargetPath)
        }}
    }} catch {{
        if (Test-Path -LiteralPath $tmp) {{ Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue }}
        throw
    }}
}}

function Write-AtomicUtf8File([string]$TargetPath, [string]$Text) {{
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    Write-AtomicBytes $TargetPath $utf8NoBom.GetBytes($Text)
}}

function Get-CursorRegEntry([string]$SubKey, [string]$Name) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($SubKey, $false)
    if ($null -eq $key) {{ return [ordered]@{{ exists = $false }} }}
    try {{
        $names = $key.GetValueNames()
        if ($names -notcontains $Name) {{ return [ordered]@{{ exists = $false }} }}
        $rawVal = $key.GetValue($Name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        $kind = $key.GetValueKind($Name)
        if ($kind -eq [Microsoft.Win32.RegistryValueKind]::DWord) {{
            $u32 = [int64][System.BitConverter]::ToUInt32([System.BitConverter]::GetBytes([int]$rawVal), 0)
            return [ordered]@{{ exists = $true; type = 4; value = $u32 }}
        }} elseif ($kind -eq [Microsoft.Win32.RegistryValueKind]::ExpandString) {{
            return [ordered]@{{ exists = $true; type = 2; value = [string]$rawVal }}
        }} else {{
            return [ordered]@{{ exists = $true; type = 1; value = [string]$rawVal }}
        }}
    }} finally {{
        $key.Dispose()
    }}
}}

function Set-CursorRegEntry([string]$SubKey, [string]$Name, [int]$RegType, $Value) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($SubKey)
    if ($null -eq $key) {{ throw "无法打开或创建注册表键 HKCU\\$SubKey" }}
    try {{
        if ($RegType -eq 4) {{
            if (-not (Test-IsValidDword $Value)) {{ throw "REG_DWORD 数值超出 32 位无符号范围 [0, 4294967295]: $Value" }}
            $i32 = [System.BitConverter]::ToInt32([System.BitConverter]::GetBytes([uint32][int64]$Value), 0)
            $key.SetValue($Name, $i32, [Microsoft.Win32.RegistryValueKind]::DWord)
        }} elseif ($RegType -eq 2) {{
            $key.SetValue($Name, [string]$Value, [Microsoft.Win32.RegistryValueKind]::ExpandString)
        }} elseif ($RegType -eq 1) {{
            $key.SetValue($Name, [string]$Value, [Microsoft.Win32.RegistryValueKind]::String)
        }} else {{
            throw "不支持的注册表值类型: $RegType"
        }}
    }} finally {{
        $key.Dispose()
    }}
}}

function Remove-CursorRegEntry([string]$SubKey, [string]$Name) {{
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($SubKey, $true)
    if ($null -eq $key) {{ return }}
    try {{
        $key.DeleteValue($Name, $false)
    }} finally {{
        $key.Dispose()
    }}
}}

function Invoke-RefreshCursors {{
    return [bool][CursorStudioPackWin32]::RefreshCursors()
}}

function Apply-CursorRegEntry([string]$SubKey, [string]$Name, $Entry) {{
    if ($Entry.exists -eq $true) {{
        Set-CursorRegEntry $SubKey $Name ([int]$Entry.type) $Entry.value
    }} else {{
        Remove-CursorRegEntry $SubKey $Name
    }}
}}

function Test-RegEntryEqual($A, $B) {{
    if ($null -eq $A -or $null -eq $B) {{ return $false }}
    if (($A.exists -isnot [bool]) -or ($B.exists -isnot [bool]) -or ($A.exists -ne $B.exists)) {{ return $false }}
    if (-not $A.exists) {{ return $true }}
    if ((-not (Test-IsIntValue $A.type)) -or (-not (Test-IsIntValue $B.type)) -or ([int]$A.type -ne [int]$B.type)) {{ return $false }}
    if ([int]$A.type -eq 4) {{
        return ((Test-IsValidDword $A.value) -and (Test-IsValidDword $B.value) -and ([int64]$A.value -eq [int64]$B.value))
    }}
    return (($A.value -is [string]) -and ($B.value -is [string]) -and ($A.value -ceq $B.value))
}}

function Get-CursorRegistrySnapshot([string]$SavedSchemeName = "") {{
    $metaScheme = Get-CursorRegEntry $ActiveSubKey ""
    $metaSource = Get-CursorRegEntry $ActiveSubKey "Scheme Source"
    $metaCursors = [ordered]@{{}}
    $flatCursors = [ordered]@{{}}
    foreach ($it in $CursorMap) {{
        $ent = Get-CursorRegEntry $ActiveSubKey $it.Reg
        $metaCursors[$it.Reg] = $ent
        $flatCursors[$it.Reg] = if ($ent.exists) {{ [string]$ent.value }} else {{ "" }}
    }}
    $snap = [ordered]@{{
        format_version = 2
        SchemeName     = if ($metaScheme.exists) {{ [string]$metaScheme.value }} else {{ "" }}
        SchemeSource   = if ($metaSource.exists) {{ [int64]$metaSource.value }} else {{ 2L }}
        Cursors        = $flatCursors
        Meta           = [ordered]@{{
            SchemeName   = $metaScheme
            SchemeSource = $metaSource
            Cursors      = $metaCursors
        }}
    }}
    if ($SavedSchemeName -ne "") {{
        $snap["SavedScheme"] = [ordered]@{{
            name  = $SavedSchemeName
            entry = Get-CursorRegEntry $SchemesSubKey $SavedSchemeName
        }}
    }}
    return $snap
}}

function Restore-CursorRegistrySnapshot($Snapshot) {{
    foreach ($it in $CursorMap) {{
        Apply-CursorRegEntry $ActiveSubKey $it.Reg $Snapshot.Meta.Cursors.($it.Reg)
    }}
    Apply-CursorRegEntry $ActiveSubKey "" $Snapshot.Meta.SchemeName
    Apply-CursorRegEntry $ActiveSubKey "Scheme Source" $Snapshot.Meta.SchemeSource
    $hasSaved = ($Snapshot -is [System.Collections.IDictionary] -and $Snapshot.Contains("SavedScheme") -and $null -ne $Snapshot["SavedScheme"]) `
        -or (($Snapshot -isnot [System.Collections.IDictionary]) -and ($Snapshot.PSObject.Properties.Name -contains "SavedScheme") -and $null -ne $Snapshot.SavedScheme)
    if ($hasSaved) {{
        $saved = $Snapshot.SavedScheme
        if ($saved.name) {{
            Apply-CursorRegEntry $SchemesSubKey ([string]$saved.name) $saved.entry
        }}
    }}
}}

function Test-RegistrySnapshotEqual($Actual, $Expected) {{
    if (-not (Test-RegEntryEqual $Actual.Meta.SchemeName $Expected.Meta.SchemeName)) {{ return $false }}
    if (-not (Test-RegEntryEqual $Actual.Meta.SchemeSource $Expected.Meta.SchemeSource)) {{ return $false }}
    foreach ($it in $CursorMap) {{
        if (-not (Test-RegEntryEqual $Actual.Meta.Cursors.($it.Reg) $Expected.Meta.Cursors.($it.Reg))) {{ return $false }}
    }}
    $hasSaved = ($Expected -is [System.Collections.IDictionary] -and $Expected.Contains("SavedScheme") -and $null -ne $Expected["SavedScheme"]) `
        -or (($Expected -isnot [System.Collections.IDictionary]) -and ($Expected.PSObject.Properties.Name -contains "SavedScheme") -and $null -ne $Expected.SavedScheme)
    if ($hasSaved) {{
        if ($Actual.SavedScheme.name -cne $Expected.SavedScheme.name) {{ return $false }}
        if (-not (Test-RegEntryEqual $Actual.SavedScheme.entry $Expected.SavedScheme.entry)) {{ return $false }}
    }}
    return $true
}}

function Test-MetaEntryValid($Entry, [string]$FieldName, [bool]$ExpectInt) {{
    if ($null -eq $Entry) {{ throw "光标备份元数据缺失: $FieldName" }}
    $propNames = @($Entry.PSObject.Properties.Name)
    if ($propNames -notcontains "exists" -or $Entry.exists -isnot [bool]) {{
        throw "光标备份元数据 exists 字段无效: $FieldName"
    }}
    if (-not $Entry.exists) {{
        if ($propNames.Count -ne 1) {{ throw "光标备份元数据缺项不应包含额外字段: $FieldName" }}
        return
    }}
    if ($propNames.Count -ne 3 -or ($propNames -notcontains "type") -or ($propNames -notcontains "value")) {{
        throw "光标备份元数据缺少 type 或 value: $FieldName"
    }}
    if (-not (Test-IsIntValue $Entry.type)) {{ throw "光标备份元数据 type 类型无效: $FieldName" }}
    $rt = [int]$Entry.type
    if ($ExpectInt) {{
        if ($rt -ne 4 -or -not (Test-IsValidDword $Entry.value)) {{ throw "光标备份元数据期望 32 位无符号 REG_DWORD: $FieldName" }}
    }} else {{
        if (($rt -ne 1 -and $rt -ne 2) -or ($Entry.value -isnot [string])) {{ throw "光标备份元数据期望 REG_SZ/REG_EXPAND_SZ 字符串: $FieldName" }}
    }}
}}

function Resolve-ExistingBackupPath {{
    if (Test-Path -LiteralPath $BackupFile) {{ return $BackupFile }}
    foreach ($cand in $LegacyBackupCandidates) {{
        if (Test-Path -LiteralPath $cand) {{ return $cand }}
    }}
    return $BackupFile
}}

function Read-CursorBackup([string]$Path = "") {{
    if ([string]::IsNullOrWhiteSpace($Path)) {{ $Path = Resolve-ExistingBackupPath }}
    if (-not (Test-Path -LiteralPath $Path)) {{ throw "未找到光标备份文件 (Backup file not found): $Path" }}
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($raw)) {{ throw "光标备份为空或已截断，无法继续" }}
    try {{
        $data = $raw | ConvertFrom-Json
    }} catch {{
        throw "光标备份 JSON 已损坏，无法继续: $($_.Exception.Message)"
    }}
    if ($null -eq $data) {{ throw "光标备份对象为空，无法继续" }}
    $topProps = @($data.PSObject.Properties.Name)
    if (($topProps -notcontains "SchemeName") -or ($data.SchemeName -isnot [string])) {{
        throw "光标备份缺少有效的 SchemeName，无法继续"
    }}
    if (($topProps -notcontains "SchemeSource") -or (-not (Test-IsValidDword $data.SchemeSource))) {{
        throw "光标备份缺少有效的 32 位无符号 REG_DWORD SchemeSource，无法继续"
    }}
    if (($topProps -notcontains "Cursors") -or ($null -eq $data.Cursors)) {{
        throw "光标备份缺少 Cursors 字段，无法继续"
    }}
    $curProps = @($data.Cursors.PSObject.Properties.Name)
    if ($curProps.Count -ne $CursorMap.Count) {{
        throw "光标备份槽位数量不匹配 ($($curProps.Count)/$($CursorMap.Count))，无法继续"
    }}
    foreach ($it in $CursorMap) {{
        if (($curProps -notcontains $it.Reg) -or ($data.Cursors.($it.Reg) -isnot [string])) {{
            throw "光标备份不完整或类型错误 ($($it.Reg))，无法继续"
        }}
    }}
    $hasFmt = ($topProps -contains "format_version")
    $hasMeta = ($topProps -contains "Meta")
    if ($hasFmt) {{
        if (-not (Test-IsIntValue $data.format_version) -or ([int64]$data.format_version -ne 1L -and [int64]$data.format_version -ne 2L)) {{
            throw "光标备份 format_version 不受支持，无法继续"
        }}
        if ([int64]$data.format_version -eq 2L -and -not $hasMeta) {{ throw "v2 光标备份缺少 Meta 元数据，无法继续" }}
        if ([int64]$data.format_version -eq 1L -and $hasMeta) {{ throw "v1 光标备份不应包含 Meta 元数据，无法继续" }}
    }}
    if ($hasMeta) {{
        $meta = $data.Meta
        if ($null -eq $meta) {{ throw "光标备份 Meta 为空，无法继续" }}
        $metaProps = @($meta.PSObject.Properties.Name)
        if ($metaProps.Count -ne 3 -or ($metaProps -notcontains "SchemeName") -or ($metaProps -notcontains "SchemeSource") -or ($metaProps -notcontains "Cursors")) {{
            throw "光标备份 Meta 结构不完整，无法继续"
        }}
        Test-MetaEntryValid $meta.SchemeName "SchemeName" $false
        $expName = if ($meta.SchemeName.exists) {{ [string]$meta.SchemeName.value }} else {{ "" }}
        if ($data.SchemeName -cne $expName) {{ throw "光标备份 Meta.SchemeName 与顶层字段不一致" }}
        Test-MetaEntryValid $meta.SchemeSource "SchemeSource" $true
        $expSrc = if ($meta.SchemeSource.exists) {{ [int64]$meta.SchemeSource.value }} else {{ 2L }}
        if ([int64]$data.SchemeSource -ne $expSrc) {{ throw "光标备份 Meta.SchemeSource 与顶层字段不一致" }}
        $mcProps = @($meta.Cursors.PSObject.Properties.Name)
        if ($mcProps.Count -ne $CursorMap.Count) {{ throw "光标备份 Meta.Cursors 槽位数量不匹配" }}
        foreach ($it in $CursorMap) {{
            if ($mcProps -notcontains $it.Reg) {{ throw "光标备份 Meta.Cursors 缺少 $($it.Reg)" }}
            $ent = $meta.Cursors.($it.Reg)
            Test-MetaEntryValid $ent ("Cursors." + $it.Reg) $false
            $expVal = if ($ent.exists) {{ [string]$ent.value }} else {{ "" }}
            if ($data.Cursors.($it.Reg) -cne $expVal) {{ throw "光标备份 Meta.Cursors.$($it.Reg) 与顶层字段不一致" }}
        }}
    }}
    return $data
}}

function Backup-Cursors {{
    $existing = Resolve-ExistingBackupPath
    if (Test-Path -LiteralPath $existing) {{
        # Existing initial backup is validated and NEVER overwritten on repeat installs!
        [void](Read-CursorBackup $existing)
        return $existing
    }}
    $snap = Get-CursorRegistrySnapshot
    $payload = [ordered]@{{
        format_version = 2
        backed_up_at   = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        SchemeName     = $snap.SchemeName
        SchemeSource   = $snap.SchemeSource
        Cursors        = $snap.Cursors
        Meta           = $snap.Meta
    }}
    $jsonText = $payload | ConvertTo-Json -Depth 6
    Write-AtomicUtf8File $BackupFile $jsonText
    [void](Read-CursorBackup $BackupFile)
    return $BackupFile
}}

function Test-AniBytesValid([byte[]]$Bytes) {{
    if ($null -eq $Bytes -or $Bytes.Length -lt 64) {{ return $false }}
    if ([System.Text.Encoding]::ASCII.GetString($Bytes, 0, 4) -cne "RIFF") {{ return $false }}
    if ([System.Text.Encoding]::ASCII.GetString($Bytes, 8, 4) -cne "ACON") {{ return $false }}
    $riffSize = [int64][System.BitConverter]::ToUInt32($Bytes, 4)
    if (($riffSize + 8L) -ne [int64]$Bytes.Length) {{ return $false }}
    $pos = 12L
    $hasAnih = $false
    $hasIcon = $false
    while ($pos + 8L -le [int64]$Bytes.Length) {{
        $fourcc = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$pos, 4)
        $ckSize = [int64][System.BitConverter]::ToUInt32($Bytes, [int]($pos + 4L))
        $dataStart = $pos + 8L
        $dataEnd = $dataStart + $ckSize
        if ($dataEnd -gt [int64]$Bytes.Length) {{ return $false }}
        if ($fourcc -ceq "anih" -and $ckSize -ge 36L) {{ $hasAnih = $true }}
        if ($fourcc -ceq "LIST" -and $ckSize -ge 12L) {{
            $listType = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$dataStart, 4)
            if ($listType -ceq "fram") {{
                $subPos = $dataStart + 4L
                while ($subPos + 8L -le $dataEnd) {{
                    $subCc = [System.Text.Encoding]::ASCII.GetString($Bytes, [int]$subPos, 4)
                    $subSize = [int64][System.BitConverter]::ToUInt32($Bytes, [int]($subPos + 4L))
                    $subEnd = $subPos + 8L + $subSize
                    if ($subEnd -gt $dataEnd) {{ return $false }}
                    if ($subCc -ceq "icon" -and $subSize -ge 22L) {{ $hasIcon = $true }}
                    $subPos = $subEnd + ($subSize % 2L)
                }}
            }}
        }}
        $pos = $dataEnd + ($ckSize % 2L)
    }}
    return ($hasAnih -and $hasIcon)
}}

function Find-Scheme([string]$Query) {{
    $q = $Query.Trim()
    foreach ($sc in $Schemes) {{
        if ($sc.Id -ieq $q -or $sc.Folder -ieq $q) {{ return $sc }}
    }}
    $idx = 0
    if ([int]::TryParse($q, [ref]$idx) -and $idx -ge 1 -and $idx -le $Schemes.Count) {{
        return $Schemes[$idx - 1]
    }}
    return $null
}}

function Install-Scheme([string]$SchemeQuery) {{
    $sc = Find-Scheme $SchemeQuery
    if ($null -eq $sc) {{ throw "不可用的方案编号或名称 (Unknown scheme): $SchemeQuery" }}
    if (-not $ExpectedFiles.ContainsKey($sc.Id)) {{ throw "安装器缺少方案 $($sc.Id) 的完整性校验清单" }}

    Write-Host ""
    Write-Host "[提示 / Notice] 此操作将修改当前用户的 Windows 鼠标指针设置 (HKCU\\Control Panel\\Cursors)。" -ForegroundColor Yellow
    Write-Host "首次安装前会自动备份原鼠标方案至: $BackupFile" -ForegroundColor Cyan
    if (-not (Confirm-Action "确认安装鼠标主题 [$($sc.Label)] 吗？")) {{
        Write-Host "已取消安装 / Cancelled." -ForegroundColor Yellow
        return
    }}

    $srcDir = Join-Path $CursorsRoot $sc.Folder
    $expectedMap = $ExpectedFiles[$sc.Id]
    $stagedBytes = @{{}}
    foreach ($it in $CursorMap) {{
        if (-not $expectedMap.ContainsKey($it.File)) {{ throw "完整性清单缺少 $($it.File)" }}
        $exp = $expectedMap[$it.File]
        $srcFile = Join-Path $srcDir $it.File
        if (-not (Test-Path -LiteralPath $srcFile -PathType Leaf)) {{
            throw "缺失光标文件 (Missing cursor file): cursors\\$($sc.Folder)\\$($it.File)"
        }}
        $rawBytes = [System.IO.File]::ReadAllBytes($srcFile)
        if ([int64]$rawBytes.Length -ne [int64]$exp.Length) {{
            throw "光标文件 $($it.File) 大小不匹配（实际 $($rawBytes.Length)，期望 $($exp.Length)）"
        }}
        if ((Get-BytesSha256 $rawBytes) -cne [string]$exp.Sha256) {{
            throw "光标文件 $($it.File) SHA-256 校验失败，可能已损坏或被修改"
        }}
        if (-not (Test-AniBytesValid $rawBytes)) {{
            throw "无效的 ANI 光标结构: $($it.File)"
        }}
        $stagedBytes[$it.File] = $rawBytes
    }}

    $usedBackup = Backup-Cursors
    $schemeName = [string]$sc.SchemeName
    $preSnap = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName

    $dstDir = Join-Path $InstallRoot $sc.InstallSubDir
    $dstDirExisted = Test-Path -LiteralPath $dstDir
    $fileBackups = @{{}}
    foreach ($it in $CursorMap) {{
        $dst = Join-Path $dstDir $it.File
        if (Test-Path -LiteralPath $dst) {{
            $fileBackups[$dst] = [System.IO.File]::ReadAllBytes($dst)
        }} else {{
            $fileBackups[$dst] = $null
        }}
    }}

    $entries = @()
    try {{
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
        foreach ($it in $CursorMap) {{
            $dst = Join-Path $dstDir $it.File
            Write-AtomicBytes $dst $stagedBytes[$it.File]
            Set-CursorRegEntry $ActiveSubKey $it.Reg 2 $dst
            $entries += $dst
        }}
        Set-CursorRegEntry $ActiveSubKey "" 1 $schemeName
        Set-CursorRegEntry $ActiveSubKey "Scheme Source" 4 1
        $csv = $entries -join ","
        Set-CursorRegEntry $SchemesSubKey $schemeName 1 $csv
        if (-not (Invoke-RefreshCursors)) {{ throw "安装后刷新系统光标失败" }}

        $postSnap = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName
        if ($postSnap.SchemeName -cne $schemeName) {{ throw "读回校验失败: 活动方案名不匹配" }}
        if (-not $postSnap.Meta.SchemeSource.exists -or [int64]$postSnap.Meta.SchemeSource.value -ne 1L) {{
            throw "读回校验失败: Scheme Source 不匹配"
        }}
        if (-not $postSnap.SavedScheme.entry.exists -or ($postSnap.SavedScheme.entry.value -cne $csv)) {{
            throw "读回校验失败: 保存方案条目不匹配"
        }}
        for ($i = 0; $i -lt $CursorMap.Count; $i++) {{
            $rn = $CursorMap[$i].Reg
            $fn = $CursorMap[$i].File
            $expDst = $entries[$i]
            $expMeta = $expectedMap[$fn]
            if (($postSnap.Cursors[$rn] -cne $expDst) -or (-not (Test-Path -LiteralPath $expDst -PathType Leaf))) {{
                throw "读回校验失败: 槽位 $rn 路径或文件不匹配"
            }}
            $writtenBytes = [System.IO.File]::ReadAllBytes($expDst)
            if ([int64]$writtenBytes.Length -ne [int64]$expMeta.Length -or (Get-BytesSha256 $writtenBytes) -cne [string]$expMeta.Sha256) {{
                throw "读回校验失败: 目标文件 $fn 字节校验不一致"
            }}
        }}
    }} catch {{
        $origErr = $_.Exception.Message
        $filesRollbackOk = $true
        foreach ($dstPath in $fileBackups.Keys) {{
            try {{
                $oldBytes = $fileBackups[$dstPath]
                if ($null -eq $oldBytes) {{
                    if (Test-Path -LiteralPath $dstPath) {{ Remove-Item -LiteralPath $dstPath -Force }}
                    if (Test-Path -LiteralPath $dstPath) {{ $filesRollbackOk = $false }}
                }} else {{
                    Write-AtomicBytes $dstPath $oldBytes
                    if (-not (Test-Path -LiteralPath $dstPath)) {{
                        $filesRollbackOk = $false
                    }} elseif ((Get-BytesSha256 ([System.IO.File]::ReadAllBytes($dstPath))) -cne (Get-BytesSha256 $oldBytes)) {{
                        $filesRollbackOk = $false
                    }}
                }}
            }} catch {{
                $filesRollbackOk = $false
            }}
        }}
        if (-not $dstDirExisted -and (Test-Path -LiteralPath $dstDir)) {{
            try {{
                if (@(Get-ChildItem -LiteralPath $dstDir -Force).Count -eq 0) {{
                    Remove-Item -LiteralPath $dstDir -Force
                }}
            }} catch {{}}
        }}
        $regRollbackOk = $false
        try {{
            Restore-CursorRegistrySnapshot $preSnap
            $rbRef = Invoke-RefreshCursors
            $afterRb = Get-CursorRegistrySnapshot -SavedSchemeName $schemeName
            $regRollbackOk = ($rbRef -and (Test-RegistrySnapshotEqual $afterRb $preSnap))
        }} catch {{
            $regRollbackOk = $false
        }}
        $rollbackOk = ($filesRollbackOk -and $regRollbackOk)
        throw "安装失败 ($origErr)；已执行自动回滚 (rollback_ok=$rollbackOk, registry_rollback_ok=$regRollbackOk, files_rollback_ok=$filesRollbackOk)。"
    }}
    Write-Host "安装完成并已生效 / Installed: $schemeName" -ForegroundColor Green
    Write-Host "原方案备份保存在 / Backup saved at: $usedBackup" -ForegroundColor Cyan
}}

function Restore-Cursors {{
    $targetBackup = Resolve-ExistingBackupPath
    if (-not (Test-Path -LiteralPath $targetBackup)) {{
        throw "未找到原鼠标备份文件 (No backup found at): $targetBackup"
    }}
    if (-not (Confirm-Action "确认从 $targetBackup 还原之前的 Windows 鼠标方案吗？")) {{
        Write-Host "已取消还原 / Cancelled." -ForegroundColor Yellow
        return
    }}
    $data = Read-CursorBackup $targetBackup
    $hasMeta = ($data.PSObject.Properties.Name -contains "Meta")
    $prevSnap = Get-CursorRegistrySnapshot
    try {{
        if ($hasMeta) {{
            Restore-CursorRegistrySnapshot $data
            if (-not (Invoke-RefreshCursors)) {{ throw "还原后刷新光标失败" }}
            $after = Get-CursorRegistrySnapshot
            if (-not (Test-RegistrySnapshotEqual $after $data)) {{ throw "还原后读回校验失败" }}
        }} else {{
            foreach ($it in $CursorMap) {{
                Set-CursorRegEntry $ActiveSubKey $it.Reg 2 ([string]$data.Cursors.($it.Reg))
            }}
            Set-CursorRegEntry $ActiveSubKey "" 1 ([string]$data.SchemeName)
            Set-CursorRegEntry $ActiveSubKey "Scheme Source" 4 ([int64]$data.SchemeSource)
            if (-not (Invoke-RefreshCursors)) {{ throw "还原后刷新光标失败" }}
            $after = Get-CursorRegistrySnapshot
            if ($after.SchemeName -cne [string]$data.SchemeName -or [int64]$after.SchemeSource -ne [int64]$data.SchemeSource) {{
                throw "旧版 v1 备份还原后读回校验失败"
            }}
            foreach ($it in $CursorMap) {{
                if ($after.Cursors[$it.Reg] -cne [string]$data.Cursors.($it.Reg)) {{
                    throw "旧版 v1 备份槽位 $($it.Reg) 读回校验失败"
                }}
            }}
        }}
    }} catch {{
        $restoreErr = $_.Exception.Message
        $rbOk = $false
        try {{
            Restore-CursorRegistrySnapshot $prevSnap
            $rbRef = Invoke-RefreshCursors
            $rbAfter = Get-CursorRegistrySnapshot
            $rbOk = ($rbRef -and (Test-RegistrySnapshotEqual $rbAfter $prevSnap))
        }} catch {{
            $rbOk = $false
        }}
        throw "还原失败 ($restoreErr)；已尝试恢复还原前方案 (rollback_ok=$rbOk)。"
    }}
    Write-Host "已成功还原原鼠标方案 / Original cursor scheme restored." -ForegroundColor Green
}}

if ($LoadOnly) {{ return }}
if ($Restore) {{ Restore-Cursors; exit 0 }}
if (-not [string]::IsNullOrWhiteSpace($Scheme)) {{ Install-Scheme $Scheme; exit 0 }}

Write-Host "===========================================================" -ForegroundColor Yellow
Write-Host '  {title_safe} — Windows 完整鼠标主题包 / Cursor Theme Pack' -ForegroundColor Cyan
Write-Host "===========================================================" -ForegroundColor Yellow
Write-Host "  原鼠标备份持久化路径 / Persistent Backup:"
Write-Host "  $BackupFile" -ForegroundColor DarkGray
Write-Host ""
for ($i = 0; $i -lt $Schemes.Count; $i++) {{
    $sc = $Schemes[$i]
    $tag = if ($sc.Id -eq "{default_id}") {{ " [推荐 / Recommended]" }} else {{ "" }}
    Write-Host ("  [{0}] {1}{2}" -f ($i + 1), $sc.Label, $tag)
}}
Write-Host "  [R] 还原之前的系统鼠标 / Restore previous Windows cursors"
Write-Host "  [0] 退出 / Exit"
$ch = (Read-Host "请输入编号或选项 / Enter option").Trim().ToUpper()
if ($ch -eq "0" -or $ch -eq "") {{ exit 0 }}
elseif ($ch -eq "R") {{ Restore-Cursors }}
else {{ Install-Scheme $ch }}
"""

    install_bat = """@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\\installer.ps1" %*
set "CS_EXIT=%ERRORLEVEL%"
echo.
if not "%CS_EXIT%"=="0" (
    echo [Cursor Studio] Installation did not complete. Exit code: %CS_EXIT%
)
pause
exit /b %CS_EXIT%
"""

    restore_bat = """@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\\installer.ps1" -Restore %*
set "CS_EXIT=%ERRORLEVEL%"
echo.
if not "%CS_EXIT%"=="0" (
    echo [Cursor Studio] Restore did not complete. Exit code: %CS_EXIT%
)
pause
exit /b %CS_EXIT%
"""

    schemes_text = "\n".join(menu_lines_readme)
    readme_txt = f"""{display_title} — Windows Cursor Theme Pack (Cursor Studio)
====================================================================

[中文使用说明]
1. 请先将整个压缩包完整解压到任意文件夹（不要在压缩包预览窗口中直接双击脚本）。
2. 双击 Install.bat，按提示选择要安装的鼠标档位并输入 Y 确认即可生效（无需管理员权限）。
3. 首次安装前，安装器会自动将您原来的 Windows 鼠标方案备份到持久化目录：
   %LOCALAPPDATA%\\CursorStudio\\backup_previous_cursors.json
   即使之后删除本解压目录，依然可以通过 Restore.bat 或 Cursor Studio 恢复原鼠标。
4. 恢复原鼠标：双击 Restore.bat 并输入 Y 确认（或运行 `cursor-studio restore --confirm-system`）。
5. 注意：各方案子目录内的 Install.inf 属于传统 Windows INF 安装方式，需要管理员权限，且不会自动备份或回滚；普通用户请优先使用根目录的 Install.bat。

[English Quick Guide]
1. Extract the entire ZIP archive to a normal folder first (do not run scripts from inside a ZIP preview).
2. Double-click Install.bat, choose one of the included presets, and type Y to confirm (no administrator rights required).
3. Before modifying HKCU\\Control Panel\\Cursors, the installer saves your original Windows cursor settings to:
   %LOCALAPPDATA%\\CursorStudio\\backup_previous_cursors.json
   Repeat installs never overwrite your original backup, and deleting this extracted folder will NOT delete your backup.
4. To restore your previous cursors, double-click Restore.bat and confirm with Y (or run `cursor-studio restore --confirm-system`).
5. Note: Legacy Install.inf files inside cursors/<scheme>/ require Administrator approval and do NOT provide automatic backup or rollback. Use Install.bat instead.

[Included Verified Schemes / 包含的已校验方案]
{schemes_text}

[Integrity / 文件校验]
All .ani cursor files are verified by SHA-256 and RIFF/ACON structure before installation.
See SHA256SUMS in this folder for full checksums.
"""

    return {
        "scripts/installer.ps1": ps1.encode("utf-8-sig"),
        "Install.bat": install_bat.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"),
        "Restore.bat": restore_bat.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"),
        "README.txt": readme_txt.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"),
    }


def _atomic_write_artifact(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def bundle_preset_zip(preset_dir: Path, zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = zip_path.parent / f".{zip_path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
            root_name = preset_dir.name
            for file_p in sorted(preset_dir.iterdir()):
                if file_p.is_file() and (file_p.name == "Install.inf" or file_p.suffix == ".ani"):
                    zf.write(file_p, arcname=f"{root_name}/{file_p.name}")
        os.replace(tmp, zip_path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return zip_path
