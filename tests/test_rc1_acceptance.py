"""RC1 checks on disposable exports, synthetic images and simulated backends."""
import io
import json
import plistlib
import sys
from types import SimpleNamespace

import pytest
from PIL import Image, ImageFont

from cursor_studio.core import preview_builder, win_applier
from cursor_studio.core.mac_packager import export_macos_cape
from cursor_studio.core.quick_variants import generate_demo_mascot_image
from cursor_studio.core.verifier import verify_cape_structure
from cursor_studio.providers.base import ExternalUploadConfirmationRequiredError, PaidConfirmationRequiredError, ProviderAPIError
from cursor_studio.providers.gemini import GeminiProvider
from cursor_studio.schema import load_default_states
from cursor_studio.services import StudioService


def test_previews_without_system_fonts(tmp_path, monkeypatch):
    fallback = ImageFont.load_default()
    monkeypatch.setattr(preview_builder, "_load_font", lambda size: fallback)
    states = load_default_states()[:1]
    img = Image.new("RGBA", (64, 64), "orange")
    title = "测试 & A <B> — 预览"
    preview_builder.render_pilot_preview([("普通", img)], title, tmp_path / "pilot.png")
    preview_builder.render_static_grid({"Normal": img}, states, title, tmp_path / "grid.png")
    preview_builder.render_real_size_qa({"Normal": img}, states, tmp_path / "qa.png")
    preview_builder.render_animated_grid_gif({"Normal": [img, img]}, states, title, tmp_path / "grid.gif")
    for name in ("pilot.png", "grid.png", "qa.png", "grid.gif"):
        with Image.open(tmp_path / name) as result:
            result.load()
    html = tmp_path / "preview.html"
    preview_builder.write_interactive_preview_html(html, title, states, {}, True)
    assert "测试 &amp; A &lt;B&gt; — 预览" in html.read_text(encoding="utf8")


def test_bundle_integrity_and_incremental_repair(tmp_path, finish_static_quick):
    svc = StudioService(tmp_path)
    ref = generate_demo_mascot_image(tmp_path / "input.png", size=128)
    svc.run_quick_single_image(ref, "batch", animated=False, platforms=["windows"], include_pointer_only=False)
    svc.update_plan("batch", {"n_frames": 4})
    finish_static_quick(svc, "batch")
    root = tmp_path / "batch/dist/windows"
    sub = root / "batch_Static_C"
    archive = root / "batch_Static_C.zip"
    before = (sub / "Help.ani").read_bytes()
    installer = root / "install_cursors.ps1"
    installer.write_bytes(b"")
    assert not svc.verify_project("batch")["overall_passed"]
    archive.write_bytes(b"truncated")
    assert svc.verify_project("batch")["structure"]["status"] == "failed"
    (sub / "Help.ani").write_bytes((sub / "Normal.ani").read_bytes())
    (sub / "Install.inf").write_bytes(b"")
    v = svc.verify_project("batch")
    assert any("Help.ani" in e for e in v["generation"]["errors"])
    assert any("Install.inf" in e for e in v["generation"]["errors"])
    fixed = svc.package_project("batch", presets=["c", "C"], platforms=["windows"], mode="static")
    assert fixed["packaged_count"] == 1 and fixed["cached_count"] == 16
    assert installer.read_text(encoding="utf-8-sig").count('"C" = "batch_Static_C"') == 1
    assert (sub / "Help.ani").read_bytes() == before
    assert svc.verify_project("batch")["overall_passed"]


def test_mousecape_rejects_invalid_plist_ids_hotspots_and_strips(tmp_path):
    states = load_default_states()
    img = Image.new("RGBA", (320, 320), "orange")
    frames = {st["key"]: ([img], (20.0, 20.0)) for st in states}
    cape = export_macos_cape(tmp_path / "test.cape", "Test", "local.test", states, frames)
    good = cape.read_bytes()
    assert verify_cape_structure(cape)[0]
    cape.write_bytes(good[:100])
    assert not verify_cape_structure(cape)[0]
    for field, value in (("HotSpotX", 400), ("HotSpotY", float("nan")), ("FrameCount", 2),
                         ("FrameDuration", 0), ("Representations", None),
                         ("Representations", [None] * 5), ("id", "other")):
        obj = plistlib.loads(good)
        cursors = obj["Cursors"]
        key = next(iter(cursors))
        if field == "id":
            cursors[value] = cursors.pop(key)
        else:
            cursors[key][field] = value
        cape.write_bytes(plistlib.dumps(obj, fmt=plistlib.FMT_BINARY))
        assert not verify_cape_structure(cape)[0], field


def test_restore_simulated_failure_readback_and_corrupt_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(win_applier, "get_user_state_dir", lambda: tmp_path)
    slots = {s["win_reg"]: "" for s in load_default_states()}

    class Registry:
        scheme = "original"
        fail = False

        def read_current(self, states):
            return {"SchemeName": self.scheme, "SchemeSource": 2, "Cursors": slots.copy()}

        def write_scheme(self, name, source, cursors, ordered_paths=None):
            self.scheme = name

        def refresh_cursors(self):
            return not (self.fail and self.scheme == "original")

    reg = Registry()
    backup = win_applier.backup_windows_cursors(backend=reg)
    reg.scheme = "new"
    reg.fail = True
    with pytest.raises(RuntimeError, match="previous scheme restored"):
        win_applier.restore_windows_cursors(confirm_system=True, backend=reg)
    assert reg.scheme == "new"
    reg.fail = False
    assert win_applier.restore_windows_cursors(confirm_system=True, backend=reg)["restored"]
    assert reg.scheme == "original"
    backup.write_text(json.dumps({"Cursors": {}}), encoding="utf8")
    with pytest.raises(ValueError, match="Incomplete"):
        win_applier.restore_windows_cursors(confirm_system=True, backend=reg)
    assert reg.scheme == "original"


def test_gemini_two_references_and_quota_without_sdk_or_network(tmp_path, monkeypatch):
    images = [generate_demo_mascot_image(tmp_path / f"ref{i}.png", size=i) for i in (128, 160)]
    calls = []
    buf = io.BytesIO()
    Image.new("RGBA", (80, 80), "orange").save(buf, "PNG")

    def generate_content(model, contents):
        calls.append([im.size for im in contents[1:]])
        if len(calls) > 1:
            raise RuntimeError("Mock quota 429")
        return SimpleNamespace(parts=[SimpleNamespace(inline_data=SimpleNamespace(data=buf.getvalue()))])

    sdk = SimpleNamespace(Client=lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setitem(sys.modules, "google", SimpleNamespace(genai=sdk))
    monkeypatch.setenv("GEMINI_API_KEY", "simulated")
    provider = GeminiProvider()
    monkeypatch.setattr(provider, "capabilities", lambda: SimpleNamespace(available=True))
    output = tmp_path / "response.png"
    with pytest.raises(PaidConfirmationRequiredError):
        provider.generate("sample", output, images, confirm_paid="true")
    with pytest.raises(ExternalUploadConfirmationRequiredError):
        provider.generate("sample", output, images, confirm_paid=True)
    assert not calls
    result = provider.generate("sample", output, images, confirm_paid=True, confirm_external_upload=True)
    assert result.reference_images_sent == 2 and calls == [[(128, 128), (160, 160)]]
    with pytest.raises(ProviderAPIError, match="quota"):
        provider.generate("sample", output, images, confirm_paid=True, confirm_external_upload=True)
    assert output.read_bytes() == buf.getvalue()
