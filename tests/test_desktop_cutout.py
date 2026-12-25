import pytest

Image = pytest.importorskip("PIL.Image")


def test_cut_out_keeps_only_her_and_trims(tmp_path, monkeypatch):
    from client import cutout

    source = tmp_path / "deskmate.png"
    Image.new("RGB", (100, 100), "white").save(source)
    model = tmp_path / "model.onnx"
    assert not cutout.cut_out(source, tmp_path / "out.png", model)  # no model: nothing cut

    model.write_bytes(b"x")
    def fake_mask(picture, _model):
        alpha = Image.new("L", picture.size, 0)
        alpha.paste(255, (20, 10, 60, 90))
        return alpha
    monkeypatch.setattr(cutout, "mask", fake_mask)
    assert cutout.cut_out(source, tmp_path / "out.png", model)
    out = Image.open(tmp_path / "out.png")
    assert out.size == (40, 80) and out.getpixel((0, 0))[3] == 255

    monkeypatch.setattr(cutout, "mask", lambda picture, _m: Image.new("L", picture.size, 0))
    assert not cutout.cut_out(source, tmp_path / "none.png", model)  # nothing found: keep the picture
