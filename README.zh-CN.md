[English](README.md) · [五步制作指南](docs/WORKFLOW.md) · [Windows](docs/INSTALL_WINDOWS.md) · [macOS](docs/INSTALL_MACOS.md) · [常见问题](docs/FAQ.md)

![Cursor Studio](docs/assets/banner.png)

# Cursor Studio

用一张角色图，做一套 Windows 动态鼠标、macOS Mousecape 主题和透明表情包。普通指针可以轻轻眨眼，帮助指针冒出问号，忙碌时角色慌张地左右张望。哪一张不满意，就单独调整那一张。

**1.0.0rc20 是候选版。** 默认的 `manual` 模式免费，在本机 CPU 上完成制作。无需账号、API Key、Node.js 或独立显卡。工作台在本机浏览器里打开，选图、预览和导出都不会自动把作品发到外部服务。

## 先试试成品

从 Releases 下载 Windows 免安装版，完整解压并打开 `CursorStudio.exe`。在首页「成品展览」里预览月光兔的 17 个动态指针，点击平台名称下载，或用「调整单图」更换某一个动作。保存会创建副本，原版保持不变。下载不会自动安装。

## 用自己的角色制作

上传参考图，在你常用的绘图工具中画好两张试稿，再分批导入其余动作。也可以直接导入 17 张透明人物图。工作台提供 20 种指针风格和 51 套动作。动作与道具复杂时，可为一个动作导入 2–12 张对齐的透明 PNG，或一张 4×2 拼图。

标准补间离线可用。公开便携版不含模型权重。使用可选 RIFE 时，请从 Python 环境运行，安装 `onnxruntime`，将模型放在应用状态目录的 `models` 文件夹中，重启并在导入前选择 RIFE。使用前请核实模型授权。

[rife422lite_fp32.onnx](https://huggingface.co/square-zero-labs/rife-onnx/tree/3e37ca8a1cece12c13111d66533f11d569d231a7) · SHA256 `a87479275b07bd529fcfcd3b7229f4b0504e1ea8b56b68698c00e44e82b56e1b`

![模拟桌面上播放的晴空小狐动态指针](docs/assets/demo.gif)

上图使用模拟桌面和 Cursor Studio 实际渲染的 24 帧动画。

## 启动工作台

**Windows x64 免安装版**　从本轮候选文件中取出 `Cursor-Studio-v1.0.0rc20-Windows-x64.zip`，**完整解压**到新文件夹。保留 `runtime/` 和 `showcase/` 文件夹，双击旁边的 `CursorStudio.exe`。用完在工作台里点「退出」。作品默认单独保存在 `%LOCALAPPDATA%\CursorStudio\projects`。

**Python 3.10 及以上版本**　在已激活的虚拟环境中进入候选 wheel 所在目录，安装并启动。

```bash
python -m pip install ./cursor_studio-1.0.0rc20-py3-none-any.whl
python -m cursor_studio ui
```

从源码安装时，在仓库根目录用 `python -m pip install .` 替换第一条命令即可。首次安装可能需要联网下载 Pillow 和 NumPy。开发环境配置见[贡献指南](CONTRIBUTING.md)。

## 制作第一套主题

1. **选图**。选取或粘贴一张主体清楚、背景简单的角色图，选择单图制作并起一个新名字。想先看看效果，也可以直接选内置示例。
2. **试做**。核对配色与指针样式，满意后确认设计。查看普通、忙碌两个状态缩到 48 和 64 像素时的轮廓和表情，再确认试做。
3. **检查静态版**。切换浅色和深色背景，逐张看完 17 个状态，必要时只替换有问题的一张。确认后可直接导出静态主题，或继续做动画。
4. **调整动画**。选动作，暂停并逐帧检查眨眼。需要时展开「调整人物动作」，拖动标记或用画笔保护道具。保存并生成后，检查并确认动画。
5. **打包**。先看热点，也就是实际点击的位置。首次建议选 **C 档**，勾选目标平台，点「生成下载包」。预览和下载都不会改变系统鼠标。

![工作台首页与内置示例](docs/assets/screenshots/workbench-home.png)

<details>
<summary>查看动画编辑器和导出界面</summary>

![角色动作与眼睛位置调整](docs/assets/screenshots/workbench-eye-editor.png)
![热点检查与主题下载](docs/assets/screenshots/workbench-export.png)

</details>

## 怎么准备素材

| 手头的素材 | 可以怎么做 |
|---|---|
| 一张角色图 | 在本机抠图，生成姿态变化和循环动画。需要露出被遮挡的手或翻开的书页时，请另备动作图。 |
| 手绘或 AI 绘制的动作图 | 按界面语言复制提示词或下载任务包。先导入双张试做图，再分批导入剩下的动作拼图。 |
| 已有 17 张表情图 | 整组导入，建议从 `01_Normal.png` 到 `17_Person.png` 依次编号。 |
| 想先体验 | 五个原创示例包括晴空小狐、星尘小机、青岚小灵、水墨雀和像素兔。月光兔成品可单独下载 `Cursor-Studio-v1.0.0rc20-Demo-Themes.zip`。 |

动作引擎会根据画面特征估计人物各部位。小眼睛、非常规姿势、手和道具重叠时可能识别有误，可以手动校正或关闭眨眼。批量调整前可以预览差异，也能让满意的状态不参与调整。

![五个原创角色的原图、指针及透明表情对比](docs/assets/before-after.png)

<details>
<summary>查看全套 17 态、透明表情包、五档比例与深浅底色对比</summary>

![全套 17 态](docs/assets/cursor-showcase.png)
![透明表情包](docs/assets/sticker-showcase.png)
![A 到 E 档的指针逐渐变大](docs/assets/size-comparison.png)
![浅色和深色背景](docs/assets/background-comparison.png)

</details>

## 使用、分享和还原

- **Windows**　每套方案包含 17 个 `.ani` 文件，每个文件有七档分辨率。完整解压主题 ZIP，先看 `Preview.png` 和 `README.txt`。决定更改系统指针后再运行 `Install.bat` 并确认。要恢复备份中的原方案，运行 `Restore.bat` 并确认。想回到系统默认样式，可在「鼠标属性 → 指针」选择「Windows 默认」。详见 [Windows 安装与还原](docs/INSTALL_WINDOWS.md)。
- **macOS**　用 [Mousecape](https://github.com/alexzielenski/Mousecape) 导入 `.cape` 文件，选择 **Apply** 应用。通过 **Capes → Restore** 恢复默认指针。主题会将 15 种状态映射到 44 个 Apple 光标标识。详见 [macOS 导入说明](docs/INSTALL_MACOS.md)。
- **表情包和展板**　可以单独下载透明 PNG 或循环 GIF。点「下载离线展板」，完整解压后打开 `index.html` 即可分享预览。动画在卡片和特写里播放，浏览器悬停时显示静态指针。Linux 可制作上述文件，目前没有原生 XCursor 导出。

本候选版支持文件校验和 Windows 进程内加载检查。Windows 真机应用与还原、Mac 真机导入与播放仍待验证。

## 保存作品和升级

「我的作品」支持搜索、收藏、重命名、复制和备份。作品备份包含素材和编辑设置，导入时会创建新作品，需要重新检查并确认。想保留完整制作记录，请另存整个原作品目录。

**从 RC9 或更早版本升级**　先退出旧工作台，备份作品目录，优先打开副本。按提示重新生成并检查过期的静态预览和动画，然后重新打包。详见[旧作品升级步骤](docs/WORKFLOW.md#upgrade)。

## 隐私与项目资料

是否把提示词或任务包发给其他服务由你决定。任务包可能包含参考图，第三方服务可能收费。可选命令行接口向远程发送图片需 `--confirm-upload`，付费调用另需 `--confirm-paid`。详见[隐私说明](PRIVACY.md)、[安全策略](SECURITY.md)和[配置示例](.env.example)。

- [故障排查](docs/TROUBLESHOOTING.md) · [架构说明](docs/ARCHITECTURE.md) · [文件格式](docs/FORMAT_SPECS.md)
- [更新日志](CHANGELOG.md) · [路线图](ROADMAP.md) · [行为准则](CODE_OF_CONDUCT.md)
- [MIT 协议](LICENSE) · [原创示例与用户素材权利](ASSETS_LICENSE.md) · [第三方组件声明](THIRD_PARTY_NOTICES.md)

### 指针美术与眼部动画工作台

- **可视化指针样式库（20 款风格）**　在第一步点「更换样式」，可按推荐、可爱、魔法、自然、幻想、科技、极简、全部浏览 20 套风格，实时切换浅/深底色、32–128px 尺寸以及与当前角色的组合效果；展开高级自定义可自由搭配 23 种纹样、7 种材质与热点锁定微动效。
- **分层眼部动画与原画保护**　人偶模式与普通模式统一先在静态坐标中完成眼睑开合与视线运动，再做身体网格变形，保留原画刘海、眉毛与前景道具；原画已闭眼、单眼眨眼或被遮挡时自动保留原表情，绝不硬画假眼或覆盖刘海。
- **让眨眼更自然（可选 AI 闭眼关键图）**　在第四步点「✨ 让眨眼更自然」，可复制精准局部编辑提示词或下载原图+眼部遮罩+4×放大图 ZIP 交给任意 AI 生成闭眼/半闭眼图，导入后自动对齐轮廓、拦截非眼部漂移并仅融合眼部局部变化。

### 完整人物抠图与动效细节

带模型的 Windows 便携版导入插画后可选「完整人物」。检查发梢与道具，48 像素下看不清脸时建议切回「人物特写」。深色素材会自动提亮暗部并增加浅边。Python 安装可选依赖 `figure` 后，把[原模型](https://huggingface.co/skytnt/anime-seg/tree/493cb60893f47441b26ec4fb9a306bce9e342982)放在 `~/.cursor-studio/isnetis.onnx` 或配置 `CURSOR_STUDIO_ANIME_MODEL`。程序不自动下载模型。无模型仍可用透明图和人物特写。

### 动画制作

确认静态图后，在动画页试用以下入口。

- **智能动作** 按动作描述、指针用途和人物轮廓给出搭配，查看并勾选后生效，跳过已锁定的动作。
- **自定义动作** 选择「自然表演」，展开分区，校正肩膀、手和眼位。可涂抹头发、道具和固定区，导出透明分区图。自动分区只按可见像素估计，不补画遮挡区域。
- **高质量动画** 导入 2–12 张同画幅的正方形透明 PNG。命名如 01、02、03，第一张为起始姿势，不用重复首图。保留相同位置与比例。相邻图片变化过大时请增加中间姿势，减少重影。素材会立即保存在当前作品，保存并生成后才会应用动画设置。关键图模式替代单图动作与特效。

整套循环可选 1.2、2.4、3、4、5 或 6 秒。长循环通过调整帧率控制文件大小。旧项目沿用原参数。Windows 增强包需保留 models 和 runtime 两个目录。
