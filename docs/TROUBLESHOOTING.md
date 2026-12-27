# Troubleshooting Guide / 故障排查指南

## 中文速查

- **打不开工作台**　便携版会尝试其他端口。如果旧窗口仍显示旧版首页，请使用新启动的便携版自动打开的地址。命令行可以运行 `cursor-studio ui --port 7861`。重启后遇到 403，请刷新旧页面。
- **打不开下一步**　先完成当前预览并明确确认。切换作品后可以从上次的步骤继续。
- **找不到动画下载**　旧版作品缺少 GIF 摘要或文件被替换时，请重新生成并检查动画。需要时重新打包。
- **旧作提示过期**　先保留原目录，在副本中从最早需要确认的预览开始重建。参阅[升级与备份](WORKFLOW.md#upgrade)。
- **导入备份失败**　请选择「我的作品」导出的源文件 ZIP，并使用未占用的作品名。展板和主题包不能导入。备份上限为压缩后 32 MiB、解压后 96 MiB。超过上限请保留整个作品目录。
- **展板没有动画**　先生成并确认动画，再重新下载离线展板。解压全部文件后打开 `index.html`。如果系统偏好减少动画，点播放。浏览器悬停时的指针始终是静态图。
- **分割线穿过人物**　勾选导入前预览，放大画面，拖动线条避开手、头饰和道具。如果两个人物重叠，请分开绘制或单独替换。
- **远程请求被拒绝**　图片传输和费用分别授权。只做本地创作时，保留默认模式即可。
- **系统恢复失败**　保留备份和报错，按 [Windows 恢复说明](INSTALL_WINDOWS.md) 检查。报告问题时移除用户名、本机路径和密钥。

For an older project without GIF digests or a changed GIF, rebuild the animation, review it and approve it again. Then package the new version.

## 1. Web Workbench & Startup

### Default port `7860` is already in use
- **Portable Edition (`CursorStudio.exe`):** Automatically detects port conflicts and binds the next free port (`7860`–`7884`, or an OS ephemeral port). The launcher checks the process ID, version and workbench revision before reusing an instance. If an old tab shows the previous interface, use the URL opened by the new launcher.
- **CLI:** Pass a different port: `cursor-studio ui --port 7861`.

### HTTP `403 Forbidden` on `POST` requests
- The local Web server enforces `Host`, `Origin`/`Referer`/`Sec-Fetch-Site`, and a per-session `X-Cursor-Studio-Token` header on browser write requests to prevent cross-site localhost attacks.
- If you restarted the server while leaving an older browser tab open, simply **refresh the browser tab** (`F5`) so it fetches the new session token from `/api/meta`.

### Binding to a non-loopback address fails
- By default, Cursor Studio only binds to `127.0.0.1`. To listen on another address on a trusted private network, pass `--allow-remote` explicitly (never expose it to the public internet).

## 2. Image Import & Local QA Errors

### "Image rejected" / "Background not removed" / "Grid count mismatch"
- Ensure your AI-generated sheet uses a **100% solid flat chroma-key background** (matching the project's configured `chroma_bg`, e.g. `#FF00FF` or `#00FF00`) with zero gradients, drop shadows, or grid lines.
- Ensure all 6 characters in a `3×2` sheet (or 2 characters in a `2×1` pilot) are completely separated with empty background margins.
- Click the **Copy Targeted Rework Prompt** button in the QA box to send exact fix instructions back to your AI.

### HTTP `413` or "pixel count exceeds safety limit"
- Single uploaded images are capped at **32 MB** and **40 megapixels** (total JSON request body capped at **48 MB**). Resize ultra-huge 8K images down to `1024px`–`2048px` before uploading.

## 3. Animation, Eyes & Upgrades

### The preview needs rebuilding after an upgrade
- RC10 changes pointer rendering and motion. Keep a complete copy of the original workspace and follow the [upgrade steps](WORKFLOW.md#upgrade).
- Start at the earliest outdated preview. Check and approve the stills if required, build the animation, review it and package again. A restored source backup always starts with design review.

### A source backup fails to import
- Use a source ZIP from **My projects** and choose a new name. Galleries, sticker packs and theme packs cannot be imported as projects.
- Limits are 32 MiB compressed and 96 MiB uncompressed. Keep the entire original folder for larger projects.

### The offline gallery looks frozen
- Build and approve the animation, download a new gallery, extract all files and open `index.html`. Click Play if reduced motion is enabled. Browser hover cursors stay static. Watch the enlarged view or use the frame controls.

### Stickers or cursor ZIP returns HTTP `409 Conflict`
- Formal exports refuse to serve stale, incomplete, corrupted, or unapproved artifacts.
- Check the warning box in Step 5 to see which state or approval is missing, rebuild/approve that step, and download again. (For unapproved sticker previews, use the clearly labeled **Preview Draft ZIP** button.)

## 4. Windows Installer & Recovery

### `Install.bat` reports "Missing cursor file" or "SHA-256 verification failed"
- Make sure you extracted the **entire** theme pack ZIP rather than copying only `Install.bat` or running directly inside a ZIP archive viewer.
- Re-download a fresh **Complete Windows Cursor Pack (.zip)** from Step 5 if any `.ani` file was truncated or altered.

### `Restore.bat` reports "Backup file not found"
- A backup is only created when an installation actually runs. If you never ran `Install.bat` on this Windows user account, no backup exists.
- You can always switch back to standard cursors in Windows *Mouse Properties → Pointers → Windows Default (system scheme)*.

## 5. Optional External AI & Remote ComfyUI

### `ExternalUploadConfirmationRequiredError` (Exit code 2 / HTTP 403)
- A remote adapter needs explicit `--confirm-upload` permission to send reference images. Paid adapters also need separate `--confirm-paid` permission. These options belong to the CLI. Keep the default `manual` workflow for local editing.
- If you intended to use a local ComfyUI instance, set `COMFYUI_URL=http://127.0.0.1:8188`.
