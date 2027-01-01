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
from datetime import date
from pathlib import Path

from .http import ROOT

BOARD = ROOT / "data" / "private" / "Board.json"
SHOWN = ROOT / "data" / "private" / "CareerShown.json"        # company -> the last day its action was in a sent email
FIELDS = ("name", "status", "next", "due")                    # all that's kept: no contacts, no dates of contact
STAGE = {"Offer": 0, "In a loop": 0, "Recruiter screen": 1, "Referral asked": 2, "Applied": 2, "Not contacted": 3}
# A next step that starts with one of these is yours to do. The rest ("Waiting on...", "Resume shortlisted") is someone else's.
YOURS = re.compile(r"(send|reply|apply|rebook|book|tell|ask|record|email|call|message|follow up|schedule|prepare|write|confirm|submit|finish|find|"
                   r"update|contact|reach out|thank|share|practi[cs]e|research|read|fix|draft)\b", re.I)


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


def action(day: date) -> dict:
    """The day's one career action: {"company", "do", "note", "read", "url"}, or {}. Each company takes its turn: the one shown longest
    ago first, then what's due, then the one in your board's next move, then the furthest along. A company with no next
    step and no contact yet comes last, with finding someone to write to as its step."""
    b, shown = load(), {}
    try:
        shown = json.loads(SHOWN.read_text())
    except (OSError, ValueError):
        pass
    got = []
    for i, c in enumerate(b.get("companies", [])):
        if c["status"] in ("Closed", "Offer"):
            continue
        do, note = yours(c["next"])
        if not do and not c["next"] and c["status"] == "Not contacted":
            do = "Find one person to message"
        if do:
            first = c["name"].split(" (")[0]
            got.append(((shown.get(c["name"], ""), not (c["due"] and c["due"] <= day.isoformat()), first.lower() not in b.get("move", "").lower(),
                         not c["next"], STAGE.get(c["status"], 3), i), {"company": c["name"], "do": do, "note": note, "read": b["read"], "url": b.get("url", "")}))
    return min(got, key=lambda x: x[0])[1] if got else {}


def mark_shown(name: str, day: str) -> None:
    try:
        shown = json.loads(SHOWN.read_text())
    except (OSError, ValueError):
        shown = {}
    SHOWN.parent.mkdir(parents=True, exist_ok=True)
    SHOWN.write_text(json.dumps(shown | {name: day}, indent=1, ensure_ascii=False))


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
