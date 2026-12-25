# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow==12.0.0"]
# ///
"""Makes the pictures of the site from screenshots of the game.

  uv run website/make_pictures.py            Make all pictures that have a screenshot.
  uv run website/make_pictures.py hero-day   Make only these pictures.

The screenshots are PNG files in the folder "captures". Git ignores this folder.
"pictures.json" has the crop and the widths of each picture. The script crops and scales. It changes nothing else.
Each picture gets one AVIF file for each width and one JPEG file for old browsers and the README.
"""
import json
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
CAPTURES = HERE.parent / "captures"
OUTPUT = HERE / "assets" / "img"
JPEG_WIDTH = 1280


def make(name, spec):
    source = CAPTURES / (spec.get("source", name) + ".png")
    if not source.is_file():
        print(f"{name}: no screenshot {source.name}")
        return
    with Image.open(source) as image:
        image = image.convert("RGB")
    if "crop" in spec:
        image = image.crop(spec["crop"])
    if max(spec["widths"]) > image.width:
        raise ValueError(f"{name}: a width is larger than the screenshot")
    for old in OUTPUT.glob(f"{name}-[0-9]*"):
        old.unlink()

    def save(width, suffix, **options):
        size = (width, round(image.height * width / image.width))
        path = OUTPUT / f"{name}-{width}{suffix}"
        image.resize(size, Image.Resampling.LANCZOS).save(path, **options)
        print(f"{path.name}: {size[0]}x{size[1]}, {path.stat().st_size // 1024} KB")

    for width in spec["widths"]:
        save(width, ".avif", quality=58, speed=3)
    save(min(JPEG_WIDTH, max(spec["widths"])), ".jpg", quality=80, optimize=True, progressive=True)


def main():
    specs = json.loads((HERE / "pictures.json").read_text(encoding="utf-8"))
    for name in sys.argv[1:] or specs:
        make(name, specs[name])


if __name__ == "__main__":
    main()
