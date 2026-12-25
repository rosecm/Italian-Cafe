#!/usr/bin/env python3
"""Finds non-ASCII characters in files and commit messages, and attribution lines in commit messages.

ASCII and the accented letters of a few languages are permitted. Each commit has one author, so a commit message
must not have a co-author line, a session link or a "Generated with" line.

Examples:
  python scripts/check_text.py                               Check all files that Git does not ignore.
  python scripts/check_text.py README.md website             Check these files and folders.
  python scripts/check_text.py --built _site                 Check all files of the built site.
  python scripts/check_text.py --fix                         Replace the characters that have a safe replacement.
  python scripts/check_text.py --commits HEAD                Check the messages of all commits.
  python scripts/check_text.py --message-file FILE           Check one message, as a commit-msg hook does.

To permit a character on one line, add a comment with a reason to that line:
  ascii-ok: the game font shows this glyph

The exit code is 0 when all is correct, 1 when there are findings, and 2 when the check cannot run.
"""
import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

# The permitted characters: the accented letters of Italian, French, German, Spanish and Portuguese.
PERMITTED_LETTERS = frozenset(
    "àèéìíîòóùú" "ÀÈÉÌÍÎÒÓÙÚ"
    "âæçêëïôœûüÿ" "ÂÆÇÊËÏÔŒÛÜŸ"
    "äöüß" "ÄÖÜ"
    "áñãõ" "ÁÑÃÕ"
)

LINE_MARKER = re.compile(r"ascii-ok:\s*\w")

# In these files, a quote or a "<" cannot end a string or break XML.
PLAIN_TEXT_SUFFIXES = (".md", ".txt")

EM_DASH = "\u2014"
REPLACEMENTS = {
    # Dashes
    **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),
    # Quotes
    **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032", "'"),
    **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033\u00ab\u00bb", '"'),
    # Arrows
    "\u2192": "->", "\u2190": "<-", "\u2194": "<->", "\u21d2": "=>",
    # Mathematics
    "\u00d7": "x", "\u00f7": "/", "\u00b1": "+/-", "\u2248": "~",
    "\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "\u00b0": " deg",
    # Punctuation
    "\u2026": "...", "\u2022": "-",
    # Special spaces
    **dict.fromkeys("\u00a0\u202f\u205f\u3000" + "".join(map(chr, range(0x2000, 0x200B))), " "),
    # Characters that nobody can see. U+FEFF is also the BOM.
    **dict.fromkeys("\u00ad\u200b\u200c\u200d\u200e\u200f\u2060\ufe0f\ufeff", ""),
    # The lines of a folder tree
    "\u2500": "-", "\u2502": "|", "\u251c": "+", "\u2514": "+",
}

ATTRIBUTION_LINES = [re.compile(pattern, re.IGNORECASE) for pattern in (
    # Co-Authored-By: Name <address>
    r"^\s*(?:co-authored|co-developed|assisted|generated|made|written)-(?:by|with):",
    # Name-Session: https://...
    r"^\s*[\w-]+-session:\s*https?://",
    # Generated with [Name](https://...), with or without an emoji before it
    r"^\W*generated (?:with|by|using)\b",
)]


def is_forbidden(char):
    return ord(char) > 126 and char not in PERMITTED_LETTERS


def is_safe_fix(replacement, is_plain_text):
    return is_plain_text or not set(replacement) & set("'\"<")


def fix_line(line, is_plain_text):
    if LINE_MARKER.search(line):
        return line
    # A dash without spaces separates two words. A hyphen joins them, so it needs spaces.
    line = re.sub(rf"(?<=\w){EM_DASH}(?=\w)", " - ", line)
    fixed = []
    for char in line:
        replacement = REPLACEMENTS.get(char)
        can_fix = replacement is not None and is_safe_fix(replacement, is_plain_text)
        fixed.append(replacement if can_fix else char)
    return "".join(fixed)


def fix_text(text, is_plain_text):
    # str.splitlines also splits at special characters, so do not use it here.
    return "\n".join(fix_line(line, is_plain_text) for line in text.split("\n"))


def describe(char):
    name = unicodedata.name(char, "no name")
    message = f"U+{ord(char):04X} {name} '{char}'"
    replacement = REPLACEMENTS.get(char)
    if replacement is None:
        return f"{message}: write it with ASCII characters"
    if replacement == "":
        return f"{message}: delete it"
    return f"{message}: use '{replacement}'"


def find_characters(text, label):
    """Returns one message for each forbidden character."""
    findings = []
    for line_number, line in enumerate(text.split("\n"), 1):
        if line.isascii() or LINE_MARKER.search(line):
            continue
        for column, char in enumerate(line, 1):
            if is_forbidden(char):
                findings.append(f"{label}:{line_number}:{column}: {describe(char)}")
    return findings


def find_attributions(message, label):
    return [
        f"{label}:{line_number}:1: this line is an attribution. Delete it: {line.strip()}"
        for line_number, line in enumerate(message.split("\n"), 1)
        if any(pattern.search(line) for pattern in ATTRIBUTION_LINES)
    ]


def check_message(message, label):
    return find_characters(message, label) + find_attributions(message, label)


def check_message_file(path):
    """Checks the file that Git gives to a commit-msg hook. Git removes the comments and the diff later."""
    message = path.read_text(encoding="utf-8", errors="replace")
    message = re.split(r"^# -+ >8 -+$", message, flags=re.MULTILINE)[0]
    lines = ("" if line.startswith("#") else line for line in message.split("\n"))
    return check_message("\n".join(lines), "commit message")


def check_file(path, label, fix=False):
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return [f"{label}:1:1: the file is UTF-16. Save it as UTF-8 without a BOM"]
    if b"\0" in data:
        return []  # A binary file
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        line_number = data.count(b"\n", 0, error.start) + 1
        return [f"{label}:{line_number}:1: the file is not UTF-8. Save it as UTF-8 without a BOM"]
    if fix:
        fixed = fix_text(text, path.suffix.lower() in PLAIN_TEXT_SUFFIXES)
        if fixed != text:
            # Bytes keep the line ends as they are.
            path.write_bytes(fixed.encode("utf-8"))
            print(f"fixed {label}")
            text = fixed
    return find_characters(text, label)


def run_git(*arguments):
    result = subprocess.run(["git", *arguments], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8", "replace")


def list_files(paths):
    """Returns the tracked files and the new files that Git does not ignore, relative to the root."""
    listed = run_git("ls-files", "-z", "--full-name", "--cached", "--others", "--exclude-standard", "--", *paths)
    names = sorted(set(filter(None, listed.split("\0"))))
    return names


def check_files(paths, fix=False):
    root = Path(run_git("rev-parse", "--show-toplevel").strip())
    findings = []
    for name in list_files(paths or [str(root)]):
        # A submodule is a folder. A deleted file is still in the index.
        if (root / name).is_file():
            findings += check_file(root / name, name, fix)
    return findings


def check_built(folder):
    """Checks all files of a folder. Git ignores the built site, so check_files does not see it."""
    paths = sorted(path for path in folder.rglob("*") if path.is_file())
    if not paths:
        raise RuntimeError(f"{folder} has no files")
    return [finding for path in paths for finding in check_file(path, path.as_posix())]


def check_commits(commit_range):
    log = run_git("log", "-z", "--encoding=UTF-8", "--format=%H%n%B", commit_range, "--")
    findings = []
    for entry in filter(None, log.split("\0")):
        commit, _, message = entry.partition("\n")
        findings += check_message(message, f"commit {commit[:10]}")
    return findings


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="*", help="files or folders (default: the complete repository)")
    parser.add_argument("--fix", action="store_true", help="replace the characters that have a safe replacement")
    parser.add_argument("--built", metavar="FOLDER", type=Path, help="check all files of this folder")
    parser.add_argument("--commits", metavar="RANGE", help="check commit messages and no files")
    parser.add_argument("--message-file", metavar="FILE", type=Path, help="check one commit message and no files")
    options = parser.parse_args(arguments)
    modes = [options.built, options.commits, options.message_file]
    if any(modes) and (options.fix or options.paths):
        parser.error("--built, --commits and --message-file do not work with --fix or with paths")
    return options


def main(arguments=None):
    options = parse_arguments(arguments)
    # The Windows console cannot show all characters.
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        if options.built:
            findings = check_built(options.built)
        elif options.commits:
            findings = check_commits(options.commits)
        elif options.message_file:
            findings = check_message_file(options.message_file)
        else:
            findings = check_files(options.paths, options.fix)
    except (OSError, RuntimeError) as error:
        print(f"The check cannot run: {error}", file=sys.stderr)
        return 2
    for finding in findings:
        print(finding)
    if findings:
        print(f"{len(findings)} findings. The rules are at the start of scripts/check_text.py.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
