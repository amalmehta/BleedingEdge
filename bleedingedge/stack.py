"""The tools your own projects use, so the email can tell you when one changes (2027-01-01).

    uv run python -m bleedingedge.stack            # look through your projects, print what was found

Reads only the dependency files (pyproject.toml, requirements*.txt, package.json) of the folders beside this one, and keeps
only tool names, in data/private/Tools.json (gitignored): never a project's name. `latest.items` then also reads
the release feeds of kind "yours" in data/Sources.csv for those tools. PyTorch 2.16 and NumPy 2.6 came out in December 2026,
your projects use both, and no email said so.
"""
import json
import os
import re
from datetime import date
from pathlib import Path

from .http import ROOT

OUT = ROOT / "data" / "private" / "Tools.json"
FOLDER = ROOT.parent
DEPTH = 3                                             # folders below FOLDER to look into
STALE = 7                                             # days before looking again
FILES = re.compile(r"^(pyproject\.toml|requirements[\w-]*\.txt|package\.json)$")
SKIP = {"node_modules", "venv", "env", "site-packages", "dist", "build", "worktrees", "ARCHIVED"}
# A package, and the name of its row in data/Sources.csv.
PACKAGES = {"torch": "PyTorch", "numpy": "NumPy", "transformers": "Transformers", "gymnasium": "Gymnasium", "fastapi": "FastAPI",
            "playwright": "Playwright", "vite": "Vite", "@anthropic-ai/sdk": "Claude SDK for JavaScript"}
NAMED = re.compile(r"(?<![\w@/.-])(" + "|".join(map(re.escape, PACKAGES)) + r")(?![\w/-])", re.I)


def scan(folder: Path) -> list[str]:
    """The tools named in the dependency files under `folder`."""
    found = set()
    for top, dirs, files in os.walk(folder):
        deep = len(Path(top).relative_to(folder).parts)
        dirs[:] = [d for d in dirs if deep < DEPTH and not d.startswith(".") and d not in SKIP]
        for f in filter(FILES.match, files):
            try:
                text = (Path(top) / f).read_text(errors="ignore")
            except OSError:
                continue
            found |= {PACKAGES[m.lower()] for m in NAMED.findall(text)}
    return sorted(found)


def tools(day: date, folder: Path | None = None) -> list[str]:
    """Your tools, looked up again once a week. A look that finds nothing keeps the last list: it was probably the wrong folder."""
    try:
        old = json.loads(OUT.read_text())
        if (day - date.fromisoformat(old["read"])).days < STALE:
            return old["tools"]
    except (OSError, ValueError, KeyError, TypeError):
        old = {}
    got = scan(folder or FOLDER) or old.get("tools", [])
    if got:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({"read": day.isoformat(), "tools": got}, indent=1))
    return got


if __name__ == "__main__":
    OUT.unlink(missing_ok=True)
    print(", ".join(tools(date.today())) or "no known tools found")
