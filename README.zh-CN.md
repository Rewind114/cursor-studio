<p align="center">
  <img src="docs/assets/banner.png" alt="Cursor Studio 横幅" width="100%" />
</p>

<h1 align="center">Cursor Studio</h1>

<p align="center">
  <strong>让你喜欢的角色，成为陪伴你的动态鼠标。</strong><br/>
  只需一张图片，即可制作属于自己的 17 态动态鼠标主题与透明表情包。<br/>
  默认完全离线、开源免费，并兼容你手头已有的任意 AI 工具。
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md"><strong>简体中文</strong></a> ·
  <a href="docs/WORKFLOW.md">五步创作流程</a> ·
  <a href="docs/INSTALL_WINDOWS.md">Windows 安装说明</a> ·
  <a href="docs/INSTALL_MACOS.md">macOS 导入说明</a> ·
  <a href="docs/FAQ.md">常见问题</a>
</p>

<p align="center">
  <code>当前版本: 1.0.0rc9</code> ·
  <code>Python 3.10 – 3.13</code> ·
  <code>开源协议: MIT</code> ·
  <code>Windows (.ani) & macOS (.cape)</code> ·
  <code>零 Node.js · 零 API Key</code>
</p>

---

## 效果预览

<p align="center">
  <img src="docs/assets/demo.gif" alt="动态鼠标模拟预览" width="640" />
  <br/>
  <sub><em>以上为本地模拟画布中播放的 Cursor Studio 真实 24 帧渲染成品（未修改本机系统鼠标）。</em></sub>
</p>

### 一张参考图 → 完整鼠标主题与透明表情包

<p align="center">
  <img src="docs/assets/before-after.png" alt="原图与成品对比" width="100%" />
</p>

### 全套 17 态鼠标指针展示

<p align="center">
  <img src="docs/assets/cursor-showcase.png" alt="17 态鼠标指针展示" width="100%" />
</p>

<details>
<summary>展开查看：17 态透明表情包、A–E 五档比例对比、浅色/深色背景效果对比</summary>

<p align="center">
  <img src="docs/assets/sticker-showcase.png" alt="17 态透明表情包" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/size-comparison.png" alt="A–E 五档比例对比" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/background-comparison.png" alt="浅色深色背景对比" width="100%" />
</p>

</details>

---

## 核心理念：用户有什么 AI，就使用什么 AI

Cursor Studio **不绑定特定 AI 平台，不强制购买 API Key，不要求安装 Node.js，也不需要独立显卡**：

- **默认 100% 离线（`manual` 模式）**：自动抠图、24 帧二维程序化角色动画（Live2D-style）、眨眼检测、`.ani` / `.cape` 打包以及透明表情包导出全部在本地 CPU 完成。
- **四种创作方式，新手与进阶用户皆宜**：

| 创作方式 | 需要准备什么 | 需要 AI / API Key 吗？ | 完全离线？ | 适合人群 |
|---|---|---|---|---|
| **1. 一张图片快速制作** | 1 张清晰角色图 | 不需要 | 100% 离线 | 想在几分钟内直接获得完整动态鼠标的新手 |
| **2. 使用任意 AI 精细制作** | 1 张参考图 + 你常用的任意 AI（ChatGPT / Gemini / Claude / 即梦 / 豆包 / Midjourney / ComfyUI 或手绘） | 零 API Key（按界面语言复制提示词或下载任务包 ZIP） | 本地处理 100% 离线 | 追求 17 种完全不同专属姿势的高品质创作者 |
| **3. 导入已有 17 态素材** | 17 张现成角色贴纸/表情图 | 不需要 | 100% 离线 | 已有手绘或成套表情包的画师与玩家 |
| **4. 使用示例体验** | 无需任何素材（内置 3 个原创示例角色） | 不需要 | 100% 离线 | 第一次打开软件想立刻体验全流程的用户 |

---

## 核心功能一览

- **完整 17 态鼠标指针**：普通选择、帮助、后台运行、忙碌、精确、文本、手写、不可用、四向调整、移动、候选、链接、位置、人员选择全部覆盖。
- **24 帧二维程序化角色动画（Live2D-style）**：自然呼吸、歪头、随风发丝摆动、专属粒子特效、可选动作增强 B 帧，以及双通道眨眼检测 + 画布手动眼部标注器。
- **Windows & macOS 双平台交付**：
  - **Windows**：7 档分辨率（`32/48/64/80/96/128/256px`）PNG-in-CUR `.ani`，使用 `cuRs` 嵌套块规避 Windows `LoadAniIcon` 64KB 偏移限制，并支持**一键下载完整 Windows 鼠标主题包 ZIP**（含 `Install.bat`、`Restore.bat`、`Preview.png`、`SHA256SUMS`，自动持久化备份与失败自动回滚）。
  - **macOS**：完整 44-ID HiDPI `.cape` 主题文件，可直接导入免费开源工具 Mousecape。
- **A–E 五档大小比例 + 可选纯指针版**：自由平衡角色可见度与点击精准度。
- **独立透明表情包**：一键导出经过完整性与版本新鲜度校验的 17 张透明 PNG 与 17 张 24 帧透明 GIF。
- **四道人工确认门禁 + 增量缓存**：支持单态返修、状态回退、断点续传、过期成品阻断，避免导出半成品或旧版本。
- **中英文双语界面**：工作台右上角一键切换简体中文 / English，且绝不改变项目数据与版本指纹。

---

## Web 工作台实机截图

<p align="center">
  <img src="docs/assets/screenshots/workbench-home.png" alt="Cursor Studio Web 工作台首页" width="100%" />
</p>

<details>
<summary>查看更多界面截图（眼部标注器、热点预览与一键导出）</summary>

<p align="center">
  <img src="docs/assets/screenshots/workbench-eye-editor.png" alt="眼部坐标标注器" width="100%" />
</p>
<p align="center">
  <img src="docs/assets/screenshots/workbench-export.png" alt="热点预览与一键导出" width="100%" />
</p>

</details>

---

## 快速开始

打开工作台后，**选图或粘贴图片 → 开始制作**。也可以点选三个示例中的一个试做，或从顶部打开旧作品。选图后再填写作品信息，更多选项默认收起。依次检查设计、试做和静态预览。只需要静态版可以直接打包。需要动画时先生成并确认动画。下载不会更改系统设置。

旧项目首次使用 RC7 时，如提示动画过期，请重新生成并确认一次。

### 方式一：Windows 免安装便携版（普通用户强烈推荐）

无需安装 Python、Node.js、Git，也无需管理员权限：

1. 下载发行包 `Cursor-Studio-v1.0.0rc9-Windows-x64.zip`。
2. **先完整解压**到任意文件夹（支持中文路径和带空格的路径）。
3. 双击 **`CursorStudio.exe`**，程序会自动启动本地工作台并打开浏览器。
4. 使用完毕后，点击网页右上角 **「退出」**（或在控制台窗口按 `Ctrl+C`）即可安全关闭。
5. 您的作品默认保存在独立目录 `%LOCALAPPDATA%\CursorStudio\projects`，日后替换或升级便携版软件时不会覆盖您的已有作品。

### 方式二：Python 安装（Windows / macOS / Linux）

需要 **Python 3.10 – 3.13**：

```bash
# 从源码目录或 wheel 安装
pip install .

# 启动本地零 Node.js 双语 Web 工作台（http://127.0.0.1:7860）
cursor-studio ui
```

### 方式三：开发者源码安装

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -e ".[dev]"
pytest -q
cursor-studio demo --name my_demo
```

---

## 平台支持与当前验证状态

| 目标平台 | 文件生成与二进制结构验证 | 真实操作系统安装实机验证 |
|---|---|---|
| **Windows 10 / 11（`.ani`、`Install.bat`、`Restore.bat`）** | 已在本地完成全帧 PNG CRC32、`dwImageOffset < 65536`、Win32 `LoadCursorFromFileW` + `GetIconInfo` 内存热点校验、PowerShell 语法与模拟注册表回滚测试 | **待项目所有者授权后在隔离 Windows 环境执行真机安装恢复验收** |
| **macOS（Mousecape `.cape`）** | 已在本地完成 44 个 Apple 光标 ID、`bplist00` 结构及全部 HiDPI 精灵条 PNG 校验 | **待 macOS 真机 Mousecape 导入与视觉验收** |
| **Linux** | 支持运行核心引擎、CLI、Web 工作台及生成双平台主题包 | V1.0 暂未包含原生 Linux XCursor 导出（见 [ROADMAP.md](ROADMAP.md)） |

---

## 隐私与安全承诺

- **默认绝不自动上传图片**：默认 `manual` 模式不连接外部服务器、不产生任何 API 费用。
- **零遥测、零静默更新**：不收集用户使用数据，不静默联网。
- **本地工作台防跨站保护**：默认仅监听 `127.0.0.1`，启用 `Host`、`Origin`/`Referer` 及会话令牌（`X-Cursor-Studio-Token`）防护。
- **系统修改必须明确确认**：应用或还原 Windows 鼠标前均需用户明确确认，并执行 SHA-256 文件完整性预检、持久化备份与失败自动回滚。

详见 [PRIVACY.md](PRIVACY.md) 与 [SECURITY.md](SECURITY.md)。

---

## 详细文档导航

- [English README (README.md)](README.md)
- [五步工作流与提示词任务包指南](docs/WORKFLOW.md)
- [Windows 安装、备份与恢复指南](docs/INSTALL_WINDOWS.md)
- [macOS Mousecape 导入指南](docs/INSTALL_MACOS.md)
- [常见问题解答 (FAQ)](docs/FAQ.md)
- [故障排查与常见错误](docs/TROUBLESHOOTING.md)
- [系统架构说明](docs/ARCHITECTURE.md)
- [光标格式技术规范（`.ani` & `.cape`）](docs/FORMAT_SPECS.md)
- [贡献指南](CONTRIBUTING.md) · [开发路线图](ROADMAP.md) · [更新日志](CHANGELOG.md)

## 高级可选 AI 适配器

如需连接 AI，请查看 [.env.example](.env.example) 和 [隐私说明](PRIVACY.md)。向远程服务器发送参考图需单独授权 `--confirm-upload`，付费请求另需 `--confirm-paid`。网页仅提供离线工作流，可选适配器请使用命令行。

## 开源协议与素材声明

- 源代码与内置原创示例素材采用 [MIT 协议](LICENSE)（用户自有角色与第三方素材版权说明见 [ASSETS_LICENSE.md](ASSETS_LICENSE.md)）。
- 第三方开源组件与便携版随包组件声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
