"""Cuts a character out of a picture, so that it stands on the desktop with no box around it.

Uses the isnet-anime model (made for drawn characters) through onnxruntime, fully on this PC. Without the model nothing is cut and the
picture stays as it is.
"""

from __future__ import annotations

from pathlib import Path

from server.character import PICTURES, ROOT

MODEL = ROOT / "brain" / "cutout.onnx"
SIZE = 1024  # the model looks at the picture at this size


def mask(picture, model: Path):
    """How much each pixel belongs to the character (a greyscale picture), from the model."""
    import numpy as np
    import onnxruntime as ort
    from PIL import Image

    small = np.asarray(picture.convert("RGB").resize((SIZE, SIZE), Image.LANCZOS), dtype=np.float32) / 255.0
    small = (small - (0.485, 0.456, 0.406)).transpose(2, 0, 1)[None].astype(np.float32)
    session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    out = session.run(None, {session.get_inputs()[0].name: small})[0][0, 0]
    out = (out - out.min()) / max(float(out.max() - out.min()), 1e-6)
    return Image.fromarray((out * 255).astype(np.uint8)).resize(picture.size, Image.LANCZOS)


def cut_out(source: Path, target: Path, model: Path) -> bool:
    """Save the character alone (see-through around it, trimmed) as `target`. False when not possible."""
    if not model.is_file():
        return False
    try:
        from PIL import Image

        with Image.open(source) as image:
            picture = image.convert("RGBA")
        alpha = mask(picture, model)
        picture.putalpha(alpha)
        box = alpha.point(lambda a: 255 if a > 24 else 0).getbbox()
        if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.03 * picture.width * picture.height:
            return False  # found almost nothing: better the picture as it is than a speck
        picture = picture.crop(box)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        picture.save(part, "PNG")
        part.replace(target)
        return True
    except Exception as exc:  # noqa: BLE001 - a picture that can't be cut stays as it was
        print(f"cutout: {type(exc).__name__}: {exc}")
        return False


def dress(source: Path, folder: Path, cut: bool = True, model: Path = MODEL) -> None:
    """Give the character in `folder` this picture: whole for its face, and cut out for the desktop. ValueError when it can't be read."""
    from PIL import Image, ImageOps

    folder.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(source) as image:
            picture = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError) as exc:
        raise ValueError("I couldn't read that picture. Try another one.") from exc
    picture.thumbnail((1400, 1400))
    for old in PICTURES:
        (folder / old).unlink(missing_ok=True)
    bare = picture.getchannel("A").getextrema()[0] < 128  # it has no background already
    picture.save(folder / ("figure.png" if bare else "portrait.png"))
    if not bare and not (cut and cut_out(folder / "portrait.png", folder / "figure.png", model)):
        picture.save(folder / "figure.png")
