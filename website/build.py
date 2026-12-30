"""Builds the site into the folder "_site" and checks the result. It needs Python 3.10 or newer.

  uv run --no-project --with-requirements website/requirements.txt website/build.py

To see the site, start a web server in the folder:

  python -m http.server --directory _site

The page works below any path, because all its links are relative.
"""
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
from markupsafe import Markup, escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT = ROOT / "_site"

SITE_URL = "https://rosecm.github.io/Italian-Cafe/"
REPOSITORY_URL = "https://github.com/rosecm/Italian-Cafe"
WORKSHOP_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id="
WORKSHOP_ITEMS = {"mod": "3851898386", "kitchenlib": "2898069883"}

# Each page has its own folder and template. The description is for search engines and link previews.
PAGES = {
    "": ("index.html", (
        "A mod for PlateUp! that moves your restaurant to an Italian piazza, with tables outside, "
        "takeout and deliveries by Vespa. Coming soon on the Steam Workshop.")),
    "how-to-play/": ("how-to-play.html", (
        "See how to make the dishes of Italian Cafe, a mod for PlateUp!, and how to ride the Vespa, "
        "step by step with moving pictures.")),
    "changelog/": ("changelog.html", "The changes in each version of Italian Cafe, a mod for PlateUp!"),
}

# The parts of a recipe step that "recipes.json" can leave out.
STEP = {"on": None, "start": None, "first": None, "stages": [], "left": None, "back": None, "seconds": None, "burns": None}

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


def list_pictures(folder, root):
    """Returns the files of each picture. "pictures.json" has the names, and make_pictures.py makes the files."""
    pictures = {}
    for name, spec in json.loads((HERE / "pictures.json").read_text(encoding="utf-8")).items():
        largest = max(spec["widths"])
        files = {}
        for type_ in ("avif", "jpg"):
            paths = folder.glob(f"{name}-[0-9]*.{type_}")
            widths = sorted(int(path.stem.rpartition("-")[2]) for path in paths)
            files[type_] = [{"url": f"{root}assets/img/{name}-{width}.{type_}", "width": width} for width in widths]
        if [file["width"] for file in files["avif"]] != sorted(spec["widths"]) or len(files["jpg"]) != 1:
            raise ValueError(f"The files of the picture {name} are not complete. Run make_pictures.py.")
        width, height = jpeg_size(folder / f"{name}-{files['jpg'][0]['width']}.jpg")
        pictures[name] = {**files, "width": largest, "height": round(height * largest / width)}
    return pictures


def list_clips(root):
    """Returns the files of each clip. "clips.json" has the names, and make_clips.py makes the files."""
    clips = {}
    for name, spec in json.loads((HERE / "clips.json").read_text(encoding="utf-8")).items():
        webm = [{"url": f"{root}assets/clips/{name}-{width}.webm", "width": width} for width in sorted(spec["widths"])]
        clips[name] = {"webm": webm, "mp4": f"{root}assets/clips/{name}.mp4"}
    return clips


def list_recipes(folder, root):
    """Returns the groups of recipes with the picture of each thing. make_things.py makes the pictures."""
    data = json.loads((HERE / "recipes.json").read_text(encoding="utf-8"))
    things = {}
    for name, thing in data["things"].items():
        width, height = webp_size(folder / f"{name}.webp")
        things[name] = {"name": thing["name"], "url": f"{root}assets/img/things/{name}.webp",
                        "width": width, "height": height}
    for group in data["groups"]:
        for recipe in group["recipes"]:
            recipe["steps"] = [STEP | step for step in recipe["steps"]]
            recipe.setdefault("tips", [])
    return {**data, "things": things}


def read_changelog():
    """Returns the versions of "changelog.md", the newest one first. The file is a copy of CHANGELOG.md of the mod."""
    releases = []
    for line in (HERE / "changelog.md").read_text(encoding="utf-8").splitlines():
        if not line or line == "# Changelog":
            continue
        if version := re.fullmatch(r"## \[([\d.]+)\] - (\d{4}-\d\d-\d\d)", line):
            part = {"title": None, "intro": [], "changes": []}
            releases.append({"version": version[1], "date": version[2], "groups": [part]})
        elif line.startswith("### "):
            part = {"title": line[4:], "intro": [], "changes": []}
            releases[-1]["groups"].append(part)
        elif line.startswith("- "):
            part["changes"].append(format_line(line[2:]))
        elif line.startswith(("#", "*", " ", "[")):
            raise ValueError(f"changelog.md has a line that the site cannot show: {line}")
        else:
            part["intro"].append(format_line(line))
    return releases


def format_line(line):
    """Changes bold text and web addresses to HTML."""
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(escape(line)))
    return Markup(re.sub(r"https://[^\s<]*[^\s<.,)]", r'<a href="\g<0>">\g<0></a>', text))


def list_addresses(version):
    """Returns the addresses outside the site. The ZIP file and its hash are in the GitHub release of this version."""
    release = f"{REPOSITORY_URL}/releases/download/v{version}"
    return {**{name: WORKSHOP_URL + item for name, item in WORKSHOP_ITEMS.items()},
            "zip": f"{release}/ItalianCafe-v{version}.zip",
            "sums": f"{release}/SHA256SUMS.txt",
            "feedback": f"{REPOSITORY_URL}/issues"}


def webp_size(path):
    """Reads the size from a WebP file with transparent parts. Such a file starts with a "VP8X" block."""
    data = path.read_bytes()
    if data[12:16] != b"VP8X":
        raise ValueError(f"{path.name} is not a WebP file with transparent parts")
    return tuple(int.from_bytes(data[start:start + 3], "little") + 1 for start in (24, 27))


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


def not_for_site(folder, names):
    """The site uses smaller font files. Only the README shows the WebP pictures beside the clips."""
    return [name for name in names if name.endswith(".ttf") or Path(folder).name == "clips" and name.endswith(".webp")]


def build(output):
    shutil.copytree(HERE / "assets", output / "assets", ignore=not_for_site)
    build_fonts(HERE / "assets" / "fonts", output / "assets" / "fonts")
    for folder, (template, description) in PAGES.items():
        page = render(output, template, "../" * folder.count("/"), page_url=SITE_URL + folder, description=description)
        (output / folder).mkdir(exist_ok=True)
        (output / folder / "index.html").write_text(page.lstrip(), encoding="utf-8", newline="\n")


def render(output, template, root, **values):
    """Returns the HTML of a page. "root" is the way from the page to the first page of the site."""

    def versioned(url):
        """A browser keeps old files for some time. A new version gets a new address."""
        return f"{root}{url}?v={hashlib.sha256((output / url).read_bytes()).hexdigest()[:8]}"

    environment = Environment(
        loader=FileSystemLoader(HERE / "templates"), undefined=StrictUndefined, autoescape=True,
        trim_blocks=True, lstrip_blocks=True)
    images = HERE / "assets" / "img"
    releases = read_changelog()
    environment.globals.update(
        site_url=SITE_URL, root=root, versioned=versioned, pictures=list_pictures(images, root),
        clips=list_clips(root), recipes=list_recipes(images / "things", root),
        releases=releases, version=releases[0]["version"], links=list_addresses(releases[0]["version"]))
    return environment.get_template(template).render(values)


class PageReader(HTMLParser):
    """Collects the data that check_page needs."""

    def __init__(self):
        super().__init__()
        self.ids, self.files, self.site_files = set(), [], []
        self.links, self.headings, self.errors = [], [], []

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
        if tag == "img" and attributes.get("loading") != "lazy" and attributes.get("fetchpriority") != "high":
            self.errors.append(f"an image loads too early: {attributes.get('src')}")
        if tag == "video" and not {"width", "height", "muted", "loop"} <= attributes.keys():
            self.errors.append("a clip has no width or height, or it has sound")
        is_link = tag == "a" or attributes.get("rel") == "canonical"
        for key in ("href", "src", "poster"):
            if attributes.get(key):
                (self.links if is_link else self.files).append(attributes[key])
        self.files += [part.split()[0] for part in attributes.get("srcset", "").split(",") if part.strip()]
        if attributes.get("property") == "og:image":
            self.site_files.append(attributes["content"].removeprefix(SITE_URL))


def check_page(output, name):
    """Returns the problems of a built page: missing files, requests to other hosts, and wrong headings."""
    page = PageReader()
    page.feed((output / name / "index.html").read_text(encoding="utf-8"))
    errors = page.errors

    def check_file(url, folder):
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or url.startswith("/"):
            errors.append(f"the address is not relative: {url}")
            return
        file = folder / unquote(parts.path)
        if file.is_dir():
            file /= "index.html"
        if not file.is_file():
            errors.append(f"the file does not exist: {url}")
        elif parts.fragment and f'id="{parts.fragment}"' not in file.read_text(encoding="utf-8"):
            errors.append(f"the link has no target: {url}")

    for url in page.files:
        check_file(url, output / name)
    for url in page.site_files:
        check_file(url, output)
    for path in output.rglob("*.css"):
        for url in re.findall(r"url\([\"']?([^\"')]+)", path.read_text(encoding="utf-8")):
            check_file(url, path.parent)
    for url in page.links:
        if url.startswith("#"):
            if url[1:] not in page.ids:
                errors.append(f"the link has no target: {url}")
        elif not url.startswith("https://"):
            check_file(url, output / name)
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
    errors = [f"{name}index.html: {error}" for name in PAGES for error in check_page(OUTPUT, name)]
    for error in errors:
        print(error)
    size = sum(path.stat().st_size for path in OUTPUT.rglob("*") if path.is_file())
    print(f"{OUTPUT.name}: {size / 1e6:.1f} MB, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
