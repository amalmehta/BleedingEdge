"""New openings at robotics and AI companies that fit your profile, for the day's career step (2027-01-01).

    uv run python -m bleedingedge.jobs                 # the fitting openings of the last 30 days

Reads the public job boards in data/JobBoards.csv: the same broad list every day, all of it, so the requests never show
which companies you follow. Matching them with your board happens here, on this Mac. A title decides whether an opening
fits; then its posting is read for the years, degree and citizenship it asks for (2027-01-01: the first pick was a role
asking for a PhD and five years). That's all that's read from it, so read the rest before applying.
"""
import csv
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .http import ROOT, get_text

BOARDS = ROOT / "data" / "JobBoards.csv"
PREFS = ROOT / "data" / "private" / "JobPrefs.json"           # {"near": ["City", ...], "years": 4}: places that go first, and your years of experience. Optional
MANY = 5                                                      # years asked for that put an opening last, until you give your own (invented)
READ = 20                                                     # postings read a day, the best first (invented)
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
            said = ""                                                # its own page has the posting: see `posting`
        elif system == "ashby":
            x = j.get("title"), j.get("jobUrl"), j.get("location"), j.get("publishedAt") if j.get("isListed", True) else None
            said = j.get("descriptionHtml")
        else:
            ms = j.get("createdAt")
            x = j.get("text"), j.get("hostedUrl"), (j.get("categories") or {}).get("location"), datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms else None
            said = "\n".join(str(y or "") for y in (j.get("description"), *(z for l in j.get("lists") or [] for z in (f"<p>{l.get('text')}</p>", l.get("content"))), j.get("additional")))
        title, url, place, posted = x
        if title and posted and str(url).startswith("https://"):
            out.append({"title": " ".join(title.split()), "url": url, "place": " ".join((place or "").split()), "posted": posted[:10], "id": j.get("id"), "said": said or ""})
    return out


def prefs() -> tuple[list[str], int | None]:
    """(places that go first, your years of experience or None)."""
    try:
        p = json.loads(PREFS.read_text())
        years = p.get("years")
        return [str(x).lower() for x in p.get("near") or []], years if isinstance(years, int) and not isinstance(years, bool) else None
    except (OSError, ValueError, AttributeError, TypeError):
        return [], None


WORDS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
YEARS = re.compile(rf"\b(\d{{1,2}}|{'|'.join(WORDS)})\s*\+?\s*(?:(?:-|–|—|to)\s*\d{{1,2}}\s*\+?\s*)?(?:or more )?years?\b(?=.*experience|.* in\b|\W*of\b)|experience.{{0,40}}?\b(\d{{1,2}})\s*\+?\s*years?\b", re.I)
EXTRA = re.compile(r"prefer|nice.to.have|bonus|\ba plus\b|ideal|stand out|even better", re.I)      # wishes, not needs


def asks(said: str) -> dict:
    """What a posting needs: {"years": 3 or None, "degree": "a master's" or "", "citizen": bool}. The first line on each counts, and nothing
    from a "preferred" list. The lowest degree that will do is the one given, so "BS, MS or PhD" asks for nothing special."""
    text = re.sub(r"<(?:/li|/p|/div|br|/h\d)[^>]*>", "\n", html.unescape(said))
    lines = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", l)).split()) for l in text.split("\n")]
    years, degree, citizen, wish = None, None, False, False
    for l in lines:
        if 0 < len(l) < 70 and not re.search(r"\d", l):                  # a heading, or a line as short as one: it can start or end a list of wishes
            wish = bool(EXTRA.search(l)) or wish and not re.search(r"require|minimum|must|qualif|what you|you (have|bring)", l, re.I)
        citizen = citizen or bool(re.search(r"(must|require|only|need).{0,60}(u\.?s\.? (citizen|person)|security clearance)|(u\.?s\.? citizen(ship)?|security clearance).{0,40}(require|only|must)", l, re.I))
        if wish or EXTRA.search(l):
            continue
        m = YEARS.search(l)
        if m and years is None:
            n = (m[1] or m[2]).lower()
            years = WORDS.get(n) or int(n)
        phd, ms = re.search(r"^\W*(?:you )?(?:have |hold )?(?:an? )?ph\.?\s?d\b|ph\.?\s?d\.?,? (?:degree )?in\b|(?:or|/) ?ph\.?\s?d", l, re.I), re.search(r"(?i:\bmaster['’]?s?\b)|\bM\.?S\.?c?\b", l)
        if re.search(r"minimum education\W+bachelor", l, re.I):               # said outright, so it beats a line above that hoped for more
            degree = ""
        if degree is None and (phd or ms or re.search(r"\bbachelor|\bB\.?[AS]\.?c?\b.*(degree|in\b)", l)):
            low = re.search(r"\bbachelor|\bB\.?[AS]\.?c?\b|undergraduate", l, re.I)
            same = " or similar experience" if re.search(r"equivalent|or (related|similar|comparable|practical) ", l, re.I) else ""
            degree = "" if low else ("a master's" if ms else "a PhD") + same
    return {"years": years, "degree": degree or "", "citizen": citizen}


def posting(j: dict, board: dict, fetch) -> dict | None:
    """What an opening's posting asks for, or None when it couldn't be read."""
    try:
        said = j["said"] or (json.loads(fetch(URLS["greenhouse"].format(board["board"]) + f"/{int(j['id'])}"))["content"] if board["system"] == "greenhouse" else "")
        return asks(said) if said.strip() else None
    except Exception:                                                # unread is said in the email, never fatal
        return None


def fits(title: str) -> int:
    """2 for a robot learning role, 1 for another that fits, 0 for the rest."""
    if NOT.search(title) or not ROLE.search(title):
        return 0
    return 2 if BEST.search(title) else 1 if FITS.search(title) else 0


def wants(a: dict | None) -> str:
    """`asks` in words, or ""."""
    if a is None:
        return ""
    need = " and ".join(x for x in (f"{a['years']}+ years" if a["years"] else "", a["degree"]) if x)
    return "; ".join(x for x in (f"asks for {need}" if need else "names no minimum years", "US citizens only" if a["citizen"] else "") if x)


def openings(day: date, fetch=get_text) -> list[dict]:
    """Every fitting opening posted in the last NEW days: near you first, then those that don't ask for more years than you have, then robot
    learning, then newest. Each has `asks` (None when its posting wasn't read) and `stretch`, when it asks for more. A board that fails is skipped."""
    def read(b: dict) -> list[dict]:
        try:
            return [j | {"company": b["name"], "fit": fits(j["title"])} for j in parse(b["system"], fetch(URLS[b["system"]].format(b["board"])))]
        except Exception:                                            # one bad board never stops the rest, or the email
            return []
    since, (places, years) = (day - timedelta(days=NEW)).isoformat(), prefs()
    board = {b["name"]: b for b in boards()}
    with ThreadPoolExecutor(6) as pool:
        got = [j for js in pool.map(read, boards()) for j in js]
    got = [j for j in got if j["fit"] and since <= j["posted"] <= day.isoformat()]


    def far(j: dict) -> bool:
        return bool(places) and not any(p in j["place"].lower() for p in places)

    def much(j: dict) -> bool:
        need = (j.get("asks") or {}).get("years") or 0
        return need > years if years is not None else need >= MANY

    def order(j: dict) -> tuple:
        return far(j), much(j), -j["fit"], -date.fromisoformat(j["posted"]).toordinal(), j["url"]
    got.sort(key=order)
    with ThreadPoolExecutor(6) as pool:                              # the best ones, whoever you follow: these requests don't show your companies either
        read = list(pool.map(lambda j: posting(j, board[j["company"]], fetch), got[:READ]))
    got = [{k: v for k, v in j.items() if k not in ("said", "id")} | {"asks": a} for j, a in zip(got, read + [None] * len(got[READ:]))]

    def spot(j: dict) -> str:
        """The one place to show: near you when it's open in several."""
        all_ = re.split(r"\s*[;|]\s*", j["place"])
        return next((x for x in all_ if any(p in x.lower() for p in places)), all_[0])
    return [j | {"stretch": much(j), "spot": spot(j)} for j in sorted(got, key=order)]


if __name__ == "__main__":
    for j in openings(date.today(), lambda u: get_text(u, retries=2, max_age=6 * 3600, timeout=30)):
        print(j["posted"], j["fit"], f"{j['company']}: {j['title']} ({j['place']})", "|", wants(j["asks"]))
