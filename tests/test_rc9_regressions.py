"""Offline RC9 checks. Only synthetic images and temporary projects."""
from PIL import Image, ImageDraw
import pytest

from cursor_studio.core.chroma_extractor import remove_background
from cursor_studio.core.layout_engine import compose_pointer_only_frame
from cursor_studio.core.live2d_animator import animate_sprite_frames, detect_eyes_universal, render_particles
from cursor_studio.core.motion import EYE_STYLES, checked_motion, motion_settings
from cursor_studio.core.pointer_engine import POINTER_HOTSPOTS_256, render_pointer_icon
from cursor_studio.core.preview_builder import write_interactive_preview_html
from cursor_studio.schema import load_pointer_styles


def test_eye_expression_masks_and_manual_priority():
    face = Image.new("RGBA", (256, 256), "#f9dbc8")
    eyes = [[96, 108, 10, 9], [160, 108, 10, 9]]
    for x, y, *_ in eyes:
        ImageDraw.Draw(face).ellipse((x-8,y-8,x+8,y+8), fill="#9257bc")
    assert motion_settings({})["eye_style"] == "blink"
    with pytest.raises(ValueError):
        checked_motion({}, {"eye_style": "unknown"})
    effects = set()
    legacy = ("blink", "wink", "sleepy", "glint")
    assert set(legacy) <= set(EYE_STYLES)
    for style in legacy:
        spec = {"motion_preset": "still", "blink": True, "eye_style": style}
        frames = animate_sprite_frames(face, spec, {}, eye_override=eyes)
        assert frames[0].tobytes() == face.tobytes()
        effects.add(frames[17].tobytes())
        if style == "wink":
            assert frames[17].crop((128,0,256,256)).tobytes() == face.crop((128,0,256,256)).tobytes()
            assert frames[17].tobytes() != face.tobytes()
    assert len(effects) == 4


def test_small_light_iris_pair_and_missing_eye():
    im = Image.new("RGBA", (256,256))
    pen = ImageDraw.Draw(im)
    pen.rectangle((40,10,216,245), fill="#343352")
    pen.ellipse((83,45,173,119), fill="#ffe9dd")
    for x in (113,143):
        pen.ellipse((x-6,81,x+6,92), fill="#b795e0")
        pen.rectangle((x-7,80,x+7,83), fill="#352c45")
    eyes = detect_eyes_universal(im)
    assert len(eyes) == 2 and all(abs(ex-x) <= 4 and abs(ey-86) <= 4
                                  for (ex,ey,*_), x in zip(eyes,(113,143)))
    pen.rectangle((134,78,152,94), fill="#ffe9dd")
    assert not detect_eyes_universal(im)


def test_comic_paths_visible_and_distinct():
    effects = set()
    for kind in ("question", "exclaim", "note", "heart", "sleep", "sweat", "tears"):
        layer = render_particles(kind, 128, (10,8,118,120), .35, {}, [(50,50,6,5),(78,50,6,5)])
        assert layer.getbbox()
        effects.add(layer.tobytes())
    assert len(effects) == 7


@pytest.mark.parametrize("key", ["HandWriting", "Precision", "Busy"])
def test_pointer_tools_are_distinct_animated_and_registered(key):
    styles = load_pointer_styles()["styles"]
    firsts = set()
    for style in styles:
        motion = set()
        for angle in (15,105,195,285):
            icon, hs = render_pointer_icon(key, {}, style, spinner_angle_deg=angle)
            assert hs == POINTER_HOTSPOTS_256[key]
            _, click = compose_pointer_only_frame(icon, hs, key)
            if angle == 15:
                anchor = click
                firsts.add(icon.tobytes())
            assert anchor == click
            motion.add(icon.tobytes())
        assert len(motion) >= 2, style
    assert len(firsts) == len(styles) == 20


def test_green_cleanup_is_optional_and_bounded():
    image = Image.new("RGBA",(200,200))
    draw = ImageDraw.Draw(image)
    draw.rectangle((20,20,180,180),fill="#554455")
    draw.rectangle((50,50,56,56),fill="#00ff00")
    draw.rectangle((80,80,145,145),fill="#00ff00")
    draw.rectangle((20,40,22,42),fill="#00ff00")
    assert remove_background(image).getpixel((54,54))[3] == 255
    clean = remove_background(image, clean_green=True)
    assert clean.getpixel((54,54)) == (0,0,0,0)
    assert clean.getpixel((100,100))[3] == clean.getpixel((21,41))[3] == 255


def test_gallery_escapes_project_labels_and_static_only(tmp_path):
    key = "HandWriting"
    st = {"key": key, "id": 7, "cn": "</script><img>", "en": "Pen"}
    page = write_interactive_preview_html(tmp_path/"preview.html", "<tag>", [st], {}, False,
                                          "#ff00ff;</style><script>")
    html = page.read_text(encoding="utf8")
    assert html.count("</script>") == 1 and "<tag>" not in html
    assert "const available = false" in html and "previews/pointer/" in html
    assert "setInterval" in html and "https://" not in html
