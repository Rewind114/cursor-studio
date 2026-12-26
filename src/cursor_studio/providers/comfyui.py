"""
ComfyUI workflow image provider with REAL /upload/image reference upload,
strict local vs. remote endpoint classification, zero passive remote probing,
redirect-origin protection, and explicit external image upload authorization.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, List, Optional

from cursor_studio.config import require_strict_bool_true
from cursor_studio.providers.base import (
    ExternalUploadConfirmationRequiredError,
    GenerationResult,
    ImageProvider,
    ProviderAPIError,
    ProviderCapabilities,
    classify_http_error,
    encode_multipart_formdata,
    is_loopback_url,
    sanitize_secret_text,
)


class _StrictSameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP redirects that switch scheme, host, or port (prevents loopback->remote exfiltration)."""

    def __init__(self, expected_url: str):
        super().__init__()
        parsed = urllib.parse.urlparse(expected_url)
        self._origin = (
            (parsed.scheme or "").lower(),
            (parsed.hostname or "").lower(),
            parsed.port or (443 if (parsed.scheme or "").lower() == "https" else 80),
        )

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlparse(target)
        new_origin = (
            (parsed.scheme or "").lower(),
            (parsed.hostname or "").lower(),
            parsed.port or (443 if (parsed.scheme or "").lower() == "https" else 80),
        )
        if new_origin != self._origin:
            raise ProviderAPIError(
                "comfyui",
                "unsafe_redirect",
                f"Blocked HTTP {code} redirect to different origin '{parsed.scheme}://{parsed.netloc}' (expected same host/port).",
                http_status=code,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ComfyUIProvider(ImageProvider):
    def _base_url(self) -> str:
        return os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")

    def _opener(self, base_url: str) -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(_StrictSameOriginRedirectHandler(base_url))

    def _inspect_workflow(self) -> tuple[bool, bool, str]:
        wf_path = os.environ.get("COMFYUI_WORKFLOW_PATH", "").strip()
        if not wf_path:
            return False, False, "COMFYUI_WORKFLOW_PATH not set"
        p = Path(wf_path)
        if not p.is_file():
            return False, False, f"COMFYUI_WORKFLOW_PATH not found: {p.name}"
        try:
            text = p.read_text(encoding="utf-8")
            json.loads(text)
        except Exception as exc:
            return False, False, f"Invalid ComfyUI workflow JSON ({exc})"
        has_ref = ("__CURSOR_STUDIO_REF_IMAGE__" in text) or ("__CURSOR_STUDIO_ANCHOR_IMAGE__" in text)
        return True, has_ref, ""

    def capabilities(self, probe_remote: bool = False) -> ProviderCapabilities:
        url = self._base_url()
        is_local, target_host = is_loopback_url(url)
        is_remote = not is_local
        wf_ok, has_ref, wf_err = self._inspect_workflow()

        # Privacy rule (Sec. 4.2): NEVER probe a remote COMFYUI_URL passively on startup or /api/meta!
        if is_remote and not probe_remote:
            reason = (
                wf_err
                if not wf_ok
                else f"Remote ComfyUI node configured ({target_host}); network probe skipped until explicit external upload confirmation."
            )
            return ProviderCapabilities(
                name="comfyui",
                display_name=f"Remote ComfyUI Server ({target_host})",
                supports_reference_image=has_ref,
                supports_batch_grid=True,
                is_paid_api=False,
                requires_network=True,
                available=wf_ok,
                reason=reason,
                fallback_target="manual",
                reference_mode="upload_placeholder" if has_ref else "none",
                is_remote=True,
                target_host=target_host,
                requires_upload_confirmation=True,
            )

        reachable = False
        err = ""
        opener = self._opener(url)
        try:
            with opener.open(f"{url}/system_stats", timeout=0.8) as r:
                reachable = (r.status == 200)
        except ProviderAPIError:
            raise
        except Exception as exc:
            err = f"ComfyUI server not reachable at {target_host or url} ({exc.__class__.__name__})"

        if reachable and not wf_ok:
            err = f"ComfyUI reachable at {target_host or url}, but {wf_err}"

        return ProviderCapabilities(
            name="comfyui",
            display_name="Local ComfyUI Server" if is_local else f"Remote ComfyUI Server ({target_host})",
            supports_reference_image=has_ref,
            supports_batch_grid=True,
            is_paid_api=False,
            requires_network=is_remote,
            available=(reachable and wf_ok),
            reason=err if not (reachable and wf_ok) else f"Connected to ComfyUI at {target_host or url} (ref_upload={has_ref})",
            fallback_target="manual",
            reference_mode="upload_placeholder" if has_ref else "none",
            is_remote=is_remote,
            target_host=target_host,
            requires_upload_confirmation=is_remote,
        )

    def _upload_image(self, opener: urllib.request.OpenerDirector, url: str, img_path: Path) -> str:
        body, content_type = encode_multipart_formdata(
            fields=[("overwrite", "true"), ("type", "input")],
            files=[("image", img_path)],
        )
        req = urllib.request.Request(
            f"{url}/upload/image",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with opener.open(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except ProviderAPIError:
            raise
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="ignore") if exc.fp else str(exc)
            raise classify_http_error("comfyui", exc.code, err_txt) from exc
        except Exception as exc:
            raise ProviderAPIError("comfyui", "upload_error", f"Failed uploading {img_path.name} to ComfyUI: {sanitize_secret_text(str(exc))}") from exc

        name = str(data.get("name", ""))
        sub = str(data.get("subfolder", ""))
        if not name:
            raise ProviderAPIError("comfyui", "bad_response", f"ComfyUI /upload/image returned no filename: {data}")
        return f"{sub}/{name}" if sub else name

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
        url = self._base_url()
        is_local, target_host = is_loopback_url(url)

        # Remote ComfyUI MUST have explicit external upload confirmation BEFORE any network contact!
        if not is_local:
            require_strict_bool_true(
                confirm_external_upload,
                f"confirm_external_upload (remote ComfyUI target: {target_host})",
                ExternalUploadConfirmationRequiredError,
            )

        caps = self.capabilities(probe_remote=not is_local)
        if not caps.available:
            raise ProviderAPIError("comfyui", "unavailable", caps.reason)

        wf_raw = Path(os.environ["COMFYUI_WORKFLOW_PATH"]).read_text(encoding="utf-8")
        wf_raw = wf_raw.replace("__CURSOR_STUDIO_PROMPT__", json.dumps(prompt)[1:-1])

        opener = self._opener(url)
        valid_refs = [p for p in (reference_images or []) if p.is_file()]
        uploaded_names: List[str] = []
        if valid_refs and caps.supports_reference_image:
            for rp in valid_refs[:2]:
                uploaded_names.append(self._upload_image(opener, url, rp))
            primary_ref = uploaded_names[0]
            anchor_ref = uploaded_names[1] if len(uploaded_names) > 1 else uploaded_names[0]
            wf_raw = wf_raw.replace("__CURSOR_STUDIO_REF_IMAGE__", json.dumps(primary_ref)[1:-1])
            wf_raw = wf_raw.replace("__CURSOR_STUDIO_ANCHOR_IMAGE__", json.dumps(anchor_ref)[1:-1])

        try:
            workflow = json.loads(wf_raw)
        except Exception as exc:
            raise ProviderAPIError("comfyui", "bad_workflow", f"Workflow JSON invalid after substitution: {exc}") from exc

        req = urllib.request.Request(
            f"{url}/prompt",
            data=json.dumps({"prompt": workflow}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with opener.open(req, timeout=30) as r:
                prompt_id = json.loads(r.read().decode("utf-8"))["prompt_id"]
        except ProviderAPIError:
            raise
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="ignore") if exc.fp else str(exc)
            raise classify_http_error("comfyui", exc.code, err_txt) from exc
        except Exception as exc:
            raise ProviderAPIError("comfyui", "network_error", f"Failed submitting ComfyUI prompt: {sanitize_secret_text(str(exc))}") from exc

        poll_timeout = float(os.environ.get("COMFYUI_TIMEOUT_SEC", "180"))
        deadline = time.time() + poll_timeout
        img_info = None
        while time.time() < deadline:
            try:
                with opener.open(f"{url}/history/{prompt_id}", timeout=10) as hr:
                    hist = json.loads(hr.read().decode("utf-8"))
            except ProviderAPIError:
                raise
            except Exception as exc:
                raise ProviderAPIError("comfyui", "network_error", f"Failed polling ComfyUI history: {sanitize_secret_text(str(exc))}") from exc

            if prompt_id in hist:
                for node_out in hist[prompt_id].get("outputs", {}).values():
                    if node_out.get("images"):
                        img_info = node_out["images"][0]
                        break
                if img_info:
                    break
            time.sleep(0.5)

        if not img_info:
            raise ProviderAPIError("comfyui", "timeout", f"ComfyUI job {prompt_id} timed out after {poll_timeout}s.")

        qs = urllib.parse.urlencode({
            "filename": img_info["filename"],
            "subfolder": img_info.get("subfolder", ""),
            "type": img_info.get("type", "output"),
        })
        try:
            with opener.open(f"{url}/view?{qs}", timeout=30) as vr:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(vr.read())
        except ProviderAPIError:
            raise
        except Exception as exc:
            raise ProviderAPIError("comfyui", "download_error", f"Failed downloading ComfyUI output image: {sanitize_secret_text(str(exc))}") from exc

        if prompt_save_path:
            prompt_save_path.parent.mkdir(parents=True, exist_ok=True)
            prompt_save_path.write_text(prompt, encoding="utf-8")

        loc_tag = "local" if is_local else f"remote ({target_host})"
        return GenerationResult(
            provider_used="comfyui",
            status="generated",
            output_path=str(output_path),
            prompt_file=str(prompt_save_path or ""),
            reference_images_sent=len(uploaded_names),
            message=f"Generated via {loc_tag} ComfyUI (refs_uploaded={len(uploaded_names)}) -> {output_path.name}",
        )
