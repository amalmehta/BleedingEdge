"""The daily email: what's new since the last one, or nothing at all.

    uv run python -m bleedingedge.daily compose --site URL --to ADDRESS   # writes site/email.json, prints a summary
    uv run python -m bleedingedge.daily sent                   # after the email went out: remember its papers
    uv run python -m bleedingedge.daily compose --date 2026-11-24 --no-fetch   # sample run, no network
    uv run python -m bleedingedge.daily compose --site URL --to ADDRESS --hooks site/hooks.json   # with the task's hook lines

A daily scheduled task runs `compose`, sends the email through Gmail only if `send` is true, then
runs `sent`. Three things can make an email, and nothing else does:
  - New arXiv papers on this week's pick and the top early topics, submitted in the last 7 days and
    never emailed before (title or abstract contains the phrase; arXiv's own search, newest first).
  - Today's step: on Tuesday to Friday, one 30-minute piece of the pick's 2-hour first step, from
    data/steps/<pick date>.json, which the Monday task writes.
  - An opportunity deadline exactly 14, 7, 3 or 1 days away (data/Opportunities.csv).
The website link sits at the top ("Open today's page") but never makes an email by itself. Reply to the
email in your own words to see more or less of a topic: the task records replies with bleedingedge.feedback
before composing, so muted topics aren't watched. Papers count as emailed only once
`sent` runs, so a failed send shows them again tomorrow.

Hooks (added 2026-12-02; redesigned 2026-12-13 as "the step is the story"): the first compose saves
each paper's abstract, the pick's paper on step days, every candidate paper's own figures (from its
arXiv HTML page), today's and tomorrow's step pieces and yesterday's open question in site/email.json
under "draft". The task writes site/hooks.json from those (prompts/DailyHooks.md): a story (headline,
inbox teaser, one of the paper's figures with a plain caption, two or three short paragraphs) about
the pick's paper on Tuesday to Friday and about the best new paper on other days; today's step as a
bet (a question with choices and how to check); one plain line per other paper; papers to leave off;
and the question tomorrow's step answers. Composing again with --hooks keeps only parts that pass
check_hooks (every number appears in its source, few numbers, short, no hype words) and drops the
rest, so the email never says more than its sources. arXiv responses are cached, so the second
compose costs nothing.

Clean sections (2026-12-21; the task moved up on 2026-12-31): the email's parts always come in one order
(the insight, today's task, the story, yesterday's bet answered, deadlines, labs and tools, new papers), each under a clear heading, with an "In this email" line on top on story days. The story and
the bet must read at grade 12 or below (EMAIL_GRADE), the insight and story paragraphs at 10 (PROSE_GRADE), and `sent` keeps the day's bet so tomorrow's
email can answer it from the paper's own text.

Today's page (added 2026-12-02): compose also stores the email's content under "day" (every paper with
its abstract, the step, deadlines and the kept hook lines). `sent` saves it to data/cache/daily/days/,
and `python -m bleedingedge.site days` turns the last 14 into site/days.json for the Radar page's
Today section. So the page shows exactly what was emailed, with room to read the abstracts.

Easier to read (2026-12-26): on a step day that comes from a move, the story is about that move, one angle
a day (`move_story`). Three updates instead of five, each tagged Try, Read or Know, with repeats merged by
the task; the rest are on today's page. Days without a story take their best item as the headline and
subject. A week strip shows where today's piece sits, and small text bars show each topic's 3 years. Since
2026-12-31 the email you see is short blocks (`as_blocks`); the story, its figure's link and the rest are in the
plain-text version (`as_text`) and, for the story, on today's page.

Shorter, applied AI first (2026-12-26): on a day whose step brings no story, the story can be about an update
from labs and tools, checked against that page's own words (`story_texts`). At most 3 papers are listed over
all topics. The More/Less vote links are gone: nobody used them by their review date.
"""
import argparse
import csv
import html
import json
import re
import time
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

from . import brief as br
from . import career
from . import feedback as fb
from . import latest as lt
from .http import CACHE, OFFLINE, get_text, online
from .notify import OPPORTUNITIES
from .site import plain_names, record
from .sources.arxiv import API, NS

OUT = br.ROOT / "site" / "email.json"
HOOKS = br.ROOT / "site" / "hooks.json"       # the task's hook lines (prompts/DailyHooks.md)
SEEN = CACHE / "daily" / "seen.json"          # arXiv ids already emailed (gitignored cache)
THREAD = CACHE / "daily" / "thread.json"      # the last sent email's "tomorrow" question
DAYS = CACHE / "daily" / "days"               # one file per sent email, for the website's Today section
STEPS = br.ROOT / "data" / "steps"
MOVES = br.ROOT / "data" / "moves"             # the Monday moves; the step's move is the step-day story
FRAGMENTS = br.ROOT / "data" / "Fragments.csv"  # mined phrases that aren't topics; never watched
LOOKBACK = 7                                  # days of submissions to look at
TOPICS = 4                                    # the pick plus up to 3 other early topics
PER_TOPIC = 3                                 # papers per topic the task may write about
BUDGET = 80                                   # seconds of fetching per compose: the runner stops a try at 180 (scripts/morning.py)
PAPERS = 3                                    # papers listed per email, over all topics (invented; 3 per topic until 2026-12-26)
STORIES = 4                                   # updates offered as a story on a day without a step: the first whose page can be read
STORY_TEXT = 8000                             # characters kept of each of those pages
HN_ITEM = "https://hn.algolia.com/api/v1/items/"
COMMENTS, COMMENT = 8, 500                    # comments offered for a post whose page can't be read, and characters of each
DOUBT = re.compile(r"\b(?:headline|title)\b.{0,60}\b(?:editoriali[sz]ed|misleading|wrong|clickbait|inaccurate|exaggerat\w+|overstat\w+|not what)\b"
                   r"|\b(?:editoriali[sz]ed|misleading|clickbait|inaccurate)\b.{0,60}\b(?:headline|title)\b", re.I)
MATERIAL, MATERIALS = 9000, 3                 # characters kept of each thing a step has you open, and how many
OPENING = 1200                                # characters of a linked page offered for an update with no summary
MIN_TEXT = 600                                # a page with fewer (blocked, or drawn by script) can't carry a story
REMIND = (14, 7, 3, 1)                        # days before a deadline that earn a reminder
RELEASES = 3                                  # items from labs, tools and people shown per email (invented; 5 until 2026-12-26)
BIG = 1000                                    # Hacker News points at which the day's top post is always in the email (invented)
COMPANIES = 2                                  # stories about your own companies added when the task left them out (invented)
NEWS = 3                                      # news stories shown per email (invented)
OFFER = 20                                    # of those, how many the task may choose from (10 hid about half the useful ones, 21-27 Dec 2026)
OFFER_NEWS = 10
THIN = 15                                     # with fewer new updates than this, unsent ones from the past week fill up to it
WEEK = 7                                      # how far back those go, in days
TAGS = {"tool": "Try", "person": "Read", "lab": "Know", "press": "Know", "forum": "Know"}   # a kind's tag unless the task picks one
SOURCE_TEXT = 12000                           # characters of a move's source kept for the story
STEP_DAYS = 6                                 # a steps file covers the 6 days after its Monday
# The email's own headings. A story heading that repeats one looks like that part of the email: on 2026-12-30 the
# story's last paragraph was headed "Today's step", above the real one.
OWN_HEADINGS = ("today's task", "today's step", "today's 30 minutes", "your 30 minutes", "today's insight", "yesterday's bet", "yesterday's guess", "the week ahead",
                "in this email", "this week's", "from labs and tools", "in the news")
# Hook limits (invented): point, today, headline and teaser in characters (the subject and inbox preview), the rest in words.
# A headline over two lines on a phone is slow to take in, so titles went from 70 to 55 on 2027-01-01 (SOFT keeps a longer one).
LIMITS = {"point": 60, "today": 55, "insight": 25, "headline": 80, "teaser": 90, "label": 4, "paragraph": 45, "caption": 35, "line": 25, "title": 55,
          "question": 30, "choice": 6, "how": 30, "done": 30, "next": 25, "why": 40, "sketch": 5}
# A good line isn't lost over a few words (2026-12-29): in 4 of 7 rehearsals lines of 26 to 28 words were
# dropped, which cost a rerun or left a bare title. The writer is still told 25.
SLACK = {"line": 3, "paragraph": 5}
# The parts you see first outlive a style slip (2026-12-31): 31 December's own insight, 3 words over, would have cost the
# email its Learn block and its subject. Up to these sizes and grades a part is kept and reported as "fix", so the
# writer still shortens it. A wrong number, hype or too many numbers still drops it. (Invented.)
SOFT = {"insight": (40, 13), "point": (80, 14), "title": (70, 12), "today": (90, 14), "paragraph": (70, 13)}
# At most this many numbers per part, not counting pointers such as "Table 3": you said the email read like
# a results table (2026-12-13), so the subject and preview carry none and a paragraph at most two.
MAX_NUMBERS = {"point": 0, "today": 1, "insight": 1, "headline": 0, "teaser": 0, "label": 0, "paragraph": 2, "caption": 1, "line": 1, "title": 1,
               "question": 1, "choice": 1, "how": 3, "done": 2, "next": 1, "why": 2, "sketch": 0}
MAX_PARAGRAPHS = 2                            # "easier to read" (2026-12-31): 3 of up to 70 words until then
# Plain words (2026-12-21): the story and the bet must read at this Flesch-Kincaid grade or below, or
# they're dropped and the task rewrites them. Stories that week ran at grade 12 to 16; by 24 December they ran below 9.
EMAIL_GRADE = 12.0
PROSE_GRADE = 10.0                            # the insight and the story's paragraphs (2026-12-31), the explainers' limit; one
                                              # short sentence scores too unevenly for it, so headlines and questions keep 12
QUOTE_WORDS = 4                               # a source quote shorter than this backs nothing (invented)
# Insider terms (2026-12-31, "more clear / easy to read"). A reading grade only counts syllables and sentence length, so
# that morning's insight passed with "unsupported blocks fail open, so permission rules had to stop credential reads".
# Each comes with plainer words. Reported, never dropped: sometimes the term is the news, and then it needs explaining.
HARD = {"fail open": "lets it through when unsure", "fails open": "lets it through when unsure", "credential": "passwords and keys",
        "credentials": "passwords and keys", "upstream": "before that step", "downstream": "after that step", "out-of-scope": "you didn't ask for", "scope rule": "a rule for what it may touch",
        "scope sentence": "a sentence on what it may touch",
        "injected": "hidden", "attack success": "attacks that worked", "clean action": "harmless action", "clean actions": "harmless actions",
        "safe completion": "tasks finished safely", "supervisor": "a second AI that checks the first", "subprocessor": "a company it shares data with",
        "auto-approve mode": "the mode where it doesn't ask you first", "vision-language model": "an AI that reads pictures and text",
        "pretraining": "earlier training", "baseline": "what it was compared with", "baselines": "what it was compared with", "sota": "best so far",
        "inference": "running the model", "latency": "delay", "throughput": "speed", "benchmark": "test", "ablation": "taking parts out",
        "end-to-end": "in one go", "diff": "code changes", "diffs": "code changes", "analytics": "usage tracking", "telemetry": "usage tracking",
        "open-weight": "free to download", "open-weights": "free to download", "full-duplex": "talks and listens at once", "honeypot": "a fake target", "zero-shot": "without examples", "fine-tuning": "extra training", "rollout": "test run", "rollouts": "test runs"}
GRADED = ("headline", "today", "title", "paragraph", "question", "why", "insight", "point")
PAPER_TEXT = 60000                            # characters of the paper kept as the source for yesterday's answer
FIGURES = 6                                   # figures offered to the task per paper
# A line that only says a post exists adds nothing to its title (26 Dec: "The title doesn't say more").
FILLER = re.compile(r"\bpeople (?:on hacker news )?are reading\b|\bpeople are reading (?:it|this)\b"
                    r"|\btitle doesn['’]t say\b|\ba (?:hacker news )?post titled\b", re.I)
BARS = "▁▂▃▅▆▇"      # a topic's trend, as text, since images don't survive sending. No ▄ or █: Apple's font sets them lower
CIRCLED = "①②③④"                              # the bet's choices


def latest_pick(day: date) -> dict | None:
    if not br.PICKS.exists():
        return None
    with br.PICKS.open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["date"] <= day.isoformat()]
    return rows[-1] if rows else None


def fragments() -> set[str]:
    if not FRAGMENTS.exists():
        return set()
    with FRAGMENTS.open(newline="") as f:
        return {r["phrase"] for r in csv.DictReader(f)}


def watched(day: date) -> list[str]:
    """This week's pick first, then topics you asked for more of, then the highest-scoring early
    topics of the latest brief. Leaves out phrases in data/Fragments.csv and topics you muted."""
    pick = latest_pick(day)
    skip = fragments() | fb.muted()
    cands = ([pick["topic"]] if pick else []) + fb.wanted()
    briefs = sorted(p for p in br.DATA.glob("20*.json") if p.stem <= day.isoformat())
    if briefs:
        early = json.loads(briefs[-1].read_text()).get("early", [])
        cands += [r["topic"] for r in sorted(early, key=lambda r: -(r.get("score") or 0))]
    out = []
    for t in cands:
        if t not in out and t not in skip and len(out) < TOPICS:
            out.append(t)
    return out


def search_url(phrase: str, day: date) -> str:
    start = day - timedelta(days=LOOKBACK)
    q = f'(ti:"{phrase}" OR abs:"{phrase}") AND submittedDate:[{start:%Y%m%d}0000 TO {day:%Y%m%d}2359]'
    return f"{API}?search_query={quote(q)}&start=0&max_results=25&sortBy=submittedDate&sortOrder=descending"


def parse(feed: str) -> list[dict]:
    out = []
    for e in ET.fromstring(feed).findall("a:entry", NS):
        last = e.findtext("a:id", "", NS).rsplit("/", 1)[-1]
        pid, version = re.fullmatch(r"(.+?)(v\d+)?", last).groups() if last else ("", "")
        title = " ".join(e.findtext("a:title", "", NS).split())
        pub = e.findtext("a:published", "", NS)[:10]
        abstract = " ".join(e.findtext("a:summary", "", NS).split())
        if pid and title:
            out.append({"id": pid, "title": title, "submitted": pub, "abstract": abstract,
                        "url": f"https://arxiv.org/abs/{pid}", "version": version or ""})
    return out


def seen() -> set[str]:
    try:
        return set(json.loads(SEEN.read_text()))
    except (OSError, ValueError):
        return set()


class Live:
    """Fetches for one compose, inside the runner's 3-minute limit (scripts/morning.py). get_text alone can
    wait 11 minutes on one site that's down, so an arXiv outage used to mean no email (found 2026-12-26).
    Here each site gets a few short tries; one that times out or refuses isn't asked again in this run; and
    once BUDGET seconds have gone, only cached pages are read. The email goes out with what did arrive."""

    def __init__(self, budget: float = BUDGET, get=get_text, clock=time.monotonic):
        self.end, self.get, self.clock, self.down = clock() + budget, get, clock, set()
        self.asked, self.silent = set(), set()              # sites tried, and those that gave no answer at all

    def __call__(self, url: str, tries: int | None = None) -> str:
        host, arxiv = urlparse(url).netloc, "arxiv.org" in url
        self.asked.add(host)
        if host in self.down or self.clock() >= self.end:
            tries = 0                                       # the cache, or an error
        elif tries is None:
            tries = 2
        try:
            # Feeds keep one URL while they change, so their cache expires (latest.FRESH); arXiv's doesn't.
            return self.get(url, retries=tries, max_age=None if arxiv else lt.FRESH, timeout=20)
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                self.down.add(host)
            raise
        except OSError:                                     # timed out, refused or no network
            self.down.add(host)
            self.silent.add(host)
            raise

    def cut_off(self) -> bool:
        """Most sites gave no answer at all: that's this Mac's connection, not the sites."""
        return len(self.silent) > len(self.asked) / 2

    def page(self, url: str) -> str:
        """A story's page: one try, since many sites block readers."""
        return self(url, tries=1)


def new_papers(day: date, fetch=get_text, missed: list[str] | None = None) -> dict[str, list[dict]]:
    """Per watched topic, papers not emailed before (a paper shows under its first topic only). A topic
    whose search fails goes in `missed`: the search looks back 7 days, so its papers show another day."""
    done, out = seen(), {}
    for phrase in watched(day):
        try:
            found = parse(fetch(search_url(phrase, day)))
        except Exception:
            if missed is None:
                raise
            missed.append(phrase)
            continue
        fresh = [p for p in found if p["id"] not in done]
        done |= {p["id"] for p in fresh}
        if fresh:
            out[phrase] = fresh
    return out


def week_steps(day: date) -> dict:
    """This week's steps file (data/steps/<Monday>.json), written by the Monday task from the first move
    since 2026-12-15 (kind "move"), from the robotics pick before. Its "pick" is the step's label and
    "first_step" its link; an older file without them takes both from the pick ledger."""
    files = sorted(p for p in STEPS.glob("20*.json")
                   if 0 <= (day - date.fromisoformat(p.stem)).days <= STEP_DAYS) if STEPS.exists() else []
    if not files:
        return {}
    s = json.loads(files[-1].read_text())
    pick = latest_pick(day)
    if pick and pick["date"] == files[-1].stem and s.get("pick", pick["topic"]) == pick["topic"]:
        s = {"pick": pick["topic"], "first_step": pick.get("first_step", "")} | s
    return s | {"date": files[-1].stem}


def no_brief(day: date) -> str:
    """Tuesday to Friday, when Monday's brief was never made: why there's no step, and how to get one. "" if
    any file of this week's exists, since a week without a move has a brief and no step (2026-12-28: a brief
    that failed offline would have taken the week's steps with it, and nothing in the email would have said so)."""
    if day.weekday() not in (1, 2, 3, 4) or not br.KEPT:
        return ""
    monday = day - timedelta(days=day.weekday())
    week = [(monday + timedelta(days=i)).isoformat() for i in range(day.weekday() + 1)]
    if any((d / f"{w}.json").exists() for d in (STEPS, MOVES, br.DATA) for w in week):
        return ""
    return (f"No step today: Monday's brief ({monday:%-d %b}) wasn't made. "
            "To make it now, open the BleedingEdge weekly brief task and press Run now.")


def new_brief(day: date) -> dict:
    """On Monday, what the brief made that morning says about the week (2026-12-29): {"insight", "url", "moves"},
    or {} when there's no brief yet. Drafts pass the brief's own check, so a run caught halfway shows
    only what the brief would keep. Trouble here never stops the email."""
    path = MOVES / f"{day}.json"
    if day.weekday() != 0 or not path.exists():
        return {}
    from . import moves as mv                         # it imports this file
    try:
        draft = json.loads(path.read_text())
        kept = mv.check(day, draft, lt.pool(day), lt.profile())[0]
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}
    if not kept["insight"] and not kept["moves"]:
        return {}
    try:
        steps = json.loads((STEPS / f"{day}.json").read_text())
        named = {steps["first_step"]: steps["pick"]}              # the project's short name, at most a few plain words
    except (OSError, ValueError, KeyError, TypeError):
        named = {}
    return {"insight": kept["insight"], "point": kept.get("point", ""), "url": draft["insight"]["from"] if kept["insight"] else "",
            "moves": [{"move": m["move"].rstrip("."), "plain": m["plain"], "url": m["first_step"]["url"], "name": named.get(m["first_step"]["url"], "")}
                      for m in kept["moves"]],
            "pieces": (STEPS / f"{day}.json").exists()}


def todays_step(day: date) -> str:
    """Tuesday to Friday only: the piece the Monday task wrote for this date, if any."""
    if day.weekday() not in (1, 2, 3, 4):
        return ""
    return week_steps(day).get("pieces", {}).get(day.isoformat(), "")


def thread(day: date) -> str:
    """Yesterday's "tomorrow" question, if yesterday's email was sent with one: today's step answers it."""
    try:
        t = json.loads(THREAD.read_text())
    except (OSError, ValueError):
        return ""
    return t.get("next", "") if t.get("date") == (day - timedelta(days=1)).isoformat() else ""


def page_text(doc: str, size: int) -> str:
    """A web page's words, scripts, comments and tags removed."""
    doc = re.sub(r"<!--.*?-->", " ", doc, flags=re.S)
    doc = re.sub(r"<(script|style|math)\b.*?</\1>", " ", doc, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", doc)).split())[:size]


def move_story(steps: dict, part: tuple[int, int] | None, fetch=get_text) -> dict:
    """What a step-day story is about when the step comes from a move: the move itself, from
    data/moves/<Monday>.json, so the story and the step are one subject. Each day gets its own angle and
    source: why now, then the other sources in turn, then what would prove it wrong. Empty if the file
    or the move isn't there; then a paper is the story, as before."""
    if steps.get("kind") != "move" or not part:
        return {}
    try:
        moves = json.loads((MOVES / f"{steps['date']}.json").read_text())["moves"]
        m = next(m for m in moves if m["first_step"]["url"] == steps.get("first_step"))
        k, n = part
        last = k == n and n > 1
        ev = m["evidence"][0 if last else min(k, len(m["evidence"])) - 1]
        out = {"id": "move", "title": m["move"], "url": ev["url"], "version": "", "submitted": ev["date"],
               "abstract": f"{m.get('plain') or ''} {m['why']} Rests on: {m['rests_on']} Wrong if: {m['wrong_if']} Today's source: {ev['what']}"
                           .strip() + "".join(f" Another source: {e['what']}" for e in m["evidence"] if e is not ev),
               "angle": "what would prove this move wrong" if last else "why start this now" if k == 1
                        else "what this source adds: " + ev["what"]}
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
        return {}
    try:
        doc = fetch(ev["url"])
        out["source"] = article_text(doc, SOURCE_TEXT)                 # without the menus...
        if len(out["source"]) < STORY_TEXT / 2:
            out["source"] = page_text(doc, SOURCE_TEXT)                # ...unless that leaves too little of the page
    except Exception:                          # the move's own words are source enough
        out["source"] = ""
    return out


def step_material(url: str, step: str, fetch=get_text) -> str:
    """What today's piece has you open: its web page, or for a GitHub project its README and the start of each
    file the piece names by path. The bet comes from it, and tomorrow's answer (2026-12-28: a rehearsal had to
    make up a bet's choices, and nothing could have answered it). "" for a paper, which has its own source."""
    if not url.startswith("https://") or paper_id(url):
        return ""
    repo = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+?)/?", url)
    if not repo:
        parts = [("", url, article_text)]
    else:
        raw = f"https://raw.githubusercontent.com/{repo[1]}/HEAD/"
        parts = [(f"[{f}] ", raw + f, lambda doc, size: " ".join(doc.split())[:size])
                 for f in dict.fromkeys(["README.md", *(f for f in FILE.findall(step) if "/" in f and not f.startswith("/") and ".." not in f)])]
    out = []
    for name, at, text in parts[:MATERIALS]:
        try:
            out.append(name + text(fetch(at), MATERIAL))
        except Exception:                      # a file you're meant to create, or a page that can't be read
            continue
    return "\n\n".join(out)


def article_text(doc: str, size: int) -> str:
    """A page's main part without its menus: the longest <article>, else <main>, else the whole page."""
    for tag in ("article", "main"):
        found = re.findall(rf"<{tag}\b.*?</{tag}>", doc, re.S | re.I)
        if found and len(page_text(max(found, key=len), MIN_TEXT)) >= MIN_TEXT:
            doc = max(found, key=len)
            break
    return page_text(re.sub(r"<(nav|header|footer|form|button)\b.*?</\1>", " ", doc, flags=re.S | re.I), size)


def page_texts(offered: list[dict], fetch=get_text) -> dict[str, str]:
    """The words of each update's web page, by id; "" when it can't be read. Only https pages are tried."""
    def read(r: dict) -> str:
        try:
            return article_text(fetch(r["url"]), STORY_TEXT)
        except Exception:
            return ""
    tried = [r for r in offered if r["url"].startswith("https://")]
    if not tried:
        return {}
    with ThreadPoolExecutor(len(tried)) as pool:
        return {r["id"]: t for r, t in zip(tried, pool.map(read, tried))}


def story_texts(offered: list[dict], pages: dict[str, str]) -> dict[str, dict]:
    """The updates a story may be about on a day without its own story, by id, each with its page's words as
    "page". Only pages with enough text count, so a story always has a source to be checked against."""
    good = [r | {"page": pages[r["id"]]} for r in offered if len(pages.get(r["id"], "")) >= MIN_TEXT]
    return {r["id"]: r for r in good[:STORIES]}


def with_openings(offered: list[dict], pages: dict[str, str]) -> list[dict]:
    """Updates with no summary (every Hacker News post) get the start of their page as "opening", so the
    email can say why each matters instead of repeating its headline (2026-12-27)."""
    return [r | {"opening": pages[r["id"]][:OPENING]} if not r.get("summary") and len(pages.get(r["id"], "")) >= MIN_TEXT else r
            for r in offered]


def with_comments(offered: list[dict], fetch=get_text) -> list[dict]:
    """A Hacker News post whose page couldn't be read gets comments as "comments", any that doubt the
    headline first and then the busiest, so the email can say what an alarming headline is about (2026-12-28).
    They're what strangers say, not facts: a line from them must say so (`check_hooks`), and the day's insight
    can't rest on them."""
    def read(r: dict) -> dict:
        n = str(r.get("discussion") or "").partition("item?id=")[2]
        if not n or r.get("summary") or r.get("opening"):
            return r
        try:
            top = json.loads(fetch(HN_ITEM + n)).get("children") or []
        except Exception:
            return r
        size = lambda c: 1 + sum(size(k) for k in c.get("children") or [])
        said = [page_text(c["text"], COMMENT) for c in sorted(top, key=size, reverse=True) if c.get("text")]
        doubts = [t for t in said if DOUBT.search(t)][:2]         # often short and unanswered, so never among the busiest
        said = doubts + [t for t in said if t not in doubts]
        return r | {"comments": said[:COMMENTS]} if said else r
    return [read(r) for r in offered]


def yesterday(day: date) -> dict:
    """Yesterday's bet, if yesterday's email was sent with one: its question, choices, step piece and
    paper. Today's email gives the answer ("Yesterday's bet"), so a bet is never left hanging."""
    try:
        t = json.loads(THREAD.read_text())
    except (OSError, ValueError):
        return {}
    if t.get("date") != (day - timedelta(days=1)).isoformat() or not t.get("question"):
        return {}
    return {k: t.get(k, d) for k, d in (("question", ""), ("choices", []), ("step", ""), ("how", ""), ("paper", ""), ("url", ""))}


def paper_text(p: dict, fetch=get_text) -> str:
    """The paper's words from its arXiv HTML page (cached: figures() already read it), the source a
    bet's answer is checked against. Empty when the paper has no HTML version."""
    if not p.get("version"):
        return ""
    try:
        doc = fetch(f"https://arxiv.org/html/{p['id']}{p['version']}")
    except Exception:
        return ""
    return page_text(doc, PAPER_TEXT)


NUM = re.compile(r"\d+(?:[.,]\d+)*")
# "Table 3", "sections 4.1 to 4.3": pointers into a paper, not results, so they don't count against a line's number budget.
# Qwen3-32B, GPT-4: a name, not a statistic. So is "Qwen Image 3.5" (2026-12-31: a line had to say "a Qwen model", so the
# reader couldn't tell which). Names with a space are only known families, or "Table 3" and "Reached 40" would pass too.
NAMES = re.compile(r"(?<![\w.-])(?:[A-Za-z][A-Za-z-]*\d[\w.-]*"
                   r"|(?:Qwen|GPT|Claude|Opus|Sonnet|Haiku|Fable|Gemini|Gemma|Llama|DeepSeek|Mistral|Grok|Phi|Kimi|GLM|Granite|Codex|Whisper|Flux)"
                   r"(?: [A-Z][a-z]+){0,2} \d+(?:\.\d+)*(?![\d%]))")
REFS = re.compile(r"\b(?:sections?|tables?|figures?|figs?\.?|eqs?\.?|equations?|appendix|parts?)\s+[A-Z]?\d+(?:\.\d+)*"
                  r"(?:\s*(?:–|-|to|and)\s*\d+(?:\.\d+)*)?", re.I)


FILE = re.compile(r"(?<![\w/.-])[\w./-]*[\w-]\.(?:csv|tsv|jsonl?|md|py|ipynb|sh|ya?ml|toml|txt|pdf)\b")


def files_in(step: str) -> list[str]:
    """The files a step piece names, by their last part: "data/pairs.csv" is "pairs.csv"."""
    return list(dict.fromkeys(f.rsplit("/", 1)[-1] for f in FILE.findall(step)))


def names_a_file(how: str, step: str) -> bool:
    """Whether the short version of a step still says which file to open, when the step does (2026-12-28: a
    rehearsal said "compare five rows" and never said of what)."""
    return not files_in(step) or any(f in how for f in files_in(step))


MAKING = re.compile(r"(make|write|run|build|create|reset|install|add|try|implement|train|record)\b", re.I)


def terms(parts) -> list[str]:
    """The insider terms in (name, text) pairs, each with plainer words. The Monday moves use it too (bleedingedge/moves.py)."""
    return [f'{name}: "{w}" (try: {plain})' for name, text in parts if text for w, plain in HARD.items()
            if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I)]


def hard_words(kept: dict) -> list[str]:
    """Insider terms in what the reader sees first: the insight, today's task, the story, the next question, the answer, and each headline and its line."""
    st, ans = kept.get("story") or {}, kept.get("answer") or {}
    parts = [(k, kept.get(k)) for k in ("point", "insight", "today", "question", "next")] + [("story headline", st.get("headline"))] \
        + [(f"story sketch {i}", x) for i, x in enumerate(st.get("sketch") or [], 1)] \
        + [(f"story paragraph {i}", p["text"]) for i, p in enumerate(st.get("paragraphs") or [], 1)] + [("answer", ans.get("why"))] \
        + [(f"{k[:-1]} {i}", x) for k in ("titles", "lines") for i, x in (kept.get(k) or {}).items()]
    return terms(parts)


KEEP = ("throwaway", "sandbox", "only", "copy", "test account", "backup", "never", "don't")


def unsafe(how: str, step: str) -> list[str]:
    """The words that keep a task safe ("in the throwaway repo only") that a plainer version of it left out."""
    has = lambda w, text: re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I)
    return [w for w in KEEP if has(w, step) and not has(w, how)]


def makes(step: str) -> bool:
    """Whether today's piece has you make or run something rather than read (2026-12-29). A rehearsed email for
    "write 10 requests" led with a riddle about one missing word in a data file and pushed the task into small
    print. On these days the email leads with the task itself, and a guess can only be about your own work."""
    return bool(MAKING.match(step.strip()))


def prose_limit(text: str) -> float:
    """The insight's and a paragraph's grade limit. A single sentence keeps 12: on 2026-12-31 "out-of-bounds" alone put a
    clear 18-word insight at 10.4, and the vaguer "bad actions" passed."""
    return PROSE_GRADE if len(sentences(text)) > 1 else EMAIL_GRADE


def task_and_done(step: str) -> tuple[str, str]:
    """A piece ends with what to have at the end ("Have a list of 10 requests."): (the task, "you have a list of
    10 requests."). The second is "" when it doesn't."""
    said = sentences(step)
    if len(said) > 1 and said[-1].startswith("Have "):
        return " ".join(said[:-1]), "you have " + said[-1][5:]
    return step, ""


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(text)}


def paper_id(url: str) -> str:
    """The arXiv id in an arxiv.org/abs link (the pick's first step), or ""."""
    m = re.search(r"arxiv\.org/abs/([\w./-]+?)(?:v\d+)?/?$", url or "")
    return m[1] if m else ""


def paper_by_id(pid: str, fetch=get_text) -> dict:
    """The pick's paper, for the step-day story. Falls back to a bare record if arXiv can't be read."""
    try:
        found = [p for p in parse(fetch(f"{API}?id_list={pid}")) if p["id"] == pid]
    except Exception:
        found = []
    return found[0] if found else {"id": pid, "title": "", "abstract": "", "version": "",
                                   "url": f"https://arxiv.org/abs/{pid}", "submitted": ""}


IMAGE = re.compile(r'<img\b[^>]*\bsrc="([^"]+)"')
CAPTION = re.compile(r"<figcaption.*?</figcaption>", re.S)
NEAR = 4000                                   # a caption this far after an image belongs to it


def figures(p: dict, fetch=get_text) -> list[dict]:
    """The paper's own figures from its arXiv HTML page: image URL and caption, in page order.
    The task picks one by number, so the email never shows an image the paper doesn't have.
    Each image gets the first caption after it (some pages put a figure's image outside its
    <figure> tag); panels sharing a caption keep only the first. Many papers have no HTML
    version; then there's no figure."""
    if not p.get("version"):
        return []
    page = f"https://arxiv.org/html/{p['id']}{p['version']}"
    try:
        doc = fetch(page)
    except Exception:
        return []
    out, used = [], set()
    for img in IMAGE.finditer(doc):
        src = html.unescape(img[1])
        url = src if src.startswith("https://") else (
            f"https://arxiv.org/html/{src}" if src.startswith(p["id"]) else f"{page}/{src.lstrip('./')}")
        if not url.startswith(f"https://arxiv.org/html/{p['id']}") or not re.search(r"\.(png|jpe?g|gif|webp)$", url, re.I):
            continue
        cap = CAPTION.search(doc, img.end())
        text = (" ".join(html.unescape(re.sub(r"<[^>]+>", " ", cap[0])).split())
                if cap and cap.start() - img.end() < NEAR else "")
        if text and text in used:
            continue
        used.add(text)
        out.append({"url": url, "caption": text[:400]})
        if len(out) == FIGURES:
            break
    return out


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"""(?<=[.!?])["”’']?\s+(?=["“‘']?[A-Z0-9])""", text.strip()) if s]


def unsupported(name: str, text: str, support, source: str) -> list[str]:
    """The sentences whose source words are missing or aren't in the source (2026-12-29). A rehearsed story said
    "A guard that stops you all day gets turned off", which its source never says, and every other check
    passed it: they catch wrong numbers, not made-up claims. This can't tell whether real words back the
    sentence; it makes the writer look, and catches words that aren't there. It reports, and drops nothing."""
    flat = lambda t: " " + " ".join(re.findall(r"\w+", str(t).lower())) + " "
    said, src = sentences(text), flat(source)
    quotes = support if isinstance(support, list) else []
    if len(quotes) != len(said):
        return [f"{name}: {len(quotes)} source quotes for {len(said)} sentences; give one per sentence, in order"]
    out, advice = [], 0
    for s, q in zip(said, quotes):
        if q == "advice" and not advice and not NUM.search(s):      # "Test it on your own agent." has no source to quote
            advice += 1
            continue
        parts = [flat(p) for p in re.split(r"\.\.\.|…", q)] if isinstance(q, str) else []
        parts = [p for p in parts if p.strip()]
        if sum(len(p.split()) for p in parts) < QUOTE_WORDS:
            out.append(f'{name}: no source words for "{s}"')
        elif not all(p in src for p in parts):
            out.append(f'{name}: these words aren\'t in the source: "{q}" (for "{s}")')
    return out


SMALL_WORDS = set("about after also before both does each else from have into just less many more most much must none only other "
                  "over same some than that their them then there these they this those what when where which will with your".split())


def hints(answer: dict, question: str, choices: list[str]) -> list[str]:
    """The choices of today's bet that yesterday's answer names (2026-12-29). It sits right above the bet, and both can
    come from the same file: a rehearsed answer said each rule names a project, and the next bet asked which limit
    the rule leaves out, with "Which project it belongs to" as a choice. Only words that set a choice apart
    count, not those in the question or in two choices. It reports, and drops nothing: a shared word can be harmless."""
    words = lambda t: {w[:-1] if w.endswith("s") else w for w in re.findall(r"[a-z]{4,}", str(t).lower()) if w not in SMALL_WORDS}
    said = words(f"{answer['question']} {answer['label']} {answer['why']}")
    each = [words(c) for c in choices]
    out = []
    for i, c in enumerate(each):
        others = set().union(*each[:i], *each[i + 1:])
        if shared := sorted((c - others - words(question)) & said):
            out.append(f'choice {i + 1} "{choices[i]}": yesterday\'s answer already says {", ".join(shared)}')
    return out


def check_hooks(hooks: dict, papers: dict[str, list[dict]], step: str, next_step: str,
                story_paper: dict | None = None, figs: dict | None = None,
                releases: list[dict] = (), yesterday: dict | None = None, news: list[dict] = (),
                texts: dict[str, dict] | None = None) -> tuple[dict, list[str]]:
    """Keep the hook lines that say nothing their source doesn't: every number in a line appears in
    its source (the paper's title and abstract, an update's title, summary and page opening, a figure's caption, or the step piece), it stays within
    its length and its number budget (the headline and teaser have none), and it has no hype words.
    Returns (kept, why each dropped line was dropped). A dropped part falls back to the plain email,
    so a bad hook costs a little pull, never a wrong fact.

    The story is about the step's paper on step days (`story_paper`). On other days it's about one of
    today's updates whose page could be read (`texts`, from story_texts) or one of today's papers. It's
    kept only with a headline and at least one paragraph that pass."""
    from .harness import HYPE, grade
    figs, story_src = figs or {}, ""
    by_id = {p["id"]: p for ps in papers.values() for p in ps}
    kept, dropped, bare, weak = {"lines": {}, "skip": []}, [], [], []

    def ok(name: str, text, source: str, key: str) -> bool:
        if not isinstance(text, str) or not text.strip():
            dropped.append(f"{name}: empty")
            return False
        chars = key in ("point", "today", "headline", "teaser", "title")
        size = len(text) if chars else len(text.split())
        bad = sorted(numbers(text) - numbers(source))
        plain = text if chars and key not in ("title", "today") else NAMES.sub("", text)       # a headline still has no numbers at all, names included
        extra = len(NUM.findall(REFS.sub("", plain))) - MAX_NUMBERS[key]
        hype = [w for w in HYPE if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I)]
        top = prose_limit(text) if key in ("insight", "paragraph") else EMAIL_GRADE
        wrong = ([f"numbers not in its source: {', '.join(bad)}"] if bad else []) \
            + ([f"too many numbers (at most {MAX_NUMBERS[key]})"] if extra > 0 else []) \
            + ([f"hype: {', '.join(hype)}"] if hype else [])
        style = ([f"over {LIMITS[key]} {'characters' if chars else 'words'} (it has {size})"] if size > LIMITS[key] + SLACK.get(key, 0) else []) \
            + ([f"reads at grade {grade(text):.1f} (at most {top:.0f}): shorter sentences, plainer words"]
               if key in GRADED and grade(text) > top else [])
        most, hardest = SOFT.get(key, (0, 0))
        if style and not wrong and size <= most and grade(text) <= hardest:
            weak.append(f"{name}: {'; '.join(style)}")
            return True
        if wrong or style:
            dropped.append(f"{name}: {'; '.join(style + wrong)}")
        return not (wrong or style)

    if hooks.get("lead"):
        dropped.append("lead: no longer used; write a story (prompts/DailyHooks.md)")
    s = hooks.get("story") or {}
    if s:
        pid = s.get("paper")
        p = story_paper if step and story_paper else by_id.get(pid) or (texts or {}).get(pid)
        if not p or p["id"] != pid:
            dropped.append(f"story: paper {pid!r} isn't " + ("this week's move (use \"move\")" if step and story_paper and story_paper["id"] == "move" else
                                                          "this week's pick paper" if step and story_paper else "one of today's papers or readable updates"))
        else:
            update = "page" in p                 # an update from labs and tools, not a paper or a move
            src = story_src = f"{p['title']} {p['summary']} {p['page']}" if update else f"{p['title']} {p.get('abstract', '')} {p.get('source', '')} {step}"
            story = {"paper": pid, "title": p["title"], "url": p["url"]}
            if update:
                story |= {"from": p["source"], "also": [i for i in dict.fromkeys(s.get("also") or [])
                                                        if i != pid and i in {r["id"] for r in releases}]}
            if ok("story headline", s.get("headline"), src, "headline"):
                story["headline"] = s["headline"].strip()
            if s.get("teaser") and ok("story teaser", s["teaser"], src, "teaser"):
                story["teaser"] = s["teaser"].strip()
            f, fl = s.get("figure"), figs.get(pid, [])
            if f is not None:
                if not (isinstance(f, int) and not isinstance(f, bool) and 0 <= f < len(fl)):
                    dropped.append(f"story figure: no figure {f!r} in the paper's list")
                elif ok("story caption", s.get("caption"), f"{src} {fl[f]['caption']}", "caption"):
                    n = re.match(r"(Figure|Fig\.)\s*(\d+)", fl[f]["caption"])
                    story["figure"] = {"url": fl[f]["url"], "caption": s["caption"].strip(),
                                       "label": f"Figure {n[2]}" if n else "A figure"}
            sk = s.get("sketch") or []
            if sk:
                if not isinstance(sk, list) or not 2 <= len(sk) <= 4:
                    dropped.append("story sketch: want 2 to 4 short steps")
                elif all([ok(f"story sketch {i + 1}", x, src, "sketch") for i, x in enumerate(sk)]):
                    story["sketch"] = [x.strip() for x in sk]
            paras = []
            for i, para in enumerate((s.get("paragraphs") or [])[:MAX_PARAGRAPHS]):
                text, label = (para.get("text"), para.get("label") or "") if isinstance(para, dict) else (para, "")
                if label and not ok(f"story paragraph {i + 1} label", label, "", "label"):
                    label = ""
                if label.strip().lower().replace("’", "'").startswith(OWN_HEADINGS):
                    dropped.append(f"story paragraph {i + 1} label: {label.strip()!r} is a heading the email already uses; say what the paragraph is about")
                    label = ""
                if ok(f"story paragraph {i + 1}", text, src, "paragraph"):
                    paras.append({"label": label.strip(), "text": text.strip()})
                    bare += unsupported(f"story paragraph {i + 1}", text, para.get("support") if isinstance(para, dict) else None, src)
            if "headline" in story and paras:
                kept["story"] = story | {"paragraphs": paras}
            else:
                dropped.append("story: needs a headline and at least one paragraph that pass")
    lines_src = {i: f"{p['title']} {p.get('abstract', '')}" for i, p in by_id.items()} \
        | {r["id"]: " ".join((r["title"], r.get("summary", ""), r.get("opening", ""), *r.get("comments", []))) for r in (*releases, *news)}
    hearsay = {r["id"] for r in releases if r.get("comments")}
    for pid, text in (hooks.get("lines") or {}).items():
        if pid not in lines_src:
            dropped.append(f"line {pid}: not in today's email")
        elif pid not in by_id and isinstance(text, str) and FILLER.search(text):
            dropped.append(f"line {pid}: only says the post exists; say what it adds to the title, or leave it out")
        elif pid in hearsay and isinstance(text, str) and not re.search(r"\bcomment(?:s|er|ers)?\b", text, re.I):
            dropped.append(f"line {pid}: its page couldn't be read, so say it's from the comments (\"Commenters say...\")")
        elif ok(f"line {pid}", text, lines_src[pid], "line"):
            kept["lines"][pid] = text.strip()
    st = kept.get("story", {})
    in_story = {st["paper"], *st["also"]} if "from" in st else set()
    offered, used, ups = {r["id"] for r in releases}, set(in_story), []
    for u in (hooks.get("updates") or []):
        rid = u.get("id") if isinstance(u, dict) else None
        if rid not in offered or rid in used:
            dropped.append(f"update {rid!r}: " + ("already in the story" if rid in in_story else "listed twice" if rid in used else "not one of today's"))
            continue
        if len(ups) == RELEASES:
            dropped.append(f"update {rid}: over {RELEASES}; it's on today's page")
            continue
        used.add(rid)
        tag = u.get("tag") if u.get("tag") in TAGS.values() else ""
        if u.get("tag") and not tag:
            dropped.append(f"update {rid} tag: want one of {', '.join(sorted(set(TAGS.values())))}")
        also = [i for i in dict.fromkeys(u.get("also") or []) if i in offered and i not in used]
        used |= set(also)
        ups.append({"id": rid, "tag": tag, "also": also})
    if ups:
        kept["updates"] = ups
    offered, used, stories = {r["id"] for r in news}, set(), []
    for u in (hooks.get("news") or []):
        rid = u.get("id") if isinstance(u, dict) else None
        if rid not in offered or rid in used:
            dropped.append(f"news {rid!r}: " + ("listed twice" if rid in used else "not one of today's"))
            continue
        if len(stories) == NEWS:
            dropped.append(f"news {rid}: over {NEWS}; it's on today's page")
            continue
        used.add(rid)
        also = [i for i in dict.fromkeys(u.get("also") or []) if i in offered and i not in used]
        used |= set(also)
        stories.append({"id": rid, "also": also})
    if "news" in hooks:
        kept["news"] = stories                   # an empty list means the task found none worth showing
    # Plain headlines (2026-12-29): the bold words under "From labs and tools" were the posts' own titles, such as
    # "Turns out OpenAI's agents going rogue and creating a daughter was bologna", which say little at a glance.
    # Papers too (a Saturday rehearsal led three papers with names like "NeSyKC: Neurosymbolic Knowledge Compilation").
    may = {i for i in by_id if i != st.get("paper")} | {u["id"] for u in (ups or releases)} | {u["id"] for u in (stories if "news" in hooks else news)}      # none chosen: the script shows its own
    for rid, text in (hooks.get("titles") or {}).items():
        if rid not in may:
            dropped.append(f"title {rid}: only for an update, news story or paper listed in this email")
        elif rid in hearsay:
            dropped.append(f"title {rid}: its page couldn't be read, so it keeps its own headline")
        elif rid not in kept["lines"]:
            dropped.append(f"title {rid}: needs a line under it that passes")
        elif ok(f"title {rid}", text, lines_src[rid], "title"):
            kept.setdefault("titles", {})[rid] = text.strip().rstrip(".")
    # Without one, the post's own title is the headline: "The Mind of a DeepSeek Engineer" went out on 31 December, unnoticed.
    own = {r["id"]: r["title"] for r in (*by_id.values(), *releases, *news)}
    weak += [f"title {i}: missing, so its headline is its own title, {own[i]!r}; say its news in plain words"
             for i in kept["lines"] if i in may and i not in hearsay and i not in (hooks.get("titles") or {})]
    # The day's insight goes first (2026-12-28: "at first glance, i should gain an important insight about the
    # day"). It must come from something shown below it, so the reader can follow it up.
    ins = hooks.get("insight")
    if ins:
        about, text = (ins.get("from"), ins.get("text")) if isinstance(ins, dict) else (None, ins)
        below = {st.get("paper")} | {u["id"] for u in (*ups, *stories)} | {i for i in kept["lines"] if i in by_id}
        words = lambda t: {w for w in re.findall(r"[a-z]{4,}", str(t).lower())}
        if not about or about not in below:
            dropped.append(f"insight: \"from\" must be the story, or an update, news story or paper shown in this email, got {about!r}")
        elif about in hearsay:
            dropped.append("insight: rests only on comments; choose something with a source")
        elif len(words(text) & words(st.get("headline", ""))) > .6 * max(1, len(words(text))):
            dropped.append("insight: repeats the headline; say what it means for the reader")
        elif ok("insight", text, story_src if about == st.get("paper") else lines_src[about], "insight"):
            kept["insight"] = text.strip()
            bare = unsupported("insight text", text, ins.get("support"), story_src if about == st.get("paper") else lines_src[about]) + bare
            # The insight in one line (2026-12-29: "make it more clear to get insights first glance"): the subject
            # and the biggest words in the email. Without a good one, the insight still opens it, as before.
            point = ins.get("point")
            if not point:
                dropped.append("insight point: missing, so the subject is the headline and the insight has no bold line")
            elif str(point).strip().endswith("?"):
                dropped.append("insight point: a question; state the takeaway")
            elif len(words(point) & words(st.get("headline", ""))) > .8 * max(1, len(words(point))):    # a short line shares its topic's words
                dropped.append("insight point: repeats the headline; say what to do or believe")
            elif ok("insight point", point, story_src if about == st.get("paper") else lines_src[about], "point"):
                kept["point"] = point.strip().rstrip(".")
            kept["insight_url"] = st.get("url", "") if about == st.get("paper") else next(
                (x["url"] for x in (*by_id.values(), *releases, *news) if x["id"] == about), "")
    # Today's task in one plain line, near the top (2026-12-30): the brief's label for it is at most 24 characters, and
    # "Run without scope" says nothing to someone who doesn't have the week's plan in their head.
    if step and ("story" in kept or "insight" in kept):
        if not hooks.get("today"):
            dropped.append("today: missing, so the card opens with the whole task instead of one plain line")
        elif str(hooks["today"]).strip().endswith("?"):
            dropped.append("today: a question; say what to do")
        elif ok("today", hooks["today"], step, "today"):
            kept["today"] = hooks["today"].strip().rstrip(".")
    for key, source in (("question", step), ("how", step), ("done", step), ("next", next_step)):
        text = hooks.get(key)
        if not text:
            continue
        if not source:
            dropped.append(f"{key}: no step piece to base it on")
        elif key == "done" and not (makes(step) and task_and_done(step)[1]):
            dropped.append("done: only for a day you make something, when the piece says what to have at the end")
        elif key == "how" and makes(step) and unsafe(text, task_and_done(step)[0]):
            dropped.append(f"how: keep what makes the task safe ({', '.join(unsafe(text, task_and_done(step)[0]))}); the email shows the whole step instead")
        elif key == "question" and makes(step) and hooks.get("choices"):
            dropped.append("question: today's piece has you make something, so ask what you'll find in your own work, with no choices, or leave it out")
        elif key not in ("how", "done") and not text.strip().endswith("?"):
            dropped.append(f"{key}: not a question")
        elif key == "how" and not names_a_file(text, step):
            dropped.append(f"how: name the file to open ({' or '.join(files_in(step))}); the email shows the whole step instead")
        elif ok(key, text, source, key):
            kept[key] = text.strip()
    choices = hooks.get("choices") or []
    if choices:
        if "question" not in kept:
            dropped.append("choices: no question kept to hang them on")
        elif not 2 <= len(choices) <= len(CIRCLED):
            dropped.append(f"choices: want 2 to {len(CIRCLED)}, got {len(choices)}")
        elif all([ok(f"choice {i + 1}", c, step, "choice") for i, c in enumerate(choices)]):
            kept["choices"] = [c.strip() for c in choices]
    a, y = hooks.get("answer"), yesterday or {}
    if a:
        n = len(y.get("choices", []))
        c = a.get("choice") if isinstance(a, dict) else None
        if not y:
            dropped.append("answer: no bet yesterday")
        elif n and not (isinstance(c, int) and not isinstance(c, bool) and 1 <= c <= n):
            dropped.append(f"answer: choice must be 1 to {n}, got {c!r}")
        elif ok("answer", a.get("why"), f"{y.get('source', '')} {y['step']} {' '.join(y['choices'])}", "why"):
            kept["answer"] = {"question": y["question"], "choice": c if n else None,
                              "label": y["choices"][c - 1] if n else "", "why": a["why"].strip()}
    if y and "answer" not in kept and not y.get("choices") and not y.get("paper"):
        # A bet on your own work has no source to answer it; it used to vanish from the next email (2026-12-28).
        kept["answer"] = {"question": y["question"], "choice": None, "label": "", "why": OWN_BET,
                          "first": ((makes(y["step"]) and y.get("how")) or y["step"]) if step and y.get("same") else ""}
    if "answer" in kept and "choices" in kept and (told := hints(kept["answer"], kept["question"], kept["choices"])):
        kept["hints"] = told
    story_id = kept.get("story", {}).get("paper")
    kept["skip"] = [i for i in hooks.get("skip") or [] if i in by_id and i != story_id]
    if "story" in kept or "insight" in kept:
        kept["unsupported"] = bare
    if told := hard_words(kept):
        kept["hard"] = told
    if weak:
        kept["weak"] = weak
    return kept, dropped


def spare_insight(steps: dict) -> dict:
    """What Learn says on a project day when the writing gave neither an insight nor a story (2026-12-31): the project's
    own "plain" lines, written and checked on Monday. The first sentence is the big one. {} without them."""
    try:
        moves = json.loads((MOVES / f"{steps['date']}.json").read_text())["moves"]
        m = next(m for m in moves if m["first_step"]["url"] == steps.get("first_step"))
        said = sentences(m["plain"])
        return {"point": said[0].rstrip("."), "insight": " ".join(said[1:]), "insight_url": m["evidence"][0]["url"]} if len(said) > 1 else {}
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
        return {}


def spare_topic(day: date, topic: str) -> dict:
    """The same for a day without a project (2026-12-31): the week's robotics pick in plain words from data/Explainers.json,
    already checked against its papers. Sunday says why it matters, other days what it is. {} without an explainer."""
    try:
        x = json.loads((br.ROOT / "data" / "Explainers.json").read_text())[topic]
        name, said = plain_names().get(topic, topic), []
        for s in sentences(x["why" if day.weekday() == 6 else "what"]):
            if said and len(" ".join([*said, s]).split()) > SOFT["insight"][0]:
                break
            said.append(s)
        return {"point": name[:1].upper() + name[1:], "insight": " ".join(said), "insight_url": x["sources"][0]["url"]} if said else {}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return {}


def limited_to(r: dict) -> str:
    """Who an opportunity is limited to, from the brief that listed it; "" when it's open to anyone or unknown."""
    try:
        text = (br.BRIEFS / f"{r['date']}.md").read_text()
    except OSError:
        return ""
    return next((who for link, who in br.openings(text) if link.endswith(f"]({r['url']})")), "")


ONLY_FOR = r" \((only for [^()]*)\)$"            # who a deadline is limited to, at the end of its name


def deadlines(day: date) -> list[dict]:
    """The deadlines due a reminder today. One limited to a group says so in its name, so the email, its
    subject and the Today page all do."""
    if not OPPORTUNITIES.exists():
        return []
    out = []
    with OPPORTUNITIES.open(newline="") as f:
        for r in csv.DictReader(f):
            try:
                due = date.fromisoformat(r["deadline"])
            except ValueError:
                continue                       # "rolling" and the like never earn a reminder
            if (due - day).days in REMIND:
                who = limited_to(r)
                out.append(r | {"days": (due - day).days, "name": r["name"] + (f" (only for {who})" if who else "")})
    return out


def step_reads(day: date) -> str:
    """Today's piece, then the week's earlier ones: "write 10 requests" on Wednesday still needs the file that
    Tuesday's piece had you open, as a model and for the bet (2026-12-28)."""
    pieces = week_steps(day).get("pieces", {})
    return " ".join([pieces.get(day.isoformat(), "")] + [pieces[d] for d in sorted(pieces, reverse=True) if d < day.isoformat()])


def arrived_late(day: date, papers: dict[str, list[dict]], lines: dict) -> list[str]:
    """Papers without a line that the task's draft didn't have: arXiv refused the first compose and answered the
    second, so they'd go out as bare titles (2026-12-28). `OUT` still holds that draft when this runs."""
    try:
        old = json.loads(OUT.read_text())
        had = {p["id"] for p in old["draft"]["papers"]} if old["date"] == day.isoformat() else None
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [] if had is None else [p["id"] for ps in papers.values() for p in ps[:PER_TOPIC] if p["id"] not in had and p["id"] not in lines]


def step_part(day: date) -> tuple[int, int] | None:
    """(k, n): today's piece is part k of the step's n pieces."""
    keys = sorted(week_steps(day).get("pieces", {}))
    return (keys.index(day.isoformat()) + 1, len(keys)) if day.isoformat() in keys else None


def new_releases(day: date, fetch=get_text) -> list[dict]:
    """What labs, tools and people published in the last few days (bleedingedge/latest.py), tailored to
    data/Profile.json and never emailed before, ranked one kind at a time. A source that fails is skipped."""
    got, _ = lt.items(day, lt.DAYS, fetch, log=lambda *_: None)
    done = seen()
    return [i for i in got if i["id"] not in done]


def earlier_releases(day: date, new: list[dict], fetch=get_text) -> list[dict]:
    """On a thin day, the best updates of the past week that were never emailed, each marked "earlier"
    (2026-12-28). Only 3 updates go out a day, so a busy week leaves useful ones behind while a quiet day
    had to fill up with weak ones. Those about a focus area come before those that only name a model, since
    the week's arguments about models earn the most points. They never make a quiet day worth an email by themselves."""
    if len(new) >= THIN:
        return []
    got, _ = lt.items(day, WEEK, fetch, log=lambda *_: None, names=career.watch())
    skip = seen() | {i["id"] for i in new}
    recent = (day - timedelta(days=lt.DAYS - 1)).isoformat()
    old = [i | {"earlier": True} for i in got if i["id"] not in skip and i["published"] < recent]
    old = sorted(lt.ranked(old, lt.profile()), key=lambda i: (not i.get("company"), not lt.fits(i["focus"])))
    return old[:THIN - len(new)]


def new_news(day: date, fetch=get_text) -> list[dict]:
    """News in your fields from the last few days (latest.news), never emailed before."""
    got, _ = lt.news(day, lt.DAYS, fetch, log=lambda *_: None, names=career.watch())
    done = seen()
    return [i for i in got if i["id"] not in done]


def area(r: dict) -> tuple[int, str]:
    """(rank, short name) of the focus area an update is about, best first, from data/Profile.json; (9, "") for none.
    A story that only names a model has none: that says nothing about why it's in your email."""
    return min(((g["rank"], g.get("short") or g["label"]) for g in lt.profile()["focus"] if g["key"] in r.get("focus", ())), default=(9, ""))


def chosen_news(news: list[dict], hooks: dict) -> list[dict]:
    """The stories to show: the task's choice (which may be none), or the first few by latest.news's ranking."""
    by_id = {r["id"]: r for r in news}
    picked = hooks["news"] if "news" in hooks else [{"id": r["id"]} for r in news[:NEWS]]
    return [by_id[u["id"]] | {"also": u.get("also", [])} for u in picked]


def chosen(releases: list[dict], hooks: dict) -> list[dict]:
    """The updates to show: the task's choice, or the first few by the feed's own ranking. Each carries its
    tag and the ids of posts on the same news ("also")."""
    by_id = {r["id"]: r for r in releases}       # without the ones in the story
    picked = hooks.get("updates") or [{"id": r["id"]} for r in releases[:RELEASES]]
    return [by_id[u["id"]] | {"tag": u.get("tag") or TAGS[by_id[u["id"]]["kind"]], "also": u.get("also", [])} for u in picked]


OWN_BET = "Only your own work can answer this one. What did you find?"
HEARSAY = "(The linked page couldn't be read.)"
UNREAD = "Shown because it had the most points today. Its page couldn't be read, so nothing here checks the headline."


def most_discussed(listed: list[dict], shown: list[dict]) -> list[dict]:
    """The day's top Hacker News post when it's big and the task left it out, chosen by points alone (2026-12-28).
    The task drops posts whose page it can't read, and on 28 Dec that hid the day's biggest, one about
    Anthropic. A Claude model picks the updates, so whether you see news about its maker isn't left to it."""
    told = {r["id"] for r in shown}                 # merged under another post isn't told: its headline is lost
    top = max((r for r in listed if not r.get("earlier")), key=lambda r: r.get("points") or 0, default=None)
    if not top or (top.get("points") or 0) < BIG or top["id"] in told:
        return []
    return [top | {"tag": "Most discussed", "also": []}]


def about_yours(listed: list[dict], told: set[str]) -> list[dict]:
    """Stories naming a company on your board that the task left out (2027-01-01): you asked for those first, so
    it isn't left to a judgement. At most COMPANIES of them, and one a company."""
    out = {}
    for r in listed:
        if r.get("company") and r["id"] not in told:
            out.setdefault(r["company"], r)
    return list(out.values())[:COMPANIES]


def no_robotics(offered: list[dict], kept: dict) -> list[dict]:
    """Robotics stories the task was offered when it chose none (2027-01-01, a main topic now). It's asked to look again; whether one is
    good enough stays its call."""
    got = {u["id"] for u in [*kept.get("updates", []), *kept.get("news", [])]} | {(kept.get("story") or {}).get("paper")}
    some = [r for r in offered if "robotics" in r.get("focus", ())]
    return [] if any(r["id"] in got for r in some) else some


def short_title(title: str, size: int = 80) -> str:
    """A title that fits a subject line: no "[Series]" prefix, cut at a word."""
    t = re.sub(r"^\[[^\]]*\]\s*", "", title).strip() or title
    return t if len(t) <= size else t[:size].rsplit(" ", 1)[0].rstrip(" ,:;–-") + "…"


GUEST = re.compile(r"\s+[|—–]\s+(?:[A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){1,3}, [A-Z][^|—–]*|[^|—–]*\b(?:CEO|CTO|[Ff]ounder)\b[^|—–]*)$")
TITLE = 110                                     # characters of a source's own title in a list (invented)


def tidy(title: str) -> str:
    """A source's own title, for when the task wrote no plain one (2026-12-31): without the "[Series]" or "Show HN:" in
    front, the podcast guest behind, or, when it's long, the asides in brackets.
    No word is changed. "Tell HN:" and "Ask HN:" stay, since they mark one person's claim or question."""
    t = re.sub(r"^(?:\[[^\]]*\]\s*|(?:Show|Launch) HN:\s*)+", "", title).strip() or title
    t = GUEST.sub("", t).replace("...", "…")
    if len(t) > TITLE:
        t = re.sub(r"\s*\([^)]*\)", "", t)
    return short_title(t, TITLE)


COMMON = set("the and for with from that this has have are was its new now how why what who can not but you your they their into about says said "
             "say some use used using should could would will been being all any more most over than".split())


def same_story(a: str, b: str) -> bool:
    """Two headlines on one story: at least 4 words that carry meaning in common, and 70% of the shorter one's (invented;
    checked on 8 days of real lists, 2026-12-31)."""
    x, y = ({w for w in re.findall(r"[a-z0-9$.]{3,}", t.lower().replace("'s", "").replace("’s", "")) if w not in COMMON} for t in (a, b))
    return len(x & y) >= max(4, .7 * min(len(x), len(y)))


def folded(items: list[dict], shown: list[dict]) -> list[dict]:
    """One row a story for today's page and the counts (2026-12-31: on 28 Dec the page listed one story 4 times). Posts
    on a story already listed go under it as "others". What the email shows always keeps its own row."""
    keep = {r["id"] for r in shown}
    under = {i: r["id"] for r in shown for i in r.get("also", []) if i not in keep}
    out = [r | {"others": []} for r in items if r["id"] in keep]
    for r in items:
        if r["id"] in keep:
            continue
        home = next((o for o in out if o["id"] == under.get(r["id"]) or same_story(o["title"], r["title"])), None)
        if home:
            home["others"].append(r["url"])
        else:
            out.append(r | {"others": []})
    order = {r["id"]: k for k, r in enumerate(items)}
    return sorted(out, key=lambda r: order[r["id"]])


def plain_headline(step: str, label: str, due: list[dict], shown: list[dict], papers: dict) -> str:
    """The headline and subject when there's no story or question: the thing itself, never a count."""
    if step:
        return f"Today's 30 minutes: {label}" if label else "Today's 30 minutes"
    if due:
        d = due[0]["days"]
        return f"{short_title(due[0]['name'], 60)} closes in {d} day{'s' if d != 1 else ''}"
    if shown:
        return short_title(shown[0]["title"])
    return short_title(next((p["title"] for ps in papers.values() for p in ps), ""))


def growth(day: date) -> dict[str, list[int]]:
    """Each flagged topic's papers per 12 weeks over about 3 years, from the latest brief."""
    files = sorted(p for p in br.DATA.glob("20*.json") if p.stem <= day.isoformat())
    if not files:
        return {}
    b, out = json.loads(files[-1].read_text()), {}
    for r in b.get("heating", []) + b.get("early", []):
        c = r.get("arxiv") or []
        sums = [sum(c[i:i + 3]) for i in range(len(c) % 3, len(c), 3)][-13:]      # whole 12-week blocks, newest last
        if len(sums) > 1 and max(sums):
            out[r["topic"]] = sums
    return out


def trends(day: date) -> dict[str, str]:
    """The same as text bars, for the plain-text email."""
    return {t: "".join(BARS[round(v / max(c) * (len(BARS) - 1))] for v in c) for t, c in growth(day).items()}


def diagram(hooks: dict) -> list[str]:
    """The story's idea as 2 to 4 short steps, when the day's insight is from the same source; a sketch of something else
    beside the insight would mislead."""
    story, at = hooks.get("story") or {}, hooks.get("insight_url", "")
    same = not hooks.get("insight") or at == story.get("url") or (paper_id(at) and paper_id(at) == story.get("paper"))
    return story.get("sketch") or [] if same else []


def week_strip(steps: dict, day: date) -> list[tuple[str, str, str]]:
    """(mark, day, label) for each piece of this week's step. ✓ means that day's email went out, not that
    you did it; nothing here can know that. Labels come from the steps file, when Monday wrote them."""
    labels = steps.get("labels") or {}
    out = []
    for d in sorted(steps.get("pieces", {})):
        mark = "●" if d == day.isoformat() else "○" if d > day.isoformat() else "✓" if (DAYS / f"{d}.json").exists() else "–"
        out.append((mark, f"{date.fromisoformat(d):%a}", str(labels.get(d, ""))[:24]))
    return out if len(out) > 1 else []


# Email layout (redesigned 2026-12-13, mockup B, then trimmed the same day): one story told well, then
# the step as a bet, then one line per other new paper. A tinted page, a small masthead, a serif story,
# the paper's own figure, the bet's choices as chips, and nothing a click away repeated on the page
# (no dates or arXiv ids under titles: the title is the link). Inline styles only: Gmail drops <style>.
# Design rules (2026-12-30, "find 10 ways to improve", all 10 built): MARK marks only the day's insight and today's task;
# text is one of five sizes (13, 16, 18, 20, 30); explanations are INK and only small print is MUTED; every colour
# used for text has a contrast of at least 4.5 on PAGE.
INK, MUTED, LINE, ACCENT, MARK, PAGE = "#14191b", "#4c575b", "#d9e2e4", "#474f69", "#325852", "#f8fbfa"
# One hue per kind of thing, as on the page (2026-12-31, "not boring"): (border, label, tint behind it). The text stays dark
# on every tint, so a mail app that drops the tint loses nothing.
# 2027-01-01, "still a bit jarring": only the hue differs now. Every dot, label and tint has the same lightness and strength
# (OKLCH 0.79/0.045, 0.43/0.045, 0.964/0.0105), and a small dot carries the colour instead of a thick edge.
HUES = {"Career": ("#b1c1a3", "#48553b", "#f1f5ed"), "Learn": ("#9bc4bd", "#325852", "#ecf6f3"), "This week": ("#cab89b", "#5d4d33", "#f7f2eb"), "Do": ("#cab89b", "#5d4d33", "#f7f2eb"),
        "News": ("#b0b9d8", "#474f69", "#f0f3fa"), "New papers": ("#c7b2ce", "#5a4860", "#f6f1f8"), "Deadlines": ("#d5b1a6", "#66473e", "#faf1ee"),
        "Yesterday's guess": ("#a0bfd5", "#385466", "#edf4f9")}
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
BOX = (f"max-width:600px;margin:0 auto;padding:0 14px 28px;background-color:{PAGE};"
       f"font-family:{SANS};font-size:17px;line-height:1.5;color:{INK}")
HEAD = f"margin:0;font-size:28px;font-weight:700;letter-spacing:-0.3px;line-height:1.2;color:{INK}"
BODY = "margin:12px 0 0;font-size:17px;line-height:1.5"
SMALL = f"font-size:15px;color:{MUTED}"
LINK = f"color:{ACCENT};text-decoration:none"
SOON = 7                                        # a deadline this many days away is one of the day's main points (invented)
POINTS = 3                                      # main points on a day with no task: more news fills the places (invented)
MOST = 4                                        # main points on any day (invented): with a lesson, a task, a career step and a deadline, the news waits below
ROWS = 3                                        # headlines a block shows; the rest are on today's page


def dot(label: str) -> str:
    """The small round mark before a label, in its kind's colour."""
    return f'<span style="color:{HUES[label][0]}">●&nbsp;</span>'


def band(label: str, head: str, small: str = "", under: str = "", url: str = "", big: bool = False) -> str:
    """One of the day's main points (2027-01-01, "still hard to quickly parse main points"): its kind, then one headline, and
    nothing to read. The bands sit together on the first phone screen; the detail is in the blocks below them."""
    _, ink, tint = HUES[label]
    words = html.escape(head, quote=False)
    words = f'<a href="{html.escape(url)}" style="color:{INK};text-decoration:none">{words}</a>' if url else words
    return (f'<div style="background-color:{tint};border:1px solid {LINE};border-radius:10px;padding:14px 16px 16px;margin:0 0 8px">'
            f'<p style="margin:0 0 4px;font-size:15px;font-weight:700;line-height:1.3;color:{ink}">{dot(label)}{html.escape(label, quote=False)}'
            + (f' <span style="font-weight:400;color:{MUTED}">{html.escape(small, quote=False)}</span>' if small else "") + "</p>"
            + (f'<p style="{HEAD}">{words}</p>' if big else f'<p style="margin:0;font-size:20px;font-weight:700;line-height:1.3;color:{INK}">{words}</p>')
            + (f'<span style="{SMALL}">{html.escape(under, quote=False)}</span>' if under else "") + "</div>")


def block(label: str, body: list[str], small: str = "", title: str = "") -> list[str]:
    """The detail behind a main point, or a lesser thing: a label in its kind's colour over plain text. No box or tint
    since 2027-01-01, so only the main points are coloured in. `title` is what the label says, when not the kind itself."""
    edge, ink, _ = HUES[label]
    # A link takes its block's colour (2026-12-31): one blue for all was dim on the brown block in dark mode.
    body = [x.replace(LINK, f"color:{ink};text-decoration:none") for x in body]
    return [f'<div style="border-top:1px solid {edge};padding:14px 2px 0;margin:28px 0 0">',
            f'<p style="margin:0 0 10px;font-size:18px;font-weight:700;line-height:1.2;color:{ink}">{dot(label)}{html.escape(title or label, quote=False)}'
            + (f' <span style="font-weight:400;color:{MUTED}">{html.escape(small, quote=False)}</span>' if small else "") + "</p>", *body, "</div>"]


def row(url: str, title: str, small: str = "", first: bool = False, line: str = "", last: bool = False) -> str:
    """One line of a block: a linked headline, with where it's from under it. `line` says what happened, in a sentence or two."""
    return (f'<p style="margin:0;padding:{0 if first else 14}px 0 {0 if last else 14}px;{"" if first else f"border-top:1px solid {LINE};"}line-height:1.35">'
            f'<a href="{html.escape(url)}" style="color:{INK};font-size:18px;font-weight:600;text-decoration:none">{html.escape(title, quote=False)}</a>'
            + (f'<span style="display:block;margin:8px 0;font-size:17px;line-height:1.5">{html.escape(line, quote=False)}</span>' if line else "<br>" if small else "")
            + (f'<span style="{SMALL}">{html.escape(small, quote=False)}</span>' if small else "") + "</p>")


# A sent email keeps only some styles. The raw copy Gmail holds of 31 Dec's email had lost every `background`, `role`,
# `text-decoration-color` and `text-underline-offset`; a test draft that night kept `background-color` and the sizes. These
# arrived. Anything else must be something the email reads well without.
ARRIVES = {"background-color", "border", "border-bottom", "border-collapse", "border-left", "border-radius", "border-top", "border-top-width", "color",
           "display", "font-family", "font-size", "font-weight", "height", "letter-spacing", "line-height", "margin", "margin-top", "max-height",
           "max-width", "overflow", "padding", "padding-top", "text-align", "text-decoration", "white-space", "width"}


def as_sent(doc: str) -> str:
    """The email's HTML with only the styles known to arrive, for previews: what this drops, you don't get."""
    def keep(m: re.Match) -> str:
        return 'style="' + ";".join(x for x in m[1].split(";") if x.split(":")[0].strip() in ARRIVES) + '"'
    return re.sub(r'style="([^"]*)"', keep, doc)


# Pictures in the email are drawn with borders and text (2026-12-31, "add more visuals"): a sent email can lose images and
# background colours, and a border stays.
TABLE = '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:{};border-collapse:separate"{}>'


def flow(steps: list[str], label: str = "Learn") -> str:
    """An idea as numbered steps, one under the other, joined by arrows."""
    edge, ink, _ = HUES[label]
    out = []
    for i, x in enumerate(steps, 1):
        if i > 1:
            out.append(f'<tr><td align="center" style="font-size:17px;line-height:1.2;color:{ink}">↓</td><td></td></tr>')
        out.append(f'<tr><td width="34" height="30" align="center" style="width:30px;height:30px;border:2px solid {edge};border-radius:17px;font-size:15px;font-weight:700;line-height:1;color:{ink}">{i}</td>'
                   f'<td style="padding:0 0 0 12px;font-size:17px;font-weight:600;line-height:1.3;color:{INK}">{html.escape(x, quote=False)}</td></tr>')
    return TABLE.format("18px 0 4px", "") + "".join(out) + "</table>"


def progress(k: int, n: int, label: str = "Do") -> str:
    """Where today is in the week's project: one bar a day, filled up to today."""
    edge = HUES[label][0]
    cells = "".join(f'<td style="border-top:8px solid {edge if i < k else LINE}">&nbsp;</td>'
                    + ('<td width="6" style="width:6px"></td>' if i < n - 1 else "") for i in range(n))
    return TABLE.format("0 0 4px", f' width="100%" aria-label="Day {k} of {n}"') + f'<tr style="font-size:15px;line-height:0.6">{cells}</tr></table>'


def numbered(text: str, label: str = "Do") -> str:
    """A task's sentences as a numbered list, so you can find your place. A single sentence stays a sentence."""
    said = sentences(text)
    if not 2 <= len(said) <= 5:
        return f'<p style="margin:0;font-size:17px;line-height:1.5">{html.escape(text, quote=False)}</p>'
    return TABLE.format("0", "") + "".join(
        f'<tr><td width="24" valign="top" style="padding:0 0 8px;font-size:17px;font-weight:700;line-height:1.4;color:{HUES[label][1]}">{i}</td>'
        f'<td style="padding:0 0 8px;font-size:17px;line-height:1.4;color:{INK}">{html.escape(x, quote=False)}</td></tr>' for i, x in enumerate(said, 1)) + "</table>"


def bare(title: str) -> bool:
    """A name and no news: 1 January's email listed a story as just "Grok 5"."""
    return len(title.split()) < 4


def news_order(shown: list[dict], stories: list[dict], lines: dict) -> list[dict]:
    """The email's news, first thing first: your companies (2027-01-01), then explained ones, then those whose headline says something, then
    today's before the week's leftovers, then by your focus areas.
    Today's page lists its news in this order too (2027-01-01: the two led with different stories)."""
    told = sorted([*shown, *stories], key=lambda r: (not r.get("company"), not lines.get(r["id"]), bare(r["title"]), bool(r.get("earlier")), area(r)[0]))
    # The day's most discussed post keeps its place even when the others are explained.
    loud = next((r for r in told if r.get("tag") == "Most discussed"), None)
    return [*[r for r in told if r is not loud][:ROWS - 1], loud] if loud and loud not in told[:ROWS] else told


def rows(items: list[tuple], total: int, site: str) -> list[str]:
    """The first few of a block's lines, (url, headline, where it's from, what happened if it needs saying), then a link to the rest."""
    more = total - len(items[:ROWS])
    return [row(*x[:3], first=k == 0, line=x[3] if len(x) > 3 else "", last=more <= 0 and k == len(items[:ROWS]) - 1) for k, x in enumerate(items[:ROWS])] \
        + ([f'<p style="margin:0">' + (f'<a href="{html.escape(site)}" style="{LINK};font-weight:600">{more} more →</a>' if site
                                       else f'<span style="{SMALL}">{more} more</span>') + "</p>"] if more > 0 else [])


def _short(d: str) -> str:
    return f"{date.fromisoformat(d):%-d %b}"


ASK = "Did you do this week's project? Reply \"did it\", \"partly\" or \"not this week\"."
FEEDBACK_TEXT = "Reply in your own words to see more or less of a topic."


def as_text(day, pick, papers, step, due, site, caveat, parts, hooks=None, part=None,
           steps=None, releases=(), shown=(), title="", bars=None, strip=(), news=(), stories=(), ask="", missed=(), unmade="", week=None, act=None) -> str:
    """The email's plain-text version, with everything in it. Hooks, when given, are already checked."""
    hooks = hooks or {"lines": {}}
    story, lines, skip = hooks.get("story"), hooks.get("lines", {}), set(hooks.get("skip", []))
    counts = " · ".join(parts)
    bars = bars or {}
    # Plain names are only shown (data/PlainNames.json). Votes, hooks and saved days keep the real phrase.
    named = plain_names()
    topic_of = {p["id"]: t for t, ps in papers.items() for p in ps}
    steps = steps or ({"pick": pick["topic"]} if pick else {})
    label = named.get(steps.get("pick", ""), steps.get("pick", ""))
    T = [f"BleedingEdge · {day:%A %-d %B}"] + ([f"Today's page: {site}"] if site else [])
    rest = {t: [p for p in ps if not story or p["id"] != story["paper"]] for t, ps in papers.items()}
    order = sorted((t for t in rest if rest[t]), key=lambda t: not (pick and t == pick["topic"]))
    # A few papers over all topics (2026-12-26): those with a line first, then each topic's newest in turn.
    ranked = sorted(((p["id"] not in lines, i, n, p["id"]) for n, t in enumerate(order)
                     for i, p in enumerate(q for q in rest[t] if q["id"] not in skip)))
    # With at least one line written, a paper without one isn't shown as a bare title (2026-12-29): it's on today's page.
    told = [r for r in ranked if not r[0]]
    listed = {r[-1] for r in (told or ranked)[:PAPERS]}
    n_rest, n_papers = sum(len(rest[t]) for t in order), len(listed)
    order = [t for t in order if any(p["id"] in listed for p in rest[t])]
    plural = lambda k, w: f"{k} {w}{'s' if k != 1 else ''}"
    contents = [x for x, on in (("The week ahead", week), ("The story", story), ("Yesterday's guess", hooks.get("answer")), ("Your 30 minutes", step),
                                (plural(len(due), "deadline"), due), (plural(len(shown), "update") + " from labs and tools", shown),
                                (f"{len(stories)} in the news", stories), (plural(n_papers, "new paper"), n_papers)) if on]
    if hooks.get("insight"):
        point, at = hooks.get("point", ""), hooks.get("insight_url", "")
        T += ["", "TODAY'S INSIGHT"] + ([point] if point else []) + [hooks["insight"]] + ([f"  {at}"] if at else []) + [""]
    task_first = bool(step) and bool(story or hooks.get("insight"))
    if step:
        # The whole task in one card (2026-12-31, "easier to read"): it used to be one line here and the card two screens
        # down, so you read it twice. The line written for today is the big one; the rest of the card is how to do it.
        q, how, choices = hooks.get("question", ""), hooks.get("how", ""), hooks.get("choices", [])
        now = hooks.get("today", "")
        head = "Today's task · about 30 minutes"
        mark = "".join(f"{CIRCLED[i]} {c}   " for i, c in enumerate(choices)).strip()
        project = label[:1].upper() + label[1:]
        # The step's material (2026-12-28: a step said to compare "five rows" and never linked to them). Left out
        # when the story is about that same paper and links to it.
        at = steps.get("first_step") or ""
        at = "" if not at.startswith("https://") or (story and paper_id(at) == story["paper"]) else at
        at_name = urlparse(at).netloc.removeprefix("www.") + urlparse(at).path.rstrip("/")
        # On a day you make something, the task comes first and the guess after it (2026-12-29).
        making = makes(step)
        task, done = task_and_done(step) if making else ("", "")
        # The writer's plainer words for it (2026-12-31), since the piece was written on Monday in the week's own terms.
        task, done = (how or task, hooks.get("done") or done) if making else ("", "")
        words = ([task] + ([f"Done when: {done}"] if done else []) + ([f"Guess first: {q}"] if q else [])) if making \
            else [x for x in (f"Guess first: {q}" if q and now else q, mark, how or step) if x]
        opens = "This week's project:" if making else "Open"              # today's own work may not need it
        Tc = ["", head.upper()] + ([now] if now else []) + words \
            + ([f"{opens.rstrip(':')}: {at_name}\n  {at}"] if at else []) \
            + ([f"Tomorrow: {hooks['next']}"] if hooks.get("next") else []) + ([ask] if ask else []) \
            + ([f"{project}: " + " · ".join(f"{d} {m}" + (f" {l}" if l else "") for m, d, l in strip) + "  (✓ = sent)"] if strip else [project]) + [""]
    if task_first:
        T += Tc
        # The nearest deadline, on days when the card takes the place of the list of what's in the email.
        soon = min(due, key=lambda x: x["days"]) if due else None
        soon = f"{soon['name']}, in {plural(soon['days'], 'day')}" if soon else ""
        T += [f"Closing soon: {soon}"] if soon else []
    elif len(contents) > 1:
        # What's in this email (2026-12-21), so a reader can see the parts before scrolling.
        T += ["In this email: " + " · ".join(contents)]
    if act:
        T += ["", "TODAY'S CAREER STEP", f"{act['company']}: {act['do'][:1].lower() + act['do'][1:]}" + (f" ({act['note']})" if act["note"] else ""),
              f"From your board, {_short(act['read'])}" + (f"\n  {act['url']}" if act["url"] else ""), ""]
    if week:
        T += ["", "THE WEEK AHEAD"] + ([week["point"]] if week["point"] else []) + ([week["insight"], f"  {week['url']}"] if week["insight"] else [])
        for k, m in enumerate(week["moves"]):
            first = "Your project" if k == 0 else "Also worth doing"
            T += [f"{first}: {m['move']}."] + ([m["plain"]] if m["plain"] and k == 0 else []) + [f"  {m['url']}"]
        if week["moves"] and week["pieces"]:
            T += ["The first 30-minute piece comes tomorrow."]
        T += [""]
    if story:
        if step and story["paper"] in ("move", paper_id(steps.get("first_step", ""))):
            kicker = "The story behind this week's project"
        elif "from" in story:
            kicker = f"Applied AI · {story['from']}"
        else:
            t = topic_of.get(story["paper"], "")
            kicker = f"Your pick · {named.get(t, t)}" if pick and t == pick["topic"] else f"{named.get(t, t)} · a topic you watch"
        T += ["", kicker.upper(), story["headline"], ""]
        if story.get("sketch"):
            T += ["  →  ".join(story["sketch"]), ""]
        fig = story.get("figure")
        if fig:
            T += [f"[{fig['label']} of the paper: {fig['caption']}]\n  {fig['url']}", ""]
        for para in story["paragraphs"]:
            T += ([para["label"].upper()] if para["label"] else []) + [para["text"], ""]
        is_move = story["paper"] == "move"
        name = urlparse(story["url"]).netloc.removeprefix("www.") if is_move else story["title"] or f"arXiv {story['paper']}"
        read = "Read the source" if is_move or "from" in story else "Read the paper"
        T += [f"{read}: {name}\n  {story['url']}", ""]
    else:
        T += ["", title or counts.capitalize(), ""]
    if step and not task_first:                  # nothing written today: the headline says what's here, then the task
        T += Tc
    # The sections, always in this order (2026-12-21; the task moved up on 2026-12-31): the insight, today's task (with
    # tomorrow's question at its foot), the story, yesterday's answer, deadlines, labs and tools, new papers. One that's empty is
    # left out; the others never move.
    ans = hooks.get("answer")
    if ans:
        pick_ = f"{CIRCLED[ans['choice'] - 1]} {ans['label']}" if ans.get("choice") else ""
        T += ["", "YESTERDAY'S GUESS", ans["question"]] + ([f"Answer: {pick_}"] if pick_ else []) + [ans["why"]] \
            + ([f"Not done yet? Start here: {ans['first']}"] if ans.get("first") else []) + [""]
    if due:
        T += ["DEADLINES"] + [f"{r['name']}: closes {_short(r['deadline'])}, in {r['days']} day{'s' if r['days'] != 1 else ''}\n  {r['url']}" for r in due] + [""]
    if releases:
        # Applied AI first (2026-12-15): what labs, tools and people put out, one line each.
        T += ["FROM LABS AND TOOLS"]
        for r in shown:
            why = lines.get(r["id"], "")
            meta = " · ".join(x for x in (r["source"], f"from {_short(r['published'])}" if r.get("earlier") else "", f"{r['points']} points" if r.get("points") else "",
                                           lt.KIND_LABEL[r["kind"]] if lt.KIND_LABEL[r["kind"]] != r["source"] else "",
                                           f"{plural(len(r['also']), 'more post')} on this" if r["also"] else "") if x)
            if r["tag"] == "Most discussed" and not why and not (r.get("summary") or r.get("opening")):
                why = UNREAD
            elif why and r.get("hearsay"):
                why += " " + HEARSAY
            talk = r["discussion"] if r["tag"] == "Most discussed" and r.get("discussion") not in (None, r["url"]) else ""
            T += [f"- [{r['tag']}] {r['title']} ({meta})" + (f"\n  {why}" if why else "") + f"\n  {r['url']}" + (f"\n  Discussion: {talk}" if talk else "")]
        more = len(releases) - len(shown)
        if more > 0:
            T += [f"  and {more} more" + (" on today's page" if site else "")]
        T += [""]
    if stories:
        # What happened in your fields (2026-12-26): launches, funding and deals, from free news feeds.
        T += ["IN THE NEWS"]
        for r in stories:
            why = lines.get(r["id"], "")
            meta = f"{r['source']} · {_short(r['published'])}" + (f" · also covered by {len(r['also'])} other{'s' if len(r['also']) != 1 else ''}" if r["also"] else "")
            T += [f"- {r['title']} ({meta})" + (f"\n  {why}" if why else "") + f"\n  {r['url']}"]
        more = len(news) - len(stories)
        if more > 0:
            T += [f"  and {more} more" + (" on today's page" if site else "")]
        T += [""]
    if n_rest:
        T += ["ALSO NEW" if story else "NEW PAPERS"]
    drawn = any(t in bars for t in order)
    if drawn:
        # The record sits beside the bars: a rising line is easy to read as a sure thing.
        note = f"Bars: papers per 12 weeks over about 3 years, each topic on its own scale. {caveat}"
        T += [note, ""]
    for phrase in order:
        shown = [p for p in rest[phrase] if p["id"] in listed]
        name = named.get(phrase, phrase)
        label = f"Your pick: {name}" if pick and phrase == pick["topic"] else name[:1].upper() + name[1:]
        term = phrase if name.lower() != phrase.lower() else ""
        bar = bars.get(phrase, "")
        T += [label.upper() + (f" ({term})" if term else "") + (f"  {bar}" if bar else "")]
        for p in shown:
            why, plain = lines.get(p["id"], ""), hooks.get("titles", {}).get(p["id"], "")       # the paper's own title stays, small
            T += [f"- {plain or p['title']}" + (f"\n  {why}" if why else "") + (f"\n  Paper: {p['title']}" if plain else "") + f"\n  {p['url']}"]
        T += [""]
    if n_rest > n_papers:
        more = n_rest - n_papers
        T += [f"and {more} more" + (" on today's page" if site else ""), ""]
    if missed:
        late = "arXiv didn't answer this morning, so " + ("some" if n_rest else "any") + " new papers will come in a later email."
        T += [late, ""]
    if unmade:
        T += [unmade, ""]
    T += [""] + ([] if drawn else [caveat]) + [FEEDBACK_TEXT]
    return "\n".join(T)


def as_blocks(day, papers, step, due, site, caveat, hooks, steps, releases=(), shown=(), strip=(), news=(), stories=(), ask="", missed=(),
              unmade="", week=None, preview="", act=None) -> str:
    """The email you see. First the day's main points, one headline each in its kind's colour (`band`): what to learn, what
    to do, the top story (more of them on a day with no task), and a deadline once it's a week away. Under them the detail, which never repeats the lesson or the
    task (2027-01-01). The story, "Done when", the choices and each update's explanation are one tap away on the page."""
    e, ea = (lambda v: html.escape(v, quote=False)), html.escape
    story, lines, titles = hooks.get("story"), hooks.get("lines", {}), hooks.get("titles", {})
    named = plain_names()
    link = lambda url, words: f'<p style="{BODY}"><a href="{ea(url)}" style="{LINK};font-weight:600">{e(words)} →</a></p>'
    para = lambda text, top=12: f'<p style="margin:{top}px 0 0;font-size:17px;line-height:1.5">{e(text)}</p>'
    top, B = [], []                                              # the bands' arguments, and the detail's HTML
    if hooks.get("insight") or story:
        point = hooks.get("point", "")
        at = hooks.get("insight_url", "") if hooks.get("insight") else story["url"]
        top.append(("Learn", point or hooks.get("insight") or story["headline"]))
        # On a step day the sketch would say the task again, which is numbered just below.
        why = ([para(hooks["insight"], 0)] if point and hooks.get("insight") else []) + ([flow(diagram(hooks))] if diagram(hooks) and not step else []) \
            + ([link(at, "Source")] if at else [])
        B += block("Learn", why, title="Learn: why") if why else []
    if week:
        # The project first, by its short name and plain words, then the week's insight (2026-12-31): the move's own
        # wording ("count the out-of-scope actions it still approves") is for the brief.
        said, m = week["point"] or week["insight"], next(iter(week["moves"]), None)
        if m or said:
            top.append(("This week", m.get("name") or m["move"], "your project") if m else ("This week", said))
        idea = ([para(week["insight"])] if week["point"] and week["insight"] else []) + ([link(week["url"], "Source")] if week["insight"] else [])
        body = (([para(m["plain"], 0)] if m["plain"] else []) + ([para("The first 30-minute piece comes tomorrow.")] if week["pieces"] else [])
                + [link(m["url"], "Open " + urlparse(m["url"]).netloc.removeprefix("www."))]
                + ([f'<p style="margin:16px 0 0;padding-top:14px;border-top:1px solid {LINE};font-size:18px;font-weight:600;line-height:1.35">{e(said)}</p>', *idea] if said else [])
                + ([f'<p style="{BODY};{SMALL}">This week\'s brief has one more project idea.</p>'] if len(week["moves"]) > 1 else [])) if m else idea
        B += block("This week", body, title="This week: the project" if m else "") if body else []
    if step:
        label = named.get(steps.get("pick", ""), steps.get("pick", ""))
        how = hooks.get("how") or (task_and_done(step)[0] if makes(step) else step)
        k = next((i for i, (m, _, _) in enumerate(strip, 1) if m == "●"), 0)
        at = steps.get("first_step") or ""
        top.append(("Do", hooks.get("today") or label[:1].upper() + label[1:], "30 min"))
        B += block("Do", ([progress(k, len(strip))] if k else []) + [numbered(how)]
                   + ([f'<p style="{BODY}"><b>Guess first:</b> {e(hooks["question"])}</p>'] if hooks.get("question") else [])
                   + ([link(at, "Open " + urlparse(at).netloc.removeprefix("www."))] if at.startswith("https://") else [])
                   + ([f'<p style="{BODY}"><b>{e(ask)}</b></p>'] if ask else []),
                   f"day {k} of {len(strip)}" if k else "", "Do: how")
    if act:                                                          # one line and no detail: the board has the rest
        top.append(("Career", f"{act['company']}: {act['do'][:1].lower() + act['do'][1:]}", "today's one step",
                    " · ".join(x for x in (act["note"], f"from your board, {_short(act['read'])}") if x), act["url"]))
    # Those the email explains come first, as on the page, then your focus areas in their order (2026-12-31).
    said = lambda r: " · ".join(x for x in ("On your list" if r.get("company") else area(r)[1], r["source"], f"from {_short(r['published'])}" if r.get("earlier") else "") if x) + (" · we couldn't open the page" if r.get("hearsay") or (r.get("tag") == "Most discussed" and not lines.get(r["id"])
                                                                        and not (r.get("summary") or r.get("opening"))) else "")
    told = news_order(shown, stories, lines)
    if told:
        total = len(releases) + len(news)
        # Weekends have no task, so the next stories take its place (2027-01-01): a second good one was two screens down.
        soon = sum(r["days"] <= SOON for r in due)
        room = int(len(top) + soon < MOST) if step or week else max(1, POINTS - len(top) - soon)
        leads = [told[0], *[r for r in told[1:ROWS] if lines.get(r["id"]) and not bare(r["title"])][:max(room, 1) - 1]]
        told = [*leads, *(r for r in told if r not in leads)]
        top += [("News", r["title"], "", "", r["url"]) for r in leads[:room]]
        # Only main points say what happened (2026-12-31), and one whose headline is just a name.
        B += block("News", rows([(r["url"], r["title"], said(r), lines.get(r["id"], "") if k < len(leads) or bare(r["title"]) else "") for k, r in enumerate(told)], total, site),
                   str(total) if total > ROWS else "")
    new = [(t, p) for t, ps in papers.items() for p in ps if not story or p["id"] != story["paper"]]
    new = sorted((x for x in new if x[1]["id"] not in hooks.get("skip", [])), key=lambda x: x[1]["id"] not in lines)
    if new:
        if not top:                                                  # nothing else today: the first paper is the main point
            top.append(("New papers", titles.get(new[0][1]["id"]) or new[0][1]["title"], "", "", new[0][1]["url"]))
        total = sum(len(ps) for ps in papers.values()) - any(story and p["id"] == story["paper"] for ps in papers.values() for p in ps)
        B += block("New papers", rows([(p["url"], titles.get(p["id"]) or p["title"], (lambda n: n[:1].upper() + n[1:])(named.get(t, t))) for t, p in new], total, site), str(total) if total > ROWS else "")
    far = []
    for r in due:
        name, left = re.sub(ONLY_FOR, "", r["name"]), f"{r['days']} day{'s' if r['days'] != 1 else ''} left"
        when = f"by {_short(r['deadline'])}" + "".join(f", {m}" for m in re.findall(ONLY_FOR, r["name"]))
        if r["days"] <= SOON:
            top.append(("Deadlines", name, left, when, r["url"]))
        else:
            far.append(row(r["url"], name, f"{left}, {when}", first=not far))
    B += block("Deadlines", far) if far else []
    ans = hooks.get("answer")
    if ans and (ans.get("choice") or ans["why"] != OWN_BET):        # "only your own work can answer this" tells you nothing
        got = f"{CIRCLED[ans['choice'] - 1]} {ans['label']}" if ans.get("choice") else ""
        B += block("Yesterday's guess", [f'<p style="margin:0;font-size:18px;font-weight:600;line-height:1.35">{e(ans["question"])}</p>', para(got or ans["why"])])
    late = ("arXiv didn't answer this morning, so " + ("some" if new else "any") + " new papers will come in a later email.") if missed else ""
    return "\n".join([
        f'<div style="{BOX}">',
        # Preheader: the inbox preview line under the subject. Hidden in the email itself.
        f'<div style="display:none;max-height:0;overflow:hidden">{e(preview)}</div>',
        f'<p style="margin:0;padding:22px 6px 14px;font-size:20px;line-height:1.3"><b>BleedingEdge</b> &nbsp;<span style="color:{MUTED}">{day:%A %-d %b}</span></p>',
        *(band(*(x + ("",) * (5 - len(x))), big=k == 0) for k, x in enumerate(top)),
        *B,
        *([f'<p style="margin:28px 0 24px;text-align:center"><a href="{ea(site)}" style="display:inline-block;border:2px solid {MARK};border-radius:999px;padding:12px 24px;'
           f'color:{MARK};font-size:18px;font-weight:700;text-decoration:none">Today\'s page: the details →</a></p>'] if site else []),
        *(f'<p style="margin:0 6px 12px;{SMALL}">{e(x)}</p>' for x in (late, unmade, f"{FEEDBACK_TEXT} {caveat}") if x), "</div>"])


def compose(day: date, site: str = "", fetch=get_text, hooks: dict | None = None,
            page=None) -> dict:
    pick = latest_pick(day)
    missed: list[str] = []
    # Papers and feeds are fetched side by side, so a slow arXiv can't use up the feeds' time.
    with ThreadPoolExecutor(1) as pool:
        searching = pool.submit(new_papers, day, fetch, missed)
        releases, news = new_releases(day, fetch), new_news(day, fetch)
        papers = searching.result()
    week = new_brief(day)
    steps = week_steps(day)
    step = todays_step(day)
    next_step = todays_step(day + timedelta(days=1)) if step else ""
    due = deadlines(day)
    offered = releases[:OFFER]
    offered_news = news[:OFFER_NEWS]
    n = sum(len(v) for v in papers.values())
    send = bool(n or step or due or releases or news)
    older = earlier_releases(day, releases, fetch) if send else []
    # What a story may be about: the step's paper on step days (when its first step is an arXiv paper),
    # today's papers otherwise. Figures come from each candidate's arXiv HTML page (cached, so the
    # second compose is free).
    sid = paper_id(steps.get("first_step", ""))
    part = step_part(day) if step else None
    story_paper = paper_by_id(sid, fetch) if send and step and sid else (move_story(steps, part, fetch) if send and step else None) or None
    cands = [story_paper] if story_paper else ([p for ps in papers.values() for p in ps[:PER_TOPIC]] if send else [])
    figs = {p["id"]: figures(p, fetch) for p in cands}
    # Yesterday's bet and the paper its answer is in (cached when it's today's story paper too).
    y = yesterday(day) if send else {}
    if y and y["paper"]:
        yp = story_paper if story_paper and story_paper["id"] == y["paper"] else paper_by_id(y["paper"], fetch)
        y |= {"title": yp["title"], "source": f"{yp['title']} {yp.get('abstract', '')} {paper_text(yp, fetch)}"}
    elif y and y["url"]:
        y |= {"title": y["step"], "source": step_material(y["url"], f"{y['step']} {step_reads(day - timedelta(days=1))}", fetch)}
    if y:                                                       # still the same project, so today's piece builds on yesterday's
        y["same"] = bool(y["url"]) and y["url"] == (steps.get("first_step") or "")
    # On a day whose step brings no story, an applied AI update can be the story (2026-12-26).
    pages = page_texts(offered + older, page or fetch)
    texts = {} if story_paper else story_texts(offered, pages)
    offered = with_comments(with_openings(offered + older, pages), fetch)
    kept, dropped = check_hooks(hooks, papers, step, next_step, story_paper, figs, offered, y, offered_news, texts) if hooks else ({"lines": {}}, [])
    written = kept.get("point")                                 # the subject never comes from the spare
    if send and not kept.get("insight") and not kept.get("story"):
        spare = spare_insight(steps) if step and steps.get("kind") == "move" else {} if step else spare_topic(day, (pick or {}).get("topic", ""))
        kept = kept | (spare | {"spare": True} if spare else {})
    plural = lambda k, w: f"{k} {w}{'s' if k != 1 else ''}"
    parts = ([plural(len(releases), "update")] if releases else []) + ([plural(n, "new paper")] if n else []) \
        + (["today's 30 minutes"] if step else []) + ([plural(len(due), "deadline")] if due else []) \
        + ([f"{len(news)} in the news"] if news else [])
    st = kept.get("story", {})
    in_story = [st["paper"], *st["also"]] if "from" in st else []
    listed = [r for r in releases if r["id"] not in in_story]
    shown = chosen(listed + [r for r in older if r["id"] not in in_story], kept)
    words = {r["id"]: r.get("opening", "") for r in offered}
    top = most_discussed([r for r in releases if r["id"] != st.get("paper")], shown)
    told = {i for r in shown for i in (r["id"], *r["also"])} | set(in_story) | {r["id"] for r in top}
    shown += [r | {"tag": TAGS[r["kind"]], "also": []} for r in about_yours([*listed, *older], told)]
    shown = [r | {"also": [i for i in r["also"] if i not in {t["id"] for t in top}]} for r in shown] \
        + [r | {"opening": words.get(r["id"], "")} for r in top]
    unread = {r["id"] for r in offered if r.get("comments")}
    shown = [r | {"hearsay": True} if r["id"] in unread else r for r in shown]
    from_week = {i for r in shown for i in (r["id"], *r["also"])}
    from_week = [r for r in older if r["id"] in from_week]          # today's page lists only the earlier ones that were sent
    stories = chosen_news(news, kept)
    stories += [r | {"also": []} for r in about_yours(news, {i for r in stories for i in (r["id"], *r["also"])})]
    act = career.action(day, {r["company"] for r in (*shown, *stories) if r.get("company")}) if send else {}
    on_page = folded([*releases, *from_week, *news], [*shown, *stories, *({"id": i} for i in in_story)])
    listed, news = [r for r in on_page if r["kind"] != "news" and r["id"] not in in_story], [r for r in on_page if r["kind"] == "news"]
    plain_titles = kept.get("titles", {})
    shown, stories = ([r | {"title": plain_titles.get(r["id"]) or tidy(r["title"])} for r in rs] for rs in (shown, stories))
    place = {r["id"]: k for k, r in enumerate(news_order(shown, stories, kept.get("lines", {})))}
    on_page = sorted(on_page, key=lambda r: place.get(r["id"], len(place)))
    title = plain_headline(step, plain_names().get(steps.get("pick", ""), steps.get("pick", "")), due, shown or stories,
                           {t: [p | {"title": plain_titles.get(p["id"], p["title"])} for p in ps] for t, ps in papers.items()})
    # Keep "BleedingEdge" in front: Gmail filters and the feedback search look for it.
    subject = f"BleedingEdge: {written or (kept['story']['headline'] if kept.get('story') else kept.get('question') or title)}" if send else ""
    rec = record()[0]
    caveat = f"Most robotics topics we flag never take off: {rec['took_off']} of {rec['flagged']} did when we tested this on past years."
    # The last step of a move asks whether you did it (2026-12-26); your reply is the only record of that.
    ask = ""
    if step and steps.get("kind") == "move" and part and part[0] == part[1]:
        so_far = fb.tally(day)
        ask = ASK + (f" ({so_far}.)" if so_far and not so_far.startswith("0 ") else "")      # "0 of 1" reads as a telling-off (2026-12-31)
    strip = week_strip(steps, day) if step else ()
    text = as_text(day, pick, papers, step, due, site, caveat, parts, kept,
                            part, steps, listed, shown, title, trends(day), strip, news, stories, ask, missed, no_brief(day), week, act)
    html_out = as_blocks(day, papers, step, due, site, caveat, kept, steps, listed, shown, strip, news, stories, ask, missed, no_brief(day), week,
                         kept.get("insight") or kept.get("story", {}).get("teaser") or " · ".join(parts).capitalize(), act)
    email = {"date": day.isoformat(), "send": send, "subject": subject, "text": text,
             "html": html_out, "html_figure": "", "attachments": [],          # no images since 2026-12-31; the daily task still reads both
             "paper_ids": [p["id"] for ps in papers.values() for p in ps],
             # Only the shown items count as emailed, so the rest can show tomorrow while still new.
             "release_ids": list(dict.fromkeys(in_story + [i for r in (*shown, *stories) for i in (r["id"], *r["also"])])),
             # What the task reads to write site/hooks.json (prompts/DailyHooks.md), and what it kept.
             "draft": {"papers": [{"id": p["id"], "topic": t, "title": p["title"], "abstract": p.get("abstract", "")}
                                  for t, ps in papers.items() for p in ps[:PER_TOPIC]],
                       "releases": [{k: r.get(k, "") for k in ("id", "kind", "source", "title", "summary", "opening", "url", "points", "focus", "published", "earlier")}
                                    | ({"your_company": r["company"]} if r.get("company") else {}) | ({"comments": r["comments"]} if r.get("comments") else {})
                                    for r in offered],
                       "news": [{k: r.get(k, "") for k in ("id", "source", "title", "summary", "url", "published", "focus")}
                                | ({"your_company": r["company"]} if r.get("company") else {})
                                for r in offered_news],
                       "pick": steps.get("pick", ""), "step_kind": steps.get("kind", "pick") if steps else "",
                       "step": step, "next_step": next_step,
                       "step_url": (steps.get("first_step") or "") if step else "",
                       "step_source": step_material(steps.get("first_step") or "", step_reads(day), fetch) if send and step else "",
                       "story_paper": ({k: story_paper[k] for k in ("id", "title", "abstract", "url", "angle", "source") if k in story_paper} if story_paper else None),
                       # Updates a story may be about instead of a paper, each with its page's words.
                       "story_updates": [{k: r[k] for k in ("id", "title", "source", "url", "summary", "page")} for r in texts.values()],
                       "figures": figs, "thread": thread(day) if step else "",
                       # Yesterday's bet, for the answer: its question, choices, step piece and the paper's text.
                       "yesterday": y or None,
                       # Monday's card about the week, already written: today's insight must say something else.
                       "week": week or None},
             "hooks": kept, "dropped": dropped, "missed": missed, "career": act.get("names", []),
             "robotics": [f"{r['id']} ({r['title'][:60]})" for r in no_robotics([*offered, *offered_news], kept)][:5] if hooks else [],
             "day": snapshot(day, pick, papers, step, due, kept, on_page, steps.get("pick", ""),
                             step_url=(steps.get("first_step") or "") if step else "", unread=unread,
                             part=next(([i, len(strip)] for i, (m, _, _) in enumerate(strip, 1) if m == "●"), []))}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    email["late"] = arrived_late(day, papers, kept["lines"]) if hooks else []
    OUT.write_text(json.dumps(email, indent=1, ensure_ascii=False))
    return email


def how_for_page(step: str, hooks: dict) -> str:
    """The page shows one line for the task: the writer's version, with what to have at the end on a day you make something."""
    how = hooks.get("how", "")
    done = hooks.get("done") or task_and_done(step)[1]
    return f"{how} Done when: {done}" if how and done and makes(step) else how


def snapshot(day, pick, papers, step, due, hooks, releases=(), label="", step_url="", unread=(), part=()) -> dict:
    """What the website's Today section shows for this email: the same papers, step, deadlines and
    checked hook lines, plus every paper's abstract (the email only has room for titles). The
    story's headline is the day's lead, so the page's headline matches the email's. On step days "pick"
    is the step's label, which is a move's name when the step comes from one; the page shows it beside
    the step. Each topic's "is_pick" still marks the robotics pick."""
    story = hooks.get("story") or {}
    ans = hooks.get("answer") or {}
    said = f"{CIRCLED[ans['choice'] - 1]} {ans['label']}\n{ans['why']}" if ans.get("choice") else ans.get("why", "")
    lines = {i: x + (f" {HEARSAY}" if i in unread else "") for i, x in hooks.get("lines", {}).items()}
    plain = hooks.get("titles", {})                          # shown first on the page too, with the real title below
    return {"date": day.isoformat(), "pick": (step and label) or (pick["topic"] if pick else ""),
            "point": hooks.get("point", ""), "insight": hooks.get("insight", ""), "lead": story.get("headline", ""), "lead_paper": story.get("paper", ""), "story": story,
            "step": step, "today": hooks.get("today", ""), "question": hooks.get("question", ""), "next": hooks.get("next", ""),
            # The rest of the email's step, so it can be done from the page too (2026-12-29).
            "choices": hooks.get("choices", []), "how": how_for_page(step, hooks), "step_url": step_url,
            "sketch": diagram(hooks), "part": list(part),
            "answer": {"question": ans["question"], "text": said, "first": ans.get("first", "")} if ans else {},
            "topics": [{"topic": t, "is_pick": bool(pick and t == pick["topic"]), "search": search_url(t, day),
                        "papers": [{"id": p["id"], "title": p["title"], "plain": plain.get(p["id"], ""), "line": hooks.get("lines", {}).get(p["id"], ""),
                                    "abstract": p.get("abstract", ""), "url": p["url"], "submitted": p["submitted"]}
                                   for p in ps]}
                       for t, ps in papers.items()],
            "deadlines": [{"name": r["name"], "url": r["url"], "deadline": r["deadline"], "days": r["days"]} for r in due],
            # Every update, not only the few in the email: "and N more" links here.
            "releases": [{k: r.get(k, "") for k in ("kind", "source", "title", "url", "points", "published", "earlier", "discussion")}
                         | {"line": lines.get(r["id"], ""), "others": r.get("others", []),
                            "plain": plain.get(r["id"]) or (tidy(r["title"]) if tidy(r["title"]) != r["title"] else "")} for r in releases]}


def already_sent(day: date) -> bool:
    """`mark_sent` ran for this day. A second run the same day ("Run now", or a run started early) would
    find the leftovers and send another email (2026-12-29), so the command line composes nothing then."""
    try:
        return json.loads(THREAD.read_text()).get("date") == day.isoformat()
    except (OSError, ValueError, AttributeError):
        return False


def nothing_to_send(day: date) -> None:
    """The task reads "send" from this file, so an old "true" must not stay there."""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"date": day.isoformat(), "send": False, "already_sent": True}))


def mark_sent() -> int:
    email = json.loads(OUT.read_text())
    if email.get("day"):
        DAYS.mkdir(parents=True, exist_ok=True)
        (DAYS / f"{email['date']}.json").write_text(json.dumps(email["day"], ensure_ascii=False))
    if email.get("career"):
        career.mark_shown(email["career"], email["date"])
    done = seen() | set(email["paper_ids"]) | set(email.get("release_ids", []))
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(sorted(done)))
    THREAD.parent.mkdir(parents=True, exist_ok=True)
    k, d = email.get("hooks", {}), email.get("draft", {})
    about = (d.get("story_paper") or {}).get("id", "")
    THREAD.write_text(json.dumps({"date": email["date"], "next": k.get("next", ""), "question": k.get("question", ""),
                                  "choices": k.get("choices", []), "step": d.get("step", ""), "how": k.get("how", ""),
                                  "paper": "" if about == "move" else about,     # a move isn't on arXiv
                                  "url": d.get("step_url", "")}))
    return len(email["paper_ids"]) + len(email.get("release_ids", []))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Compose the daily BleedingEdge email.")
    ap.add_argument("action", choices=["compose", "sent"])
    ap.add_argument("--date", type=date.fromisoformat, default=date.today())
    ap.add_argument("--site", default="", help="the website link to include")
    ap.add_argument("--to", default="", help="no longer used (the vote links went on 2026-12-26); still accepted because the 6:30 task passes it")
    ap.add_argument("--no-fetch", action="store_true", help="no network: every arXiv search comes back empty")
    ap.add_argument("--again", action="store_true", help="compose even if this day's email was already sent (for a preview; never for sending)")
    ap.add_argument("--hooks", type=Path, help="the task's hook lines (prompts/DailyHooks.md); unchecked lines are dropped")
    a = ap.parse_args()
    if a.action == "sent":
        print(f"Remembered {mark_sent()} papers and updates as emailed.")
    elif already_sent(a.date) and not a.again:
        nothing_to_send(a.date)
        print("send: false | today's email was already sent, so nothing was composed")
    else:
        empty = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        hooks = json.loads(a.hooks.read_text()) if a.hooks else None
        live = Live()
        offline = "OFFLINE: this Mac has no internet connection, so nobody knows yet whether there's anything new"
        if not a.no_fetch and not online():
            print(offline)
            raise SystemExit(OFFLINE)
        e = compose(a.date, a.site, (lambda url: empty) if a.no_fetch else live, hooks,
                    (lambda url: "") if a.no_fetch else live.page)
        if not a.no_fetch and live.cut_off():                # it dropped part-way: never call that a quiet day
            print(offline)
            raise SystemExit(OFFLINE)
        print(f"send: {str(e['send']).lower()}" + (f" | subject: {e['subject']}" if e["send"] else " | nothing new today"))
        if e["missed"]:
            print(f"note: arXiv didn't answer for {', '.join(e['missed'])}; those papers will come in a later email")
        if not a.no_fetch and live.down:
            print(f"note: skipped after no answer: {', '.join(sorted(live.down))}")
        if hooks:
            k = e["hooks"]
            st = k.get("story")
            opens = "with words written earlier (the project's, or the week's robotics topic)" if k.get("spare") else "without one"
            print(f"hooks kept: point {'yes' if k.get('point') and not k.get('spare') else 'NO: write or fix it and rerun'}, insight {'yes' if k.get('insight') and not k.get('spare') else f'NO: the email opens {opens}, so write or fix it and rerun'}, story {'yes' if st else 'no'}" + (f" ({len(st['paragraphs'])} paragraphs, figure "
                  f"{'yes' if st.get('figure') else 'no'})" if st else "") + f", {len(k['lines'])} paper and update lines, "
                  f"question {'yes' if k.get('question') else 'no'}, choices {len(k.get('choices', []))}, "
                  f"{len(k['skip'])} papers skipped, tomorrow {'yes' if k.get('next') else 'no'}")
            for d in e["dropped"]:
                print(f"dropped {d}")
            for d in k.get("weak", []):
                print(f"fix {d}")
            for d in k.get("unsupported", []):
                print(f"unsupported {d}")
            for d in k.get("hard", []):
                print(f"hard word: {d}")
            for d in k.get("hints", []):
                print(f"hint {d}")
            if e["robotics"]:
                print(f"robotics: no story chosen, though these were offered: {'; '.join(e['robotics'])}")
            if e["late"]:
                print(f"note: new since your draft, so no line yet: {', '.join(e['late'])}. Read them under draft.papers, add their lines and rerun")
