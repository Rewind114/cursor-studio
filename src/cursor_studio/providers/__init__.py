"""Provider registry, capability inspection, and automatic graceful fallback to manual mode."""

from __future__ import annotations

import os
from typing import Dict, List, Tuple

from cursor_studio.providers.base import ImageProvider, ProviderCapabilities
from cursor_studio.providers.comfyui import ComfyUIProvider
from cursor_studio.providers.gemini import GeminiProvider
from cursor_studio.providers.manual import ManualProvider
from cursor_studio.providers.openai_compat import OpenAICompatProvider

PROVIDER_CLASSES = {
    "manual": ManualProvider,
    "gemini": GeminiProvider,
    "openai_compat": OpenAICompatProvider,
    "comfyui": ComfyUIProvider,
}


def get_default_provider_name() -> str:
    name = os.environ.get("CURSOR_STUDIO_PROVIDER", "manual").strip().lower()
    return name if name in PROVIDER_CLASSES else "manual"


def list_all_provider_capabilities() -> List[Dict[str, object]]:
    out = []
    for name, cls in PROVIDER_CLASSES.items():
        caps: ProviderCapabilities = cls().capabilities()
        out.append(caps.to_dict())
    return out


def resolve_provider(
    requested: str,
    allow_fallback: bool = True,
) -> Tuple[ImageProvider, str, str]:
    """
    Resolve an ImageProvider by name. If unavailable and `allow_fallback=True`,
    gracefully downgrade to `manual` and return (provider, downgraded_from, downgrade_reason).
    """
    key = (requested or get_default_provider_name()).strip().lower()
    if key not in PROVIDER_CLASSES:
        if allow_fallback:
            return ManualProvider(), key, f"Unknown provider '{key}'; downgraded to manual."
        raise ValueError(f"Unknown image provider: {key}")

    prov = PROVIDER_CLASSES[key]()
    caps = prov.capabilities()
    if caps.available:
        return prov, "", ""

    if allow_fallback:
        return ManualProvider(), key, f"Provider '{key}' unavailable ({caps.reason}); gracefully downgraded to manual."
    raise RuntimeError(f"Provider '{key}' unavailable: {caps.reason}")
