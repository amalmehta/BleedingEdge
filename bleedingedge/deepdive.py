"""Hard checks for a weekly deep dive (prompts/DeepDive.md), run by the Monday task before it links one.

    uv run python -m bleedingedge.deepdive briefs/deepdives/2026-12-14-action-tokenization.md
    uv run python -m bleedingedge.deepdive --offline briefs/deepdives/...   # skip the arXiv id lookup

The model writes the deep dive; this script decides whether it's kept. It checks the shape a reader
relies on, not whether the prose is good: the file name, the caveat line, every section in order,
a 15-minute length, a source in every section after the first, at least 3 papers that arXiv knows,
and no hype words. Exit 1 with one line per problem.
"""
import argparse
import re
import sys
from pathlib import Path

from .harness import HYPE, _arxiv_ids_exist, grade

SECTIONS = ["In short", "Why it's new now", "Ideas you need first", "The key papers",
            "How the approaches differ", "Open problems", "Who's working on it", "Get up to speed",
            "What would make it a dead end"]
CAVEAT = ("> **Why this topic.** It's the newest topic BleedingEdge flagged that has no deep dive yet. "
          "Flags are long shots (see the brief's track record), so read this to learn what the work is, "
          "not as a forecast that it will take off.")
WORDS = (1500, 3000)    # about 15 minutes at 200 words a minute; invented limits
MIN_PAPERS = 3          # "The key papers" links at least this many arXiv papers
NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
ARXIV = re.compile(r"https://arxiv\.org/abs/(\d{4}\.\d{4,5})")


def sections(text: str) -> dict[str, str]:
    """Heading -> body for every '## ' section, in order."""
    parts = re.split(r"^## +(.+?)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def check(path: Path, offline: bool = False) -> list[str]:
    text = path.read_text()
    problems = []
    if not NAME.fullmatch(path.name):
        problems.append(f"file name {path.name}: want YYYY-MM-DD-topic-slug.md")
    if not text.startswith("# "):
        problems.append("no title: the first line should be '# <title>'")
    if CAVEAT not in text:
        problems.append("the caveat line is missing or changed (copy deepdive.CAVEAT word for word)")
    found = sections(text)
    if list(found) != SECTIONS:
        problems.append(f"sections {list(found)}; want, in this order: {SECTIONS}")
    n = len(re.findall(r"[A-Za-z0-9][\w'’-]*", re.sub(r"\(https?://[^)]*\)", "", text)))
    if not WORDS[0] <= n <= WORDS[1]:
        problems.append(f"{n} words (want {WORDS[0]}–{WORDS[1]}, about 15 minutes)")
    for head in SECTIONS[1:]:
        if head in found and "https://" not in found[head]:
            problems.append(f"'{head}' has no source link")
    papers = sorted(set(ARXIV.findall(found.get("The key papers", ""))))
    if len(papers) < MIN_PAPERS:
        problems.append(f"'The key papers' links {len(papers)} arXiv papers (want at least {MIN_PAPERS})")
    for w in HYPE:
        if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I):
            problems.append(f"hype word '{w}'")
    ids = sorted(set(ARXIV.findall(text)))
    if ids and not offline:
        try:
            problems += [f"arXiv has no paper {i}" for i in _arxiv_ids_exist(ids)]
        except Exception as err:          # network trouble is reported, not passed
            problems.append(f"couldn't check arXiv ids: {err}")
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Check a weekly deep dive before the brief links it.")
    ap.add_argument("path", type=Path)
    ap.add_argument("--offline", action="store_true", help="skip the arXiv id lookup")
    a = ap.parse_args(argv)
    problems = check(a.path, a.offline)
    for p in problems:
        print(f"FAIL {p}")
    if not problems:
        body = re.sub(r"\(https?://[^)]*\)|^#.*$|^>.*$", "", a.path.read_text(), flags=re.M)
        print(f"ok {a.path.name} (reading grade {grade(body):.1f}, for information only)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
