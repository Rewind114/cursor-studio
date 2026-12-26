"""Pluggable image generation provider base classes, security helpers, multipart uploader, error taxonomy, and prompt builders."""

from __future__ import annotations

import ipaddress
import mimetypes
import os
import re
import urllib.parse
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cursor_studio.schema import ProjectManifest


class PaidConfirmationRequiredError(PermissionError):
    """Raised when a paid external API image provider is invoked without explicit `confirm_paid is True`."""


class ExternalUploadConfirmationRequiredError(PermissionError):
    """Raised when transmitting images/prompts to a remote external service without explicit `confirm_external_upload is True`."""


_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{8,}", re.IGNORECASE),
    re.compile(r"([?&](?:key|api_key|token|access_token)=)[^&\s'\"]+", re.IGNORECASE),
    re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{20,})\b"),
]


def sanitize_secret_text(text: str) -> str:
    """Scrub API keys, bearer tokens, and active secret environment values from logs/errors."""
    if not text:
        return ""
    out = str(text)
    for env_key in ("GEMINI_API_KEY", "IMAGE_API_KEY", "OPENAI_API_KEY"):
        val = os.environ.get(env_key, "").strip()
        if len(val) >= 6:
            out = out.replace(val, "[REDACTED]")
    out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[2].sub("[REDACTED]", out)
    return out


def is_loopback_url(url: str) -> Tuple[bool, str]:
    """
    Classify whether an HTTP(S) URL strictly targets the local loopback interface.
    Returns (is_loopback, normalized_host_port).
    Only `localhost`, `127.0.0.0/8`, and `::1` are treated as loopback; 0.0.0.0, LAN IPs,
    and external hostnames are strictly classified as remote.
    """
    parsed = urllib.parse.urlparse((url or "").strip())
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    netloc = parsed.netloc or host
    if scheme not in ("http", "https") or not host:
        return False, netloc or (url or "")
    if host == "localhost":
        return True, netloc
    try:
        ip = ipaddress.ip_address(host)
        return bool(ip.is_loopback), netloc
    except ValueError:
        return False, netloc


class ProviderAPIError(RuntimeError):
    """Structured error for online/local image generation backends with sanitized diagnostics."""

    def __init__(self, provider: str, code: str, message: str, http_status: Optional[int] = None):
        clean_msg = sanitize_secret_text(message)
        super().__init__(f"[{provider}:{code}] {clean_msg}")
        self.provider = provider
        self.code = code
        self.http_status = http_status
        self.detail = clean_msg
        self.retryable = code in ("rate_limited", "upstream_5xx", "timeout", "network_error")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": str(self),
            "provider": self.provider,
            "code": self.code,
            "http_status": self.http_status,
            "retryable": self.retryable,
            "detail": self.detail,
        }


def classify_http_error(provider: str, status: int, body_preview: str) -> ProviderAPIError:
    snippet = sanitize_secret_text(body_preview.strip().replace("\n", " ")[:240])
    if status in (401, 403):
        return ProviderAPIError(provider, "auth_error", f"Authentication failed (HTTP {status}). Check API key/permissions. {snippet}", status)
    if status == 429:
        return ProviderAPIError(provider, "rate_limited", f"Rate limit or quota exceeded (HTTP 429). Try later or fallback to manual mode. {snippet}", status)
    if 500 <= status <= 599:
        return ProviderAPIError(provider, "upstream_5xx", f"Upstream server error (HTTP {status}). {snippet}", status)
    return ProviderAPIError(provider, "http_error", f"Request rejected (HTTP {status}): {snippet}", status)


def encode_multipart_formdata(
    fields: List[Tuple[str, str]],
    files: List[Tuple[str, Path]],
) -> Tuple[bytes, str]:
    """Pure-stdlib RFC 7578 multipart/form-data encoder for reference image uploads."""
    boundary = f"----CursorStudioBoundary{uuid.uuid4().hex}"
    body = bytearray()

    for name, val in fields:
        body += f"--{boundary}\r\n".encode("utf-8")
        body += f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8")
        body += str(val).encode("utf-8") + b"\r\n"

    for field_name, file_path in files:
        mime, _ = mimetypes.guess_type(str(file_path))
        content_type = mime or "application/octet-stream"
        data = file_path.read_bytes()
        body += f"--{boundary}\r\n".encode("utf-8")
        body += (
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        body += data + b"\r\n"

    body += f"--{boundary}--\r\n".encode("utf-8")
    return bytes(body), f"multipart/form-data; boundary={boundary}"


@dataclass
class ProviderCapabilities:
    name: str
    display_name: str
    supports_reference_image: bool
    supports_batch_grid: bool
    is_paid_api: bool
    requires_network: bool
    available: bool
    reason: str = ""
    fallback_target: str = "manual"
    reference_mode: str = "none"  # "manual_attach" | "multipart_edits" | "upload_placeholder" | "inline_multimodal" | "none"
    is_remote: bool = False
    target_host: str = ""
    requires_upload_confirmation: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GenerationResult:
    provider_used: str
    status: str  # "generated" | "awaiting_manual" | "already_exists"
    output_path: str
    prompt_file: str = ""
    downgraded_from: str = ""
    downgrade_reason: str = ""
    reference_images_sent: int = 0
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ImageProvider(ABC):
    @abstractmethod
    def capabilities(self) -> ProviderCapabilities:
        ...

    @abstractmethod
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
        ...


def build_pilot_prompt(manifest: ProjectManifest, language: Optional[str] = None) -> str:
    from cursor_studio.prompts.engine import build_pilot_card
    return build_pilot_card(manifest).to_markdown(language)


def build_static_batch_prompts(manifest: ProjectManifest) -> Dict[str, str]:
    from cursor_studio.prompts.engine import build_static_sheet_cards
    return {k: card.to_markdown() for k, card in build_static_sheet_cards(manifest).items()}
