"""Synthetic local matting fixtures. No network, weights or artwork needed."""
import numpy as np
from PIL import Image, ImageDraw
from cursor_studio.core import figure


def test_soft_hair_without_colour_spill():
    rgb = Image.new("RGBA", (30, 24), "lime")
    mask = Image.new("L", rgb.size)
    ImageDraw.Draw(rgb).rectangle((4, 4, 16, 20), fill="purple")
    ImageDraw.Draw(mask).rectangle((4, 4, 16, 20), fill=255)
    mask.putpixel((17, 9), 90)
    out = figure.refine(rgb, mask)
    assert out.getpixel((17, 9))[3] == 90
    assert out.getpixel((17, 9))[1] < 230
    assert out.getpixel((0, 0)) == (0, 0, 0, 0)


def test_detached_islands_and_fine_strands():
    a = Image.new("L", (320, 180))
    d = ImageDraw.Draw(a)
    d.rectangle((120, 60, 190, 130), 255)
    d.line((120, 70, 30, 14), 105)
    d.rectangle((260, 45, 280, 55), 255)
    out = figure.connected(a, [[.45, .5], [.55, .5]])
    assert out.getpixel((30, 14)) == 105
    assert not out.getpixel((270, 50))
    assert figure.connected(a, [[0, 0], [.1, 0]]) is None


def test_full_height_and_eye_mapping():
    a = Image.new("RGBA", (240, 400))
    ImageDraw.Draw(a).rectangle((20, 10, 219, 389), fill="ivory")
    out, pair = figure.prepare(a, [[.4, .25], [.6, .25]])
    assert out.size == (512, 512)
    assert out.getbbox()[1::2] == (14, 498)
    assert abs(pair[0][1]*512 - (14+90*484/380)) < .01
    assert abs(pair[0][0]*512 - (128 + 76*255/200)) < .01


def test_dark_subject_gains_contrast():
    a = Image.new("RGBA", (128, 128))
    ImageDraw.Draw(a).rectangle((30, 30, 98, 98), fill=(32, 28, 55, 255))
    b = figure.enhance(a)
    assert all(np.array(b.getpixel((64,64))[:3]) > [32, 28, 55])
    assert b.getpixel((28,64))[3] > 100
    assert not b.getpixel((0,0))[3]
    white = Image.new("RGBA", (20,20), "white")
    assert figure.enhance(white).tobytes() == white.tobytes()


def test_bad_or_missing_model_falls_back(tmp_path, monkeypatch):
    f = tmp_path / "missing.onnx"
    monkeypatch.setattr(figure, "model_path", lambda: f)
    for present in [False, True]:
        if present:
            f.write_bytes(b"bad")
        assert figure.prepare(Image.new("RGBA", (64,64), "red"), []) is None


def test_letterbox_roundtrip(monkeypatch, tmp_path):
    class Fake:
        name = "frame"

        def get_inputs(self):
            return [self]

        def run(self, _, feeds):
            a = feeds[self.name]
            assert a.shape == (1, 3, 1024, 1024)
            return [a[:, :1]]
    monkeypatch.setattr(figure, "model_path", lambda: tmp_path / "fake")
    (tmp_path / "fake").touch()
    monkeypatch.setattr(figure, "_session", lambda p: Fake())
    for size in [(256,128),(128,256)]:
        im = Image.new("RGB", size)
        ImageDraw.Draw(im).rectangle((15, 26, 75, 95), fill="red")
        box = figure.matte(im).point(lambda v: 255 if v>128 else 0).getbbox()
        assert box == (15,26,76,96)
