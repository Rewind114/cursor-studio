"""Manual / offline zero-key provider (always available default & graceful fallback target)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

from cursor_studio.providers.base import GenerationResult, ImageProvider, ProviderCapabilities


class ManualProvider(ImageProvider):
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name="manual",
            display_name="人工辅助创作（默认推荐 · 零 API Key · 适配任意 AI）",
            supports_reference_image=True,
            supports_batch_grid=True,
            is_paid_api=False,
            requires_network=False,
            available=True,
            reason="Default recommended offline mode: use any AI you already have (ChatGPT/Gemini/Claude/Midjourney/即梦/可灵/ComfyUI/hand-drawn) via bilingual task cards & task packs.",
            fallback_target="manual",
            reference_mode="manual_attach",
        )

    def generate(
        self,
        prompt: str,
        output_path: Path,
        reference_images: Optional[List[Path]] = None,
        aspect_ratio: str = "3:2",
        confirm_paid: Any = False,
        prompt_save_path: Optional[Path] = None,
        confirm_external_upload: Any = None,
    ) -> GenerationResult:
        p_file = prompt_save_path or output_path.with_suffix(".prompt.md")
        p_file.parent.mkdir(parents=True, exist_ok=True)
        p_file.write_text(prompt, encoding="utf-8")

        if output_path.is_file():
            return GenerationResult(
                provider_used="manual",
                status="already_exists",
                output_path=str(output_path),
                prompt_file=str(p_file),
                message=f"Image already present at {output_path.name}; prompt refreshed at {p_file.name}.",
            )

        return GenerationResult(
            provider_used="manual",
            status="awaiting_manual",
            output_path=str(output_path),
            prompt_file=str(p_file),
            message=(
                f"Prompt exported to {p_file.name}. Generate the image with any tool (or AI agent) "
                f"and save/import it to {output_path.name}."
            ),
        )
