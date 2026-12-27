# Security Policy (`SECURITY.md`)

## 1. Supported Versions

Security fixes are maintained on the latest active release line:

| Version | Supported |
|---|---|
| `1.0.0rc10` (local candidate) | Yes |
| `1.0.0rc1` – `1.0.0rc9` | No (back up and upgrade to the current candidate) |

## 2. Security Boundaries of Cursor Studio

### Local Web Workbench
- By default, `cursor-studio ui` and `CursorStudio.exe` bind strictly to loopback (`127.0.0.1`).
- Binding to a non-loopback address requires an explicit `--allow-remote` flag (`allow_remote=True`) and is **not recommended on untrusted or public networks**.
- Built-in defenses on the local HTTP server include:
  - `Host` header validation on loopback binds (DNS-rebinding defense).
  - Browser `Origin` / `Referer` / `Sec-Fetch-Site` validation and a per-session `X-Cursor-Studio-Token` header on browser write requests (cross-site request forgery defense).
  - No permissive `Access-Control-Allow-Origin` headers, plus `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
  - Strict request body limits (48 MB JSON body / 32 MB per decoded image) and Pillow decompression-bomb pixel cap (40 megapixels).
  - Path traversal confinement on `/files/` and `/static/`.

### OS Cursor Modifications (Windows)
- Cursor Studio **never** modifies Windows mouse settings automatically or silently.
- Applying or restoring Windows cursors via CLI/Web requires an explicit literal confirmation (`--confirm-system` / `confirm_system=True` / interactive `Y` in `Install.bat` & `Restore.bat`).
- Portable installers verify per-file byte length, SHA-256 checksums, and RIFF/ACON `.ani` structure before writing, save a v2 backup prior to changes, and perform read-back verification with automatic rollback on failure.
- Legacy `Install.inf` files require Administrator approval and do **not** provide automatic backup or rollback; use `Install.bat` or the CLI instead.
- Experimental `SoftCursor` (`SPI_SETMOUSETRAILS=-1`) is **OFF by default** and requires explicit confirmation.

### External AI & Remote ComfyUI
- Default `manual` mode makes zero outbound requests.
- Remote `COMFYUI_URL` targets are never probed passively and require explicit `confirm_external_upload=True` (`--confirm-upload`), with same-origin redirect enforcement to block redirect-based exfiltration.
- Paid API adapters (`gemini`, `openai_compat`) require explicit `confirm_paid=True` (`--confirm-paid`). Transferring images remotely requires separate `--confirm-upload` permission.

### Untrusted Files & Third-Party Theme Packs
- Only open galleries and backups from trusted sources. A gallery contains executable browser code. Import a source backup through **My projects** into a new project name. The importer checks allowed file names, sizes and image formats. Review the results again before export.
- Keep source backup ZIPs private. Use one of the bundled examples to reproduce problems. Share a minimal description with secrets, machine paths, artwork and tokens removed.
- Only install `.ani` cursor themes, `.cape` files, or `Install.bat` packs from sources you trust.
- Verify the included `SHA256SUMS` file before running a shared Windows theme pack.

## 3. Reporting a Vulnerability

Before a public repository is published, report security concerns directly to the project maintainer through a private channel.

Once published on GitHub, the project maintainer recommends enabling **GitHub Private Vulnerability Reporting** under *Repository Settings → Code security and analysis → Private vulnerability reporting* so researchers can submit confidential advisories without exposing details in public Issues.

**Please do NOT post active security exploits, API keys, private images, or full system backups in public Issues or Pull Requests.**
