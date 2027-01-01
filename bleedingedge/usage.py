"""How you used Claude Code lately, as counts only, kept on this Mac.

    uv run python -m bleedingedge.usage                 # count the last 30 days, write data/private/ClaudeUsage.json
    uv run python -m bleedingedge.usage tools.Agent     # print one count from the saved file

Added 2027-01-01, for the brief's "Use Claude better" suggestion (bleedingedge/tips.py, prompts/ClaudeTips.md).
A suggestion is only worth reading if it fits how you work, so the Monday task compares what Claude shipped
with what this file says you use.

What it reads: the session files Claude Code keeps under ~/.claude/projects, and the names of what you have
set up in ~/.claude (hook events, skills, scheduled tasks). What it keeps: names and numbers. Which tools,
skills, sub-agent types, slash commands, models and effort levels were used and how often, and token totals.
It never keeps the text of a prompt, a reply, a file or a command's arguments (your choice, 2027-01-01:
"counts only"), and the test suite checks that. The session files do hold that text, so the script has to
read past it; only lines that carry a tool call, a token count, a prompt or a compaction are parsed at all.

The output goes to data/private/, which git ignores, because this repo is public. Nothing here is sent anywhere.

What it can't see: the Claude apps outside Claude Code (chats on claude.ai or the phone), and API calls from
your own programs. A count of 0 means "not in these files", which for those is not the same as "never".
"""
import argparse
import json
import re
import statistics
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .http import ROOT

HOME = Path.home() / ".claude"
OUT = ROOT / "data" / "private" / "ClaudeUsage.json"
DAYS = 30                                             # the same window as a suggestion's release (tips.FRESH_DAYS)
# A line is parsed only if it has one of these: session files also hold request logs far larger than the turns.
WANTED = ('"type":"assistant"', '"type":"user"', '"compact_boundary"')
NAME = re.compile(r"[\w:.<>/@-]{1,64}")                                 # what a tool, skill, model or count's name may look like
COMMAND = re.compile(r"<command-name>(/[\w:-]+)</command-name>")      # the tag Claude Code writes for a slash command
ABOUT = ("Counts from Claude Code's session files on this Mac (bleedingedge/usage.py). Names and numbers only: "
         "no prompt, reply, file or command text. Not in git. Chats in the Claude apps and your own API calls aren't here.")


def named(value) -> str:
    """A name as it is, or "other" for anything that doesn't look like one: these fields are free text in the
    session files, so a sentence in one of them must not reach the counts."""
    return value if isinstance(value, str) and NAME.fullmatch(value) else "other"


def tool_name(name) -> str:
    """Connector tools are counted per connector, since one connector can have dozens of tools."""
    name = named(name)
    return "mcp:" + name.split("__")[1] if name.startswith("mcp__") and name.count("__") >= 2 else name


def _int(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def read_session(path: Path, since: datetime, seen: set | None = None) -> dict | None:
    """One session file's counts from `since` on, or None if it has no turn in the window. `seen` holds the
    replies already counted: one reply is written as several lines with the same token count (4,504 repeats
    checked on 2027-01-01, none with a different count), and a resumed session copies its earlier lines."""
    c = {"turns": 0, "prompts": 0, "compactions": 0, "tools": Counter(), "skills": Counter(), "agents": Counter(),
         "commands": Counter(), "effort": Counter(), "models": {}, "entry": Counter()}
    seen = set() if seen is None else seen
    with path.open(errors="replace") as f:
        for line in f:
            if not any(w in line for w in WANTED):
                continue
            try:
                d = json.loads(line)
                when = datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00"))
            except (ValueError, AttributeError):          # not JSON, not an object, or no readable time
                continue
            if (when if when.tzinfo else when.replace(tzinfo=timezone.utc)) < since:
                continue
            kind, msg = d.get("type"), d.get("message") if isinstance(d.get("message"), dict) else {}
            if kind == "system" and d.get("subtype") == "compact_boundary":
                c["compactions"] += 1
            elif kind == "user":
                body = msg.get("content")
                parts = [body] if isinstance(body, str) else [p["text"] for p in body if isinstance(p, dict) and p.get("type") == "text"
                                                              and isinstance(p.get("text"), str)] if isinstance(body, list) else []
                # A prompt is a user line that isn't a tool's result, a command's output, an interruption or a summary.
                # Its text is searched for the command tag and dropped.
                if parts and not d.get("isMeta") and not d.get("isCompactSummary") and not parts[0].startswith(("<local-command-stdout>", "[Request interrupted")):
                    c["prompts"] += 1
                    c["commands"].update(n for p in parts for n in COMMAND.findall(p) if NAME.fullmatch(n))
            elif kind == "assistant":
                for p in msg.get("content") if isinstance(msg.get("content"), list) else []:
                    if isinstance(p, dict) and p.get("type") == "tool_use":
                        c["tools"][tool_name(p.get("name"))] += 1
                        args = p.get("input") if isinstance(p.get("input"), dict) else {}
                        if p.get("name") == "Skill" and args.get("skill"):
                            c["skills"][named(args["skill"])] += 1
                        if p.get("name") in ("Agent", "Task"):
                            c["agents"][named(args.get("subagent_type") or "general-purpose")] += 1
                mid = msg.get("id") if isinstance(msg.get("id"), str) else None
                if mid in seen or not isinstance(msg.get("usage"), dict):
                    continue
                if mid:                                   # a reply with no id can't be matched, so each one counts
                    seen.add(mid)
                u, m = msg["usage"], c["models"].setdefault(named(msg.get("model")), Counter())
                c["turns"] += 1
                c["effort"][named(d.get("effort") or "not-set")] += 1
                c["entry"][named(d.get("entrypoint") or "unknown")] += 1
                m["turns"] += 1
                for name, key in (("input", "input_tokens"), ("output", "output_tokens"),
                                  ("cache_read", "cache_read_input_tokens"), ("cache_write", "cache_creation_input_tokens")):
                    m[name] += _int(u.get(key))
    return c if c["turns"] else None


def setup(home: Path) -> dict:
    """The names of what's set up: never a hook's command, a skill's text or a task's prompt."""
    try:
        settings = json.loads((home / "settings.json").read_text())
    except (OSError, ValueError):
        settings = {}
    settings = settings if isinstance(settings, dict) else {}
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}      # its keys are event names; a list would be commands
    names = lambda sub: sorted(named(p.name) for p in (home / sub).iterdir() if not p.name.startswith(".") and p.name != "synced") if (home / sub).is_dir() else []
    perms = settings.get("permissions") if isinstance(settings.get("permissions"), dict) else {}
    return {"hook_events": sorted(named(k) for k in hooks), "skills_installed": names("skills"),
            "scheduled_tasks": len(names("scheduled-tasks")), "custom_agents": names("agents"), "custom_commands": names("commands"),
            "allow_rules": len(perms.get("allow") or []), "status_line": "statusLine" in settings,
            "user_instructions_file": (home / "CLAUDE.md").exists()}


def count(day: date, days: int = DAYS, home: Path | None = None, log=print) -> dict:
    home = home or HOME
    since = datetime.combine(day - timedelta(days=days), time(), tzinfo=timezone.utc)
    tot = {k: Counter() for k in ("tools", "skills", "agents", "commands", "effort", "entry")}
    models, turns_per, n, seen = {}, [], Counter(), set()
    files = [p for p in (home / "projects").rglob("*.jsonl") if p.stat().st_mtime >= since.timestamp()] if (home / "projects").is_dir() else []
    for k, path in enumerate(sorted(files), 1):
        if k % 500 == 0:
            log(f"read {k} of {len(files)} session files")
        c = read_session(path, since, seen)
        if not c:
            continue
        sub = "subagents" in path.parts               # a sub-agent's turns are kept in their own file
        n["subagent_runs" if sub else "sessions"] += 1
        n["turns"] += c["turns"]
        n["prompts"] += 0 if sub else c["prompts"]
        n["compactions"] += c["compactions"]
        n["sessions_compacted"] += bool(c["compactions"]) and not sub
        n["subagent_output"] += sum(m["output"] for m in c["models"].values()) if sub else 0
        if not sub:
            turns_per.append(c["turns"])
        for key in tot:
            tot[key].update(c[key])
        for name, m in c["models"].items():
            models.setdefault(name, Counter()).update(m)
    tokens = sum(models.values(), Counter())
    read_in = tokens["input"] + tokens["cache_read"] + tokens["cache_write"]
    share = lambda a, b: round(a / b, 3) if b else None
    ordered = lambda c: dict(c.most_common())
    return {"about": ABOUT, "made": day.isoformat(), "days": days,
            "sessions": n["sessions"], "prompts": n["prompts"], "turns": n["turns"], "subagent_runs": n["subagent_runs"],
            "compactions": n["compactions"], "sessions_compacted": n["sessions_compacted"],
            "turns_per_session": {"median": statistics.median(turns_per) if turns_per else 0,
                                  "p90": sorted(turns_per)[int(.9 * (len(turns_per) - 1))] if turns_per else 0,
                                  "max": max(turns_per, default=0)},
            "tokens": {k: tokens[k] for k in ("input", "output", "cache_read", "cache_write")}
                      | {"cache_read_share": share(tokens["cache_read"], read_in), "subagent_output_share": share(n["subagent_output"], tokens["output"])},
            "models": {k: dict(v) for k, v in sorted(models.items(), key=lambda kv: -kv[1]["output"])},
            "effort": ordered(tot["effort"]), "entry": ordered(tot["entry"]), "tools": ordered(tot["tools"]),
            "skills": ordered(tot["skills"]), "agents": ordered(tot["agents"]), "commands": ordered(tot["commands"]),
            "setup": setup(home)}


def shown(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def load(path: Path | None = None) -> dict:
    try:
        return json.loads((path or OUT).read_text())
    except (OSError, ValueError):
        return {}


MISSING = object()


def look(usage: dict, key: str):
    """The value at a dotted key such as "tools.Agent" or "setup.hook_events". A name that was never used
    (tools.X, skills.X, agents.X, commands.X, effort.X) is 0, since the file lists only what was used. Anything else
    that isn't there is MISSING, so a suggestion can't rest on a count this file doesn't have."""
    node, parts = usage, key.split(".")
    for k, part in enumerate(parts):
        rest = ".".join(parts[k:])                    # a skill can be named "plugin:skill.v2"
        if isinstance(node, dict) and rest in node:
            return node[rest]
        if not isinstance(node, dict) or part not in node:
            return 0 if k == 1 and parts[0] in ("tools", "skills", "agents", "commands", "effort") and isinstance(node, dict) else MISSING
        node = node[part]
    return node


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Count how you used Claude Code lately. Names and numbers only, kept in data/private/.")
    ap.add_argument("key", nargs="?", help='print one saved count, such as "tools.Agent", instead of counting again')
    ap.add_argument("--date", type=date.fromisoformat, default=date.today())
    ap.add_argument("--days", type=int, default=DAYS)
    a = ap.parse_args(argv)
    if a.key:
        value = look(load(), a.key)
        print(f"{a.key}: no such count in {shown(OUT)} (run this with no key to write it)" if value is MISSING
              else f"{a.key}: {json.dumps(value)}")
        return value is MISSING
    got = count(a.date, a.days)
    if not got["turns"]:
        print(f"NO USAGE FOUND: no Claude Code turns under {HOME / 'projects'} in the {a.days} days to {a.date}, so nothing was written")
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(got, indent=1))
    t = got["tokens"]
    print(f"wrote {shown(OUT)}: {got['sessions']} sessions and {got['turns']} turns in the {a.days} days to {a.date}; "
          f"{t['output']:,} tokens written, {t['cache_read_share']:.0%} of what was read came from the cache; "
          f"{len(got['tools'])} tools, {len(got['skills'])} skills and {len(got['agents'])} kinds of sub-agent used")
    return 0


if __name__ == "__main__":
    sys.exit(main())
