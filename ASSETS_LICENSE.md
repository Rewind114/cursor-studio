# Assets & Content Licensing (`ASSETS_LICENSE.md`)

This document clarifies the license and copyright boundaries between Cursor Studio's source code, built-in original demo assets, and user-provided content.

## 1. Source Code & Built-In Presets

- All Python source code, Web Workbench HTML/CSS/JS/locale files, build scripts, and JSON cursor/pointer presets (`presets/*.json`, `src/cursor_studio/data/presets/*.json`) are licensed under the **MIT License** (see [LICENSE](LICENSE)).

## 2. Built-In Brand Visuals & Original Demo Mascots

The following assets included in the open-source repository were created procedurally from scratch specifically for Cursor Studio (using `scripts/generate_brand_assets.py` and `src/cursor_studio/core/quick_variants.py` with zero external AI calls and zero third-party copyrighted references):

- Brand logo and icon: `docs/assets/logo.svg`, `docs/assets/logo.png`, `assets/CursorStudio.ico`, `src/cursor_studio/web/static/favicon.svg`
- Original demo mascots:
  - **Sunny Fox** (`src/cursor_studio/data/examples/demo_mascot/mascot_ref.png`)
  - **PixelBot** (`src/cursor_studio/data/examples/demo_robo/robo_ref.png`)
  - **Misty Leaf** (`src/cursor_studio/data/examples/demo_sprite/sprite_ref.png`)
  - **Ink Finch** (`src/cursor_studio/data/examples/demo_ink/ink_ref.png`), a bird drawn with tapered strokes, seeded wash and grain
  - **Bit Bunny** (`src/cursor_studio/data/examples/demo_pixel/pixel_ref.png`), a hand-plotted 32 × 32 sprite enlarged with nearest-neighbor sampling
- Mirrored samples in `examples/`, previews in `src/cursor_studio/web/static/demo_*.gif`, and cursor files in the Demo Themes archive.
- Showcase renders generated directly by Cursor Studio from these mascots (`docs/assets/banner.png`, `demo.gif`, `before-after.png`, `cursor-showcase.png`, `sticker-showcase.png`, `size-comparison.png`, `background-comparison.png`) and Workbench UI screenshots (`docs/assets/screenshots/*.png`).

These built-in original assets are distributed under the same **MIT License** as the project.

The optional Moon Bunny edition in the public RC20 download uses a locally drawn demo character. It is separate from the five starter projects. The private collection is excluded from this download.

## 3. User-Provided Artwork & Generated Themes

Optional curated editions under the portable application's `showcase/` folder may include contributed artwork, animation frames and downloadable themes. These are separate from the original demo mascots listed above. Inclusion in a build does not grant an MIT license to those designs. Check the permissions for each theme before redistribution.

- **You retain full responsibility and applicable rights** for any reference images, sprites, or character designs you import into Cursor Studio.
- The MIT License of Cursor Studio applies **only to Cursor Studio itself** — it does **not** grant you copyright, trademark, or redistribution rights to third-party characters, fan art, game assets, or commercial IP you process with the tool.
- If you use third-party AI image generators (ChatGPT, Gemini, Midjourney, ComfyUI models, etc.) alongside Cursor Studio's prompt cards, you must comply with the respective AI platform's and model's Terms of Service and licensing terms.
- Never submit third-party copyrighted character art or private user artwork to this repository in Pull Requests or Issues.
