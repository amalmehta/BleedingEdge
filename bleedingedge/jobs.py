"""New openings at robotics and AI companies that fit your profile, for the day's career step (2027-01-01).

    uv run python -m bleedingedge.jobs                 # the fitting openings of the last 30 days

Reads the public job boards in data/JobBoards.csv: the same broad list every day, all of it, so the requests never show
which companies you follow. Matching them with your board happens here, on this Mac. An opening is judged by its
title alone: the posting may still ask for years of experience or a clearance you don't have, so read it before applying.
"""
import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .http import ROOT, get_text

BOARDS = ROOT / "data" / "JobBoards.csv"
PREFS = ROOT / "data" / "private" / "JobPrefs.json"           # {"near": ["City", ...]}: places that go first. Optional
NEW = 30                                                      # days an opening counts as new (invented)
URLS = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs", "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
        "lever": "https://api.lever.co/v0/postings/{}?mode=json"}
# Invented lists, checked against the titles open on 1 January 2027.
BEST = re.compile(r"reinforcement|robot(ics)? learning|manipulation|locomotion|sim.?(to|2).?real|embodied|\bVLA\b|humanoid|imitation|\bpolicy learning|world (action )?model", re.I)
FITS = re.compile(r"machine learning|\bML\b|research (engineer|scientist)|applied ai|foundation model|simulation|autonomy|robotics (software )?engineer|"
                  r"evaluation|\bevals?\b|post.?training|fine.?tuning|\bagents?\b", re.I)
ROLE = re.compile(r"engineer|scientist|research|member of technical staff", re.I)
NOT = re.compile(r"manager|director|\bhead\b|\bvp\b|intern(ship)?\b|(?<!technical )\bstaff\b|\bqa\b|actuation|principal|\blead\b|mechanical|electrical|hardware|technician|sales|account|"
                 r"recruit|compliance|policy (analyst|counsel)|support|solutions|customer|field (service|engineer)|test (technician|operator)|data cent|facilities|"
                 r"manufactur|quality|security|counsel|finance|marketing|design(er)?\b|fellow|ph\.?d\b|life sciences|biolog|chemi|disease|\bcyber|legal|mapping|radar", re.I)


def boards() -> list[dict]:
    with BOARDS.open(newline="") as f:
        return list(csv.DictReader(f))


def parse(system: str, text: str) -> list[dict]:
    """A board's answer -> [{title, url, place, posted}]."""
    d = json.loads(text)
    out = []
    for j in d if isinstance(d, list) else d.get("jobs", []):
        if system == "greenhouse":
            x = j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name"), j.get("first_published")
        elif system == "ashby":
            x = j.get("title"), j.get("jobUrl"), j.get("location"), j.get("publishedAt") if j.get("isListed", True) else None
        else:
            ms = j.get("createdAt")
            x = j.get("text"), j.get("hostedUrl"), (j.get("categories") or {}).get("location"), datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms else None
        title, url, place, posted = x
        if title and posted and str(url).startswith("https://"):
            out.append({"title": " ".join(title.split()), "url": url, "place": " ".join((place or "").split()), "posted": posted[:10]})
    return out


def near() -> list[str]:
    try:
        return [str(x).lower() for x in json.loads(PREFS.read_text())["near"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def fits(title: str) -> int:
    """2 for a robot learning role, 1 for another that fits, 0 for the rest."""
    if NOT.search(title) or not ROLE.search(title):
        return 0
    return 2 if BEST.search(title) else 1 if FITS.search(title) else 0


def openings(day: date, fetch=get_text) -> list[dict]:
    """Every fitting opening posted in the last NEW days: near you first, then robot learning, then newest. A board that fails is skipped."""
    def read(b: dict) -> list[dict]:
        try:
            return [j | {"company": b["name"], "fit": fits(j["title"])} for j in parse(b["system"], fetch(URLS[b["system"]].format(b["board"])))]
        except Exception:                                            # one bad board never stops the rest, or the email
            return []
    since, places = (day - timedelta(days=NEW)).isoformat(), near()
    with ThreadPoolExecutor(6) as pool:
        got = [j for js in pool.map(read, boards()) for j in js]
    got = [j for j in got if j["fit"] and since <= j["posted"] <= day.isoformat()]
    return sorted(got, key=lambda j: (bool(places) and not any(p in j["place"].lower() for p in places), -j["fit"], -date.fromisoformat(j["posted"]).toordinal(), j["url"]))


if __name__ == "__main__":
    for j in openings(date.today(), lambda u: get_text(u, retries=2, max_age=6 * 3600, timeout=30)):
        print(j["posted"], j["fit"], f"{j['company']}: {j['title']} ({j['place']})")
