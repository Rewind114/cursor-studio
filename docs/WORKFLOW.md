# Cursor Studio 五步制作指南

[English quick start](../README.md#make-your-first-theme) · [升级与备份 / Upgrades and backups](#upgrade) · [故障排查](TROUBLESHOOTING.md)

第一次做，建议先点示例，或者用一张透明背景的正面角色图。工作台默认在本机处理图片，无需 API Key。用 Python 安装的用户运行 `python -m cursor_studio ui`。Windows 便携版双击 `CursorStudio.exe`。

## 单图与示例的逐步确认

1. **设计**　选图，选单图制作，起一个未用过的作品名。检查配色和指针造型，满意后点「确认并试做」。
2. **试做**　看普通和忙碌两张试做图。切到浅色和深色背景，检查缩小后能否看清眼睛、指针尖端和忙碌圆环。满意后点「确认试做，制作全套」。
3. **静态**　检查全部 17 态。有问题时可以替换单张素材。检查后确认静态效果，选择只做静态主题或继续做动画。
4. **动画**　试播单态或批量调整。保存并生成动画，检查循环、人物轮廓和点击位置后确认。
5. **下载**　选平台、静态或动态、尺寸档位，生成下载包。下载不改变系统设置。安装和还原请查看 [Windows 指南](INSTALL_WINDOWS.md)或 [macOS 指南](INSTALL_MACOS.md)。

使用命令行时，下列命令任选其一。前两条使用内置示例，第三条使用自己的图片。

```bash
python -m cursor_studio demo --name ink_test --mascot demo_ink
python -m cursor_studio demo --name pixel_test --mascot demo_pixel
python -m cursor_studio quick character.png --name my_cursor
```

另外三个示例标识为 `demo_mascot`、`demo_robo`、`demo_sprite`。`demo` 默认作品名为 `demo_starfox`。创建时可用 `--static-only` 跳过动画。默认禁止覆盖已有作品。

每次查看下表中的文件。**本人满意后**，用 `python -m cursor_studio approve my_cursor --stage planned` 确认当前结果，再运行一次 `python -m cursor_studio quick-next my_cursor`。请将作品名和阶段参数替换为当前值。每次只推进一步。设计、试做、静态和动画分别确认，静态版在前三次确认后即可打包。

| 在项目文件夹中查看 | 确认时的阶段参数 | 下一步结果 |
|---|---|---|
| `design_plan.md` | `planned` | 试做预览 |
| `pilot/pilot_preview.png` | `pilot_approved` | 补齐缺少的素材并生成 17 态预览 |
| `previews/static_grid.png`、`previews/real_size_qa.png` | `static_approved` | 动画预览。仅静态模式直接打包 |
| `previews/animated_preview.gif`、`preview.html` | `animated_approved` | 按创建时的选项打包并校验 |

使用本地接口提交确认时，必须显式传入布尔值 `"confirmed": true`。进入下一步及安装主题均需单独操作。

## 让每个状态有自己的姿势

单图制作会沿用原图的姿势和可见细节。需要大幅改变手势、增加道具或换朝向时，请准备更多原画。

**已有 17 张单图**　按 `01_Normal.png` 到 `17_Person.png` 编号。确认设计后，在静态页一次选齐 17 张，或执行 `python -m cursor_studio import-sprites my_cursor --dir ./sprites --prepare-pilot`。先确认由 01、04 生成的试做预览。已经确认试做时省略 `--prepare-pilot`。无编号时按自然顺序匹配，部分编号或编号重复会阻止导入。

**准备手绘或 AI 动作图**　先起一个新作品，选择精细制作。按角色特征选构图，复制当前提示词，或点「下载提示词和参考图 ZIP」。工作台按当前界面语言生成任务，手写说明仍用原文。命令行 `prompts` 和 `task-pack` 默认提供双语内容。导入角色分析只会带入文字、配色等信息。需要另行绘制并导入图片。任务包可能包含原图、试做图和用于制作第二张动作图的素材，请在发送给外部工具前检查内容和使用权限。

**试做**　画 2 列 1 行，一格一人，左侧 01 普通，右侧 04 忙碌。建议 1024 × 512 像素。先确认画风，再选下面的一种方案。按从左到右、从上到下的顺序绘制。画面里不要写编号、画网格或留空格。每格建议至少 512 × 512 像素。

| 方案 | 每张图的列 × 行 | 图号与复用规则 | 命令行 `--sheet-key` |
|---|---|---|---|
| 一次画 15 个 | 5 × 3 | 保留 01、04，画余下 15 个 | `rest15` |
| 分两次画 9 + 6 | 3 × 3、3 × 2 | 保留 01、04，画余下的前 9 个和后 6 个 | `rest9`、`rest6` |
| 细画 4 + 4 + 4 + 3 | 三张 2 × 2、一张 3 × 1 | 保留 01、04，按余下顺序分四组 | `quad1` 至 `quad4` |
| 分两次画 12 + 3 | 4 × 3、3 × 1 | 保留 01、04，先画至 14，再画 15–17 | `dozen1`、`dozen2` |
| 全套重画 | 三张 3 × 2 | 01–06、07–12、13–17 和 01 闭眼参考 | `sheet1` 至 `sheet3` |
| 17 + 闭眼 | 一张 6 × 3 | 01–17，右下角画 01 闭眼参考 | `all17` |

复用试做图时，余下的图号为 **02、03、05、06、07、08、09、10、11、12、13、14、15、16、17**。15 宫格建议 2560 × 1536，17 + 闭眼建议 3072 × 1536。大拼图容易出现人物变小、跨格或错序，遇到这种情况优先分批绘制。切换方案前先备份已有素材。只有打算混用旧图时才选「未导入的动作沿用旧图」。

## 导入、切割与返修

- 背景尽量使用任务卡指定的纯色，避免渐变和阴影。先试「标准」。浅色发丝、半透明区域或饰品颜色接近背景时选「保守」。有明显残色再试「加强」，检查有没有误删眼睛或饰物。
- 导入拼图前选择「导入前预览并调整分割线」，比较原图和处理结果，放大检查手部、发梢和留白。拖动分割线，让每格只包含一个完整人物。需要时撤销调整，或取消后重新选图。背景清理过度时换档再导入。
- 「检查动作与配色」参考低分辨率轮廓、倾角、重心和局部色差，提示重复、镜像、旋转、服装或画面比例异常。相似制服、刻意成对的姿势、细小表情和道具容易误报。请对照图号决定是否使用「复制返修提示词」。
- 命令行 `static-import` 支持 `--cuts auto` 寻找空隙，或 `--cuts fixed` 等分切割。`static-import`、`import-sprites` 均支持 `--cleanup gentle`、`standard`、`strong` 和可选的 `--clean-green`。后者可能清掉小块绿色饰品。

以下命令分别用于导入一张拼图、查看单态返修建议、替换一张已重画的图，以及重建静态预览。请按需要分开执行。

```bash
python -m cursor_studio static-import my_cursor --sheet-key rest15 --sheet poses.png --cleanup gentle --cuts auto
python -m cursor_studio qa my_cursor --kind state --state Busy
python -m cursor_studio replace-state my_cursor --state Busy --image busy.png
python -m cursor_studio static-build my_cursor
```

## 调整动画与点击位置

**先试一个状态**　确认静态版后进入「动画」。点缩略图，切换「当前试播」「静态原图」和「调整前」。暂停并逐帧查看眼睛和道具。可选自然、活泼、夸张、安静或自定义。画面左右按观看者方向区分。闭眼、单眼遮挡或识别不准时先关闭眨眼，或手动标记一对眼睛。

**调整人物动作**　展开同名面板，放大后可平移画布。拖动眼睛、脸部中心、颈部、双肩、身体中心、双手和固定支点，方向键可微调选中的点。位置来自对轮廓和眼位的估计，异形角色需要核对。

- 「画笔」可画允许摆动区、头发、道具、保护形状和固定区域。书本容易扭曲时先保护书页，脚底漂动时画固定区。固定区优先，其次是保护形状和道具。擦除工具按所选区域移除笔画。
- 「复制到相似姿势」只复制标记点。逐张查看叠加预览，取消不合适的项目。差异大、已锁定或已有手工标注的状态会跳过。笔刷区域请逐态绘制。
- 勾选「不参与批量调整」可锁定满意的动作。选择自动搭配、风格调整、减少晃动、仅保留眼部动画或恢复默认搭配，再点「预览搭配」。核对变化，选择需要的状态后「应用到草稿」。可以撤销和重做。
- 保存并生成后再切换作品。单独调整动作时，已确认的静态效果可以保留。想让人物完全静止，选「身体不动」，关闭眨眼、第二张动作图和装饰。后台工作和忙碌的进度环仍可旋转。

**指针布局**　打开「调整指针与角色布局」，拖动角色或使用九宫格，在 C 档查看位置。可改大小、间距和装饰强度，再应用到当前状态或全部 17 态。请重新生成并确认静态预览，动画装饰以重建后的动画为准。A 档指针最小，E 档指针最大。逐一核对箭尖、笔尖、文本和精确选择中心。

## 分享离线展板

项目内预览入口是 `preview.html`。分享时点「下载离线展板」，完整解压 ZIP，在浏览器打开 `index.html`。必须保留相邻的素材目录。只有静态已确认时可导出静态展板，动画也已确认且未过期时才包含动态轨道。

切换纯指针、纯角色、组合、尺寸和背景，检查透明边缘。浏览器悬停光标是静态的，动画在卡片与特写里播放。在焦点离开按钮和输入框后，按左右方向键切换状态，空格暂停或播放，逗号和句号逐帧查看。展板含作品名和画面，分享前请确认可公开。

<a id="upgrade"></a>
## 升级与备份 / Upgrades and backups

1. 退出旧版，保留原版程序和完整作品目录。便携版默认使用 `%LOCALAPPDATA%\CursorStudio\projects`。源码版默认是仓库根目录下的 `projects/`，wheel 默认在启动目录下查找。自定义位置请继续使用同一 `--projects-dir`。
2. 把新版解压到新目录。在副本上检查原图、17 张静态素材、旧眼位和配色。命令行可用 `python -m cursor_studio --projects-dir ./project-copies ui` 打开单独的副本目录。
3. RC10 更新了指针和动画。按页面提示从最早失效的步骤开始，重新生成、查看并确认。通常先检查静态预览，然后是动画。重新打包并运行 `python -m cursor_studio verify my_cursor`。若使用自定义目录，在 `verify` 前也加上相同的 `--projects-dir` 参数。
4. 「我的作品」支持复制、备份与导入。备份 ZIP 包含原图、可用的静态图和动作参考、手工眼位、动作标记与布局。它不含旧确认记录、生成的主题或完整历史。导入时选一个新名称，从设计开始复核。请私下保管备份，分享效果用展板。

**English** — Quit the old workbench. Keep a complete copy of the old program and project folders. Open a copied workspace with `python -m cursor_studio --projects-dir ./project-copies ui`. Check the original artwork, palette, poses and manual eye marks. Rebuild and approve any outdated stills, then review the new animation and repackage. Use the same workspace option with `verify`. A **My projects** backup contains private source art and editing settings. Import it under a new name and review the design again. Keep your original folder for history and previous builds.
