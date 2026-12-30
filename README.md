[简体中文](README.zh-CN.md) · [Workflow](docs/WORKFLOW.md) · [Windows](docs/INSTALL_WINDOWS.md) · [macOS](docs/INSTALL_MACOS.md) · [FAQ](docs/FAQ.md)

![Cursor Studio](docs/assets/banner.png)

# Cursor Studio

Make a Windows cursor theme, a Mousecape theme for macOS and a transparent sticker pack from one character image. Try a sleepy blink on the normal cursor, a question mark on Help or a flustered glance on Busy. Adjust one pose without redrawing the rest.

**1.0.0rc20 is a release candidate.** The default `manual` workflow is free and runs on your CPU. No API key, account, Node.js or dedicated GPU is required. The workbench opens in a browser on your own computer. Your art stays on that computer unless you choose to share it.

## Try a finished theme

Download the Windows portable ZIP from Releases, extract the whole folder and launch `CursorStudio.exe`. In **Cursor gallery**, preview Moon Bunny’s 17 animated cursors. Choose a platform to download the theme, or select **Edit one** to change an individual pose. Saving creates a copy and keeps the original intact. Downloads never apply a theme automatically.

## Make your own

Use two pilot drawings to check the style before importing the other poses from your preferred drawing tool. You can also import all 17 transparent sprites at once. Choose from 20 pointer styles and 51 actions. For detailed hand movements and props, supply 2–12 aligned transparent PNGs or a 4×2 sheet per state.

Standard interpolation works offline. The public portable build contains no model weights. To use optional RIFE, run the Python version with `onnxruntime`, put the model under `models` in the application state directory, restart, then select RIFE before import. Check the model’s usage terms before use.

[rife422lite_fp32.onnx](https://huggingface.co/square-zero-labs/rife-onnx/tree/3e37ca8a1cece12c13111d66533f11d569d231a7) · SHA256 `a87479275b07bd529fcfcd3b7229f4b0504e1ea8b56b68698c00e44e82b56e1b`

![Simulated desktop using rendered frames from Sunny Fox](docs/assets/demo.gif)

The desktop above is simulated. The animation uses 24 frames rendered by Cursor Studio.

## Start the workbench

**Windows x64** — Use `Cursor-Studio-v1.0.0rc20-Windows-x64.zip` from the candidate files. Extract the **entire** archive into a new folder. Keep `runtime/` and `showcase/` next to `CursorStudio.exe` and double-click the executable. Select **Quit** in the workbench when finished. The portable edition stores projects separately under `%LOCALAPPDATA%\CursorStudio\projects` by default.

**Python 3.10 or later** — In an activated virtual environment, install the candidate wheel from the folder containing it, then launch the workbench.

```bash
python -m pip install ./cursor_studio-1.0.0rc20-py3-none-any.whl
python -m cursor_studio ui
```

From a source checkout, use `python -m pip install .` for the install step. Python needs Pillow and NumPy. A first install may download these packages. See [Contributing](CONTRIBUTING.md) for editable installs and tests.

## Make your first theme

1. Choose or paste a clear character image with an uncluttered background. Pick the single-image workflow and a new project name. You can also start with a built-in demo.
2. Review the colors and pointer style, then approve the design. Compare Normal and Busy at 48 and 64 pixels. Approve the pilot when the outline and face read clearly.
3. Check all 17 stills on both light and dark backgrounds. Replace individual pictures as needed. Approve the stills to export a static theme or continue to animation.
4. Try the motion presets. Pause and step through a blink. Open the character controls to move a landmark or protect a prop. Save and build, then review and approve the animation.
5. Check the hotspot, the point that registers a click. Start with size **C**, select your platform and build the download. Downloading or previewing leaves the system cursor unchanged.

![Local workbench with built-in demos](docs/assets/screenshots/workbench-home.png)

<details>
<summary>See the animation editor and export preview</summary>

![Character and eye controls](docs/assets/screenshots/workbench-eye-editor.png)
![Hotspot preview and downloads](docs/assets/screenshots/workbench-export.png)

</details>

## Choose your source art

| Starting point | What to expect |
|---|---|
| One image | Local cutout, small pose variations and looping motion. Use extra artwork for a newly visible hand or a turning page. |
| Drawn or generated poses | Copy a prompt or download a task pack in your interface language. Import the pilot pair, then fill in the remaining poses with sheets. |
| 17 existing images | Import a complete set. Number the files from `01_Normal.png` through `17_Person.png`. |
| Five original demos | Try Sunny Fox, PixelBot, Misty Leaf, Ink Finch or Bit Bunny without providing a picture. Moon Bunny is available separately in `Cursor-Studio-v1.0.0rc20-Demo-Themes.zip`. |

The local animation engine estimates motion regions from the artwork. Small eyes, unusual poses and overlapping props can confuse it. Correct the marks manually or turn off blinks. You can compare batch changes and exclude individual states before saving.

![Five original characters with sample states and stickers](docs/assets/before-after.png)

<details>
<summary>Compare all 17 states, sticker output, size presets and backgrounds</summary>

![All 17 cursor states](docs/assets/cursor-showcase.png)
![Transparent stickers](docs/assets/sticker-showcase.png)
![Pointer size increases from A to E](docs/assets/size-comparison.png)
![Light and dark previews](docs/assets/background-comparison.png)

</details>

## Use, share or restore

- **Windows** — The theme ZIP contains 17 `.ani` cursors per scheme in seven resolutions. Extract it and review `Preview.png` and `README.txt`. To change your pointers, run `Install.bat` and confirm. To return to the saved scheme, run `Restore.bat` and confirm. For Windows defaults, choose **Windows Default** in Mouse Properties → Pointers. [Windows recovery guide](docs/INSTALL_WINDOWS.md)
- **macOS** — Import a `.cape` file into [Mousecape](https://github.com/alexzielenski/Mousecape), then choose **Apply**. Use **Capes → Restore** to return to the defaults. The file maps 15 states to 44 Apple cursor IDs. [macOS instructions](docs/INSTALL_MACOS.md)
- **Other uses** — Export transparent PNGs or looping GIFs. To share a preview, select **Download offline gallery**, extract the ZIP and open `index.html`. Cards animate while the browser hover cursor is static. Linux users can create both theme formats and stickers. Native XCursor export is unavailable.

This candidate supports file checks and Windows in-memory cursor loading. Real Windows installation and restoration and real Mac import and playback still need device testing.

## Keep your work editable

**My projects** lets you search, star, rename, copy and back up projects. A source backup contains artwork and editing settings. Importing it creates a new project for review. Keep a separate copy of the entire original folder for a complete record.

**Upgrading from RC9 or earlier** — Quit the previous workbench and back up your project folders. Open a copy first. Rebuild and review any outdated stills, then the animation, before packaging again. See [Upgrade steps](docs/WORKFLOW.md#upgrade).

## Privacy and project information

Pasting a prompt or sending a task pack to another service is your choice. A task pack can contain your reference image. External tools may charge you. Optional CLI adapters require `--confirm-upload` for remote image transfers and separately `--confirm-paid` for billable calls. See [Privacy](PRIVACY.md), [Security](SECURITY.md) and [.env.example](.env.example).

- [Troubleshooting](docs/TROUBLESHOOTING.md) · [Architecture](docs/ARCHITECTURE.md) · [File formats](docs/FORMAT_SPECS.md)
- [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Code of conduct](CODE_OF_CONDUCT.md)
- [MIT license](LICENSE) · [Original samples and artwork rights](ASSETS_LICENSE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

### pointer art & eye studio

- **Visual Pointer Gallery (20 Styles)**: Open **Change Style** in Step 1 to browse 8 categories (Featured, Cute, Magic, Nature, Fantasy, Tech, Minimal, All) with light/dark backdrops, 32–128 px preview, live character-composite preview, and optional modular overrides for 23 motifs, 7 surface materials, and hotspot-locked pointer motions.
- **Layered Eye Engine & Safe Protection**: Eye animation runs in static character coordinates before body warping across all modes, protects overlapping bangs/eyebrows/props, and automatically preserves original artwork when eyes are already closed, winking, or occluded.
- **Make Blinking Natural (Optional AI Eye Keyframes)**: In Step 4, copy precision local-edit prompts (Natural Closed, Happy Closed, Single Wink, Half-Closed) or download a mask + 4× eye-zoom ZIP for your chosen AI, then import the result. Cursor Studio aligns the silhouette, rejects body/hair drift, and fuses only the local eye change onto your untouched static sprite.

### Full figure cutout & motion studio

Choose **Full figure** after importing an illustration in the model-enabled Windows build. Check hair and props before saving. Portrait is often clearer at 48 px. Dark subjects receive a light edge and shadow lift. For Python, install the `figure` extra and place the [original weights](https://huggingface.co/skytnt/anime-seg/tree/493cb60893f47441b26ec4fb9a306bce9e342982) at `~/.cursor-studio/isnetis.onnx` or set `CURSOR_STUDIO_ANIME_MODEL`. No automatic download. Transparent art works without the model. For a model-enabled portable build use `--model path/to/isnetis.onnx` with the Apache license saved beside it as `Apache-2.0.txt` and ONNX Runtime installed in the build interpreter.

### motion studio

After reviewing the static artwork, try **Smart motion** to review recommendations for unlocked states. **Adjust motion** shows approximate regions and editable landmarks. Export regions as transparent PNGs. Use **Performance** to animate a single pose, or **Key poses** for 2–12 aligned transparent square PNGs in filename order. Include the starting pose once. Import stores artwork immediately. Save and build applies the selected motion and loop duration to the project. The length selector affects all states. Prior projects retain their existing settings.

Regional animation cannot recover hidden details. The CPU interpolation works best with small displacements. Add intermediate poses when fingers cross props. No extra model or remote service is needed.
