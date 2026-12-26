# Frequently Asked Questions (FAQ) / 常见问题解答

## General / 通用问题

### Do I need an AI API key or paid subscription? / 需要购买 API Key 吗？
**EN:** No. The default `manual` mode is 100% offline and requires zero API keys. You can either use **1-Image Offline Quick Mode**, import your own 17 stickers, or copy bilingual prompt cards into any AI chat/image app you already use.
**ZH:** 不需要。默认 `manual` 模式 100% 本地离线，无需任何 API Key。你可以直接用「单图离线快速模式」、导入已有 17 张表情图，或把中英文提示词复制到你手头已有的任意 AI 工具中使用。

### Do I need Python, Node.js, or a dedicated GPU? / 需要安装 Python、Node.js 或独立显卡吗？
**EN:** Everyday Windows users can download the **Windows Portable Edition** (`CursorStudio.exe`) which requires zero Python, zero Node.js, zero GPU, and zero admin rights. Developers installing via Python need only Python 3.10+ (`Pillow` and `NumPy`) — still zero Node.js and zero GPU.
**ZH:** Windows 普通用户直接使用免安装便携版（`CursorStudio.exe`）即可，无需 Python、Node.js、独立显卡和管理员权限。开发者使用 Python 版本也只需要 Python 3.10+、`Pillow` 和 `NumPy`，同样不依赖 Node.js 和独立显卡。

### Does Cursor Studio upload my images to the cloud? / 软件会自动上传我的图片吗？
**EN:** Never by default. In `manual` mode, zero network connections are made. External uploads occur only if you explicitly enable and confirm an optional adapter under Advanced Settings (`--confirm-paid` for paid APIs, `--confirm-upload` for remote image transfers, including to paid providers). See [PRIVACY.md](../PRIVACY.md).
**ZH:** 默认绝不上传。在 `manual` 模式下软件不发起任何外部网络连接；只有在高级设置中明确启用并手动确认付费接口或远程 ComfyUI 时才会传输。详见 [PRIVACY.md](../PRIVACY.md)。

### Does Cursor Studio import official Live2D `.moc3` models? / 支持导入官方 Live2D 模型吗？
**EN:** No. Cursor Studio uses a built-in **2D procedural character animation (Live2D-style)** engine operating directly on transparent PNG character sprites (breathing, head tilt, hair sway, eye blinks, particles, and optional B-frames). No Live2D SDK or `.moc3` model is required or imported.
**ZH:** 不支持。Cursor Studio 内置的是基于透明 PNG 角色图的**二维程序化角色动画（Live2D-style 风格）**引擎，自动实现呼吸、歪头、发丝摆动、眨眼、粒子和可选 B 帧，无需任何 Live2D SDK 或 `.moc3` 工程文件。

## Creation & Quality / 制作与效果

### Why did an export button become disabled or show "Rebuild Needed"? / 为什么导出按钮变灰或提示需要重新生成？
**EN:** Cursor Studio tracks cryptographic revision fingerprints across all stages. When you rework a single sprite, edit eye markers, change FPS, or upgrade to a newer animation engine version, affected downstream previews and packages are marked stale so you never accidentally download outdated or mismatched files. Click **Incremental Rebuild** and approve the updated review step to re-enable formal export.
**ZH:** Cursor Studio 为每个阶段记录版本指纹。当你单态返修、修改眼部标注、调整帧率或跨版本升级动画引擎后，受影响的下游预览和光标包会被标记为过期，防止误下载旧版本成品。按提示点击「增量重渲」并重新确认对应门禁即可恢复正式下载。

### Why does a state say "No eyes detected" or "Closed-eye ref rejected"? / 为什么提示未检测到眼部或闭眼参考图被回退？
**EN:** Some stylized characters (side profiles, shaded visors, very tiny eyes) cannot be auto-detected reliably, and a closed-eye reference (`raw/blink_Normal.png`) is only blended if its silhouette matches the open sprite (`IoU >= 0.80`) to avoid ghosting. Click the state chip in Step 4's **Eye Marker Editor**, place the Left and Right eye markers directly on the canvas, and save.
**ZH:** 部分风格化立绘（如侧脸、深色护目镜、极小眼睛）可能无法自动识别；此外闭眼参考图必须与原立绘轮廓吻合（`IoU >= 0.80`）才会被启用，避免出现重影。只需在「第 4 步 · 眼部坐标标注器」点击该形态标签，在画布上点选左眼和右眼保存即可。

## Installation & Restore / 安装与还原

### Where is my Windows original cursor backup stored? / Windows 原鼠标备份存在哪里？删掉解压文件夹还能还原吗？
**EN:** In the One-Click Complete Windows Cursor Theme Pack (`Install.bat` / `Restore.bat`), your original Windows cursor settings are persisted to `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`. Deleting the extracted theme pack folder does **not** erase your backup, and repeat installs never overwrite your initial backup.
**ZH:** 使用完整主题包的 `Install.bat` 安装时，系统原鼠标配置会持久化备份至 `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`。即使删掉解压目录，备份依然保留，且重复安装不会静默覆盖最初的原鼠标备份。

### Why is `Install.inf` not recommended for everyday Windows users? / 为什么不建议普通用户右键安装 `Install.inf`？
**EN:** Windows INF installation copies files into `%SystemRoot%\Cursors` (requiring Administrator approval) and does **not** create an automatic backup or perform rollback on errors. Always prefer `Install.bat` (zero-admin, SHA-256 preflight, persistent backup, atomic rollback).
**ZH:** 传统 `Install.inf` 会写入系统目录并需要管理员权限，且不会自动备份原鼠标，出错也无法自动回滚。普通用户请优先使用根目录的 `Install.bat`。
