"""RC7 consent, exported image identity and release checks using local fixtures."""
import runpy
import subprocess
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from cursor_studio import __version__
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.providers.base import ExternalUploadConfirmationRequiredError, PaidConfirmationRequiredError
from cursor_studio.providers.gemini import GeminiProvider
from cursor_studio.providers.openai_compat import OpenAICompatProvider
from cursor_studio.schema import ProjectManifest, StageTransitionError
from cursor_studio.services import StudioService

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("provider", [GeminiProvider, OpenAICompatProvider])
@pytest.mark.parametrize("upload", [False, None, "true", 1])
def test_paid_does_not_authorize_image_upload(tmp_path, monkeypatch, provider, upload):
    monkeypatch.setenv("IMAGE_API_BASE", "https://example.invalid/v1")
    monkeypatch.setenv("IMAGE_SUPPORTS_EDITS", "true")
    instance = provider()
    caps = instance.capabilities()
    caps.available = True
    monkeypatch.setattr(instance, "capabilities", lambda: caps)
    refs = [generate_demo_mascot_image(tmp_path / "m.png", size=128)]
    with pytest.raises(ExternalUploadConfirmationRequiredError):
        StudioService._check_generation_consent(caps, refs, True, upload)
    with pytest.raises(ExternalUploadConfirmationRequiredError):
        instance.generate("local fixture", tmp_path / "out.png", refs, confirm_paid=True, confirm_external_upload=upload)
    with pytest.raises(PaidConfirmationRequiredError):
        StudioService._check_generation_consent(caps, refs, 1, True)
    StudioService._check_generation_consent(caps, refs, True, True)


def test_animated_export_identity_and_legacy_rebuild(tmp_path, finish_static_quick):
    svc = StudioService(projects_root=tmp_path)
    img = generate_demo_mascot_image(tmp_path / "m.png", size=128)
    svc.run_quick_single_image(img, "sample", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    svc.update_plan("sample", {"n_frames": 4, "fps": 12})
    finish_static_quick(svc, "sample")
    svc.build_animated("sample")
    svc.approve_stage("sample", "animated_approved", confirmed=True)
    p = svc.project_dir("sample")
    first = p / "stickers_animated/01_Normal.gif"
    original = first.read_bytes()
    for mutation in ("swapped", "tiny", "legacy"):
        if mutation == "swapped":
            first.write_bytes((p / "stickers_animated/04_Busy.gif").read_bytes())
        elif mutation == "tiny":
            Image.new("RGB", (10, 10), "red").save(first)
        else:
            manifest = ProjectManifest.load(p)
            manifest.animated_gif_hashes.clear()
            manifest.save(p)
        assert not ProjectManifest.load(p).is_gate_valid("animated_approved", p)
        for draft in (False, True):
            with pytest.raises(StageTransitionError):
                svc.build_stickers_zip_bytes("sample", kind="animated", allow_draft=draft)
        result = svc.build_animated("sample")
        assert len(result["rendered_states"]) == (17 if mutation == "legacy" else 1)
        assert first.read_bytes() == original
        assert not ProjectManifest.load(p).is_gate_valid("animated_approved", p)
        svc.approve_stage("sample", "animated_approved", confirmed=True)
        svc.build_stickers_zip_bytes("sample", kind="animated")


def test_candidate_version_tag_and_checkout(tmp_path, monkeypatch):
    module = runpy.run_path(str(ROOT / "scripts/check_release.py"))
    check, git = module["preflight"], module["git"]
    monkeypatch.chdir(tmp_path)
    for name in ["pyproject.toml", "src/cursor_studio/__init__.py"]:
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        Path(name).write_bytes((ROOT / name).read_bytes())
    git("init", "-q")
    git("add", ".")
    commit = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture", "--allow-empty")
    git(*commit)
    version, tag = __version__, "v" + __version__
    with pytest.raises(subprocess.CalledProcessError):
        check(version, tag)
    git("tag", tag)
    head = git("rev-parse", "HEAD")
    assert check(version, tag, head, "refs/tags/" + tag) == check(version, "") == head
    for bad in ((version, "v0"), ("0.0.0", ""), (version, "", "bad"), (version, "", head, "refs/tags/v0")):
        with pytest.raises(ValueError):
            check(*bad)
    git(*commit)
    with pytest.raises(ValueError):
        check(version, tag)


@pytest.mark.parametrize("missing", ["LICENSE", "ASSETS_LICENSE.md", "THIRD_PARTY_NOTICES.md"])
def test_wheel_notices_required(tmp_path, missing):
    audit = runpy.run_path(str(ROOT / "scripts/audit_dist.py"))["audit_dist_dir"]
    with zipfile.ZipFile(tmp_path / "candidate.whl", "w") as archive:
        for filename in ("LICENSE", "ASSETS_LICENSE.md", "THIRD_PARTY_NOTICES.md"):
            if filename != missing:
                archive.writestr("sample.dist-info/licenses/" + filename, "notice")
    errors = " ".join(audit(tmp_path))
    assert "missing or empty license file " + missing in errors


def test_service_never_calls_provider_without_both_consents(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from cursor_studio.services import studio_service

    svc = StudioService(projects_root=tmp_path)
    img = generate_demo_mascot_image(tmp_path / "source.png", size=128)
    svc.run_quick_single_image(img, "demo", presets=["C"], platforms=["windows"], animated=False, include_pointer_only=False)
    provider = Mock()
    provider.capabilities.return_value = GeminiProvider().capabilities()
    monkeypatch.setattr(studio_service, "resolve_provider", lambda *a, **kw: (provider, "", ""))
    svc.approve_stage("demo", "planned", confirmed=True)
    for method in (svc.run_pilot, svc.prepare_static_sheets):
        if method == svc.prepare_static_sheets:
            svc.advance_quick("demo")
            svc.approve_stage("demo", "pilot_approved", confirmed=True)
        for options in ({}, {"confirm_external_upload": None}, {"confirm_external_upload": "true"},
                        {"confirm_external_upload": False}, {"confirm_external_upload": 1}):
            with pytest.raises(ExternalUploadConfirmationRequiredError):
                method("demo", confirm_paid=True, **options)
        with pytest.raises(PaidConfirmationRequiredError):
            method("demo", confirm_external_upload=True)
    provider.generate.assert_not_called()
