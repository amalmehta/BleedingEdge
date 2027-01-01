"""The website's data: JSON files built from the weekly briefs and the daily emails, for the BleedingEdge Radar page.

    uv run python -m bleedingedge.site            # writes site/*.json (gitignored build output)
    uv run python -m bleedingedge.site days       # writes only site/days.json (the 6:30 task)

The page (a private claude.ai dashboard) draws everything from these files, so every number on it
can be traced back here and from here to the repo's data:

  topics.json   one row per topic flagged in any brief (heating or early), with its latest numbers and
                its plain-language explainer, if written (data/Explainers.json), and a plain name to show
                beside the real one (data/PlainNames.json; the topic itself when none is written);
                phrases in data/Fragments.csv are left out
  series.json   papers and new repos per 4-week window, about 3 years, from the latest brief that
                flagged the topic (only flagged topics have this history saved)
  scores.json   each covered topic's score in every brief since 27 Oct 2026 (data/Trends.csv)
  picks.json    every study pick with its ledger grade (data/Picks.csv) and the brief's own words
  record.json   the backtest's track record the brief leads with, read from the round-2 result files
  days.json     the last 14 days of daily emails, for the Today section: one row per day (lead fact,
                step, its question), per paper (topic, title, the checked line, abstract), per
                deadline and per update. Read from data/cache/daily/days/, which `daily sent` writes; kept off GitHub

Each file is {"rows": [...], "meta": [...]}; meta carries this script's text and its inputs, so a
reader can check how a number was made. Nothing here changes a number: it only reshapes.
"""
import csv
import json
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

from . import brief as br
from .http import CACHE
from .windows import WINDOW_DAYS

CIRCLED = "①②③④"            # the bet's choices, as in the email (bleedingedge/daily.py)

OUT = br.ROOT / "site"
REPO = "https://github.com/amalmehta/BleedingEdge/blob/main"
DAYS = CACHE / "daily" / "days"   # written by `daily sent`, one file per email that went out
KEEP_DAYS = 14                    # how far back the Today section can step (your choice, 2026-12-02)
SMALL = 30          # the brief's "consensus" line: 30+ bulk papers in 12 weeks (backtest.LOCAL_SMALL_MAX)


def briefs() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(br.DATA.glob("20*.json"))]


def picks() -> list[dict]:
    if not br.PICKS.exists():
        return []
    with br.PICKS.open(newline="") as f:
        return list(csv.DictReader(f))


def what_it_is(day: str) -> str:
    """The first sentence of the pick's "What it is" paragraph, as the brief wrote it."""
    path = br.BRIEFS / f"{day}.md"
    if not path.exists():
        return ""
    m = re.search(r"\*\*What it is\.\*\*\s*(.+)", path.read_text())
    if not m:
        return ""
    s = re.split(r"(?<=[.!?])\s+(?=[A-Z\"(])", m[1].strip(), maxsplit=1)[0]
    return s


def plain_names() -> dict[str, str]:
    """Topic -> a name a visitor understands. Only shown: the topic stays the key everywhere."""
    path = br.ROOT / "data" / "PlainNames.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _num(v):
    return None if v is None else round(float(v), 3)


def record() -> list[dict]:
    """The same counts brief.record() prints: robotics phrases new in 2024, both halves."""
    flagged = hit = took_off = judged = 0
    for path in (br.LEAD_FROM, br.LEAD_FROM.parent / "Holdout" / "Summary.json"):
        d = json.loads(path.read_text())
        flagged += d["precision"]["tuned"]["topics_flagged"]
        hit += d["precision"]["tuned"]["topics_hit"]
        took_off += d["candidates"]["crowd_in_judged_year_or_later"]
        judged += d["candidates"]["judged"]
    return [{"flagged": flagged, "took_off": hit, "candidates": judged, "took_off_any": took_off}]


def days(today: date | None = None, keep: int = KEEP_DAYS) -> list[dict]:
    """The daily emails of the last `keep` days, flattened to rows the page can draw and mark:
    kind "day" (one per email), "paper" (in the email's order, pick first), "deadline" and "update"
    (everything labs, tools and people published, not only the few the email showed)."""
    today = today or date.today()
    first = (today - timedelta(days=keep - 1)).isoformat()
    rows = []
    for path in sorted(DAYS.glob("20*.json")) if DAYS.exists() else []:
        if not first <= path.stem <= today.isoformat():
            continue
        d = json.loads(path.read_text())
        n = sum(len(t["papers"]) for t in d["topics"])
        rows.append({"kind": "day", "date": d["date"], "pick": d["pick"], "point": d.get("point", ""), "insight": d.get("insight", ""), "lead": d["lead"],
                     "lead_paper": d["lead_paper"], "step": d["step"], "question": d["question"],
                     "next": d["next"], "papers": n, "topics": len(d["topics"]), "deadlines": len(d["deadlines"]),
                     "updates": len(d.get("releases", [])),
                     # Days before 30 Dec 2026 have none of these ("today": before 1 Jan 2027).
                     "choices": "\n".join(f"{CIRCLED[i]} {c}" for i, c in enumerate(d.get("choices", []))),
                     "today": d.get("today", ""), "how": d.get("how", ""), "step_url": d.get("step_url", ""),
                     "bet": d.get("answer", {}).get("question", ""), "answer": d.get("answer", {}).get("text", ""),
                     "first": d.get("answer", {}).get("first", ""),
                     # Pictures: the idea's steps, one a line, and where the day is in the week's project ("2/4"). Days before
                     # 1 Jan 2027 have the steps in their story.
                     "sketch": "\n".join(d.get("sketch", d.get("story", {}).get("sketch") or [])), "part": "/".join(map(str, d.get("part", []))),
                     # A story about a move links its source here: it has no paper row to link from.
                     "story": "\n\n".join((f"{x['label']}: " if x.get("label") else "") + x["text"] for x in d.get("story", {}).get("paragraphs", [])),
                     "lead_title": d.get("story", {}).get("title", ""), "lead_url": d.get("story", {}).get("url", "")})
        for k, t in enumerate(d["topics"]):
            for p in t["papers"]:
                rows.append({"kind": "paper", "date": d["date"], "topic": t["topic"], "is_pick": t["is_pick"],
                             "order": k, "search": t["search"], "plain": "", **p})
        for r in d["deadlines"]:
            rows.append({"kind": "deadline", "date": d["date"], **r})
        for r in d.get("releases", []):                  # "from" is lab, tool, person, forum or news; "kind" is the row's
            rows.append({"kind": "update", "date": d["date"], "from": r["kind"],
                         **{k: r.get(k, "") for k in ("source", "title", "plain", "url", "points", "line", "discussion")},
                         "others": "\n".join(r.get("others", [])),       # links to more posts on the same story
                         # Its date, only when it came out before that day's email window (daily.earlier_releases).
                         "from_day": r.get("published", "") if r.get("earlier") else ""})
    return rows


def build() -> dict[str, list[dict]]:
    bs = briefs()
    if not bs:
        return {"topics": [], "series": [], "scores": [], "picks": [], "record": record(), "days": days()}
    latest = bs[-1]["date"]
    picked = {p["topic"]: p["date"] for p in picks()}
    ex_path = br.ROOT / "data" / "Explainers.json"
    explained = json.loads(ex_path.read_text()) if ex_path.exists() else {}
    named = plain_names()
    seen: dict[str, tuple[dict, dict]] = {}          # topic -> (its latest record, that brief)
    from .daily import fragments                     # imported here: daily imports this module
    skip = fragments() - set(picked)                 # data/Fragments.csv: phrases that aren't topics
    for b in bs:
        for r in b.get("heating", []) + b.get("early", []):
            if r["topic"] not in skip:
                seen[r["topic"]] = (r, b)
    topics, series = [], []
    for g, (r, b) in sorted(seen.items(), key=lambda kv: (kv[1][1]["date"] != latest, -(kv[1][0].get("score") or 0))):
        day = date.fromisoformat(b["date"])
        early, heating = bool(r.get("early")), bool(r.get("heating"))
        papers, repos = sum(r["arxiv"][-3:]), sum(r.get("github", [])[-3:])
        status = ("Not flagged this week" if b["date"] != latest else "Early" if early
                  else "Consensus" if heating and papers >= SMALL else "Heating")
        topics.append({
            "topic": g, "name": named.get(g, g), "status": status, "last_flagged": b["date"], "score": _num(r.get("score")),
            "papers_12w": papers, "repos_12w": repos,
            "papers_vs_year_ago": _num(r.get("g_trend_arxiv")), "repos_vs_year_ago": _num(r.get("g_trend_github")),
            "first_flagged": r.get("first_flag") or "", "picked_on": picked.get(g, ""),
            "plain_what": explained.get(g, {}).get("what", ""), "plain_why": explained.get(g, {}).get("why", ""),
            "plain_sources": explained.get(g, {}).get("sources", []),
            "papers_link": br.arxiv_search_url(g),
            "repos_link": br.github_search_url(g, day - timedelta(days=3 * WINDOW_DAYS), day)})
        start = date.fromisoformat(b["grid_start"])
        for k, n in enumerate(r["arxiv"]):
            end = start + timedelta(days=WINDOW_DAYS * (k + 1) - 1)
            series.append({"topic": g, "window_end": end.isoformat(), "papers": n,
                           "new_repos": r["github"][k] if "github" in r else None})
    covered = set(seen)
    scores = []
    if br.TRENDS.exists():
        with br.TRENDS.open(newline="") as f:
            for r in csv.DictReader(f):
                if r["topic"] in covered and r["score"]:
                    scores.append({"date": r["date"], "topic": r["topic"], "score": _num(r["score"]),
                                   "papers_12w": int(r["arxiv_12w"])})
    prows = [{"date": p["date"], "topic": p["topic"], "name": named.get(p["topic"], p["topic"]), "what_it_is": what_it_is(p["date"]),
              "first_step": p["first_step"], "brief": f"{REPO}/briefs/{quote(p['date'])}.md",
              "papers_when_picked": int(p["papers_12w"]) if p.get("papers_12w") else None,
              "bar": int(p["bar"]) if p.get("bar") else None, "due": p.get("due") or "",
              "peak_12w": int(p["peak_12w"]) if p.get("peak_12w") else None,
              "status": p.get("status") or "open", "graded_on": p.get("checked_on") or ""}
             for p in picks()]
    return {"topics": topics, "series": series, "scores": scores, "picks": prows, "record": record(), "days": days()}


def write(out: Path = OUT, only: str = "") -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    code = Path(__file__).read_text()
    inputs = {"topics": "data/briefs/*.json, data/Picks.csv, data/Explainers.json, data/PlainNames.json", "series": "data/briefs/*.json",
              "scores": "data/Trends.csv", "picks": "data/Picks.csv, briefs/*.md, data/PlainNames.json",
              "record": "data/backtest/Run2024RO/Summary.json, data/backtest/Run2024RO/Holdout/Summary.json",
              "days": f"data/cache/daily/days/*.json (the last {KEEP_DAYS} days of sent emails)"}
    paths = {}
    built = {"days": days()} if only == "days" else build()
    for name, rows in built.items():
        p = out / f"{name}.json"
        p.write_text(json.dumps({"rows": rows, "meta": [
            {"label": "site.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Input", "value": inputs[name]},
            {"label": "Built", "value": date.today().isoformat()}]}, ensure_ascii=False))
        paths[name] = p
    return paths


if __name__ == "__main__":
    import sys
    for name, p in write(only=sys.argv[1] if len(sys.argv) > 1 else "").items():
        print(f"{p.relative_to(br.ROOT)}: {len(json.loads(p.read_text())['rows'])} rows, {p.stat().st_size // 1024} KB")
