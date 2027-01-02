"""The latest feed: what labs, tools and people published in the last few days, tailored to a profile.

    uv run python -m bleedingedge.latest                       # last 2 days, printed
    uv run python -m bleedingedge.latest --deals               # the week's funding and acquisition headlines
    uv run python -m bleedingedge.latest --days 7 --save       # the Monday pool: data/latest/YYYY-MM-DD.json

Added 2026-12-15, when the brief turned to applied AI first. The topic detector counts arXiv phrases
over 12 weeks, so it lags by weeks; a model launch, an API feature or a major tool release is an event
that a fixed list of sources reports the day it happens. So this is a release feed, not a detector:
nothing here is scored or forecast.

Sources are fixed in data/Sources.csv (every URL checked to return items on 2026-12-15):
  - lab: news feeds of OpenAI, Google DeepMind, Google, Hugging Face; Anthropic has no feed, so a page
    under /news/ or /research/ counts as new the first day it appears in its sitemap.
  - tool: GitHub release feeds of the main agent, eval, post-training and serving tools. Only a new
    major version counts, or a new minor while still below 1.0 (semver's breaking-change rule);
    pre-releases and patches don't. Some SDKs ship a minor every few days, so a version number
    alone would be noise.
  - person: the blogs of builders and researchers worth reading (Simon Willison, Latent Space, ...).
  - press: robotics news sites (added 2027-01-01, when robotics became a main topic). Roundups and event notices are skipped.
  - forum: Hacker News stories with MIN_POINTS or more (FIT_POINTS about a focus area): what builders are reading this week. HN was
    too sparse to mark robotics trends (BACKTEST.md), but applied AI is its daily subject.
  - yours: release feeds of tools your own projects use (2027-01-01, bleedingedge/stack.py), for the daily email only. A row whose
    `counts` is "minor" has every new minor version count, since those tools rarely make a major one.
  - news: free technology news feeds (added 2026-12-26), for the email's "In the news" only: never in
    the Monday pool, so a move can't rest on a headline. See `news`.
Lab posts and HN stories count only if they match the profile's keywords (data/Profile.json); tool
releases, and any other source with a focus of its own, are tagged with it; people's posts always count, because the person was
chosen for it. A source that fails is reported and skipped, never fatal.
"""
import argparse
import csv
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode

from .career import company
from .http import CACHE, ROOT, get_text, wait_online

PROFILE = ROOT / "data" / "Profile.json"
SOURCES = ROOT / "data" / "Sources.csv"
CATCH_UP = 14                                                 # a feed reaches back to the last one, at most this many days (invented)
POOL = ROOT / "data" / "latest"                       # the Monday pool, one file per brief (public feeds only)
FIRST_SEEN = CACHE / "latest" / "first_seen.json"     # sitemap URL -> the day it first appeared
FRESH = 6 * 3600                                      # feeds are fetched again after 6 hours (seconds)
MIN_POINTS = 150                                      # Hacker News points to count (invented)
FIT_POINTS = 60                                       # the same for a story about a focus area, not only a model (invented; see `items`)
READERS = 6                                           # feeds read at once (invented)
DAYS = 2                                              # the daily email looks this far back
KIND_ORDER = {"lab": 0, "tool": 1, "press": 2, "forum": 3, "person": 4}      # what `items` reads; "news" has its own section
KIND_LABEL = {"lab": "lab", "tool": "release", "press": "robotics news", "forum": "Hacker News", "person": "worth reading", "news": "news"}
SUMMARY = 600                                         # characters of summary kept per item
ATOM = "{http://www.w3.org/2005/Atom}"
PRE = re.compile(r"(rc|alpha|beta|dev|pre|preview|nightly|canary|untagged|bleeding)", re.I)
VERSION = re.compile(r"(?<![\d.])v?(\d+)\.(\d+)(?:\.(\d+))?(?![\d.])")
# A headline that reports something that happened: money and deals first, then launches. An opinion or a
# trend piece has neither. Invented lists, checked against the five feeds of 26 Dec 2026.
DEAL = re.compile(r"\b(raises?|raised|bags|lands|secures|nabs|funding|acquir\w+|acquisition|buys|bought|merg\w+|valuation|valued|IPO|goes public)\b", re.I)
LAUNCH = re.compile(r"\b(launch\w*|releas\w+|unveil\w*|debut\w*|introduc\w+|announc\w+|open[- ]sourc\w+|brings|ships|rolls out|starts|now works with|is available)\b", re.I)
# A thread or a personal story rather than a thing to use or know: ranked after the rest, never dropped.
TALK = re.compile(r"^(?:ask|tell|warn) hn\b|\b(?:I|my|me)\b", re.I)
# A press item that isn't a story: roundups, holiday videos, event notices (invented, from three sites' December 2026 posts).
NOTICE = re.compile(r"\b(video friday|call for|holidays?|webinar|most popular|top \d+|award winners|roadmaps|robots in society|podcast|happy)\b", re.I)
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def fetch(url: str) -> str:
    """Feeds keep one URL while their content changes, so cached copies expire after FRESH.
    3 tries: with the usual 6, a lost connection cost 2.5 minutes per source, 88 in all."""
    return get_text(url, retries=3, max_age=FRESH)


def profile() -> dict:
    return json.loads(PROFILE.read_text())


def sources() -> list[dict]:
    with SOURCES.open(newline="") as f:
        return list(csv.DictReader(f))


def item_id(url: str) -> str:
    """A short stable id, so the task's hook lines can name an item (arXiv ids never start with r)."""
    return "r" + hashlib.sha1(url.encode()).hexdigest()[:9]


def _text(s: str | None) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))
    return " ".join(s.split())


def _day(s: str | None) -> date | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(s).date()
    except (TypeError, ValueError):
        return None


def parse_feed(text: str) -> list[dict]:
    """RSS 2.0 or Atom -> [{title, url, published, summary}], in feed order."""
    root = ET.fromstring(text.encode() if isinstance(text, str) else text)
    out = []
    for it in root.iter("item"):                                   # RSS 2.0
        out.append({"title": _text(it.findtext("title")), "url": (it.findtext("link") or "").strip(),
                    "published": _day(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
                    "summary": _text(it.findtext("description"))[:SUMMARY]})
    for e in root.iter(ATOM + "entry"):                            # Atom
        links = e.findall(ATOM + "link")
        link = next((l.get("href") for l in links if l.get("rel") in (None, "alternate")), links[0].get("href") if links else "")
        out.append({"title": _text(e.findtext(ATOM + "title")), "url": (link or "").strip(),
                    "published": _day(e.findtext(ATOM + "published") or e.findtext(ATOM + "updated")),
                    "summary": _text(e.findtext(ATOM + "summary") or e.findtext(ATOM + "content"))[:SUMMARY]})
    return [i for i in out if i["title"] and i["url"].startswith("http")]


def notable(title: str, url: str, minor: bool = False) -> bool:
    """A release worth a line: a new major version (x.0.0, x >= 1), a new minor below 1.0 (0.y.0), or a
    dated spec version. Pre-releases, patches and minors above 1.0 aren't. With `minor`, every new minor counts."""
    tag = url.rstrip("/").rsplit("/", 1)[-1]
    if PRE.search(title) or PRE.search(tag):
        return False
    if DATED.match(title.strip()):
        return True
    m = VERSION.search(title) or VERSION.search(tag)
    if not m:
        return False
    major, minor_, patch = int(m[1]), int(m[2]), int(m[3] or 0)
    return patch == 0 and ((major >= 1 and (minor_ == 0 or minor)) or (major == 0 and minor_ > 0))


def _pattern(words: list[str]) -> re.Pattern:
    parts = [re.escape(w[:-1]) + r"[\w-]*" if w.endswith("*") else re.escape(w) for w in words]
    return re.compile(r"(?<![\w-])(?:" + "|".join(parts) + r")(?![\w-]|\.txt)", re.I)          # "robots.txt" isn't about robots


def matchers(prof: dict) -> list[tuple[str, int, re.Pattern]]:
    groups = [prof["models"]] + prof["focus"]
    return [(g["key"], g["rank"], _pattern(g["keywords"])) for g in groups]


def tags(text: str, prof: dict) -> list[str]:
    """The profile's focus keys whose keywords appear in the text, best rank first ("models" is rank 0)."""
    return [k for k, _, p in sorted(matchers(prof), key=lambda m: m[1]) if p.search(text)]


def first_seen(urls: list[str], source: str, day: date) -> dict[str, str]:
    """Each URL's first-seen day. The first time a source is read, everything already there is marked
    "before", so the sitemap's whole history never shows up as new."""
    try:
        seen = json.loads(FIRST_SEEN.read_text())
    except (OSError, ValueError):
        seen = {}
    known = seen.setdefault(source, {})
    first = not known
    for u in urls:
        known.setdefault(u, "before" if first else day.isoformat())
    FIRST_SEEN.parent.mkdir(parents=True, exist_ok=True)
    FIRST_SEEN.write_text(json.dumps(seen, indent=0, sort_keys=True))
    return known


def page_title(url: str, get=fetch) -> str:
    try:
        doc = get(url)
    except Exception:
        doc = ""
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', doc) or re.search(r"<title>(.*?)</title>", doc, re.S)
    title = _text(m[1]) if m else ""
    return re.sub(r"\s*[|\\-]\s*Anthropic\s*$", "", title) or url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").capitalize()


def from_sitemap(src: dict, day: date, since: date, get=fetch) -> list[dict]:
    prefixes = [src["url"].split("/sitemap")[0] + p for p in ("/news/", "/research/")]
    urls = [u for u in re.findall(r"<loc>([^<]+)</loc>", get(src["url"])) if any(u.startswith(p) for p in prefixes)]
    known = first_seen(urls, src["name"], day)
    out = []
    for u in urls:
        d = known.get(u)
        if d and d != "before" and since <= date.fromisoformat(d) <= day:
            out.append({"title": page_title(u, get), "url": u, "published": date.fromisoformat(d), "summary": ""})
    return out


# PyTorch's own release feed is full of build tags, so its versions come from PyPI and the link goes to their notes.
NOTES = {"PyTorch": "https://github.com/pytorch/pytorch/releases/tag/v{}"}


def from_pypi(src: dict, get=fetch) -> list[dict]:
    return [i | {"url": NOTES[src["name"]].format(i["title"]) if src["name"] in NOTES else i["url"], "title": f"v{i['title']}", "summary": ""}
            for i in parse_feed(get(src["url"]))]


TRACKING = re.compile(r"(utm_\w+|referrer|fbclid|gclid)=", re.I)


def hn_url(day: date, since: date) -> str:
    ts = lambda d: int(datetime.combine(d, time(), tzinfo=timezone.utc).timestamp())
    return "https://hn.algolia.com/api/v1/search_by_date?" + urlencode({
        "tags": "story", "hitsPerPage": 1000,
        "numericFilters": f"points>={FIT_POINTS},created_at_i>={ts(since)},created_at_i<{ts(day + timedelta(days=1))}"})


def from_hn(day: date, since: date, get=fetch) -> list[dict]:
    out = []
    for h in json.loads(get(hn_url(day, since))).get("hits", []):
        disc = f"https://news.ycombinator.com/item?id={h['objectID']}"
        out.append({"title": _text(h.get("title")), "url": h.get("url") or disc, "discussion": disc,
                    "points": h.get("points", 0), "published": _day(h.get("created_at")), "summary": ""})
    return out


def untracked(url: str) -> str:
    """The link without the parts that only say where a click came from (utm_..., referrer)."""
    head, q, rest = url.partition("?")
    query, h, anchor = rest.partition("#")
    keep = [p for p in query.split("&") if p and not TRACKING.match(p)]
    return url if len(keep) == len(query.split("&")) else head + ("?" + "&".join(keep) if keep else "") + h + anchor


def together(urls: list[str], get=fetch):
    """A `get` that has read these pages side by side already, and gives each one's text or its error. One at a time, 30 release feeds used up
    the daily email's 80 seconds (2027-01-01), and whatever came after them was never read."""
    def read(u: str):
        try:
            return get(u)
        except Exception as e:
            return e
    with ThreadPoolExecutor(READERS) as pool:
        got = dict(zip(urls, pool.map(read, urls)))

    def give(u: str) -> str:
        x = got[u] if u in got else get(u)
        if isinstance(x, Exception):
            raise x
        return x
    return give


def items(day: date, days: int = DAYS, get=fetch, log=print, names=(), tools=()) -> tuple[list[dict], list[str]]:
    """Every profile-relevant item published in the `days` days up to `day`, ranked (see `ranked`),
    plus one line per source that failed. `names` (career.watch) also lets in any headline naming one of your companies, and
    marks it. `tools` (stack.tools) lets in the release feeds of kind "yours" for the tools you use. Only the daily email passes
    either: the Monday pool is committed, and must not show whom you follow or what you run."""
    prof, since = profile(), day - timedelta(days=days - 1)
    out, errors, urls, titles = [], [], set(), set()
    read = [s for s in sources() if s["kind"] in KIND_ORDER or s["kind"] == "yours" and s["name"] in tools]
    get = together([s["url"] for s in read if s["format"] != "hn"], get)          # Hacker News has its own address for each span of days
    for src in read:
        mine = src["kind"] == "yours"
        src = src | {"kind": "tool"} if mine else src
        try:
            if src["format"] == "sitemap":
                got = from_sitemap(src, day, since, get)
            elif src["format"] == "hn":
                got = from_hn(day, since, get)
            elif src["format"] == "pypi":
                got = from_pypi(src, get)
            else:
                got = parse_feed(get(src["url"]))
        except Exception as e:                                       # one bad source never stops the rest
            errors.append(f"{src['name']}: {type(e).__name__}: {str(e)[:120]}")
            continue
        for it in got:
            if not it["published"] or not since <= it["published"] <= day or it["url"] in urls:
                continue
            if src["kind"] == "tool":
                if not notable(it["title"], it["url"], src.get("counts") == "minor"):
                    continue
                it["title"] = f"{src['name']} {it['title']}" if src["name"].lower() not in it["title"].lower() else it["title"]
                t = [src["focus"]] if src["focus"] else []
            elif src["kind"] == "press":
                if NOTICE.search(it["title"]):
                    continue
                t = tags(f"{it['title']}", prof)
                t = t if src["focus"] in t else [src["focus"], *t]
            elif src["kind"] in ("lab", "forum"):
                # Title only: lab summaries name products in passing ("...with Codex"), which let
                # customer stories through on 15 Dec 2026's first run.
                t = tags(it["title"], prof)
                if src["focus"] and src["focus"] not in t:
                    t.append(src["focus"])
                # A story that only names a model needs more points than one about a focus area (2026-12-31): in the week to
                # 31 Dec, 36 of 48 stories over 150 points only named one, and 7 about a focus area had 60 to 149.
                if not company(it["title"], names) and (not t or src["kind"] == "forum" and not fits(t) and it["points"] < MIN_POINTS):
                    continue
            else:
                t = tags(f"{it['title']} {it['summary']}", prof)
            key = re.sub(r"\W+", " ", it["title"].lower()).strip()
            if key in titles:
                continue                                             # the same post on two Google blogs
            urls.add(it["url"])
            titles.add(key)
            out.append(it | {"id": item_id(it["url"]), "url": untracked(it["url"]), "source": src["name"], "kind": src["kind"], "focus": t,
                             "published": it["published"].isoformat()} | marked(it["title"], names) | ({"your_tool": True} if mine else {}))
    for e in errors:
        log(f"source failed: {e}")
    return ranked(out, prof), errors


def marked(title: str, names) -> dict:
    """{"company": name} when a headline names one of your companies. Absent otherwise, so saved pools never have the field."""
    name = company(title, names)
    return {"company": name} if name else {}


def news(day: date, days: int = DAYS, get=fetch, log=print, names=()) -> tuple[list[dict], list[str]]:
    """Headlines about your fields that report an event, deals before launches, then best focus rank, then
    newest. Judged on the title alone, like lab posts. One about your companies (`names`) needs no event. A source that fails is reported and skipped."""
    prof, since = profile(), day - timedelta(days=days - 1)
    extra, rank = _pattern(prof["news"]["keywords"]), {k: r for k, r, _ in matchers(prof)}
    out, errors, seen = [], [], set()
    for src in (s for s in sources() if s["kind"] == "news"):
        try:
            got = parse_feed(get(src["url"]))
        except Exception as e:
            errors.append(f"{src['name']}: {type(e).__name__}: {str(e)[:120]}")
            continue
        for it in got:
            t = tags(it["title"], prof)
            deal, launch = bool(DEAL.search(it["title"])), bool(LAUNCH.search(it["title"]))
            if (not it["published"] or not since <= it["published"] <= day or it["url"] in seen
                    or not company(it["title"], names) and (not (deal or launch) or not (t or extra.search(it["title"])))):
                continue
            seen.add(it["url"])
            out.append(it | {"id": item_id(it["url"]), "source": src["name"], "kind": "news", "focus": t, "deal": deal,
                             "published": it["published"].isoformat()} | marked(it["title"], names))
    for e in errors:
        log(f"source failed: {e}")
    out.sort(key=lambda i: (not i.get("company"), not i["deal"], min((rank[k] for k in i["focus"]), default=9),
                            -date.fromisoformat(i["published"]).toordinal()))
    return out, errors


def deals(day: date, get=fetch, log=print) -> list[dict]:
    """Every funding or acquisition headline in the news feeds from last Monday to today, those in your fields
    first, for the brief's company stories. The rest are kept, since a headline often doesn't name its field.
    On 28 Dec 2026 web search alone missed a $22.5M round these feeds had."""
    prof, since, out = profile(), day - timedelta(days=7), {}
    extra = _pattern(prof["news"]["keywords"])
    for src in (s for s in sources() if s["kind"] == "news"):
        try:
            got = parse_feed(get(src["url"]))
        except Exception as e:
            log(f"source failed: {src['name']}: {type(e).__name__}: {str(e)[:120]}")
            continue
        for it in got:
            if it["published"] and since <= it["published"] <= day and DEAL.search(it["title"]):
                field = bool(tags(it["title"], prof) or extra.search(it["title"]))
                out.setdefault(it["url"], it | {"source": src["name"], "field": field})
    return sorted(out.values(), key=lambda i: (not i["field"], -i["published"].toordinal()))


def fits(focus: list[str]) -> bool:
    """Whether an item is about one of the profile's focus areas, and doesn't only name a model."""
    return bool(set(focus) - {"models"})


def ranked(got: list[dict], prof: dict) -> list[dict]:
    """One item from each kind in turn (lab, release, Hacker News, person), so a busy lab blog can't
    push a 2,000-point story off the list. Within a kind: threads and
    personal stories (TALK) last, since complaints earn the most points; then, for Hacker News and people, those about a
    focus area (2026-12-31), since arguments about the companies crowded them out. A lab's own posts keep their order: a new
    model matters to every area. Then most points, best focus rank, newest. daily.most_discussed still adds the day's
    biggest story, so this can't hide one about any company, Claude's maker included."""
    rank = {g["key"]: g["rank"] for g in [prof["models"]] + prof["focus"]}
    key = lambda i: (i["kind"] == "forum" and bool(TALK.search(i["title"])), i["kind"] in ("forum", "person") and not fits(i["focus"]), -i.get("points", 0), min((rank.get(k, 9) for k in i["focus"]), default=9),
                     -date.fromisoformat(i["published"]).toordinal())
    queues = [sorted((i for i in got if i["kind"] == k), key=key) for k in sorted(KIND_ORDER, key=KIND_ORDER.get)]
    out = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def last_pool(day: date) -> date | None:
    """The date of the newest saved feed before `day`."""
    seen = [p.stem for p in POOL.glob("20*.json") if p.stem < day.isoformat()] if POOL.exists() else []
    return date.fromisoformat(max(seen)) if seen else None


def save(day: date, days: int = 7, get=fetch, log=print) -> Path:
    """The Monday pool: every item of the past week, for the moves and the brief's latest section. When
    most sources fail, that's the connection: it's read once more, and an all but empty pool is never saved,
    since the brief would call it a week with nothing to do.

    It reaches back to the day of the last feed, not just `days`, and leaves out what that one had. Seven days
    counting today skipped whatever came out on a Monday after its brief ran: on 28 Dec 2026 that was 15 items,
    the week's biggest model release among them. A missed week is caught up the same way."""
    before = last_pool(day)
    if before:
        days = max(days, min((day - before).days + 1, CATCH_UP))
    had = {i["id"] for i in pool(before).values()} if before else set()
    n = sum(s["kind"] in KIND_ORDER for s in sources())
    wait_online(log)
    got, errors = items(day, days, get, log)
    if len(errors) > n / 2:
        log(f"{len(errors)} of {n} sources failed, so reading them once more")
        wait_online(log)
        got, errors = items(day, days, get, log)
    if len(errors) > n / 2:
        raise SystemExit(f"FEED NOT READ: {len(errors)} of {n} sources failed twice, so no pool was written")
    got = [i for i in got if i["id"] not in had]
    POOL.mkdir(parents=True, exist_ok=True)
    path = POOL / f"{day}.json"
    path.write_text(json.dumps({"date": day.isoformat(), "days": days, "errors": errors, "items": got},
                               indent=1, ensure_ascii=False))
    return path


def pool(day: date) -> dict[str, dict]:
    """The saved Monday pool, by URL."""
    path = POOL / f"{day}.json"
    return {i["url"]: i for i in json.loads(path.read_text())["items"]} if path.exists() else {}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="What labs, tools and people published lately, tailored to data/Profile.json.")
    ap.add_argument("--date", type=date.fromisoformat, default=date.today())
    ap.add_argument("--days", type=int, default=DAYS)
    ap.add_argument("--save", action="store_true", help="write data/latest/YYYY-MM-DD.json (the Monday pool)")
    ap.add_argument("--deals", action="store_true", help="print the week's funding and acquisition headlines, for the brief's company stories")
    a = ap.parse_args()
    if a.deals:
        failed = []
        found = deals(a.date, log=lambda m: (failed.append(m), print(m)))
        for i in found:
            print(f"{i['published']}  {'your field' if i['field'] else 'check field'}  {i['source']}: {i['title']}\n    {i['url']}\n    {(i.get('summary') or '')[:200]}")
        print(f"{len(found)} deal headlines in the week to {a.date}"
              + (f". INCOMPLETE: {len(failed)} of {sum(s['kind'] == 'news' for s in sources())} feeds failed, so run it again" if failed else ""))
    elif a.save:
        p = save(a.date, a.days)
        print(f"wrote {p.relative_to(ROOT)}: {len(json.loads(p.read_text())['items'])} items")
    else:
        got, _ = items(a.date, a.days)
        for i in got:
            extra = f" · {i['points']} points" if i.get("points") else ""
            print(f"{i['published']}  {i['kind']:<6} {i['source']}{extra}: {i['title']}  [{', '.join(i['focus'])}]")
        print(f"{len(got)} items in the {a.days} days to {a.date}")
