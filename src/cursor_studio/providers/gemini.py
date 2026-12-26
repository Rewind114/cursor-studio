"""Optional Google Gemini API image provider (paid API — strict confirm_paid is True + structured errors)."""

from __future__ import annotations

from contextlib import ExitStack
import importlib.util
import os
from pathlib import Path
from typing import Any, List, Optional

from cursor_studio.config import require_strict_bool_true
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    GenerationResult,
    ImageProvider,
    PaidConfirmationRequiredError,
    ProviderAPIError,
    ProviderCapabilities,
    sanitize_secret_text,
)


class GeminiProvider(ImageProvider):
    def capabilities(self) -> ProviderCapabilities:
        try:
            has_sdk = importlib.util.find_spec("google.genai") is not None
        except (ModuleNotFoundError, ValueError):
            has_sdk = False
        has_key = bool(os.environ.get("GEMINI_API_KEY"))
        missing = []
        if not has_sdk:
            missing.append("google-genai package not installed (pip install 'cursor-studio[gemini]')")
        if not has_key:
            missing.append("GEMINI_API_KEY env var not set")
        return ProviderCapabilities(
            name="gemini",
            display_name="Google Gemini Image API",
            supports_reference_image=True,
            supports_batch_grid=True,
            is_paid_api=True,
            requires_network=True,
            available=(has_sdk and has_key),
            reason="; ".join(missing) if missing else "Ready (requires explicit confirm_paid=True / --confirm-paid).",
            fallback_target="manual",
            reference_mode="inline_multimodal",
            is_remote=True,
            target_host="generativelanguage.googleapis.com",
            requires_upload_confirmation=True,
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
        caps = self.capabilities()
        if not caps.available:
            raise ProviderAPIError("gemini", "unavailable", caps.reason)
        require_strict_bool_true(confirm_paid, "confirm_paid", PaidConfirmationRequiredError)
        valid_refs = [rp for rp in (reference_images or []) if rp.is_file()]
        if valid_refs:
            require_strict_bool_true(
                confirm_external_upload,
                "confirm_external_upload",
                ExternalUploadConfirmationRequiredError,
            )

        from google import genai
        from PIL import Image

        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image-preview")

        try:
            with ExitStack() as stack:
                opened = [stack.enter_context(Image.open(rp)) for rp in valid_refs]
                contents: List[object] = [prompt] + opened
                resp = client.models.generate_content(model=model, contents=contents)
        except Exception as exc:
            msg = sanitize_secret_text(str(exc))
            low = msg.lower()
            if "429" in low or "quota" in low or "resource_exhausted" in low:
                raise ProviderAPIError("gemini", "rate_limited", f"Gemini quota/rate limit exceeded: {msg}", 429) from exc
            if "401" in low or "403" in low or "api_key" in low or "permission" in low:
                raise ProviderAPIError("gemini", "auth_error", f"Gemini authentication error: {msg}", 401) from exc
            if "503" in low or "unavailable" in low or "500" in low:
                raise ProviderAPIError("gemini", "upstream_5xx", f"Gemini upstream unavailable: {msg}", 503) from exc
            raise ProviderAPIError("gemini", "api_error", f"Gemini generation failed: {msg}") from exc

        output_path.parent.mkdir(parents=True, exist_ok=True)
        saved = False
        for part in getattr(resp, "parts", []) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                output_path.write_bytes(inline.data)
                saved = True
                break
        if not saved:
            raise ProviderAPIError("gemini", "bad_response", "Gemini API returned no inline image data.")

        if prompt_save_path:
            prompt_save_path.parent.mkdir(parents=True, exist_ok=True)
            prompt_save_path.write_text(prompt, encoding="utf-8")

        return GenerationResult(
            provider_used="gemini",
            status="generated",
            output_path=str(output_path),
            prompt_file=str(prompt_save_path or ""),
            reference_images_sent=len(valid_refs),
            message=f"Generated via Gemini ({model}, refs={len(valid_refs)}) -> {output_path.name}",
        )
