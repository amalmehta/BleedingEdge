"""The Monday "Use Claude better" suggestion: written by the model, kept by rules.

    uv run python -m bleedingedge.tips 2027-01-04 --save     # read what Claude shipped: data/tips/2027-01-04.releases.json
    uv run python -m bleedingedge.tips 2027-01-04            # check data/private/tips/2027-01-04.json, write the brief's section
    uv run python -m bleedingedge.tips 2027-01-04 --check    # report only, write nothing

Added 2027-01-01. You asked that BleedingEdge "also provide ways claude can be used better (for me)". A list
of general tips would be the generic advice this project refuses to print, so a suggestion has to rest on two
things at once (your choice): something Claude shipped in the last 30 days, and a count of how you use Claude
Code (bleedingedge/usage.py). It's the gap between them: a feature that fits your work and that your counts
say you haven't picked up, a setting that would spend fewer tokens, or a way of asking that gets a better
first answer. One a week, in the Monday brief under Start doing now (your choice).

The Monday task reads the releases and your counts and writes data/private/tips/YYYY-MM-DD.json
(prompts/ClaudeTips.md), out of git, since a draft that gets dropped may have a count in it.
This script keeps the suggestion only if:
  - it names what it's for (a feature you're not using, less usage, or better results per request);
  - its release is dated within the 30 days before the brief, and is either in the saved release list, with
    the list's own date, or a page on one of Claude's maker's own sites;
  - it names a count that exists in your usage file, and that file is at most a week old;
  - no number in it is missing from its release's notes (when the release is in the list; an official page
    outside it can't be read here), and none of your counts is in it, "wrong if" included, since the brief is
    public and the counts are not (your choice: "counts only", kept in data/private/);
  - it says what would prove it wrong and gives a first step of about 30 minutes, linked to an official page
    that wasn't the first step of a suggestion in the last 8 weeks;
  - no hype words, each part within its length, and the "why" at reading grade 10 or below (invented limits).
A kept suggestion is logged in data/ClaudeTips.csv with a check date 30 days on, where you mark whether you
did it and whether it helped. The model never grades one.

What this can't check: whether the release says what the suggestion claims, or whether the count really shows
a gap. That rests on the task rereading both.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date, timedelta
from urllib.parse import urlparse

from . import brief as br
from . import latest, usage
from .daily import numbers
from .harness import grade
from .http import ROOT
from .moves import hype

TIPS = ROOT / "data" / "tips"                   # the release list, one per brief (public release notes)
DRAFTS = ROOT / "data" / "private" / "tips"     # the task's draft, out of git: one that's dropped may have a count in it
LEDGER = ROOT / "data" / "ClaudeTips.csv"
FIELDS = ["date", "tip", "kind", "release", "usage_key", "first_step", "wrong_if", "check_on", "did_it", "verdict"]
KINDS = {"feature": "a feature you're not using", "usage": "less usage for the same result", "results": "better results per request"}
FRESH_DAYS = 30                                 # a release older than this isn't news (the same as a move's sources)
CHECK_DAYS = 30                                 # a habit shows sooner than a bet about the field, so sooner than a move's 90
NO_REPEAT_DAYS = 56
USAGE_FRESH = 7                                 # the counts must have been made within this many days of the brief
GRADE = 10
WORDS = {"do": 20, "why": 50, "what": 25, "wrong_if": 30, "first_step": 40, "none": 30}
KEY = re.compile(r"[\w:.<>/@-]{1,80}")          # a count's name, as the brief prints it
NOTES = 60                                      # notes kept per release, "Added" ones first: on 2027-01-01, 36 of the last
                                                # 60 releases had more than 40 notes that weren't fixes, and one had 170
# Release notes that describe no new way to use it.
DULL = re.compile(r"^(fixed\b|bug fixes and reliability improvements)", re.I)
CAVEAT = ("One suggestion a week: something Claude shipped in the last 30 days, matched against counts of how you use "
          "Claude Code. The counts stay on this Mac, not in this repo. Judgement, not a forecast.")


def official(url: str) -> bool:
    """A page on one of Claude's maker's own sites, or in its GitHub organisation."""
    u = urlparse(url)
    host, path = u.netloc.removeprefix("www."), u.path.lower()
    if u.scheme != "https" or re.search(r"[\s()\[\]<>\"']", url):        # nothing that could break out of a Markdown link
        return False
    # On GitHub only what the organisation itself writes: its releases and files, not issues or discussions.
    return (any(host == d or host.endswith("." + d) for d in ("claude.com", "anthropic.com"))
            or host == "github.com" and bool(re.match(r"/anthropics/[\w.-]+(/(releases|blob|tree)(/|$)|/?$)", path)))


def releases(day: date, get=latest.fetch) -> tuple[list[dict], list[str]]:
    """What the sources of kind "claude" in data/Sources.csv released in the FRESH_DAYS before `day`, newest
    first: [{source, version, url, published, notes}]. Every version counts, unlike the feed's tool releases:
    Claude Code ships a patch most days and its features arrive in them. Notes that only fix bugs are left out,
    and so is a release with nothing else. A long release keeps its first NOTES notes, what it added first."""
    out, errors = [], []
    for src in (s for s in latest.sources() if s["kind"] == "claude"):
        try:
            got = json.loads(get(src["url"]))
            if not isinstance(got, list):             # the API's error reply is an object
                raise ValueError(f"not a list of releases: {str(got)[:80]}")
        except Exception as e:                        # a failed source is reported, like the feed's
            errors.append(f"{src['name']}: {type(e).__name__}: {str(e)[:120]}")
            continue
        days = [latest._day(r.get("published_at")) for r in got if isinstance(r, dict)]
        if got and all(d and d >= day - timedelta(days=FRESH_DAYS) for d in days):
            errors.append(f"{src['name']}: all {len(got)} releases it returned are inside the {FRESH_DAYS} days, so older ones may be missing")
        for r in (r for r in got if isinstance(r, dict)):
            when = latest._day(r.get("published_at"))
            if r.get("prerelease") or r.get("draft") or not when or not day - timedelta(days=FRESH_DAYS) <= when <= day:
                continue
            notes = [" ".join(m[1].split()) for m in re.finditer(r"^\s*[-*]\s+(.+)$", r.get("body") or "", re.M)]
            notes = sorted((n for n in notes if not DULL.match(n)), key=lambda n: not n.lower().startswith("added"))[:NOTES]
            if notes:
                out.append({"source": src["name"], "version": str(r.get("tag_name")), "url": r.get("html_url"),
                            "published": when.isoformat(), "notes": notes})
    return sorted(out, key=lambda r: r["published"], reverse=True), errors


def save(day: date, get=latest.fetch):
    got, errors = releases(day, get)
    TIPS.mkdir(parents=True, exist_ok=True)
    path = TIPS / f"{day}.releases.json"
    path.write_text(json.dumps({"date": day.isoformat(), "days": FRESH_DAYS, "errors": errors, "releases": got}, indent=1, ensure_ascii=False))
    return path, got, errors


def saved(day: date) -> dict[str, dict]:
    """The saved release list, by URL."""
    path = TIPS / f"{day}.releases.json"
    return {r["url"]: r for r in json.loads(path.read_text())["releases"]} if path.exists() else {}


def ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    with LEDGER.open(newline="") as f:
        return list(csv.DictReader(f))


def count_numbers(counts: dict, key_value=None) -> set[str]:
    """Every number in the usage file that could be recognised in a sentence: each count of 10 or more, each
    share as written (0.976) and as a percentage (97.6, 98), and any size for the count a suggestion rests on.
    Small counts elsewhere are left out, or "3 tasks" and "30 minutes" could never be written."""
    out = set()

    def walk(node, any_size=False):
        if isinstance(node, dict):
            for v in node.values():
                walk(v, any_size)
        elif isinstance(node, list):
            for v in node:
                walk(v, any_size)
        elif isinstance(node, bool) or not isinstance(node, (int, float)):
            return
        elif isinstance(node, float) and 0 < node < 1:
            out.update({f"{node:g}", f"{node * 100:g}", f"{round(node * 100)}"})
        elif any_size or abs(node) >= 10:
            out.add(f"{node:g}" if isinstance(node, float) else str(node))
    walk({k: v for k, v in counts.items() if k not in ("days", "made", "about")})
    walk(key_value, any_size=True)
    return out


def check_none(none, counts: dict) -> tuple[str, list[str]]:
    """The draft's line on why there's no suggestion, or "" with the reason it can't be printed."""
    if not isinstance(none, str) or not none.strip():
        return "", []
    bad = ([f"over {WORDS['none']} words"] if len(none.split()) > WORDS["none"] else []) \
        + ([f"hype: {', '.join(hype(none))}"] if hype(none) else []) \
        + (["has a number that is one of your counts"] if numbers(none) & count_numbers(counts) else [])
    return ("" if bad else none.strip()), [f"none: {b} (the brief gives the usual line instead)" for b in bad]


def check(day: date, draft: dict, shipped: dict[str, dict], counts: dict) -> tuple[dict | None, list[str]]:
    """(the suggestion if it's kept, why it was dropped)."""
    t, bad = draft.get("tip") if isinstance(draft, dict) else None, []
    if t is None:
        return None, []
    if not isinstance(t, dict):
        return None, ["tip: not an object"]

    def text(name: str, value, key: str) -> str:
        if not isinstance(value, str) or not value.strip():
            bad.append(f"{name}: empty")
            return ""
        if len(value.split()) > WORDS[key]:
            bad.append(f"{name}: over {WORDS[key]} words")
        if hype(value):
            bad.append(f"{name}: hype: {', '.join(hype(value))}")
        return value.strip()

    rel, step = (t.get(k) if isinstance(t.get(k), dict) else {} for k in ("release", "first_step"))
    do, why = text("do", t.get("do"), "do"), text("why", t.get("why"), "why")
    what, wrong = text("release", rel.get("what"), "what"), text("wrong if", t.get("wrong_if"), "wrong_if")
    first = text("first step", step.get("text"), "first_step")
    if not isinstance(t.get("kind"), str) or t["kind"] not in KINDS:
        bad.append(f"kind: {t.get('kind')!r} isn't one of {', '.join(KINDS)}")
    if why and grade(why) > GRADE:
        bad.append(f"why: reads at grade {grade(why):.1f} (at most {GRADE}): shorter sentences, plainer words")
    # The release: dated, recent, and either in the list or on an official site.
    url, when, src = str(rel.get("url", "")), str(rel.get("date", "")), shipped.get(str(rel.get("url", "")))
    try:
        d = date.fromisoformat(when)
        if not day - timedelta(days=FRESH_DAYS) <= d <= day:
            bad.append(f"release: dated {d}, outside the {FRESH_DAYS} days before the brief")
    except ValueError:
        bad.append(f"release: date {when!r} isn't YYYY-MM-DD")
    if src and src["published"] != when:
        bad.append(f"release: the list dates it {src['published']}, not {when}")
    if not src and not official(url):
        bad.append(f"release: {url or 'no link'} is neither in data/tips/{day}.releases.json nor a page on an official Claude site")
    public = " ".join([do, why, what, first, wrong])        # everything the brief and the ledger print
    in_notes = numbers(" ".join(src["notes"] + [src["version"]])) if src else set()
    if src and numbers(public) - in_notes:
        bad.append(f"numbers not in the release's notes: {', '.join(sorted(numbers(public) - in_notes))}")
    # The count it rests on: it must exist, be recent, and stay out of the public text, like every other count.
    key = t.get("usage_key") if isinstance(t.get("usage_key"), str) and KEY.fullmatch(t.get("usage_key")) else ""
    value = usage.look(counts, key) if key else usage.MISSING
    if not counts:
        bad.append("usage: no counts on this Mac (run `uv run python -m bleedingedge.usage` first)")
    elif value is usage.MISSING:
        bad.append(f"usage: {str(t.get('usage_key'))[:40]!r} isn't a count in data/private/ClaudeUsage.json")
    else:
        try:
            age = (day - date.fromisoformat(str(counts.get("made")))).days
        except ValueError:
            age = 999
        if abs(age) > USAGE_FRESH:
            bad.append(f"usage: the counts were made {counts.get('made')}, not within {USAGE_FRESH} days of the brief (run bleedingedge.usage again)")
        leaked = sorted(numbers(public) & count_numbers(counts, value) - in_notes)
        if leaked:
            bad.append(f"usage: {', '.join(leaked)} is one of your own counts; the brief is public, so say it without the number")
    link = str(step.get("url", ""))
    if not official(link):
        bad.append("first step: needs an https link to an official Claude page (docs, support, or its GitHub)")
    elif any(r.get("first_step") == link and 0 < (day - d).days <= NO_REPEAT_DAYS
             for r in ledger() for d in [latest._day(r.get("date"))] if d):
        bad.append(f"first step: used in the last {NO_REPEAT_DAYS // 7} weeks")
    if bad:
        return None, bad
    return {"do": do.rstrip("."), "kind": t["kind"], "why": why, "release": {"url": url, "date": when, "what": what.rstrip(".")},
            "usage_key": key, "wrong_if": wrong, "first_step": {"text": first, "url": link},
            "check_on": (day + timedelta(days=CHECK_DAYS)).isoformat()}, []


def render(tip: dict | None, none: str = "") -> str:
    """The brief's section, as Markdown. The count's name is shown, never its value."""
    if not tip:
        return f"_{CAVEAT}_\n\nNo suggestion this week: {none or 'none passed the checks (see the task report).'}"
    r = tip["release"]
    return "\n".join([
        f"_{CAVEAT}_", "", f"**{tip['do']}** ({KINDS[tip['kind']]})", "", tip["why"], "",
        f"**First step, about 30 minutes:** [{tip['first_step']['text']}]({tip['first_step']['url']})", "",
        "<details><summary>What it rests on, and what would prove it wrong</summary>", "",
        f"- **Shipped:** [{r['what']}]({r['url']}) ({date.fromisoformat(r['date']):%-d %b}).",
        f"- **Your usage:** a count kept on this Mac. See it with `uv run python -m bleedingedge.usage {tip['usage_key']}`.",
        f"- **Wrong if:** {tip['wrong_if']} Checked {date.fromisoformat(tip['check_on']):%-d %b %Y}.", "", "</details>"])


def fill(text: str, body: str) -> str | None:
    """The brief with the section written, or None for a brief made before it had a place for one."""
    if br.CLAUDE_START not in text or br.CLAUDE_END not in text:
        return None
    head, rest = text.split(br.CLAUDE_START, 1)
    return head + br.CLAUDE_START + "\n" + body + "\n" + br.CLAUDE_END + rest.split(br.CLAUDE_END, 1)[1]


def record(day: date, tip: dict | None) -> None:
    """Rewrite this brief's row in the ledger (a re-run replaces it), keeping your marks."""
    old = ledger()
    marks = {(r["date"], r["tip"]): r for r in old}
    rows = [r for r in old if r["date"] != day.isoformat()]
    if tip:
        prev = marks.get((day.isoformat(), tip["do"]), {})
        rows.append({"date": day.isoformat(), "tip": tip["do"], "kind": tip["kind"], "release": tip["release"]["url"],
                     "usage_key": tip["usage_key"], "first_step": tip["first_step"]["url"], "wrong_if": tip["wrong_if"],
                     "check_on": tip["check_on"], "did_it": prev.get("did_it", ""), "verdict": prev.get("verdict", "")})
    if not rows and not LEDGER.exists():
        return
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def due(day: date) -> list[dict]:
    """Suggestions past their check date that you haven't given a verdict yet."""
    return [r for r in ledger() if r.get("check_on", "9") <= day.isoformat() and not r.get("verdict")]


def main(day: date, only_check: bool = False, brief_dir=None) -> int:
    path = DRAFTS / f"{day}.json"
    if not path.exists():
        print(f"no draft at {usage.shown(path)}: write it first (prompts/ClaudeTips.md)")
        return 1
    try:
        draft = json.loads(path.read_text())
    except ValueError as e:
        print(f"the draft at {usage.shown(path)} isn't JSON: {e}")
        return 1
    draft, counts = draft if isinstance(draft, dict) else {}, usage.load()
    tip, dropped = check(day, draft, saved(day), counts)
    none, off = check_none(draft.get("none"), counts) if not tip else ("", [])
    print("kept the suggestion" if tip else "kept no suggestion")
    for d in dropped + off:
        print(f"dropped {d}")
    if only_check:
        return 0 if tip or none else 1
    brief = (brief_dir or ROOT / "briefs") / f"{day}.md"
    if not brief.exists():
        print(f"no brief at {usage.shown(brief)}: run bleedingedge.brief first")
        return 1
    new = fill(brief.read_text(), render(tip, none))
    if new is None:
        print(f"the brief has no {br.CLAUDE_START} markers; regenerate it with bleedingedge.brief")
        return 1
    brief.write_text(new)
    record(day, tip)
    print(f"wrote the brief's section{' and its ledger row' if tip else ''}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Check the Monday Claude suggestion and write it into the brief.")
    ap.add_argument("date", type=date.fromisoformat)
    ap.add_argument("--save", action="store_true", help="read what Claude shipped and write data/tips/YYYY-MM-DD.releases.json")
    ap.add_argument("--check", action="store_true", help="report only; write nothing")
    a = ap.parse_args()
    if a.save:
        p, got, errors = save(a.date)
        for e in errors:
            print(f"source failed: {e}")
        print(f"wrote {p.relative_to(ROOT)}: {len(got)} releases with notes in the {FRESH_DAYS} days to {a.date}")
        sys.exit(0)
    sys.exit(main(a.date, a.check))
