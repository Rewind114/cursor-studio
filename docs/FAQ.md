# Frequently Asked Questions (FAQ) / 常见问题解答

## General / 通用问题

### Do I need an AI API key or paid subscription? / 需要购买 API Key 吗？
**EN:** No. The default `manual` mode is 100% offline and requires zero API keys. You can either use **1-Image Offline Quick Mode**, import your own 17 stickers, or copy bilingual prompt cards into any AI chat/image app you already use.
**ZH:** 不需要。默认 `manual` 模式 100% 本地离线，无需任何 API Key。你可以直接用「单图离线快速模式」、导入已有 17 张表情图，或把中英文提示词复制到你手头已有的任意 AI 工具中使用。

### Do I need Python, Node.js, or a dedicated GPU? / 需要安装 Python、Node.js 或独立显卡吗？
**EN:** Everyday Windows users can download the **Windows Portable Edition** (`CursorStudio.exe`) which requires zero Python, zero Node.js, zero GPU, and zero admin rights. Developers installing via Python need only Python 3.10+ (`Pillow` and `NumPy`) — still zero Node.js and zero GPU.
**ZH:** Windows 普通用户直接使用免安装便携版（`CursorStudio.exe`）即可，无需 Python、Node.js、独立显卡和管理员权限。开发者使用 Python 版本也只需要 Python 3.10+、`Pillow` 和 `NumPy`，同样不依赖 Node.js 和独立显卡。

### Does Cursor Studio upload my images to the cloud? / 软件会自动上传我的图片吗？
The browser talks to the local workbench. The default `manual` workflow keeps your art on your computer. Optional CLI adapters require `--confirm-upload` to send images remotely and separately `--confirm-paid` for billable calls. See [Privacy](../PRIVACY.md).

浏览器连接本机工作台，默认 `manual` 模式不会把作品发到外部服务。命令行可选接口远程传图需 `--confirm-upload`，付费调用还需 `--confirm-paid`。详见[隐私说明](../PRIVACY.md)。

### Does Cursor Studio import official Live2D `.moc3` models? / 支持导入官方 Live2D 模型吗？
**EN:** No. Cursor Studio uses a built-in **2D procedural character animation (Live2D-style)** engine operating directly on transparent PNG character sprites (breathing, head tilt, hair sway, eye blinks, particles, and optional B-frames). No Live2D SDK or `.moc3` model is required or imported.
**ZH:** 不支持。Cursor Studio 内置的是基于透明 PNG 角色图的**二维程序化角色动画（Live2D-style 风格）**引擎，自动实现呼吸、歪头、发丝摆动、眨眼、粒子和可选 B 帧，无需任何 Live2D SDK 或 `.moc3` 工程文件。

## Creation & Quality / 制作与效果

### Which ZIP should I keep? / 哪个压缩包用来保存作品？

Choose **My projects → Backup** for editable artwork and settings. Keep it private. A copy or import needs a new folder name and fresh reviews. Keep the original folder for the complete project history. A gallery is for viewing, a task pack contains prompts and references, and a theme pack is for installation.

在「我的作品」选择「导出备份」，私下保存素材和编辑设置。复制或导入时使用新文件夹名，并重新检查确认。完整历史请另存整个原目录。展板用于预览，任务包带有提示词和参考图，主题包用于安装。

### Can I transfer adjustments between states? / 可以把标记复制到其他姿势吗？

Open the character controls, place landmarks, then preview copying them to similar poses. Only the points transfer. Paint masks separately for each pose. A lock excludes a state from motion batch edits. Save and build before leaving the project.

在「调整人物动作」中拖动标记，再点「复制到相似姿势」核对预览。此操作只复制标记点，笔刷区域要逐态绘制。勾选「不参与批量调整」后可以跳过该状态。离开作品前请保存并生成。

### Why did an export button become disabled or show "Rebuild Needed"? / 为什么导出按钮变灰或提示需要重新生成？
Changes to artwork, layout, motion or rendering can make older previews and packages obsolete. Rebuild the first affected preview, review and approve it, then rebuild the later steps you need.

返修图片、调整布局或动作、升级渲染引擎都可能使旧预览和成品过期。先从页面提示的最早步骤重新生成并确认，再重建后续需要的内容。

### Why does a state say "Eyes are hard to detect here — keeping original expression"? / 为什么提示「这张图的眼睛不太容易识别，已保留原表情」？
Already-closed smiles, winks, heavy bangs, glasses, magnifying lenses, side profiles, or very tiny eyes automatically trigger RC15's safe protection mode so Cursor Studio never paints fake ovals or erases bangs. You can click **Adjust Manually** to drag the eye circles, click **✨ Make Blinking Natural** to import an AI-edited closed-eye image (local eye-only fusion), or choose **Keep Original**.

原画本身已经闭眼、单眼眨眼、被刘海/眼镜/放大镜遮挡、侧脸或眼睛过小时，RC15 会自动启用安全保护模式并保留原表情，避免强行覆盖刘海或画错眼睛。你可以点击「手动调整」拖动眼位、点击「✨ 让眨眼更自然」导入外部 AI 生成的闭眼图做局部融合，或直接保持原表情。

## Installation & Restore / 安装与还原

### Where is my Windows original cursor backup stored? / Windows 原鼠标备份存在哪里？删掉解压文件夹还能还原吗？
**EN:** In the One-Click Complete Windows Cursor Theme Pack (`Install.bat` / `Restore.bat`), your original Windows cursor settings are persisted to `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`. Deleting the extracted theme pack folder does **not** erase your backup, and repeat installs never overwrite your initial backup.
**ZH:** 使用完整主题包的 `Install.bat` 安装时，系统原鼠标配置会持久化备份至 `%LOCALAPPDATA%\CursorStudio\backup_previous_cursors.json`。即使删掉解压目录，备份依然保留，且重复安装不会静默覆盖最初的原鼠标备份。

### Why is `Install.inf` not recommended for everyday Windows users? / 为什么不建议普通用户右键安装 `Install.inf`？
**EN:** Windows INF installation copies files into `%SystemRoot%\Cursors` (requiring Administrator approval) and does **not** create an automatic backup or perform rollback on errors. Always prefer `Install.bat` (zero-admin, SHA-256 preflight, persistent backup, atomic rollback).
**ZH:** 传统 `Install.inf` 会写入系统目录并需要管理员权限，且不会自动备份原鼠标，出错也无法自动回滚。普通用户请优先使用根目录的 `Install.bat`。
