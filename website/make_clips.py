# /// script
# requires-python = ">=3.10"
# dependencies = ["imageio-ffmpeg==0.6.0", "pillow==12.0.0"]
# ///
"""Makes the clips of the site from numbered pictures of the game.

  uv run website/make_clips.py         Make all clips that have pictures.
  uv run website/make_clips.py ride    Make only these clips.

The pictures are JPEG files in the folder "captures/film/SOURCE", with 30 pictures for each second. Git ignores this folder.
"clips.json" has the source, the first second, the length and the crop of each clip. A crop is [left, top, right, bottom].
A clip can have a "cut": the script removes these seconds, because nothing happens in them.
Each clip has no sound. It gets a WebM file (AV1) for each width, and one MP4 file (H.264) for other browsers.
A clip with a "preview" also gets a small animated WebP for the README.
The first frame goes to the folder "captures". Then make_pictures.py makes the still picture of the clip from it.
With "still": "last", this is the last frame. Use it when the end of the clip shows more than the start.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

HERE = Path(__file__).resolve().parent
CAPTURES = HERE.parent / "captures"
OUTPUT = HERE / "assets" / "clips"
RATE = 30
MP4_WIDTH = 960
PREVIEW_RATE = 10


def make(name, spec):
    pictures = sorted((CAPTURES / "film" / spec["source"]).glob("*.jpg"))
    if not pictures:
        print(f"{name}: no pictures in {spec['source']}")
        return
    first = round(spec["start"] * RATE)
    count = round(spec["seconds"] * RATE)
    if first + count > len(pictures):
        raise ValueError(f"{name}: there are only {len(pictures) / RATE:.1f} seconds of pictures")

    left, top, right, bottom = spec["crop"]
    source = ["-framerate", str(RATE), "-start_number", str(int(pictures[first].stem)), "-i", str(pictures[0].parent / "%04d.jpg")]
    metadata = ["-map_metadata", "-1", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]

    def height_for(width):
        # Video formats need even numbers.
        return round((bottom - top) * width / (right - left) / 2) * 2

    cut = [round(second * RATE) - first for second in spec.get("cut", [])]
    if cut:
        count -= cut[1] - cut[0]
        cut = f"select=not(between(n\\,{cut[0]}\\,{cut[1] - 1})),setpts=N/{RATE}/TB,"

    def run(frames, width, *arguments, before="", after=""):
        filters = f"{cut or ''}{before}crop={right - left}:{bottom - top}:{left}:{top},scale={width}:{height_for(width)}:flags=lanczos{after}"
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *source, "-frames:v", frames, "-vf", filters]
        subprocess.run(list(map(str, [*command, *arguments])), check=True)

    still = first + round(spec["seconds"] * RATE) - 1 if spec.get("still") == "last" else first
    with Image.open(pictures[still]) as picture:
        picture.convert("RGB").crop(spec["crop"]).save(CAPTURES / f"{name}.png")

    OUTPUT.mkdir(exist_ok=True)
    for old in OUTPUT.glob(f"{name}[-.]*"):
        if old.stem.removeprefix(name).lstrip("-").isdigit() or old.stem == name:
            old.unlink()
    colors = ":out_range=tv:out_color_matrix=bt709,format=yuv420p"
    for width in spec["widths"]:
        run(count, width, "-c:v", "libaom-av1", "-crf", spec.get("av1", 40), "-b:v", 0, "-cpu-used", 4, "-row-mt", 1, "-tiles", "2x1",
            *metadata, OUTPUT / f"{name}-{width}.webm", after=colors)
    run(count, min(MP4_WIDTH, max(spec["widths"])), "-c:v", "libx264", "-preset", "veryslow", "-crf", spec.get("h264", 28),
        "-movflags", "+faststart", *metadata, OUTPUT / f"{name}.mp4", after=colors)

    if "preview" in spec:
        with tempfile.TemporaryDirectory() as folder:
            run(count * PREVIEW_RATE // RATE, spec["preview"], Path(folder) / "%04d.png", before=f"fps={PREVIEW_RATE},")
            frames = [Image.open(path).convert("RGB") for path in sorted(Path(folder).glob("*.png"))]
            frames[0].save(OUTPUT / f"{name}.webp", save_all=True, append_images=frames[1:], duration=1000 // PREVIEW_RATE,
                           loop=0, quality=spec.get("webp", 40), method=6)

    files = sorted(path for path in OUTPUT.glob(f"{name}[-.]*") if path.stem in {name, *(f"{name}-{w}" for w in spec["widths"])})
    print(f"{name}: {count / RATE:.1f} s, " + ", ".join(f"{path.name} {path.stat().st_size // 1024} KB" for path in files))


def main():
    specs = json.loads((HERE / "clips.json").read_text(encoding="utf-8"))
    for name in sys.argv[1:] or specs:
        make(name, specs[name])


if __name__ == "__main__":
    main()
