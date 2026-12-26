"""
OpenAI / OpenAI-compatible image provider with REAL multipart/form-data reference-image edits,
honest capability declarations, strict paid-API confirmation, and structured error handling.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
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
    classify_http_error,
    encode_multipart_formdata,
    is_loopback_url,
    sanitize_secret_text,
)


class OpenAICompatProvider(ImageProvider):
    def _supports_edits(self) -> bool:
        val = os.environ.get("IMAGE_SUPPORTS_EDITS", "true").strip().lower()
        return val not in ("0", "false", "no", "off")

    def capabilities(self) -> ProviderCapabilities:
        has_key = bool(os.environ.get("IMAGE_API_KEY") or os.environ.get("OPENAI_API_KEY"))
        base = os.environ.get("IMAGE_API_BASE", "https://api.openai.com/v1")
        is_local, target_host = is_loopback_url(base)
        edits_ok = self._supports_edits()
        return ProviderCapabilities(
            name="openai_compat",
            display_name="OpenAI / Compatible Image API",
            supports_reference_image=edits_ok,
            supports_batch_grid=True,
            is_paid_api=True,
            requires_network=True,
            available=has_key,
            reason="" if has_key else f"IMAGE_API_KEY (or OPENAI_API_KEY) env var not set (target={target_host or base})",
            fallback_target="manual",
            reference_mode="multipart_edits" if edits_ok else "none",
            is_remote=not is_local,
            target_host=target_host,
            requires_upload_confirmation=not is_local,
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
            raise ProviderAPIError("openai_compat", "unavailable", caps.reason)
        require_strict_bool_true(confirm_paid, "confirm_paid", PaidConfirmationRequiredError)

        api_key = os.environ.get("IMAGE_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
        base = os.environ.get("IMAGE_API_BASE", "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("IMAGE_MODEL", "gpt-image-1")
        size = "1536x1024" if aspect_ratio in ("3:2", "2:1") else "1024x1024"
        valid_refs = [p for p in (reference_images or []) if p.is_file()]

        if valid_refs and caps.supports_reference_image and caps.is_remote:
            require_strict_bool_true(
                confirm_external_upload,
                "confirm_external_upload",
                ExternalUploadConfirmationRequiredError,
            )

        if valid_refs and caps.supports_reference_image:
            # Real multipart/form-data upload to /images/edits passing reference images!
            field_name = "image" if len(valid_refs) == 1 else "image[]"
            fields = [("model", model), ("prompt", prompt), ("size", size)]
            resp_fmt = os.environ.get("IMAGE_RESPONSE_FORMAT", "").strip()
            if resp_fmt:
                fields.append(("response_format", resp_fmt))
            files = [(field_name, rp) for rp in valid_refs]
            body_bytes, content_type = encode_multipart_formdata(fields, files)
            url = f"{base}/images/edits"
            refs_sent = len(valid_refs)
        else:
            payload_obj = {"model": model, "prompt": prompt, "size": size}
            resp_fmt = os.environ.get("IMAGE_RESPONSE_FORMAT", "b64_json").strip()
            if resp_fmt:
                payload_obj["response_format"] = resp_fmt
            body_bytes = json.dumps(payload_obj).encode("utf-8")
            content_type = "application/json"
            url = f"{base}/images/generations"
            refs_sent = 0

        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": content_type},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw_body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="ignore") if exc.fp else str(exc)
            raise classify_http_error("openai_compat", exc.code, err_txt) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderAPIError("openai_compat", "network_error", f"Network error calling {url}: {sanitize_secret_text(str(exc))}") from exc

        try:
            body = json.loads(raw_body)
            item = body["data"][0]
        except Exception as exc:
            raise ProviderAPIError("openai_compat", "bad_response", f"Unexpected JSON payload: {raw_body[:200]}") from exc

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if "b64_json" in item:
            output_path.write_bytes(base64.b64decode(item["b64_json"]))
        elif "url" in item:
            try:
                with urllib.request.urlopen(item["url"], timeout=60) as img_r:
                    output_path.write_bytes(img_r.read())
            except Exception as exc:
                raise ProviderAPIError("openai_compat", "download_error", f"Failed downloading image URL: {exc}") from exc
        else:
            raise ProviderAPIError("openai_compat", "bad_response", "API response contained neither b64_json nor url.")

        if prompt_save_path:
            prompt_save_path.parent.mkdir(parents=True, exist_ok=True)
            prompt_save_path.write_text(prompt, encoding="utf-8")

        return GenerationResult(
            provider_used="openai_compat",
            status="generated",
            output_path=str(output_path),
            prompt_file=str(prompt_save_path or ""),
            reference_images_sent=refs_sent,
            message=f"Generated via openai_compat ({model}, endpoint={'edits' if refs_sent else 'generations'}, refs={refs_sent}) -> {output_path.name}",
        )
