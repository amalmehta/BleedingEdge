"""The Monday desktop notification: the week's insight, this week's first move, the robotics pick, its deep dive, last week's
question and any move due for its 90-day check, or an alert that
the weekly brief didn't finish. Once the trial's 4 briefs are out, it also says the trial review is
due, every Monday until its result line is filled in. The review kept the brief (brief.KEPT), so a
brief is expected every Monday; with KEPT off, only the opportunities file until 28 Dec.

    uv run python -m bleedingedge.notify                    # end of the weekly task, even after a failure
    uv run python -m bleedingedge.notify --only-if-missing  # the later check: silent if the brief finished
                                                            # prints NOT STARTED first if no file was saved
    uv run python -m bleedingedge.notify --dry-run          # print the message, send nothing

Reads files only. Nothing about applications is read or shown.
"""
import argparse
import csv
import json
import re
import subprocess
from datetime import date, timedelta

from . import brief as br
from .site import plain_names

OPPORTUNITIES = br.ROOT / "data" / "Opportunities.csv"
REVIEW = br.ROOT / "docs" / "TrialReview.md"
FEED = br.ROOT / "data" / "latest"           # the weekly task's first files (bleedingedge/latest.py, moves.py)
MOVES = br.ROOT / "data" / "moves"
STEPS = br.ROOT / "data" / "steps"
NOT_STARTED = "NOT STARTED"
OPPS_ONLY = br.BRIEFS / "opportunities"     # the task's output once the trial's 4 briefs are done
OPPS_END = date(2026, 12, 28)               # the opportunities review date
TRIAL_BRIEFS = 4
ACT_DAYS = 14                               # a pick counts as acted on within 14 days of its brief
REVIEW_OPEN = "Picks acted on: _ of 4"      # the review's result line, until the user fills it in


def expected(day: date):
    """The file the weekly task should have finished by now, or None if nothing is due."""
    done = sum(1 for p in br.BRIEFS.glob("20*.md") if br.TRIAL_START.isoformat() <= p.stem < day.isoformat())
    if done < TRIAL_BRIEFS or br.KEPT:             # kept after the trial: a brief every Monday
        return br.BRIEFS / f"{day}.md"
    return OPPS_ONLY / f"{day}.md" if day < OPPS_END else None


def finished(path) -> bool:
    if not path.exists():
        return False
    text = path.read_text()
    return "_Not written yet." not in text and all(d not in text for d in (br.OPPS_DRAFT, br.STORIES_DRAFT, br.MOVES_DRAFT, br.LATEST_DRAFT, br.CLAUDE_DRAFT, br.GLANCE_DRAFT))


def started(day: date) -> bool:
    """Whether the weekly task got as far as saving any file for `day`. The feed is its first, so a run with
    none never got going: on 28 Dec 2026 all three tries failed because Claude itself had no internet."""
    return any(p.exists() for p in (br.BRIEFS / f"{day}.md", OPPS_ONLY / f"{day}.md", br.DATA / f"{day}.json",
                                    FEED / f"{day}.json", MOVES / f"{day}.json"))


def missing(day: date) -> str:
    """What's wrong with the brief and what to do about it."""
    if started(day):
        return (f"The brief for {day:%-d %b} isn't finished. It may still be working: "
                "open the weekly brief task's latest run to see.")
    return (f"The brief for {day:%-d %b} never started, most likely because there was no internet. "
            "Open the weekly brief task and press Run now.")


def deep_dive(day: date) -> str:
    """This week's deep dive, named by its title, or "" if none was written."""
    files = sorted(br.deep_dir().glob(f"{day}-*.md")) if br.deep_dir().exists() else []
    if not files:
        return ""
    first = files[0].read_text().partition("\n")[0]
    title = first[2:].strip() if first.startswith("# ") else files[0].stem[11:].replace("-", " ")
    return f"Deep dive: {title}."


def _rows(path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def acted_cells() -> dict[str, str]:
    """Brief date -> what's in the "Acted on" column of the trial review table."""
    if not REVIEW.exists():
        return {}
    out = {}
    for line in REVIEW.read_text().splitlines():
        m = re.match(r"\|\s*\[?(\d{4}-\d{2}-\d{2})", line)
        if m:
            cells = line.split("|")
            out[m[1]] = cells[4].strip() if len(cells) > 4 else ""
    return out


def last_pick_question(day: date) -> str:
    """Ask about the oldest earlier pick not marked yet whose window is still open, since it closes first. One
    past its window isn't asked about: on 28 Dec 2026 that asked about a window closed two weeks before."""
    acted = acted_cells()
    for r in _rows(br.PICKS):
        if r["date"] < day.isoformat() and not acted.get(r["date"]):
            by = date.fromisoformat(r["date"]) + timedelta(days=ACT_DAYS)
            if by < day:
                continue
            return f"Did you spend 2 hours on {r['topic']}? Mark it in TrialReview (window ends {by:%-d %b})."
    return ""


def insight(path) -> str:
    """The brief's opening insight, first here too (2026-12-28): its one-line point when it has one, since a
    notification shows only a few lines. "" if the brief has none."""
    text = path.read_text()
    if br.INSIGHT_START not in text or br.INSIGHT_END not in text:
        return ""
    body = text.split(br.INSIGHT_START, 1)[1].split(br.INSIGHT_END, 1)[0]
    said = body.partition("insight:**")[2].strip()
    point = re.match(r"\*\*(.+?)\*\*", said)
    return point[1] if point else said


def short_name(day: date, row: dict) -> str:
    """The project's short name, written with its daily pieces; the move's own words when there are none."""
    try:
        steps = json.loads((STEPS / f"{day}.json").read_text())
        return steps["pick"] if steps["first_step"] == row["first_step"] else row["move"]
    except (OSError, ValueError, KeyError, TypeError):
        return row["move"]


def moves_line(day: date) -> str:
    """This week's first move, and how many there are (data/Moves.csv, written by bleedingedge/moves.py)."""
    from .moves import LEDGER
    rows = [r for r in _rows(LEDGER) if r["date"] == day.isoformat()]
    if not rows:
        return "No project this week."
    more = f" (+{len(rows) - 1} more)" if len(rows) > 1 else ""
    return f"This week's project: {short_name(day, rows[0]).rstrip('.')}{more}."


def moves_due(day: date) -> str:
    """Moves whose 90-day check has come, until you give each a verdict in data/Moves.csv."""
    from .moves import due
    n = len(due(day))
    return f"{n} project{'s are' if n != 1 else ' is'} due for its check: mark did_it and verdict in data/Moves.csv." if n else ""


def tips_due(day: date) -> str:
    """Claude suggestions whose 30-day check has come, until you give each a verdict in data/ClaudeTips.csv."""
    from .tips import due
    n = len(due(day))
    return f"{n} Claude suggestion{'s are' if n != 1 else ' is'} due for its check: mark did_it and verdict in data/ClaudeTips.csv." if n else ""


def review_reminder(day: date) -> str:
    """Once the trial's briefs are all out, a nudge until the review's result line is filled in."""
    done = sum(1 for p in br.BRIEFS.glob("20*.md") if br.TRIAL_START.isoformat() <= p.stem < day.isoformat())
    if done < TRIAL_BRIEFS or not REVIEW.exists() or REVIEW_OPEN not in REVIEW.read_text():
        return ""
    acted = acted_cells()
    trial = [r["date"] for r in _rows(br.PICKS) if r["date"] >= br.TRIAL_START.isoformat()][:TRIAL_BRIEFS]
    marked = sum(1 for d in trial if acted.get(d))
    return (f"Trial over: {marked} of {len(trial)} picks marked. "
            "Fill in TrialReview and make the call: keep, change or stop.")


def message(day: date) -> str | None:
    """What to tell the user today, or None if nothing is due."""
    path = expected(day)
    review = review_reminder(day)
    if path is None:
        return review or None
    if not finished(path):
        return " ".join(p for p in (missing(day), review) if p)
    opps = sum(r["date"] == day.isoformat() for r in _rows(OPPORTUNITIES))
    listed = f"{opps} new {'opportunity' if opps == 1 else 'opportunities'}."
    if path.parent == OPPS_ONLY:
        return " ".join(p for p in (f"Weekly opportunities are ready: {listed}", review) if p)
    pick = next((r["topic"] for r in _rows(br.PICKS) if r["date"] == day.isoformat()), None)
    parts = [insight(path), moves_line(day), f"Robotics topic: {plain_names().get(pick, pick)}." if pick else "No robotics topic this week.", deep_dive(day),
             listed, last_pick_question(day), moves_due(day), tips_due(day)]
    return " ".join(p for p in parts if p)


def send(text: str) -> None:
    # The text goes in as an argument, not into the script, so nothing in a file can run as AppleScript.
    subprocess.run(["osascript", "-e", "on run argv", "-e",
                    'display notification (item 1 of argv) with title "BleedingEdge"', "-e", "end run", text],
                   check=True)


def main(day: date, only_if_missing: bool = False, dry_run: bool = False) -> None:
    path = expected(day)
    if only_if_missing and (path is None or finished(path)):  # the 11:00 check: only a missing brief
        return
    text = message(day)
    if text is None:
        return
    if only_if_missing and not started(day):
        print(NOT_STARTED)                        # the check task's cue that a restart can't clash with a live run
    print(text)
    if not dry_run:
        send(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Send the weekly brief's desktop notification.")
    ap.add_argument("--only-if-missing", action="store_true", help="stay silent if the brief finished")
    ap.add_argument("--dry-run", action="store_true", help="print the message, send nothing")
    ap.add_argument("--date", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD; defaults to today")
    a = ap.parse_args()
    main(a.date, a.only_if_missing, a.dry_run)
