"""RAW adapter contract tests. Real camera validation is documented separately."""
from __future__ import annotations

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from lenslab.core.image_loader import load_image
from lenslab.core.raw_decoder import decode_raw


@pytest.mark.parametrize("kind,flip,oriented_exif", [("jpeg", 0, False), ("jpeg", 6, False), ("jpeg", 6, True), ("bitmap", 5, False), ("missing", 0, False)])
def test_raw_preview_and_render_contract(tmp_path, monkeypatch, kind, flip, oriented_exif):
    import rawpy
    path = tmp_path / "camera.nef"
    path.write_bytes(b"test container")
    raw_pixels = np.full((40, 60, 3), [100, 120, 140], np.uint8)
    calls = []
    class FakeRaw:
        sizes = SimpleNamespace(width=600, height=400, flip=flip)
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def extract_thumb(self):
            if kind == "missing":
                raise rawpy.LibRawNoThumbnailError()
            if kind == "bitmap":
                return SimpleNamespace(format=rawpy.ThumbFormat.BITMAP, data=raw_pixels)
            buffer = io.BytesIO()
            exif = Image.Exif()
            if oriented_exif:
                exif[274] = 6
            Image.fromarray(raw_pixels).save(buffer, "JPEG", exif=exif)
            return SimpleNamespace(format=rawpy.ThumbFormat.JPEG, data=buffer.getvalue())
        def postprocess(self, **kwargs):
            calls.append(kwargs)
            return raw_pixels
    monkeypatch.setattr(rawpy, "imread", lambda _: FakeRaw())
    image, representation = decode_raw(path, preview=True)
    if kind == "missing":
        assert "demosaiced" in representation
        assert calls[0]["output_bps"] == 8
        assert calls[0]["no_auto_bright"] is True
        assert calls[0]["gamma"] == (2.4, 12.92)
    else:
        assert "embedded" in representation
        assert image.info["lenslab_source_size"] == ((400, 600) if flip in (5, 6) else (600, 400))
        assert image.size == ((40, 60) if flip in (5, 6) else (60, 40))
        loaded = load_image(path, 100, raw_preview=True)
        assert loaded.original_size == image.info["lenslab_source_size"]
        assert loaded.metadata["width"] == loaded.original_size[0]
    image, representation = decode_raw(path, preview=False)
    assert "display referred" in representation
    assert image.size == (60, 40)


def test_missing_rawpy_has_installation_message(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "rawpy", None)
    with pytest.raises(ValueError, match="requires rawpy"):
        decode_raw(tmp_path / "photo.nef")
