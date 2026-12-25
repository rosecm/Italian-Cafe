"""Builds the site into the folder "_site" and checks the result. It needs Python 3.10 or newer.

  uv run --no-project --with-requirements website/requirements.txt website/build.py

To see the site, start a web server in the folder:

  python -m http.server --directory _site

The page works below any path, because all its links are relative.
"""
import base64
import hashlib
import json
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from fontTools import subset
from jinja2 import Environment, FileSystemLoader, StrictUndefined

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT = ROOT / "_site"

SITE_URL = "https://rosecm.github.io/Italian-Cafe/"
DESCRIPTION = (
    "A mod for PlateUp! that moves your restaurant to an Italian piazza, with tables outside, "
    "takeout and deliveries by Vespa. Coming soon."
)

# The letters that scripts/check_text.py permits.
FONT_LETTERS = "".join(map(chr, [*range(0x20, 0x7F), 0xA9, *range(0xC0, 0x100)]))


def build_fonts(source, target):
    """Converts the fonts to WOFF2 and keeps only the letters of the page."""
    options = subset.Options(flavor="woff2", layout_features=["*"])
    for path in sorted(source.glob("*.ttf")):
        font = subset.load_font(path, options)
        subsetter = subset.Subsetter(options)
        subsetter.populate(text=FONT_LETTERS)
        subsetter.subset(font)
        subset.save_font(font, target / f"{path.stem}.woff2", options)


def list_pictures(folder):
    """Returns the files of each picture. "pictures.json" has the names, and make_pictures.py makes the files."""
    pictures = {}
    for name, spec in json.loads((HERE / "pictures.json").read_text(encoding="utf-8")).items():
        largest = max(spec["widths"])
        files = {}
        for type_ in ("avif", "jpg"):
            paths = folder.glob(f"{name}-[0-9]*.{type_}")
            widths = sorted(int(path.stem.rpartition("-")[2]) for path in paths)
            files[type_] = [{"url": f"assets/img/{name}-{width}.{type_}", "width": width} for width in widths]
        if [file["width"] for file in files["avif"]] != sorted(spec["widths"]) or len(files["jpg"]) != 1:
            raise ValueError(f"The files of the picture {name} are not complete. Run make_pictures.py.")
        width, height = jpeg_size(folder / f"{name}-{files['jpg'][0]['width']}.jpg")
        pictures[name] = {**files, "width": largest, "height": round(height * largest / width)}
    return pictures


def list_clips():
    """Returns the files of each clip. "clips.json" has the names, and make_clips.py makes the files."""
    clips = {}
    for name, spec in json.loads((HERE / "clips.json").read_text(encoding="utf-8")).items():
        webm = [{"url": f"assets/clips/{name}-{width}.webm", "width": width} for width in sorted(spec["widths"])]
        clips[name] = {"webm": webm, "mp4": f"assets/clips/{name}.mp4"}
    return clips


def jpeg_size(path):
    data = path.read_bytes()
    position = 2
    while data[position] == 0xFF:
        marker, length = data[position + 1], int.from_bytes(data[position + 2:position + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = (int.from_bytes(data[position + i:position + i + 2], "big") for i in (5, 7))
            return width, height
        position += 2 + length
    raise ValueError(f"{path.name} is not a JPEG file")


def build(output):
    shutil.copytree(HERE / "assets", output / "assets", ignore=shutil.ignore_patterns("*.ttf", "*.webp"))
    build_fonts(HERE / "assets" / "fonts", output / "assets" / "fonts")

    def versioned(url):
        """A browser keeps old files for some time. A new version gets a new address."""
        return f"{url}?v={hashlib.sha256((output / url).read_bytes()).hexdigest()[:8]}"

    environment = Environment(
        loader=FileSystemLoader(HERE / "templates"), undefined=StrictUndefined, autoescape=True,
        trim_blocks=True, lstrip_blocks=True)
    environment.globals["pictures"] = list_pictures(HERE / "assets" / "img")
    environment.globals["clips"] = list_clips()
    page = environment.get_template("index.html").render(
        site_url=SITE_URL,
        description=DESCRIPTION,
        css=versioned("assets/css/site.css"),
        js=versioned("assets/js/site.js"),
        fonts={"sign": "assets/fonts/Caprasimo-Regular.woff2", "text": "assets/fonts/Rosario-Variable.woff2"},
    )
    (output / "index.html").write_text(page.lstrip(), encoding="utf-8", newline="\n")


def build_trivia(output):
    """Puts the questions and the fonts into the one page of the trivia game. The page makes no requests."""
    questions = []
    for path in sorted((ROOT / "trivia" / "questions").glob("batch-*.json")):
        questions += json.loads(path.read_text(encoding="utf-8"))
    data = json.dumps(questions, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    fonts = ""
    for family, name in (("Caprasimo", "Caprasimo-Regular"), ("Rosario", "Rosario-Variable")):
        font = base64.b64encode((output / "assets" / "fonts" / f"{name}.woff2").read_bytes()).decode()
        fonts += (f'@font-face {{ font-family: "{family}"; font-weight: 300 700; '
                  f'src: url("data:font/woff2;base64,{font}") format("woff2"); }}\n')
    page = (ROOT / "trivia" / "index.html").read_text(encoding="utf-8")
    for mark, text in (('type="application/json">[]<', f'type="application/json">{data}<'), ("/* FONTS */", fonts)):
        if page.count(mark) != 1:
            raise ValueError(f"trivia/index.html must have this text one time: {mark}")
        page = page.replace(mark, text)
    (output / "trivia").mkdir()
    (output / "trivia" / "index.html").write_text(page, encoding="utf-8", newline="\n")


class PageReader(HTMLParser):
    """Collects the data that check_page needs."""

    def __init__(self):
        super().__init__()
        self.ids, self.files, self.links, self.headings, self.errors = set(), [], [], [], []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if "id" in attributes:
            if attributes["id"] in self.ids:
                self.errors.append(f"the id {attributes['id']} is not unique")
            self.ids.add(attributes["id"])
        if re.fullmatch("h[1-6]", tag):
            self.headings.append(int(tag[1]))
        if tag == "img" and not {"alt", "width", "height"} <= attributes.keys():
            self.errors.append(f"an image has no alt, width or height: {attributes.get('src')}")
        if tag == "video" and not {"width", "height", "muted", "loop"} <= attributes.keys():
            self.errors.append("a clip has no width or height, or it has sound")
        is_link = tag == "a" or attributes.get("rel") == "canonical"
        for key in ("href", "src", "poster"):
            if attributes.get(key):
                (self.links if is_link else self.files).append(attributes[key])
        self.files += [part.split()[0] for part in attributes.get("srcset", "").split(",") if part.strip()]
        if attributes.get("property") == "og:image":
            self.files.append(attributes["content"].removeprefix(SITE_URL))


def check_page(output):
    """Returns the problems of the built page: missing files, requests to other hosts, and wrong headings."""
    page = PageReader()
    page.feed((output / "index.html").read_text(encoding="utf-8"))
    errors = page.errors

    def check_file(url, folder):
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or url.startswith("/"):
            errors.append(f"the address is not relative: {url}")
        elif not (folder / unquote(parts.path)).is_file():
            errors.append(f"the file does not exist: {url}")

    for url in page.files:
        check_file(url, output)
    for path in output.rglob("*.css"):
        for url in re.findall(r"url\([\"']?([^\"')]+)", path.read_text(encoding="utf-8")):
            check_file(url, path.parent)
    for url in page.links:
        if url.startswith("#"):
            if url[1:] not in page.ids:
                errors.append(f"the link has no target: {url}")
        elif not url.startswith("https://"):
            check_file(url, output)
    if page.headings.count(1) != 1 or page.headings[0] != 1:
        errors.append("the page must start with its only h1")
    for before, after in zip(page.headings, page.headings[1:]):
        if after > before + 1:
            errors.append(f"an h{after} comes after an h{before}")
    return errors


def main():
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir()
    build(OUTPUT)
    build_trivia(OUTPUT)
    errors = check_page(OUTPUT)
    for error in errors:
        print(f"index.html: {error}")
    size = sum(path.stat().st_size for path in OUTPUT.rglob("*") if path.is_file())
    print(f"{OUTPUT.name}: {size / 1e6:.1f} MB, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
