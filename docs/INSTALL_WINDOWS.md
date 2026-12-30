# Windows Installation, Backup & Recovery Guide / Windows 安装、备份与恢复指南

## 中文操作

1. 在「下载」选择 Windows 和静态版或动态版，默认尺寸为 C。点击「生成下载包」，完成后下载 Windows 主题包。只查看效果时，到这里即可。
2. 完整解压，先查看 `Preview.png` 和 `README.txt`。只有本人决定更改系统指针时才运行 `Install.bat`，选择方案并确认。保留解压目录和原始备份。
3. 需要还原时运行同一主题包的 `Restore.bat` 并确认。若读回校验或回滚失败，请保留备份，停止重复安装，参阅下方手动恢复说明。当前只完成了隔离模拟，实体机安装和恢复尚待验证。
4. 如果要使用 Windows 默认样式，在「鼠标属性 → 指针 → 方案」选择「Windows 默认」并应用。恢复安装前自定义方案仍需原有备份。

使用本地示例包时，先解压 `Cursor-Studio-v1.0.0rc20-Demo-Themes.zip`，再完整解压 `Windows_Theme_Packs/` 中选中的主题 ZIP。请保留所有子文件夹。

> **Verification Note:** All `.ani` binary structures, Win32 in-memory cursor loads (`LoadCursorFromFileW` + `GetIconInfo`), PowerShell syntax/AST checks, and mock-registry transactional rollback paths have been verified locally. Full real-machine Windows install/restore sign-off is tracked separately pending explicit system authorization.

## 1. Recommended Way: One-Click Complete Windows Cursor Theme Pack (Zero-Admin)

Build a Windows package in **Step 5** of the workbench, then download the complete Windows theme. The equivalent export command after packaging is `cursor-studio export-pack <project>`. In the optional Demo Themes archive, extract the outer ZIP and then one ZIP from `Windows_Theme_Packs/`.

Inside the ZIP you will find:

```text
MyCharacter_Cursor_Pack/
├── Install.bat           # Double-click to install (zero-admin)
├── Restore.bat           # Double-click to revert to your previous cursors
├── README.txt            # Bilingual quick instructions
├── Preview.png           # Visual preview sheet
├── SHA256SUMS            # Cryptographic checksums for all files
├── scripts/
│   └── installer.ps1     # Transactional PowerShell installer
└── cursors/
    ├── Animated_C/       # Verified 17 .ani + Install.inf
    ├── Static_C/         # (Included if packaged and fresh)
    └── PointerOnly/      # (Optional pointer-only pack)
```

### How to Install
1. **Extract the entire ZIP archive first** (right-click → Extract All). Do not run `Install.bat` directly inside a ZIP preview window.
2. Double-click **`Install.bat`**.
3. Pick one of the verified schemes listed in the menu (e.g. `1` for `Animated C`) and type **`Y`** when prompted to confirm modifying `HKCU\Control Panel\Cursors`.
4. Before changing anything, the installer:
   - Checks every `.ani` file's byte length, embedded SHA-256 digest, and RIFF/ACON header integrity.
   - Saves a v2 metadata backup of your original Windows cursor settings to:
     `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`
   - Installs cursor files into `%LOCALAPPDATA%\Microsoft\Windows\Cursors\<Scheme>\` (no admin rights required) and verifies read-back after refreshing system cursors.
   - Automatically rolls back files and registry entries if any write or read-back check fails.

### How to Restore Your Previous Windows Cursors
- **Option A (Theme Pack):** Double-click **`Restore.bat`** inside the extracted folder and type **`Y`** to confirm.
- **Option B (CLI):** Run `cursor-studio restore --confirm-system`.
- **Option C (Web Workbench):** Open Step 5 → click **Restore Previous Windows Cursors** and confirm.
- **Option D (Windows Settings):** Open *Settings → Bluetooth & devices → Mouse → Additional mouse settings → Pointers* and choose **Windows Default (system scheme)**.

Because the backup is saved in `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`, **deleting the extracted theme folder will not erase your backup**, and installing another preset later will **not** overwrite your original pre-install backup.

## 2. Legacy `Install.inf` (Advanced / Not Recommended)

Each `cursors/<Scheme>/` folder also includes a classic `Install.inf` for Windows Control Panel compatibility.
- **Requires Administrator approval** (writes to `%SystemRoot%\Cursors` and `HKLM\...\Runonce`).
- **Does NOT create an automatic backup** and **does NOT perform automatic rollback**.
- Everyday users should always use `Install.bat` instead.

## 3. Optional Experimental `SoftCursor` (Windows HDR / MPO Only)

- **OFF by default.** Keep it off unless Windows HDR causes hardware cursors to look washed out.
- Enabling it sets `SPI_SETMOUSETRAILS = -1` (after backing up the original value) and requires explicit confirmation.
- You can revert anytime via `cursor-studio softcursor --restore --confirm-system` or the Step 5 toggle.
