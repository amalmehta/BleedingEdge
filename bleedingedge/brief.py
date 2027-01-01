"""The weekly brief: applied AI first (moves and the latest feed, written by the weekly task), then the
robotics radar, which is the round-2 backtest method applied to this week's data.

    uv run python -m bleedingedge.brief                 # brief for today; tops up arXiv first
    uv run python -m bleedingedge.brief 2026-10-27 --no-update
    uv run python -m bleedingedge.brief glance 2026-12-28      # last: fill the 30-second box from the written sections

Trial scope (decided 2026-10-27, a bar lowered after the backtest failed; see BleedingEdge.md):
robotics only. Candidates are phrases new in the last complete year, mined from cs.RO titles,
exactly as backtested (phrases new in 2024, flagged during 2025). Phrases that only appeared
this year wait until next year's list, as they did in the backtest.

Windows are 4 weeks long and end on the run date, so each weekly brief sees a fresh last
window. Writes briefs/YYYY-MM-DD.md (the study pick, deep dive, opportunities and company stories are left for
the weekly task to write),
briefs/img/YYYY-MM-DD.png, data/briefs/YYYY-MM-DD.json and rows in data/Trends.csv.
"""
import csv
import http.client
import json
import re
import sys
import urllib.error
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

from . import awake
from . import backtest as bt
from . import mining as mn
from . import scoring as sc
from .http import online, wait_online
from .sources import arxiv_bulk, github
from .windows import WINDOW_DAYS, counts

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "briefs"
DATA = ROOT / "data" / "briefs"
TRENDS = ROOT / "data" / "Trends.csv"
PICKS = ROOT / "data" / "Picks.csv"
LEAD_FROM = ROOT / "data" / "backtest" / "Run2024RO" / "Summary.json"  # lead weights as backtested
ALL_CATEGORIES = ROOT / "data" / "backtest" / "Run2024" / "Holdout" / "Summary.json"

TRIAL_START = date(2026, 10, 27)
TRIAL_WEEKS = 4
KEPT = True         # trial review, 2026-11-19: keep the weekly brief after the trial. False = stop picks
N = 40              # windows of history: enough for the trend (1 year) and newness (2 years) checks
SHOW = 5            # items per section ("readable in 15 minutes")
SHORTLIST = 3       # candidates offered to the weekly task for the study pick
NO_REPEAT = 3       # a pick can't repeat any of the last 3
PICK_START, PICK_END = "<!-- pick:start -->", "<!-- pick:end -->"  # the weekly task writes between these
OPPS_START, OPPS_END = "<!-- opportunities:start -->", "<!-- opportunities:end -->"  # and between these
OPPS_DRAFT = "_No opportunities written yet. The weekly task writes this section (prompts/WeeklyBrief.md)._"
STORIES_START, STORIES_END = "<!-- stories:start -->", "<!-- stories:end -->"  # news, written by the weekly task
STORIES_DRAFT = "_No stories written yet. The weekly task writes this section (prompts/WeeklyBrief.md, step 6b)._"
DEEP_START, DEEP_END = "<!-- deepdive:start -->", "<!-- deepdive:end -->"  # a link to this week's deep dive
DEEP_DRAFT = "_No deep dive written yet. The weekly task writes it from the topics below (prompts/DeepDive.md)._"
GLANCE_START, GLANCE_END = "<!-- glance:start -->", "<!-- glance:end -->"   # `brief glance` fills this last
INSIGHT_START, INSIGHT_END = "<!-- insight:start -->", "<!-- insight:end -->"   # the week's insight (bleedingedge/moves.py)
INSIGHT_DRAFT = "<!-- no insight yet -->"      # shows nothing: a brief without one opens with the box, as before
GLANCE_DRAFT = "_The week in 30 seconds goes here once the sections below are written._"
MOVES_START, MOVES_END = "<!-- moves:start -->", "<!-- moves:end -->"      # bleedingedge/moves.py writes these two
MOVES_DRAFT = "_No moves written yet. The weekly task writes them (prompts/Moves.md)._"
LATEST_START, LATEST_END = "<!-- latest:start -->", "<!-- latest:end -->"
CLAUDE_START, CLAUDE_END = "<!-- claude:start -->", "<!-- claude:end -->"   # one way to use Claude better (bleedingedge/tips.py)
CLAUDE_DRAFT = "_No suggestion written yet. The weekly task writes it (prompts/ClaudeTips.md)._"
LATEST_DRAFT = "_No feed items picked yet. The weekly task picks these from the week's feed (prompts/Moves.md)._"
OPPS_AND_STORIES = [
    "## Opportunities to apply to", "", OPPS_START, OPPS_DRAFT, OPPS_END, "",
    "## Companies and funding", "",
    "News, not a detector flag: new companies and disclosed rounds in applied AI tooling, RL, robotics and neurotech "
    "from the past week, each cited. Funding shows where interest is going; it is never advice to buy, sell or hold.", "",
    STORIES_START, STORIES_DRAFT, STORIES_END, ""]
NOT_CHECKED = "_Not checked this week: "   # robotics when arXiv or GitHub is down; a re-run replaces it
DEEP_OFFER = 5      # deep-dive candidates offered, newest first (room to skip fragments and the pick)
DEEP_PAPERS = 8     # recent papers listed per candidate, as a starting reading list

def record() -> str:
    """The backtest record, read from the round-2 robotics results (both halves; the method was
    fixed before either was run), so the brief can't drift from what the backtest found."""
    flagged = hit = took_off = judged = 0
    for path in (LEAD_FROM, LEAD_FROM.parent / "Holdout" / "Summary.json"):
        d = json.loads(path.read_text())
        flagged += d["precision"]["tuned"]["topics_flagged"]
        hit += d["precision"]["tuned"]["topics_hit"]
        took_off += d["candidates"]["crowd_in_judged_year_or_later"]
        judged += d["candidates"]["judged"]
    return (f"In a backtest on robotics phrases new in 2024, **{hit} of {flagged} flagged topics "
            f"({hit / flagged:.0%}) took off within a year**. Picking at random would have found {took_off} of {judged} "
            f"({took_off / judged:.0%}). It caught {hit} of the {took_off} that took off. "
            "That failed the 50% bar set before testing. This trial runs on a bar lowered after seeing that result, "
            f"so treat every flag below as roughly a 1-in-{round(flagged / hit) if hit else '∞'} bet. "
            "[Details](../docs/BACKTEST.md#round-2-results)")


def all_categories() -> str:
    """The held-out result on all four categories, read from the results like record()."""
    d = json.loads(ALL_CATEGORIES.read_text())
    hit, flagged = d["precision"]["tuned"]["topics_hit"], d["precision"]["tuned"]["topics_flagged"]
    took_off, judged = d["candidates"]["crowd_in_judged_year_or_later"], d["candidates"]["judged"]
    return ("Across all four categories the method scored about random in the backtest "
            f"(on held-out phrases, {hit} of {flagged} flagged topics took off, {hit / flagged:.0%}, "
            f"against {took_off / judged:.0%} at random), ")


def grid(day: date) -> tuple[date, list[tuple[date, date]]]:
    start = day - timedelta(days=WINDOW_DAYS * N)
    return start, [(start + timedelta(days=WINDOW_DAYS * k), start + timedelta(days=WINDOW_DAYS * (k + 1)))
                   for k in range(N)]


def arxiv_search_url(phrase: str) -> str:
    return "https://arxiv.org/search/?" + urlencode({"query": f'"{phrase}"', "searchtype": "all"})


def github_search_url(phrase: str, start: date, end: date) -> str:
    q = f'"{phrase}" in:name,description created:{start:%Y-%m-%d}..{end - timedelta(days=1):%Y-%m-%d}'
    return "https://github.com/search?" + urlencode({"q": q, "type": "repositories"})


def recent_picks(day: date, n: int | None = NO_REPEAT) -> list[str]:
    """The picks before `day`: the last `n`, or all of them with n=None."""
    if not PICKS.exists():
        return []
    with PICKS.open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["date"] < day.isoformat()]
    return [r["topic"] for r in (rows if n is None else rows[-n:])]


def deep_dir() -> Path:
    return BRIEFS / "deepdives"


def deep_slug(topic: str) -> str:
    """The file-name form of a topic: briefs/deepdives/YYYY-MM-DD-<slug>.md."""
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def deep_covered() -> set[str]:
    """Slugs of topics that already have a deep dive."""
    return {p.stem[11:] for p in deep_dir().glob("20??-??-??-*.md")} if deep_dir().exists() else set()


def deepdive_offer(recs: list[dict], skip: set[str]) -> list[dict]:
    """Candidates for this week's deep dive: flagged topics with no deep dive yet, newest first.
    Newest = the most recent first heating-up flag; early topics before consensus ones, then by score.
    `skip` holds past picks (their 2-hour first step covered them), fragments and muted topics.
    This week's pick isn't known yet, so the weekly task skips it when choosing."""
    done = deep_covered()
    pool = [r for r in recs if r.get("heating") and r.get("first_flag")
            and r["topic"] not in skip and deep_slug(r["topic"]) not in done]
    pool.sort(key=lambda r: (not r.get("early"), -date.fromisoformat(r["first_flag"]).toordinal(),
                             -(r.get("score") or 0)))
    return pool[:DEEP_OFFER]


def score_topics(papers: list[dict], day: date, log=print) -> tuple[list[dict], date, list]:
    """Mine last year's cs.RO phrases, count them on the brief's grid and flag them at the last window."""
    year = day.year - 1
    rows, _ = mn.mine(papers, year, ro=True, min_titles=mn.ro_min_titles(papers, year))
    start, wins = grid(day)
    log(f"{len(rows)} candidates: cs.RO phrases new in {year}")
    phrases = [r["topic"] for r in rows]
    dates = mn.phrase_dates(papers, phrases)
    total = counts([date.fromisoformat(p["created"]) for p in papers], start, N)
    lam = json.loads(LEAD_FROM.read_text())["lead_weights"]
    k = N - 1
    out = []
    for r in rows:
        g = r["topic"]
        t = bt.Topic(bt._slug(g), g, "rl_robotics", [g], [], [g], False, local=True)
        t.counts["arxiv"] = counts(dates[g], start, N)
        gb = sc.relative(sc.growth(t.counts["arxiv"]), sc.growth(total))
        gt = sc.relative(sc.trend(t.counts["arxiv"]), sc.trend(total))
        rec = {"topic": g, "titles_last_year": r["titles_in_year"], "arxiv": t.counts["arxiv"],
               "g_burst_arxiv": gb[k], "g_trend_arxiv": gt[k]}
        # Heating up needs 2 rising signals, so a topic whose arXiv count isn't rising now can't be
        # flagged now. GitHub is only fetched for the rest (one search per topic, rate-limited).
        if (gb[k] or 0) >= sc.BURST["g"] or (gt[k] or 0) >= sc.TREND["g"]:
            log(f"  {g}: github")
            t.counts["github"] = counts(github.dates([g], start, day), start, N)
            t.gb = {"arxiv": gb, "github": sc.growth(t.counts["github"])}
            t.gt = {"arxiv": gt, "github": sc.trend(t.counts["github"])}
            t.rolled = {s: sc.rolling(c) for s, c in t.counts.items()}
            f = bt.flags(t, lam)
            first = sc.first(f["heating"])
            rec |= {"github": t.counts["github"], "g_burst_github": t.gb["github"][k],
                    "g_trend_github": t.gt["github"][k], "score": f["score"][k],
                    "mode": "burst" if f["burst"][k] else "trend" if f["trend"][k] else None,
                    "heating": f["heating"][k], "early": f["early"][k],
                    "first_flag": wins[first][1].isoformat() if first is not None else None}
        out.append(rec)
    return out, start, wins


def examples(papers: list[dict], phrases: list[str], day: date, n: int = 3) -> dict[str, list[dict]]:
    """The most recent papers per phrase (title or abstract), cs.RO first: the concrete way in."""
    want = mn.findable(phrases)
    found: dict[str, list[dict]] = {g: [] for g in phrases}
    for p in papers:
        if p["created"] >= day.isoformat():
            continue
        for g in mn.found(p["title"] + " " + p["abstract"], want):
            found[g].append(p)
    return {g: [{"id": p["id"], "title": p["title"], "created": p["created"], "url": f"https://arxiv.org/abs/{p['id']}"}
                for p in sorted(ps, key=lambda p: ("cs.RO" in p["cats"], p["created"]), reverse=True)[:n]]
            for g, ps in found.items()}


def append_trends(day: date, recs: list[dict]) -> None:
    cols = ["date", "topic", "domain", "arxiv_4w", "arxiv_12w", "g_burst_arxiv", "g_trend_arxiv",
            "github_4w", "github_12w", "g_burst_github", "g_trend_github", "score", "heating", "early"]
    old = []
    if TRENDS.exists():
        with TRENDS.open(newline="") as f:
            old = [r for r in csv.DictReader(f) if r["date"] != day.isoformat()]  # a re-run replaces its day
    rnd = lambda v: "" if v is None else round(v, 3)
    new = [{"date": day.isoformat(), "topic": r["topic"], "domain": "rl_robotics",
            "arxiv_4w": r["arxiv"][-1], "arxiv_12w": sum(r["arxiv"][-3:]),
            "g_burst_arxiv": rnd(r["g_burst_arxiv"]), "g_trend_arxiv": rnd(r["g_trend_arxiv"]),
            "github_4w": r["github"][-1] if "github" in r else "",
            "github_12w": sum(r["github"][-3:]) if "github" in r else "",
            "g_burst_github": rnd(r.get("g_burst_github")), "g_trend_github": rnd(r.get("g_trend_github")),
            "score": rnd(r.get("score")), "heating": r.get("heating", False), "early": r.get("early", False)}
           for r in recs]
    with TRENDS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(old + new)


def chart(path: Path, recs: list[dict], wins: list, span: int = 26) -> None:
    """Small multiples, one per early topic: papers per 4-week window over the last 2 years.
    One hue and a shared y-axis, so the panels compare by height and the title names each."""
    from .report import BG, BLUE, INK, MUTED, plt
    mids = [s + timedelta(days=WINDOW_DAYS // 2) for s, _ in wins][-span:]
    fig, axes = plt.subplots(len(recs), 1, figsize=(7, 1.1 * len(recs) + 0.5), sharex=True, sharey=True, squeeze=False)
    fig.patch.set_facecolor(BG)
    for ax, r in zip(axes[:, 0], recs):
        ax.set_facecolor(BG)
        ax.bar(mids, r["arxiv"][-span:], width=22, color=BLUE)
        ax.set_title(r["topic"], loc="left", fontsize=8, color=INK, pad=2)
        ax.tick_params(colors=MUTED, labelsize=7)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(MUTED)
    fig.suptitle("arXiv papers per 4-week window (bulk count)", x=0.01, ha="left", fontsize=9, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor=BG)
    plt.close(fig)


def openings(body: str) -> list[tuple[str, str]]:
    """Each opportunity line's [name](link), with who it's limited to ("Only for: full-time PhD students.") or ""."""
    return [(m[1], only[1].strip() if (only := re.search(r"\bOnly for: ([^.\n]+)", line)) else "")
            for line in body.splitlines() if (m := re.match(r"- (?:\*\*.+?\*\*\s*)?(\[.+?\]\(\S+?\))", line))]


def apply_to(body: str) -> str:
    """The opportunity for the 30-second box: the first one open to anyone, else the first with who it's
    for. On 28 Dec 2026 the box said to apply to one only PhD students can take."""
    found = openings(body)
    link, who = next((f for f in found if not f[1]), found[0] if found else ("", ""))
    return f"{link} (only for {who})" if who else link


def glance(text: str) -> str:
    """The brief with its 30-second box filled from its own sections, so the box can't say anything the
    brief doesn't. Run last, once the weekly task has written the sections. An empty section says so."""
    if GLANCE_START not in text or GLANCE_END not in text:
        raise ValueError("the brief has no 30-second box; regenerate it with bleedingedge.brief")
    def part(start, end):
        return text.split(start, 1)[1].split(end, 1)[0] if start in text and end in text else ""
    def first(pattern, body):
        m = re.search(pattern, body, re.M)
        return m[1].strip() if m else ""
    pick = first(r"^\*\*(?!What it is|Why now)([^*\n]+)\*\*[ \t]*$", part(PICK_START, PICK_END))
    rows = [("Do", first(r"^\*\*1\. (.+?)\*\*", part(MOVES_START, MOVES_END)), "No move this week"),
            ("Try or read", first(r"^- (\[.+?\]\(\S+?\))", part(LATEST_START, LATEST_END)), "Nothing picked from the feed"),
            ("Apply", apply_to(part(OPPS_START, OPPS_END)), "None this week"),
            ("Study", f"{pick} (robotics, a long shot)" if pick else "", "No robotics pick this week")]
    box = ["| | This week in 30 seconds |", "|---|---|"] + [f"| **{k}** | {(v or none).replace('|', '/')} |" for k, v, none in rows]
    head, rest = text.split(GLANCE_START, 1)
    return head + GLANCE_START + "\n" + "\n".join(box) + "\n" + GLANCE_END + rest.split(GLANCE_END, 1)[1]


def _table(recs: list[dict], start: date, day: date) -> list[str]:
    """What most readers need (topic, growth, papers), with every column a fold away."""
    short = [f"| **{r['topic']}** | {_ratio(r['g_trend_arxiv'])} | [{sum(r['arxiv'][-3:])}]({arxiv_search_url(r['topic'])}) |" for r in recs]
    return ["| Topic | Papers vs a year ago | Papers, 12 wk |", "|---|---|---|", *short, "",
            "<details><summary>Scores, new repos and first-flag dates</summary>", "",
            "| Topic | Score | Why flagged | Papers, 12 wk | New repos, 12 wk | First flagged (window ending) |", "|---|---|---|---|---|---|",
            *[_row(r, start, day) for r in recs], "", "</details>"]


def _ratio(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}×"


def _row(r: dict, start: date, day: date) -> str:
    g = r["topic"]
    last4 = day - timedelta(days=WINDOW_DAYS)
    why = (f"burst: papers {_ratio(r['g_burst_arxiv'])}, new repos {_ratio(r['g_burst_github'])} vs the 12 weeks before"
           if r["mode"] == "burst" else
           f"trend: papers {_ratio(r['g_trend_arxiv'])}, new repos {_ratio(r['g_trend_github'])} vs a year ago")
    return (f"| **{g}** | {r['score']:.2f} | {why} | [{sum(r['arxiv'][-3:])}]({arxiv_search_url(g)}) "
            f"| [{sum(r['github'][-3:])}]({github_search_url(g, day - timedelta(days=3 * WINDOW_DAYS), day)}) "
            f"| {r['first_flag']} |")


def deep_facts(r: dict, day: date) -> dict:
    """What a deep dive quotes about its topic, worked out here so the weekly task copies rather than computes:
    the 12-week counts, the search links behind them, and the pick-style test for a dead end."""
    papers = sum(r["arxiv"][-3:])
    bar = max(20, 4 * papers)
    return {"file": f"briefs/deepdives/{day}-{deep_slug(r['topic'])}.md",
            "papers_12w": papers, "repos_12w": sum(r["github"][-3:]) if "github" in r else None,
            "arxiv_search": arxiv_search_url(r["topic"]),
            "github_search": github_search_url(r["topic"], day - timedelta(days=3 * WINDOW_DAYS), day),
            "dead_end": f"Its 12-week paper count (bulk) never passes {bar} by "
                        f"{day.replace(year=day.year + 1):%-d %b %Y}"
                        + (" (the floor of 20 applies, since 4 × today's count is less)." if bar == 20 else
                           f" (4 × today's {papers}).")}


def render(day: date, week: int, recs: list[dict], ex: dict, start: date, shortlist: list[dict],
           skipped: list[str], img: str | None, n_muted: int = 0, n_boosted: int = 0,
           fragments: list[str] = (), deep: list[dict] = (), down: str = "") -> str:
    """`down` names the site that didn't answer: robotics then says it wasn't checked, never "none"."""
    note = f"{NOT_CHECKED}{down} didn't answer, so there are no new robotics numbers. The rest of the brief doesn't need them._"
    short = f"{NOT_CHECKED}{down} didn't answer._"
    early = [r for r in recs if r.get("early")][:SHOW]
    consensus = [r for r in recs if r.get("heating") and sum(r["arxiv"][-3:]) >= bt.LOCAL_SMALL_MAX][:SHOW]
    L = [f"# BleedingEdge brief, {day:%-d %b %Y}", "",
         (f"Week {week} of {TRIAL_WEEKS} of the trial." if week <= TRIAL_WEEKS else
          f"Week {week}. The {TRIAL_WEEKS}-week trial is over and you chose to keep the brief (docs/TrialReview.md).")
         + " Applied AI first, tailored to data/Profile.json; robotics second, as a shorter track.", "",
         INSIGHT_START, INSIGHT_DRAFT, INSIGHT_END, "",
         GLANCE_START, GLANCE_DRAFT, GLANCE_END, "",
         "## Start doing now", "", MOVES_START, MOVES_DRAFT, MOVES_END, "",
         "### Use Claude better", "", CLAUDE_START, CLAUDE_DRAFT, CLAUDE_END, "",
         "## Tools and labs this week", "",
         "From a fixed list of lab, tool and people feeds plus Hacker News (data/Sources.csv). A feed, not a forecast.", "",
         LATEST_START, LATEST_DRAFT, LATEST_END, ""]
    L += OPPS_AND_STORIES
    L += ["## Robotics radar", "",
          "The second track: the topic detector on cs.RO phrases, as backtested.", "",
          f"> **Track record, read before the flags below.** {record()}", "",
          "### Study this next", "", PICK_START]
    L += [note] if down else [
         "_Not written yet. The weekly task writes this section from the shortlist below "
         "(prompts/WeeklyBrief.md)._", ""]
    for r in shortlist:
        L.append(f"- **{r['topic']}** (score {r['score']:.2f}). Recent papers: "
                 + "; ".join(f"[{p['title']}]({p['url']}) ({p['created']})" for p in ex[r["topic"]]))
    if skipped:
        L.append(f"- Left out as repeats of recent picks: {', '.join(skipped)}")
    if fragments:
        L.append(f"- Left out as fragments, not topics (data/Fragments.csv): {', '.join(fragments)}")
    if n_muted or n_boosted:
        L.append(f"- Your email feedback: {n_muted} topic{'s' if n_muted != 1 else ''} left out as muted, "
                 f"{n_boosted} ranked up by your taste boost. Scores shown are the detector's, unchanged.")
    if not shortlist and not down:
        L.append("- No early robotics topic this week. Say so; don't force a pick.")
    L += [PICK_END, "", "### Deep dive", "",
          "One newly flagged topic each week, explained so you can get up to speed in about 15 minutes. "
          "It says what the work is, not that it will take off.", "", DEEP_START, short if down else DEEP_DRAFT]
    for r in deep:
        L.append(f"- **{r['topic']}** (first flagged {r['first_flag']}, {sum(r['arxiv'][-3:])} papers in 12 weeks, "
                 f"{'early' if r.get('early') else 'consensus is moving'})")
    if not deep and not down:
        L.append("- No flagged topic without a deep dive this week. Say so; don't force one.")
    L += [DEEP_END, "", "### Early / speculative", "",
          "Confidence for every row: **low** (see the track record above). "
          "Score = weighted log₂ growth of papers and new repos (1 = doubling). Paper ratios are relative to arXiv's own growth; repo ratios are raw GitHub counts.", ""]
    L += _table(early, start, day) if early else [short if down else "None this week."]
    if img and early:
        L += ["", f"![4-week paper counts for this week's early topics]({img})"]
    L += ["", "### Consensus is moving", "",
          f"Heating up with {bt.LOCAL_SMALL_MAX} or more papers in 12 weeks: no longer early.", ""]
    L += _table(consensus, start, day) if consensus else [short if down else "None this week."]
    L += ["", "## Not covered in this brief", "",
          "Scored flags for tools, companies, AI tooling and the wider field. "
          + all_categories() +
          "so the brief leaves them out rather than print flags known to be noise. "
          "Tools and labs, the moves, and companies and funding above are news and judgement chosen by rules, not scored.", "",
          "## How this was made", "",
          f"- Robotics topics weren't counted this week, because {down} didn't answer." if down else
          f"- Candidates: {len(recs)} two- and three-word phrases in cs.RO titles in {day.year - 1} that were rare in the two years before "
          "(`bleedingedge/mining.py`). Mined by rule, not picked.",
          *([] if down else [
              f"- Paper counts: arXiv bulk metadata (cs.RO, cs.LG, cs.AI, cs.CL; title or abstract) to {day - timedelta(days=1):%-d %b %Y}. "
              "The linked arXiv searches count differently (the bulk count is about 0.6× arXiv search); they are there to read the papers. "
              "The newest days are thin because arXiv announces papers a day or two late.",
              "- New repos: GitHub repository search on name and description, linked per row.",
              "- Thresholds are invented starting points, unchanged from the backtest. Every row is in `data/Trends.csv`."
          ]),
          "- Tools and labs: `bleedingedge/latest.py` reads the feeds in data/Sources.csv; the week's items are in data/latest/. "
          "Moves are written by the weekly task (prompts/Moves.md) and kept only if `bleedingedge/moves.py` passes them.",
          "- No buy, sell or hold advice, ever."]
    return "\n".join(L) + "\n"


def keep_pick(old: str, new: str) -> str:
    """`new` with the written sections taken from `old`, so a re-run doesn't erase what the weekly
    task already wrote. Kept only once written: a draft still holding the placeholder is replaced."""
    for start, end, draft in ((PICK_START, PICK_END, "_Not written yet."), (OPPS_START, OPPS_END, OPPS_DRAFT),
                              (STORIES_START, STORIES_END, STORIES_DRAFT), (DEEP_START, DEEP_END, DEEP_DRAFT),
                              (MOVES_START, MOVES_END, MOVES_DRAFT), (LATEST_START, LATEST_END, LATEST_DRAFT),
                              (CLAUDE_START, CLAUDE_END, CLAUDE_DRAFT),
                              (INSIGHT_START, INSIGHT_END, INSIGHT_DRAFT), (GLANCE_START, GLANCE_END, GLANCE_DRAFT)):
        if start not in old or end not in old or start not in new:
            continue
        kept = old.split(start, 1)[1].split(end, 1)[0]
        if draft in kept or NOT_CHECKED in kept:
            continue
        head, rest = new.split(start, 1)
        new = head + start + kept + end + rest.split(end, 1)[1]
    return new


def taste_order(cands: list[dict], day: date) -> tuple[list[dict], int, int]:
    """The shortlist: muted topics out, then ranked by detector score + your taste boost
    (bleedingedge/feedback.py), using only votes dated on or before `day`. The scores themselves never
    change. Topic names of your votes stay out of the public brief: only counts are returned."""
    from . import feedback as fb
    mute = fb.muted(day)
    kept = [r for r in cands if r["topic"] not in mute]
    kept.sort(key=lambda r: -((r.get("score") or -99) + fb.boost(r["topic"], day)))
    top = kept[:SHORTLIST]
    return top, len(cands) - len(kept), sum(1 for r in top if fb.boost(r["topic"], day) > 0)


def without_robotics(day: date, down: str, log=print) -> Path:
    """The brief when arXiv or GitHub is down: applied AI comes first and needs neither, so it still goes out.
    No data file or Trends.csv rows are written, so the page and emails keep last week's topics and the pick
    ledger never grades against a partial count. Running the brief again later fills robotics in."""
    out = BRIEFS / f"{day}.md"
    if out.exists() and (DATA / f"{day}.json").exists():
        log(f"{down} didn't answer; {out.name} already has its robotics numbers, so it's left as it was")
        return out
    BRIEFS.mkdir(parents=True, exist_ok=True)
    text = render(day, week_number(day), [], {}, grid(day)[0], [], [], None, down=down)
    out.write_text(keep_pick(out.read_text(), text) if out.exists() else text)
    log(f"ROBOTICS NOT CHECKED: {down} didn't answer. Wrote {out.name} for the applied AI sections; no data file.")
    return out


def week_number(day: date) -> int:
    return 1 + sum(1 for p in BRIEFS.glob("20*.md") if TRIAL_START.isoformat() <= p.stem < day.isoformat())


OUTAGE = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, ET.ParseError)


def main(day: date, update: bool = True, log=print, again: bool = True) -> Path:
    if update:
        wait_online(log)
    try:
        if update:
            arxiv_bulk.update(log)
    except OUTAGE as e:
        log(f"arXiv top-up failed: {e!r}")
        if again and not online():               # the Mac's connection, not arXiv: wait, then start over once
            wait_online(log)
            return main(day, update, log, again=False)
        return without_robotics(day, "arXiv", log)
    papers = arxiv_bulk.papers()
    try:
        recs, start, wins = score_topics(papers, day, log)
    except OUTAGE as e:
        log(f"GitHub search failed: {e!r}")
        if again and not online():
            wait_online(log)
            return main(day, update, log, again=False)
        return without_robotics(day, "GitHub", log)
    recs.sort(key=lambda r: -(r.get("score") or -99))
    picks = recent_picks(day)
    early = [r for r in recs if r.get("early")]
    from .daily import fragments
    frags = fragments()
    dropped = [r["topic"] for r in early if r["topic"] in frags and r["topic"] not in picks]
    shortlist, n_muted, n_boosted = taste_order(
        [r for r in early if r["topic"] not in picks and r["topic"] not in frags], day)
    skipped = [r["topic"] for r in early[:SHORTLIST + len(picks)] if r["topic"] in picks]
    from . import feedback as fb
    deep = deepdive_offer(recs, set(recent_picks(day, None)) | frags | fb.muted(day))
    show = {r["topic"] for r in early[:SHOW]} | {r["topic"] for r in shortlist}
    ex = examples(papers, sorted(show), day)
    deep_ex = examples(papers, [r["topic"] for r in deep], day, DEEP_PAPERS)
    BRIEFS.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    img = None
    if early:
        (BRIEFS / "img").mkdir(exist_ok=True)
        chart(BRIEFS / "img" / f"{day}.png", early[:SHOW], wins)
        img = f"img/{day}.png"
    week = week_number(day)
    out = BRIEFS / f"{day}.md"
    text = render(day, week, recs, ex, start, shortlist, skipped, img, n_muted, n_boosted, dropped, deep)
    out.write_text(keep_pick(out.read_text(), text) if out.exists() else text)
    append_trends(day, recs)
    (DATA / f"{day}.json").write_text(json.dumps({
        "date": day.isoformat(), "week": week, "grid_start": start.isoformat(), "candidates": len(recs),
        "screened": sum(1 for r in recs if "github" in r), "recent_picks": picks,
        "feedback": {"muted": n_muted, "boosted": n_boosted}, "fragments_dropped": dropped,
        "shortlist": [r | {"papers": ex[r["topic"]]} for r in shortlist],
        "deepdive": [r | deep_facts(r, day) | {"papers": deep_ex[r["topic"]]} for r in deep],
        "early": [r | {"papers": ex.get(r["topic"], [])} for r in early],
        "heating": [r for r in recs if r.get("heating")]}, indent=1))
    log(f"wrote {out.name}: {len(early)} early, shortlist {[r['topic'] for r in shortlist]}, "
        f"deep dive offer {[r['topic'] for r in deep]}")
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args[:1] == ["glance"]:                 # fill the 30-second box of a finished brief
        path = BRIEFS / f"{date.fromisoformat(args[1]) if args[1:] else date.today()}.md"
        path.write_text(glance(path.read_text()))
        sys.exit(print(f"filled the 30-second box in {path.name}"))
    awake.hold(awake.BRIEF)
    main(date.fromisoformat(args[0]) if args else date.today(), "--no-update" not in sys.argv)
