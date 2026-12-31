"""The Monday "Start doing now" moves and "Tools and labs this week": written by the model, kept by rules.

    uv run python -m bleedingedge.moves 2026-12-21            # check data/moves/2026-12-21.json, write the brief's sections
    uv run python -m bleedingedge.moves 2026-12-21 --check    # report only, write nothing

Added 2026-12-15. The Monday task reads the week's pool (data/latest/YYYY-MM-DD.json, from
bleedingedge.latest) and the profile (data/Profile.json), and writes data/moves/YYYY-MM-DD.json
(prompts/Moves.md): 1 to 3 moves, each a concrete thing to start doing now, plus up to 5 items from the
pool with one line each on why they matter. This script keeps what passes and drops the rest, like the
email's hooks:
  - a move names a focus area from the profile, cites at least 2 dated sources from 2 different sites,
    at least one of them from this week's pool (so every move rests on something that just happened)
    and at least one from outside it (so it doesn't rest on the feed alone),
    says what it rests on and what would prove it wrong, and gives a first step of about 2 hours;
  - no source is older than 30 days or dated after the brief, and a pool item's date must match the pool's;
  - a first step used in the last 8 weeks is a repeat;
  - no hype words, and each part within its length (invented limits);
  - a move's plain line reads at grade 10 or below, with only numbers the move itself has. A bad one is
    left out and reported, but never costs the move (2026-12-26);
  - a pool line's numbers must all appear in the item's own title or summary;
  - the week's insight, the brief's first line (2026-12-28), rests on a kept item or a kept move's source,
    says more than the first move, and is short and plain. Without one the brief opens with its box. Its
    one-line `point` leads it (2026-12-29); a bad one is left out and the insight stays.
Kept moves are logged in data/Moves.csv with a check date 90 days on, where you mark whether you did it
and whether it held. The model never grades a move. Moves are judgement from evidence, not a backtested
forecast, and the brief says so.

What this can't check: whether a source says what the move claims. That rests on the task rereading it.
"""
import argparse
import csv
import json
import re
import sys
from datetime import date, timedelta
from urllib.parse import urlparse

from . import brief as br
from . import latest
from .daily import LIMITS, NAMES, NUM, REFS, numbers, prose_limit, terms
from .harness import HYPE, grade
from .http import ROOT

MOVES = ROOT / "data" / "moves"                 # the task's drafts, one per brief
LEDGER = ROOT / "data" / "Moves.csv"
FIELDS = ["date", "move", "focus", "first_step", "wrong_if", "check_on", "did_it", "verdict"]
MAX_MOVES, MAX_LATEST = 3, 5
MIN_EVIDENCE = 2
FRESH_DAYS = 30                                 # evidence older than this isn't "now"
CHECK_DAYS = 90                                 # when a move is checked
NO_REPEAT_DAYS = 56                             # a first step can't come back within 8 weeks
PLAIN_GRADE = 10                                # the plain line's reading level, the same limit as the explainers
WORDS = {"insight": 25, "move": 20, "plain": 45, "why": 60, "what": 25, "rests_on": 30, "wrong_if": 30, "first_step": 50, "line": 25}
START = {"insight": br.INSIGHT_START, "moves": br.MOVES_START, "latest": br.LATEST_START}     # markers in the brief (bleedingedge/brief.py)
END = {"insight": br.INSIGHT_END, "moves": br.MOVES_END, "latest": br.LATEST_END}
CAVEAT = ("Judgement from this week's dated sources, aimed at your profile (data/Profile.json). "
          "Not backtested: each move is checked on its date in data/Moves.csv, where you mark whether it held.")


def hype(text: str) -> list[str]:
    return [w for w in HYPE if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.I)]


def ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    with LEDGER.open(newline="") as f:
        return list(csv.DictReader(f))


def check(day: date, draft: dict, pool: dict[str, dict], prof: dict) -> tuple[dict, list[str]]:
    """(kept, why each dropped part was dropped)."""
    focus = {f["key"]: f["label"] for f in prof["focus"]}
    by_link = pool | {i["discussion"]: i for i in pool.values() if i.get("discussion")}
    recent = {r["first_step"] for r in ledger()
              if r["date"] != day.isoformat() and (day - date.fromisoformat(r["date"])).days <= NO_REPEAT_DAYS}
    kept, dropped = {"insight": "", "moves": [], "latest": [], "none": ""}, []

    def text_ok(name: str, value, key: str, out: list[str]) -> bool:
        if not isinstance(value, str) or not value.strip():
            out.append(f"{name}: empty")
            return False
        why = ([f"over {WORDS[key]} words"] if len(value.split()) > WORDS[key] else []) \
            + ([f"hype: {', '.join(hype(value))}"] if hype(value) else [])
        out += [f"{name}: {w}" for w in why]
        return not why

    for n, m in enumerate((draft.get("moves") or [])[:MAX_MOVES], 1):
        bad: list[str] = []
        if not isinstance(m, dict):
            dropped.append(f"move {n}: not an object")
            continue
        for key in ("move", "why", "rests_on", "wrong_if"):
            text_ok(f"move {n} {key}", m.get(key), key, bad)
        if m.get("focus") not in focus:
            bad.append(f"move {n} focus: {m.get('focus')!r} isn't one of {', '.join(focus)}")
        step = m.get("first_step") or {}
        text_ok(f"move {n} first step", step.get("text"), "first_step", bad)
        if not str(step.get("url", "")).startswith("https://"):
            bad.append(f"move {n} first step: needs an https link")
        elif step["url"] in recent:
            bad.append(f"move {n} first step: used in the last {NO_REPEAT_DAYS // 7} weeks")
        ev, hosts, from_pool = m.get("evidence") or [], set(), 0
        for k, e in enumerate(ev, 1):
            url, when = str(e.get("url", "")), str(e.get("date", ""))
            text_ok(f"move {n} source {k}", e.get("what"), "what", bad)
            try:
                d = date.fromisoformat(when)
            except ValueError:
                bad.append(f"move {n} source {k}: date {when!r} isn't YYYY-MM-DD")
                continue
            if not url.startswith("https://"):
                bad.append(f"move {n} source {k}: needs an https link")
                continue
            if not day - timedelta(days=FRESH_DAYS) <= d <= day:
                bad.append(f"move {n} source {k}: dated {d}, outside the {FRESH_DAYS} days before the brief")
            if url in by_link:
                from_pool += 1
                if by_link[url]["published"] != when:
                    bad.append(f"move {n} source {k}: the feed dates it {by_link[url]['published']}, not {when}")
            hosts.add(urlparse(url).netloc.removeprefix("www."))
        if len(ev) < MIN_EVIDENCE or len(hosts) < MIN_EVIDENCE:
            bad.append(f"move {n}: needs at least {MIN_EVIDENCE} sources from {MIN_EVIDENCE} different sites")
        if not from_pool:
            bad.append(f"move {n}: no source from this week's feed (data/latest/{day}.json)")
        elif from_pool == len(ev):
            # Added after the first live test (2026-12-15): all seven sources came from the feed, so the
            # second source never had to come from anyone but the feed's own publishers.
            bad.append(f"move {n}: needs at least one source from outside this week's feed, found by your own search")
        if any(step.get("url") == k["first_step"]["url"] for k in kept["moves"]):
            bad.append(f"move {n} first step: same as an earlier move's")
        if bad:
            dropped += bad
        else:
            plain, off = m.get("plain"), []
            if text_ok(f"move {n} plain", plain, "plain", off):
                own = " ".join([m["move"], m["why"], step["text"], *(e["what"] for e in ev)])
                extra = sorted(numbers(plain) - numbers(own))
                off += ([f"move {n} plain: numbers not in the move: {', '.join(extra)}"] if extra else []) \
                    + ([f"move {n} plain: reads at grade {grade(plain):.1f} (at most {PLAIN_GRADE}): shorter sentences, plainer words"]
                       if grade(plain) > PLAIN_GRADE else [])
            dropped += [f"{d} (the move is kept without it)" for d in off]
            kept["moves"].append({k: m[k] for k in ("move", "focus", "why", "evidence", "rests_on", "wrong_if", "first_step")}
                                 | {"plain": "" if off else plain.strip()}
                                 | {"check_on": (day + timedelta(days=CHECK_DAYS)).isoformat()})
    if len(draft.get("moves") or []) > MAX_MOVES:
        dropped.append(f"moves: only the first {MAX_MOVES} are read")
    if not kept["moves"]:
        kept["none"] = str(draft.get("none") or "").strip()
    for k, it in enumerate((draft.get("latest") or [])[:MAX_LATEST], 1):
        url, line, bad = str(it.get("url", "")), it.get("line"), []
        src = by_link.get(url)
        if not src:
            dropped.append(f"latest {k}: {url} isn't in this week's feed")
            continue
        text_ok(f"latest {k} line", line, "line", bad)
        extra = sorted(numbers(line or "") - numbers(f"{src['title']} {src.get('summary', '')}"))
        if extra:
            bad.append(f"latest {k} line: numbers not in its source: {', '.join(extra)}")
        if bad:
            dropped += bad
        else:
            kept["latest"].append(src | {"line": line.strip()})
    # Everything the insight may rest on: link -> the text its numbers must come from.
    below = {u: f"{i['title']} {i.get('summary', '')} {i['line']}" for i in kept["latest"] for u in (i["url"], i.get("discussion")) if u}
    for m in kept["moves"]:
        own = " ".join([m["move"], m["why"], *(e["what"] for e in m["evidence"])])
        below |= {e["url"]: f"{below.get(e['url'], '')} {own}" for e in m["evidence"]}
    ins, bad = draft.get("insight"), []
    about, text = (ins.get("from"), ins.get("text")) if isinstance(ins, dict) else (None, ins)
    words = lambda t: set(re.findall(r"[a-z]{4,}", t.lower()))
    if text_ok("insight", text, "insight", bad):
        if about not in below:
            bad.append(f'insight: "from" must be a link the brief shows (a kept move\'s source or feed item), got {about!r}')
        elif numbers(text) - numbers(below[about]):
            bad.append(f"insight: numbers not in its source: {', '.join(sorted(numbers(text) - numbers(below[about])))}")
        if len(NUM.findall(REFS.sub("", NAMES.sub("", text)))) > 1:
            bad.append("insight: more than one number")
        if grade(text) > prose_limit(text):
            bad.append(f"insight: reads at grade {grade(text):.1f} (at most {prose_limit(text):.0f}): shorter sentences, plainer words")
        if kept["moves"] and len(words(text) & words(kept["moves"][0]["move"])) > .6 * len(words(text)):
            bad.append("insight: repeats the first move; say what the week changed")
    dropped += [f"{b} (the brief opens without one)" for b in bad]
    kept["insight"] = "" if bad else text.strip()
    # Its one-line version (2026-12-29), as in the daily email: the brief's first words and the notification's.
    point, off = (ins.get("point") if isinstance(ins, dict) else None) or "", []
    if kept["insight"]:
        point = str(point).strip().rstrip(".")
        off = (["missing"] if not point else []) \
            + ([f"over {LIMITS['point']} characters (it has {len(point)})"] if len(point) > LIMITS["point"] else []) \
            + (["has a number"] if NUM.search(point) else []) + (["a question; state the takeaway"] if point.endswith("?") else []) \
            + ([f"hype: {', '.join(hype(point))}"] if hype(point) else []) \
            + (["repeats the first move"] if point and kept["moves"] and len(words(point) & words(kept["moves"][0]["move"])) > .8 * max(1, len(words(point))) else [])
        dropped += [f"insight point: {o} (the insight is kept without it)" for o in off]
    kept["point"] = point if kept["insight"] and not off else ""
    return kept, dropped


def hard(kept: dict) -> list[str]:
    """Insider terms in what the brief shows first and the week's emails repeat (2026-12-31): that week's move was named
    "Write an explicit scope rule for your coding agent's auto-approve mode", and four emails carried its words."""
    return terms([("insight point", kept.get("point")), ("insight", kept.get("insight"))]
                 + [(f"move {n}{name}", text) for n, m in enumerate(kept["moves"], 1)
                    for name, text in (("", m["move"]), (" plain", m.get("plain")), (" first step", m["first_step"]["text"]))]
                 + [(f"latest {n}", i["line"]) for n, i in enumerate(kept["latest"], 1)])


def render(kept: dict, prof: dict) -> dict[str, str]:
    """The brief's two sections, as Markdown."""
    label = {f["key"]: f["label"] for f in prof["focus"]}
    M = [f"_{CAVEAT}_", ""]
    for n, m in enumerate(kept["moves"], 1):
        src = "; ".join(f"[{e['what'].strip()}]({e['url']}) ({date.fromisoformat(e['date']):%-d %b})" for e in m["evidence"])
        # What to do first, the evidence a tap away (2026-12-26).
        M += [f"**{n}. {m['move'].strip()}** ({label[m['focus']]})", ""] \
            + ([f"**In plain words:** {m['plain']}", ""] if m.get("plain") else []) \
            + [f"**First step, about 2 hours:** [{m['first_step']['text'].strip()}]({m['first_step']['url']})", "",
               "<details><summary>Why now, the sources, and what would prove it wrong</summary>", "", m["why"].strip(), "",
               f"- **Sources:** {src}.", f"- **Rests on:** {m['rests_on'].strip()}",
               f"- **Wrong if:** {m['wrong_if'].strip()} Checked {date.fromisoformat(m['check_on']):%-d %b %Y}.", "", "</details>", ""]
    if not kept["moves"]:
        M += [f"No move this week: {kept['none'] or 'none passed the checks (see the task report).'}", ""]
    L = []
    for it in kept["latest"]:
        kind = latest.KIND_LABEL.get(it["kind"], it["kind"])
        meta = ", ".join(x for x in (it["source"], f"{it['points']} points" if it.get("points") else "",
                                     kind if kind != it["source"] else "", f"{date.fromisoformat(it['published']):%-d %b}") if x)
        L.append(f"- [{it['title']}]({it['url']}) ({meta}). {it['line']}")
    if not L:
        L = ["Nothing from the week's feed was picked."]
    point = f"**{kept['point']}.**\n>\n> " if kept.get("point") else ""
    insight = f"> **This week's insight:** {point}{kept['insight']}" if kept.get("insight") else br.INSIGHT_DRAFT
    return {"insight": insight, "moves": "\n".join(M).rstrip(), "latest": "\n".join(L)}


def fill(text: str, sections: dict[str, str]) -> str:
    for k, body in sections.items():
        if k == "insight" and START[k] not in text:
            continue                              # a brief made before 28 Dec 2026 has no place for one
        if START[k] not in text or END[k] not in text:
            raise ValueError(f"the brief has no {START[k]} markers; regenerate it with bleedingedge.brief")
        head, rest = text.split(START[k], 1)
        text = head + START[k] + "\n" + body + "\n" + END[k] + rest.split(END[k], 1)[1]
    return text


def record(day: date, kept: dict) -> None:
    """Rewrite this brief's rows in the ledger (a re-run replaces them), keeping your marks on rows you filled."""
    old = ledger()
    marks = {(r["date"], r["move"]): r for r in old}
    rows = [r for r in old if r["date"] != day.isoformat()]
    for m in kept["moves"]:
        prev = marks.get((day.isoformat(), m["move"].strip()), {})
        rows.append({"date": day.isoformat(), "move": m["move"].strip(), "focus": m["focus"],
                     "first_step": m["first_step"]["url"], "wrong_if": m["wrong_if"].strip(),
                     "check_on": m["check_on"], "did_it": prev.get("did_it", ""), "verdict": prev.get("verdict", "")})
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def due(day: date) -> list[dict]:
    """Moves past their check date that you haven't given a verdict yet."""
    return [r for r in ledger() if r["check_on"] <= day.isoformat() and not r.get("verdict")]


def main(day: date, only_check: bool = False, brief_dir=None) -> int:
    path = MOVES / f"{day}.json"
    if not path.exists():
        print(f"no draft at {path.relative_to(ROOT)}: write it first (prompts/Moves.md)")
        return 1
    prof = latest.profile()
    kept, dropped = check(day, json.loads(path.read_text()), latest.pool(day), prof)
    print(f"kept {len(kept['moves'])} move{'s' if len(kept['moves']) != 1 else ''} and {len(kept['latest'])} feed lines")
    for d in dropped:
        print(f"dropped {d}")
    for d in hard(kept):
        print(f"hard word: {d}")
    if only_check:
        return 0 if kept["moves"] else 1
    brief = (brief_dir or ROOT / "briefs") / f"{day}.md"
    brief.write_text(fill(brief.read_text(), render(kept, prof)))
    record(day, kept)
    print(f"wrote the brief's sections and {len(kept['moves'])} ledger rows")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Check the Monday moves and write them into the brief.")
    ap.add_argument("date", type=date.fromisoformat)
    ap.add_argument("--check", action="store_true", help="report only; write nothing")
    a = ap.parse_args()
    sys.exit(main(a.date, a.check))
