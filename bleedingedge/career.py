"""Your companies and the day's one career action, read from a private file (2027-01-01).

    uv run python -m bleedingedge.career save site/board.json     # keep what your board says today
    uv run python -m bleedingedge.career show                     # today's action and the names watched

The names live in data/private/Board.json (gitignored) and nowhere else: this repo is public, and who you're
talking to is nobody else's business. So nothing here may reach data/latest/, the website's saved days or a
commit; `latest.items` and `latest.news` look for these names only when the daily email asks them to.
Without the file, the email is the same as before.
"""
import argparse
import json
import re
from datetime import date, timedelta
from pathlib import Path

from .http import ROOT
from .jobs import wants

BOARD = ROOT / "data" / "private" / "Board.json"
SHOWN = ROOT / "data" / "private" / "CareerShown.json"        # company -> the last day its action was in a sent email
FIELDS = ("name", "status", "next", "due", "contact", "touched")      # "touched" is the day you last changed it on the board
QUIET = 10                                                    # days without a change before you ask for news; your board's own limit
EVERY = 3                                                     # days between openings at companies that aren't on your board (invented)
AGAIN = 3                                                     # a company in the news can jump the queue, but not this soon after its turn (invented)
STAGE = {"Offer": 0, "In a loop": 0, "Recruiter screen": 1, "Referral asked": 2, "Applied": 2, "Not contacted": 3}
# A next step that starts with one of these is yours to do. The rest ("Waiting on...", "Resume shortlisted") is someone else's.
YOURS = re.compile(r"(send|reply|apply|rebook|book|tell|ask|record|email|call|message|follow up|schedule|prepare|write|confirm|submit|finish|find|"
                   r"update|contact|reach out|thank|share|practi[cs]e|research|read|fix|draft)\b", re.I)

# Steps that need nobody to answer, for weekends. The rest are messages, which wait for a working day.
ALONE = re.compile(r"(apply|send (the|your|my) application|submit|finish|record|find|prepare|research|read|update|practi[cs]e|draft)\b", re.I)
WHOM = re.compile(r"^(\w+) (?:him|her|them)\b", re.I)          # "send him the go-ahead": the note's first half said who


def load() -> dict:
    """The saved board, or {} when there's none or it can't be read: that never costs you the email."""
    try:
        b = json.loads(BOARD.read_text())
        return b if isinstance(b.get("companies"), list) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def save(raw: dict, day: date) -> dict:
    """Keep the board's pipeline and next career move. An empty pipeline is refused, so a failed read can't wipe a good copy."""
    items = [x for x in (raw.get("pipeline") or {}).get("items") or [] if isinstance(x, dict) and str(x.get("name") or "").strip()]
    if not items:
        raise SystemExit("BOARD NOT SAVED: no companies in it, so the last copy stays")
    move = ((raw.get("moves") or {}).get("career") or {})
    b = {"read": day.isoformat(), "url": str(raw.get("url") or load().get("url") or ""), "move": "" if move.get("done") else str(move.get("text") or "").strip(),
         "companies": [{k: str(x.get(k) or "").strip() for k in FIELDS} for x in items]}
    BOARD.parent.mkdir(parents=True, exist_ok=True)
    BOARD.write_text(json.dumps(b, indent=1, ensure_ascii=False))
    return b


def watch() -> list[tuple[str, re.Pattern]]:
    """(name, pattern) for each company still open. Capitals must match, since a name like "Cog" is a word too. A lower-case
    word says which part of a big company you mean ("BigCo robotics"), so a headline needs both. A name with a note in
    brackets ("BigCo (contract)") is left out: nearly every day has news about it, and none about that job."""
    out = []
    for c in load().get("companies", []):
        name = c["name"]
        if c["status"] == "Closed" or "(" in name:
            continue
        words = name.split()
        proper = " ".join(w for w in words if not w.islower()) or name
        part = "".join(rf"(?=.*(?i:\b{re.escape(w[:5])}))" for w in words if w.islower() and proper != name)
        out.append((name, re.compile(rf"^{part}.*(?<![\w-]){re.escape(proper)}(?![\w-])", re.S)))
    return out


def company(title: str, names) -> str:
    """The first watched company a headline names, or ""."""
    return next((n for n, p in names if p.search(title)), "")


def yours(text: str) -> tuple[str, str]:
    """(what to do, the rest of the note) from a next step: its first part that's yours to do, or ("", "")."""
    parts = [p.strip() for p in text.split(";") if p.strip()]
    k = next((i for i, p in enumerate(parts) if YOURS.match(p)), None)
    return ("", "") if k is None else (parts[k], "; ".join(parts[k + 1:]))


def person(contact: str) -> str:
    """The first name in a contact ("Sam Lee, Hire Co"), or "" when it isn't a person ("Direct application")."""
    who, comma, _ = contact.partition(",")
    words = who.split()
    return words[0] if words and all(w[:1].isupper() for w in words) and (comma or len(words) == 2) else ""


def joined(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def action(day: date, news=(), jobs=()) -> dict:
    """The day's one career action: {"company", "names", "do", "note", "read", "url"}, or {}. Each company takes its turn: the one shown
    longest ago first, then what's due, then one in today's news (`news`: names), then the one in your board's next move. After
    those come your own steps, then the quiet ones, then companies with nobody to write to yet; the furthest along first in each.

    Waiting on someone is a step of yours once it's late (2027-01-01: the email skipped a recruiter screen whose date had
    passed): its date has passed, nothing changed on your board for QUIET days, or the company gives you a reason to write by
    being in the news. A new opening (`jobs`, from jobs.openings) goes before the rest, but never before a late follow-up or your
    board's next move. At weekends a step you can do alone comes first, since recruiters are away: applying, or finding
    someone to write to at a company you haven't contacted. One person looking after several quiet companies gets one message about all of them."""
    b, shown = load(), {}
    try:
        shown = json.loads(SHOWN.read_text())
    except (OSError, ValueError):
        pass
    lately = (day - timedelta(days=AGAIN)).isoformat()
    got, quiet = [], {}
    for i, c in enumerate(b.get("companies", [])):
        if c["status"] in ("Closed", "Offer"):
            continue
        name = c["name"]
        late, told = bool(c["due"]) and c["due"] <= day.isoformat(), name in news
        do, note = yours(c["next"])
        who = person(c.get("contact", ""))
        do = WHOM.sub(rf"\1 {who}", do) if who else do
        kind = 0
        if not do and c["next"]:
            still = (day - date.fromisoformat(c["touched"])).days if re.fullmatch(r"\d{4}-\d\d-\d\d", c.get("touched", "")) else 0
            if not (late or told or still >= QUIET):
                continue
            kind = 1
            do = f"ask {who} for an update" if who else "ask for an update"
            note = f"{date.fromisoformat(c['due']):%-d %b} came and went" if late else "" if told else f"no change on your board for {still} days"
            if who and not late and not told:
                quiet.setdefault(c["contact"], []).append(name)
        elif not do and c["status"] == "Not contacted":
            do, kind = "Find one person to message", 2
        if not do:
            continue
        note = "; ".join(x for x in (note, "" if not told else "in the news below" if ALONE.match(do) else "in the news below, so you have a reason to write") if x)
        seen = shown.get(name, "")
        key = (day.weekday() >= 5 and not ALONE.match(do), "" if told and seen < lately else seen, not late, not told, name.split(" (")[0].lower() not in b.get("move", "").lower(), kind, STAGE.get(c["status"], 3), i)
        got.append((key, {"company": name, "names": [name], "do": do, "note": note, "read": b["read"], "url": b.get("url", ""), "contact": c.get("contact", "")}))
    key, best = min(got, key=lambda x: x[0]) if got else (None, {})
    # key: (a message at the weekend, last shown, not late, not in the news, not your board's next move, ...)
    if not key or key[0] or key[2] and (key[1] or key[4]):
        job = opening(day, jobs, b, shown) if b else {}
        if job:
            return job
    if not got:
        return {}
    same = quiet.get(best.pop("contact"), [])
    if best["company"] in same and len(same) > 1:
        best |= {"company": joined(same), "names": same, "note": f"no change on your board for {QUIET} days or more"}
    return best


def opening(day: date, jobs: list[dict], b: dict, shown: dict) -> dict:
    """The opening worth a day's step, or {}: never one you've been shown, one that doesn't ask for more years than you have first, then one at a company on your board. A company you're
    already talking to is left out, since applying around the person helping you can hurt. Others, and those that ask for more, get a turn every EVERY days."""
    names, status = watch(), {c["name"]: c for c in b.get("companies", [])}
    closed = [c["name"].split(" (")[0].lower() for c in status.values()]
    wait = (day - timedelta(days=EVERY)).isoformat() < max((d for n, d in shown.items() if n.startswith("job:")), default="")
    got = []
    for i, j in enumerate(jobs):
        mine = company(j["company"], names)
        if f"job:{j['url']}" in shown or (wait and (not mine or j.get("stretch"))) or (not mine and j["company"].lower() in closed) \
                or mine and (status[mine]["status"] != "Not contacted" or person(status[mine].get("contact", ""))):
            continue
        got.append((bool(j.get("stretch")), not mine, i, mine, j))
    if not got:
        return {}
    *_, mine, j = min(got, key=lambda x: x[:3])
    when, place = f"{date.fromisoformat(j['posted']):%-d %b}", re.sub(r"\s*\(HQ\)", "", j.get("spot") or j["place"])
    return {"company": j["company"], "names": [f"job:{j['url']}"] + ([mine] if mine else []), "do": f"Apply for {j['title']}", "job": True, "checked": j.get("asks") is not None,
            "note": " · ".join(x for x in (f"new opening, {when}", place, wants(j.get("asks"))) if x), "read": day.isoformat(), "url": j["url"]}


def mark_shown(names: list[str], day: str) -> None:
    try:
        shown = json.loads(SHOWN.read_text())
    except (OSError, ValueError):
        shown = {}
    SHOWN.parent.mkdir(parents=True, exist_ok=True)
    SHOWN.write_text(json.dumps(shown | {n: day for n in names}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Your companies and the day's career action, kept in data/private/ only.")
    ap.add_argument("do", choices=["save", "show"])
    ap.add_argument("file", nargs="?", type=Path, help='{"pipeline": <the board\'s state/pipeline>, "moves": <its state/moves>, "url": <the board\'s link>}')
    ap.add_argument("--date", type=date.fromisoformat, default=date.today())
    a = ap.parse_args()
    if a.do == "save":
        if not a.file:
            ap.error("save needs a file")
        print(f"board saved: {len(save(json.loads(a.file.read_text()), a.date)['companies'])} companies")      # no names: runs leave logs
    else:
        x = action(a.date)
        print(f"{x['company']}: {x['do']}" if x else "no action")
        print("watching: " + (", ".join(n for n, _ in watch()) or "nothing"))
