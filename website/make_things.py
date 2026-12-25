# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow==12.0.0", "numpy==2.2.6"]
# ///
"""Makes the pictures of the items and machines for the recipes.

  uv run website/make_things.py        Make all pictures that are new.
  uv run website/make_things.py egg    Make only these pictures again.

"recipes.json" has the names. The folder "captures/items" has two pictures of each thing from the game, one on black
and one on white. Git ignores this folder. The difference between both pictures shows which parts are transparent.
The game made these pictures with 70 and with 55 percent of its light. "light" in "recipes.json" is the percentage for
one thing. White things need less light and yellow things need more, so that their colours look right.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
CAPTURES = HERE.parent / "captures" / "items"
OUTPUT = HERE / "assets" / "img" / "things"
SIZE = 300
LIGHT = 70
LOW_LIGHT = 55


def read(path):
    """Returns the light of each pixel. The numbers in a PNG file are not proportional to the light."""
    with Image.open(path) as image:
        values = np.asarray(image.convert("RGB"), dtype=np.float64) / 255
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def cut_out(black, white, gain):
    alpha = np.clip(1 - (white - black).mean(axis=2, keepdims=True), 0, 1)
    alpha[alpha < 0.004] = 0
    light = np.clip(gain * np.divide(black, alpha, out=np.zeros_like(black), where=alpha > 0), 0, 1)
    values = np.where(light <= 0.0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - 0.055)
    image = Image.fromarray((np.dstack([values, alpha]) * 255 + 0.5).astype(np.uint8), "RGBA")
    return image.crop(image.getbbox())


def make(name, thing):
    light = thing.get("light", LIGHT)
    captured = LOW_LIGHT if light <= LOW_LIGHT else LIGHT
    black, white = (read(CAPTURES / f"{thing['source']}-{captured}-{color}.png") for color in ("black", "white"))
    image = cut_out(black, white, light / captured)
    image.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    path = OUTPUT / f"{name}.webp"
    image.save(path, quality=80, alpha_quality=50, method=6)
    print(f"{path.name}: {image.width}x{image.height}, {path.stat().st_size / 1024:.1f} KB")


def main():
    things = json.loads((HERE / "recipes.json").read_text(encoding="utf-8"))["things"]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for old in OUTPUT.glob("*.webp"):
        if old.stem not in things:
            old.unlink()
    for name in sys.argv[1:] or [name for name in things if not (OUTPUT / f"{name}.webp").is_file()]:
        make(name, things[name])


if __name__ == "__main__":
    main()
