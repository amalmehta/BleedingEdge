"""Hands the daily email from GitHub, which can reach the sources, to Claude's cloud, which can write and send it.

    python3 scripts/relay.py restore     # GitHub, before compose: what was sent before, and Monday's unmerged files
    python3 scripts/relay.py pack        # GitHub, after compose: publish the day's build
    python3 scripts/relay.py open        # the cloud task: lay the day's build over its checkout
    python3 scripts/relay.py save        # the cloud task, after `daily sent`: publish what's now been sent
    python3 scripts/relay.py home DIR    # the Mac: bring what was sent into the project at DIR

Why (2027-01-01): the email came from a task on the Mac, so it waited for the Mac to be awake, online, plugged in
and not overloaded, with the Claude app open; that morning it left at 10:29 instead of 6:37. A cloud task needs
none of that, but its sandbox can't reach arXiv, the feeds or GitHub's release pages (tried in both cloud
environments, 2027-01-01). GitHub's own runners can. So a GitHub workflow (.github/workflows/daily.yml) composes
the plain email and publishes everything it fetched; the cloud task composes again from those pages alone
(`daily compose --cached`), writes the hooks and sends.

Two branches carry it. Each is one commit, replaced every time, and never merged:
  daily/build   written by GitHub: data/cache (the day's fetched pages and the memory below), site/email.json,
                site/relay.json (the day, and main's commit) and Monday's files that main lacks.
  daily/sent    written by the cloud task: the email's memory. Ids already emailed, the last email's open
                question, the last 14 sent days for the Today page, and when each site page was first seen.
                Never the email itself: it carries the link to the private page.
The repo is public, so both are too. Votes and anything else in data/private never leave the Mac.

Standard library only, and it runs on Apple's /usr/bin/python3 (3.9), like scripts/morning.py.
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "scripts"))
import morning  # noqa: E402  (its git call, time limit and the list of Monday's files)

BUILD = "daily/build"
SENT = "daily/sent"
NOTE = "site/relay.json"
EMAIL = "site/email.json"
SEEN = "data/cache/daily/seen.json"
THREAD = "data/cache/daily/thread.json"
DAYS = "data/cache/daily/days"
FIRST_SEEN = "data/cache/latest/first_seen.json"
KEEP_DAYS = 14               # the Today page steps back this far (bleedingedge/site.py)
RECENT = 10                  # days: a branch older than this can't hold this week's files
ZONE = "America/Los_Angeles"
# These commits are a machine's notes, not anyone's work, so they carry no person's name.
WHO = {"GIT_AUTHOR_NAME": "BleedingEdge daily", "GIT_AUTHOR_EMAIL": "daily@bleedingedge.invalid",
       "GIT_COMMITTER_NAME": "BleedingEdge daily", "GIT_COMMITTER_EMAIL": "daily@bleedingedge.invalid"}


def today():
    """The email's day: the Pacific date, wherever this runs."""
    out = subprocess.run(["date", "+%Y-%m-%d"], env=dict(os.environ, TZ=ZONE), stdout=subprocess.PIPE, check=True)
    return out.stdout.decode().strip()


def fetch(root, branch):
    """The branch's newest commit, or "" if it doesn't exist or can't be reached."""
    code, _ = morning.bounded([morning.GIT, "fetch", "--quiet", "--force", "origin",
                               "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch)], root, 120)
    if code != 0:
        return ""
    return morning.git(root, "rev-parse", "refs/remotes/origin/" + branch)


def lay(root, ref, to, paths=()):
    """Copy a commit's files (all, or those under `paths` that it has) into `to`. They get today's time, not
    the commit's: a feed's saved copy counts as fresh for 6 hours from then (latest.FRESH)."""
    have = [p for p in paths if morning.bounded([morning.GIT, "cat-file", "-e", "%s:%s" % (ref, p)], root, 30)[0] == 0]
    if paths and not have:
        return
    Path(to).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile() as tar:
        subprocess.run([morning.GIT, "archive", "--format=tar", ref, *have], cwd=str(root), stdout=tar, check=True, timeout=120)
        tar.seek(0)
        subprocess.run(["tar", "-xmf", "-", "-C", str(to)], stdin=tar, check=True, timeout=120)


def read(root, ref, path):
    """A file's JSON from a commit, or None."""
    code, out = morning.bounded([morning.GIT, "show", "%s:%s" % (ref, path)], root, 30)
    try:
        return json.loads(out) if code == 0 else None
    except ValueError:
        return None


def publish(root, branch, paths, message):
    """Replace `branch` with one commit holding `paths` as they are in `root`, ignored files included. The
    checkout, its index and its branch aren't touched."""
    paths = [p for p in paths if (root / p).exists()]
    if not paths:
        raise RuntimeError("nothing to publish to %s" % branch)
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"), **WHO)
        def g(*args):
            return subprocess.run([morning.GIT, *args], cwd=str(root), env=env, stdout=subprocess.PIPE, check=True,
                                  timeout=300).stdout.decode().strip()
        g("read-tree", "--empty")
        g("add", "--force", "--", *paths)
        commit = g("commit-tree", g("write-tree"), "-m", message)
        g("push", "--quiet", "--force", "origin", "%s:refs/heads/%s" % (commit, branch))
    return commit


def unmerged(root):
    """Monday's files reach main when the brief's pull request merges. Until then they're on its branch, so
    take from every recent branch what this checkout lacks (morning.carry: never overwrites a file, and a
    table only with a newer one)."""
    now, laid = datetime.now().timestamp(), []
    refs = morning.git(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname) %(committerdate:unix)",
                       "refs/remotes/origin")
    for line in refs.splitlines():
        ref, _, when = line.rpartition(" ")
        name = ref.replace("refs/remotes/origin/", "", 1)
        if name in ("main", "HEAD") or name.startswith("daily/") or now - float(when or 0) > RECENT * 86400:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            lay(root, ref, tmp, (*morning.KEPT_DIRS, *morning.KEPT_TABLES))
            laid += morning.carry(Path(tmp), root)
    return laid


def restore(root):
    sent = fetch(root, SENT)
    if sent:
        lay(root, sent, root, (SEEN, THREAD, DAYS, FIRST_SEEN))
    laid = unmerged(root)
    note = {"date": today(), "main": morning.git(root, "rev-parse", "HEAD"), "laid": laid}
    (root / NOTE).parent.mkdir(parents=True, exist_ok=True)
    (root / NOTE).write_text(json.dumps(note, indent=1))
    print("memory: %s" % (("%s, last email %s" % (SENT, (read(root, sent, THREAD) or {}).get("date", "unknown"))) if sent
                          else "none yet, so everything counts as new"))
    print("Monday's files main lacks: %s" % (", ".join(laid) or "none"))
    return 0


def pack(root):
    note, email = json.loads((root / NOTE).read_text()), json.loads((root / EMAIL).read_text())
    if email.get("date") != note["date"]:
        raise RuntimeError("the email is for %s, not %s" % (email.get("date"), note["date"]))
    publish(root, BUILD, ["data/cache", EMAIL, NOTE, *note["laid"]], "Build for %s" % note["date"])
    print("published %s for %s (send: %s)" % (BUILD, note["date"], str(email.get("send")).lower()))
    return 0


def built(root):
    """(commit, note) of the build on GitHub; ("", {}) when there is none."""
    commit = fetch(root, BUILD)
    return commit, (read(root, commit, NOTE) or {}) if commit else {}


def open_(root):
    """Prints one of READY, ALREADY SENT, STALE or NO BUILD as its last line; the cloud task goes by it."""
    commit, note = built(root)
    if not commit:
        print("NO BUILD: %s isn't on GitHub, so the gather workflow has never finished" % BUILD)
        return 3
    if note.get("date") != today():
        print("STALE: the newest build is for %s, so today's gather workflow hasn't finished" % note.get("date"))
        return 3
    # The code the build was made with, so both composes agree.
    if morning.bounded([morning.GIT, "cat-file", "-e", note["main"] + "^{commit}"], root, 30)[0] != 0:
        morning.bounded([morning.GIT, "fetch", "--quiet", "origin", note["main"]], root, 120)
    if morning.bounded([morning.GIT, "checkout", "--quiet", "--detach", note["main"]], root, 60)[0] != 0:
        print("note: couldn't switch to the build's commit %s, so using the code as it is here" % note["main"][:7])
    lay(root, commit, root)
    sent = fetch(root, SENT)                     # newer than the build's copy if a run already sent today
    if sent:
        lay(root, sent, root, (SEEN, THREAD, DAYS))
    print("build: %s for %s, on main at %s" % (commit[:7], note["date"], note["main"][:7]))
    try:
        last = json.loads((root / THREAD).read_text()).get("date")
    except (OSError, ValueError, AttributeError):
        last = None
    if last == note["date"]:
        print("ALREADY SENT: today's email went out in an earlier run")
        return 0
    print("READY")
    return 0


def save(root):
    days = sorted((root / DAYS).glob("20*.json"))[-KEEP_DAYS:] if (root / DAYS).exists() else []
    paths = [SEEN, THREAD, FIRST_SEEN, *(str(p.relative_to(root)) for p in days)]
    publish(root, SENT, paths, "Sent state, %s" % today())
    print("published %s (%d days)" % (SENT, len(days)))
    return 0


def merged(mine, theirs):
    """first_seen.json, per source and URL: the earlier day wins, and "before" is earlier than any day."""
    out = {s: dict(urls) for s, urls in mine.items()}
    for source, urls in theirs.items():
        known = out.setdefault(source, {})
        for u, day in urls.items():
            known[u] = min(known.get(u, day), day, key=lambda d: "" if d == "before" else d)
    return out


def home(root, project):
    """The Mac's copy of the memory: the Today page is built from it, and the Monday brief reads first_seen.
    Adds, never removes: ids are joined, a day's file is copied when the Mac lacks it or the cloud's differs,
    and the later email's open question wins."""
    sent = fetch(root, SENT)
    if not sent:
        print("note: %s isn't on GitHub yet, so nothing to bring home" % SENT)
        return 0
    def local(path, default):
        try:
            return json.loads((project / path).read_text())
        except (OSError, ValueError):
            return default
    def write(path, value, **how):
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_text(json.dumps(value, **how))
    write(SEEN, sorted(set(local(SEEN, [])) | set(read(root, sent, SEEN) or [])))
    theirs = read(root, sent, THREAD) or {}
    if (theirs.get("date") or "") > (local(THREAD, {}).get("date") or ""):
        write(THREAD, theirs)
    first = read(root, sent, FIRST_SEEN)
    if first:
        write(FIRST_SEEN, merged(local(FIRST_SEEN, {}), first), indent=0, sort_keys=True)
    with tempfile.TemporaryDirectory() as tmp:
        lay(root, sent, tmp, (DAYS,))
        new = []
        for f in sorted((Path(tmp) / DAYS).glob("20*.json")):
            to = project / DAYS / f.name
            if not to.exists() or to.read_bytes() != f.read_bytes():
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(f.read_bytes())
                new.append(f.stem)
    print("brought home from %s: %s; last email %s" % (SENT, ", ".join(new) or "no new days", theirs.get("date", "unknown")))
    return 0


def main(argv):
    try:
        if argv == ["restore"]:
            return restore(HERE)
        if argv == ["pack"]:
            return pack(HERE)
        if argv == ["open"]:
            return open_(HERE)
        if argv == ["save"]:
            return save(HERE)
        if argv[:1] == ["home"] and len(argv) == 2:
            return home(HERE, Path(argv[1]))
        if argv == ["built"]:                     # the workflow's second run of the morning: is there anything to do?
            print("yes" if built(HERE)[1].get("date") == today() else "no")
            return 0
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print("RELAY FAILED: %s" % e)
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
