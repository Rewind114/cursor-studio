# macOS Installation & Recovery Guide (Mousecape) / macOS 导入与恢复指南

## 中文操作

1. 在「下载」勾选 macOS，选择静态版或动态版，生成并下载 `.cape`。导出不会更改系统设置。
2. 在 Mac 上打开自行安装的 Mousecape，将文件拖入窗口。需要切换指针时，右击导入的主题并选择 **Apply**。
3. 使用 **Capes → Restore** 恢复。请核对不同缩放比例下的点击位置、动画和恢复效果。目前只验证了文件结构，尚待 Mac 实机验收。

> **Verification Note:** All macOS `.cape` binary plist structures (`bplist00`), 44 Apple cursor ID mappings, hotspot bounds, and HiDPI (`1x`/`2x`/`5x`/`10x`) PNG sprite strips have been verified locally via automated binary inspection. Visual/apply testing on physical macOS hardware with Mousecape is pending macOS device access.

## 1. Prerequisites

Cursor Studio exports standard `.cape` cursor theme files compatible with **[Mousecape](https://github.com/alexzielenski/Mousecape)**, a free open-source macOS cursor manager. Cursor Studio does not bundle Mousecape and does not modify macOS system files directly.

## 2. How to Import & Apply a `.cape` Theme

1. In Cursor Studio **Step 5 (Export)**, select `macOS` and package your desired size preset (e.g. `C`).
2. Download the generated `<Name>_Animated_C.cape` (or `<Name>_Static_C.cape`) file.
3. Install and open **Mousecape** on your Mac.
4. Drag and drop the `.cape` file into the Mousecape window (or use **File → Import Cape...**).
5. Right-click the imported cape in Mousecape and choose **Apply**.

## 3. How to Restore Default macOS Cursors

- Open **Mousecape** → click **Capes → Restore** (or right-click the active cape and unapply).
- Mousecape applies custom cursors at the user session level without altering read-only macOS system bundles, so restoring or logging out returns macOS to its default cursors cleanly.

## 4. macOS Compatibility Notes

- Each `.cape` file maps all **44 Apple cursor identifiers** (`com.apple.coregraphics.*` and `com.apple.cursor.*`) so standard pointers, text I-beams, resize arrows, hand links, and wait cursors stay visually unified.
- Every cursor contains 4 HiDPI vertical sprite strips (`32px`, `64px`, `160px`, `320px`) for crisp rendering on standard and Retina displays.
- Compatibility with specific macOS releases (e.g. Sonoma / Sequoia) depends on the installed version of Mousecape.
