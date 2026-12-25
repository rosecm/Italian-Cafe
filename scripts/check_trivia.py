#!/usr/bin/env python3
"""Checks the questions of the trivia game in trivia/questions. It needs no packages.

Examples:
  python scripts/check_trivia.py                       Check all batch files and show the counts.
  python scripts/check_trivia.py --print               Print all questions as text lines.
  python scripts/check_trivia.py --print FILE          Print the questions of this file only.

A text line is: id | topic | level | question | right answer | wrong answers | fact

The check always reads all batch files, because it also finds double questions in different files.
The exit code is 0 when all is correct and 1 when there are findings.
"""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "trivia" / "questions"

TOPICS = (
    "die-hard", "home-alone", "christmas-movies", "christmas-traditions", "italy", "food",
    "places", "history", "science", "music", "animals", "movies-tv", "video-games",
)
LEVELS = ("easy", "medium", "hard")
KEYS = {"id", "topic", "level", "q", "a", "w", "fact"}

# A question with these words does not work when the game shows no choices.
NEEDS_CHOICES = re.compile(r"\b(?:of these|of the following|which one|listed)\b", re.IGNORECASE)

# Two questions are probably double when they share this part of their important words.
SHARED_WITH_SAME_ANSWER = 0.5
SHARED = 0.85
SMALL_WORDS = frozenset(
    "a an and are at by did do does first for from has have how in is it its many most of on one or people that the "
    "their to was were what when where which who whose with you your film name".split())

# If the right answer is the longest one too often, players can guess it. Pure chance is 0.25.
MOST_LONGEST = 0.4


def simplify(text):
    """Returns the text in small letters, without accents and punctuation."""
    text = unicodedata.normalize("NFKD", str(text).lower())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(char for char in text if not unicodedata.combining(char))))


def read_batch(path):
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("the file is not a JSON list")
    return entries


def check_entry(entry):
    """Returns the problems of one question."""
    if not isinstance(entry, dict) or set(entry) != KEYS:
        return [f"the keys must be exactly {', '.join(sorted(KEYS))}"]
    if not isinstance(entry["w"], list) or len(entry["w"]) != 3:
        return ["there must be three wrong answers"]
    texts = [entry[key] for key in ("id", "topic", "level", "q", "a", "fact")] + entry["w"]
    if not all(isinstance(text, str) and text.strip() == text and text for text in texts):
        return ["a field is empty, has spaces at an end, or is not a text"]
    problems = []
    if not re.fullmatch(r"b\d{2}-\d{3}", entry["id"]):
        problems.append("the id must look like b01-001")
    if entry["topic"] not in TOPICS:
        problems.append(f"the topic {entry['topic']} does not exist")
    if entry["level"] not in LEVELS:
        problems.append(f"the level {entry['level']} does not exist")
    if len({simplify(choice) for choice in (entry["a"], *entry["w"])}) != 4:
        problems.append("the four choices are not different")
    if NEEDS_CHOICES.search(entry["q"]):
        problems.append("the question does not work without choices")
    if len(simplify(entry["a"])) > 3 and f" {simplify(entry['a'])} " in f" {simplify(entry['q'])} ":
        problems.append("the question contains the right answer")
    if any("<" in text or ">" in text for text in texts):
        problems.append("the characters < and > are not permitted")
    return problems


def find_doubles(entries):
    findings = []
    texts = [(entry["id"], set(simplify(entry["q"]).split()) - SMALL_WORDS, simplify(entry["a"])) for entry in entries]
    for index, (id_, words, answer) in enumerate(texts):
        for other_id, other_words, other_answer in texts[:index]:
            limit = SHARED_WITH_SAME_ANSWER if answer == other_answer else SHARED
            if len(words & other_words) >= limit * len(words | other_words):
                findings.append(f"{id_}: the question is almost the same as {other_id}")
    return findings


def is_longest(entry):
    return len(entry["a"]) > max(map(len, entry["w"]))


def check_batches(paths):
    """Returns the correct entries and the findings."""
    entries, findings, ids = [], [], set()
    for path in paths:
        try:
            batch = read_batch(path)
        except (OSError, ValueError) as error:
            findings.append(f"{path.name}: {error}")
            continue
        for number, entry in enumerate(batch, 1):
            label = entry.get("id") if isinstance(entry, dict) else None
            problems = check_entry(entry)
            if label in ids:
                problems.append("the id is not unique")
            ids.add(label)
            findings += [f"{path.name}: {label or f'entry {number}'}: {problem}" for problem in problems]
            if not problems:
                entries.append(entry)
        good = [entry for entry in batch if not check_entry(entry)]
        if good and sum(map(is_longest, good)) / len(good) > MOST_LONGEST:
            findings.append(f"{path.name}: the right answer is the longest one too often")
    return entries, findings + find_doubles(entries)


def format_line(entry):
    fields = (entry["id"], entry["topic"], entry["level"], entry["q"], entry["a"], " / ".join(entry["w"]), entry["fact"])
    return " | ".join(fields)


def format_counts(entries):
    counts = Counter((entry["topic"], entry["level"]) for entry in entries)
    lines = [f"{'topic':22}" + "".join(f"{name:>8}" for name in (*LEVELS, "all"))]
    for topic in TOPICS:
        row = [counts[topic, level] for level in LEVELS]
        lines.append(f"{topic:22}" + "".join(f"{count:8}" for count in (*row, sum(row))))
    row = [sum(counts[topic, level] for topic in TOPICS) for level in LEVELS]
    lines.append(f"{'all':22}" + "".join(f"{count:8}" for count in (*row, sum(row))))
    if entries:
        share = sum(map(is_longest, entries)) / len(entries)
        lines.append(f"The right answer is the longest one in {share:.0%} of the questions.")
    return "\n".join(lines)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--print", action="store_true", dest="show", help="print the questions as text lines")
    parser.add_argument("files", nargs="*", type=Path, help="the files for --print (default: all)")
    options = parser.parse_args(arguments)
    if options.files and not options.show:
        parser.error("files are only for --print")
    # The Windows console cannot show all characters.
    sys.stdout.reconfigure(errors="backslashreplace")
    paths = sorted(FOLDER.glob("*.json"))
    if options.show:
        for path in options.files or paths:
            for entry in read_batch(path):
                print(format_line(entry))
        return 0
    entries, findings = check_batches(paths)
    if not entries:
        findings.append(f"{FOLDER} has no correct questions")
    wrong_names = [path.name for path in paths if not re.fullmatch(r"batch-\d{2}\.json", path.name)]
    findings += [f"{name}: the name must look like batch-01.json" for name in wrong_names]
    print(format_counts(entries))
    for finding in findings:
        print(finding)
    print(f"{len(paths)} files, {len(entries)} correct questions, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
