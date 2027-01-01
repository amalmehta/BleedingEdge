"""Runs the daily email's commands from their own checkout, with a time limit and retries.

    /usr/bin/python3 scripts/morning.py sync                       # update the checkout, then its data
    /usr/bin/python3 scripts/morning.py run daily compose --to ... # python -m bleedingedge.daily compose ...
    /usr/bin/python3 scripts/morning.py ready                      # the evening before: will the Mac manage it?

Why (2026-12-23): `uv` hung at launch for hours, so the email never came and nothing said why; and the
task ran from the project folder, so whatever branch was open there decided what it sent.

The checkout is a git worktree beside the project, "<project>-daily", on origin/main. Two things in it
aren't main's:
  - data/cache, data/private and site are links to the project's, so there is one memory of what was sent.
  - The Monday task's files reach main only when its pull request merges. Each sync saves the newest ones
    it can see (KEPT below) and lays them over the checkout, so an unmerged brief or a branch switch in
    the project never costs a step.

Standard library only, and it must run on Apple's /usr/bin/python3 (3.9): on 2026-12-23 that still
started when every other program hung. A program hung that way ignores even a forced kill, so nothing
here ever waits for one to exit.
"""
import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RUNNER = "scripts/morning.py"
GIT = "/usr/bin/git"
MAIN = "origin/main"
LIMIT = 180          # seconds per try
TRIES = 3
GAP = 300            # seconds between tries
OFFLINE = 75         # a command's exit code for "no internet" (bleedingedge/daily.py)
WAIT = 60            # seconds between looks for the internet
WAITS = 15           # looks before giving up
PROBE = 15           # seconds for `uv --version` to answer before the Mac is blamed
AWAKE = 1500         # seconds the Mac is asked to stay awake once a morning run starts
LOW = 50             # percent: below this, plugged in without charging is worth a warning (invented)
SLOW = 8             # hours to full: a battery below LOW that needs this long is barely charging (invented)
VERY_LOW = 20        # percent: below this, charging with no estimate from macOS counts as slow too (invented)
CLAUDE = "Claude sessions"
BUSY = 3             # programs waiting per processor, over 5 minutes, that count as overloaded (invented)
LINKS = ("data/cache", "data/private", "site")
KEPT_DIRS = ("data/steps", "data/briefs", "data/latest", "data/moves")   # one new file per Monday
KEPT_TABLES = ("data/Picks.csv", "data/Opportunities.csv")   # rows added each Monday, dated in "date"


def bounded(cmd, cwd, limit):
    """(exit code, output). The code is None if it ran past the limit: it's killed, but not waited for."""
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
        end = time.monotonic() + limit
        while p.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        code = p.poll()
        if code is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
        out.seek(0)
        return code, out.read().decode("utf-8", "replace")


def git(cwd, *args):
    code, out = bounded([GIT, *args], cwd, 60)
    if code != 0:
        raise RuntimeError("git %s: %s" % (args[0], "timed out" if code is None else out.strip()))
    return out.strip()


def project():
    """The main project folder, whether this file runs from it or from a worktree."""
    common = Path(git(HERE, "rev-parse", "--git-common-dir"))
    return (common if common.is_absolute() else HERE / common).resolve().parent


def checkout(root):
    return root.parent / (root.name + "-daily")


def newest(path):
    """A table's latest "date", then its row count, so the copy with the newest Monday wins."""
    if not path.exists():
        return ("", 0)
    with path.open(newline="", encoding="utf-8") as f:
        dates = [r.get("date") or "" for r in csv.DictReader(f)]
    return (max(dates, default=""), len(dates))


def carry(src, dst):
    """Copy weekly files that dst lacks, and tables that are newer in src. Never deletes."""
    done = []
    for d in KEPT_DIRS:
        for f in sorted((src / d).glob("20*.json")):
            to = dst / d / f.name
            if not to.exists():
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(f), str(to))
                done.append("%s/%s" % (d, f.name))
    for t in KEPT_TABLES:
        if newest(src / t) > newest(dst / t):
            (dst / t).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src / t), str(dst / t))
            done.append(t)
    return done


def link(root, work):
    exclude = root / ".git" / "info" / "exclude"        # .gitignore's "site/" matches folders, not links
    have = exclude.read_text() if exclude.exists() else ""
    new = [x for x in ("/" + p for p in LINKS) if x not in have.splitlines()]
    if new:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text(have.rstrip("\n") + "\n" * bool(have) + "\n".join(new) + "\n")
    for p in LINKS:
        to = work / p
        if to.is_symlink():
            continue
        if to.exists():
            raise RuntimeError("%s is a real folder; expected a link to the project's" % to)
        (root / p).mkdir(parents=True, exist_ok=True)
        to.parent.mkdir(parents=True, exist_ok=True)
        to.symlink_to(root / p)


def stay_awake(seconds=AWAKE):
    """Ask macOS not to sleep while the morning run works. It wakes a sleeping Mac for about 45 seconds at a
    time, so on 2026-12-27 the run stalled for 20 minutes with the Mac plugged in. This ends by itself, and
    macOS ignores it on battery: with the lid closed as well, only opening the Mac helps (2026-12-29)."""
    try:
        subprocess.Popen(["/usr/bin/caffeinate", "-s", "-t", str(seconds)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if "'Battery Power'" in bounded(["/usr/bin/pmset", "-g", "batt"], HERE, 10)[1]:
            print("note: the Mac is on battery, so closing the lid stops this run until it's opened")
    except OSError:
        pass                                     # never a reason to miss the email


def battery(text):
    """What `ioreg -rn AppleSmartBattery -w0` says is really happening: hours to full at the current going in (None when
    nothing is going in), and the charger's watts. {} when it can't be read."""
    def field(name):
        m = re.search(r'^\s*"%s" = (\d+)' % name, text, re.M)
        return int(m[1]) if m else None
    flow, have, full = field("Amperage"), field("AppleRawCurrentCapacity"), field("AppleRawMaxCapacity")
    if flow is None or have is None or not full:
        return {}
    flow = flow - 2 ** 64 if flow >= 2 ** 63 else flow                # negative: the battery is draining
    watts = re.search(r'"Watts"=(\d+)', text)
    return {"hours": (full - have) / float(flow) if flow > 0 else None, "watts": int(watts[1]) if watts else 0}


def power(text, real=None):
    """What's wrong with the power, from `pmset -g batt`, or "" when nothing is. A Mac without a battery is fine.
    `real` (from `battery`) catches a charger too weak for the load: on 2026-12-31 a 60 W one held the Mac at 21% for
    an hour, and pmset said "charging" half the time."""
    m = re.search(r"(\d+)%; ([^;]+)", text)
    if not m:
        return ""
    if "'Battery Power'" in text:
        return "The Mac is on battery (%s%%). Plug it in tonight." % m[1]
    if int(m[1]) < LOW and real and (real["hours"] is None or real["hours"] >= SLOW):
        return "The Mac is plugged in but its battery is %s (%s%%). %s" % (
            "barely filling" if real["hours"] else "not filling", m[1],
            "The %d W charger can't keep up: use a stronger one or stop what you don't need." % real["watts"] if real["watts"]
            else "Try another outlet, cable or charger.")
    if int(m[1]) < LOW and real:
        return ""
    if int(m[1]) < LOW and m[2].strip() in ("AC attached", "discharging"):
        return "The Mac is plugged in but not charging (%s%%). Try another outlet, cable or charger." % m[1]
    if int(m[1]) < LOW and m[2].strip() == "charging":
        # On 2026-12-30 it sat at 4 to 5% for an hour, "charging", with 13 hours to full.
        left = re.search(r"(\d+):\d\d remaining", text)
        if int(left[1]) >= SLOW if left else int(m[1]) < VERY_LOW:
            return "The Mac's battery is at %s%% and charging slowly%s. Use a stronger charger or close what you don't need." % (
                m[1], " (%s hours to full)" % left[1] if left else "")
    return ""


def busiest(text):
    """The two programs using the most processor time, from `ps -Ao pid,ppid,pcpu,comm`, by a name the owner knows.
    What a Claude session starts (tests, builds, browsers) counts as Claude's: on 2026-12-31 that was most of an
    overload, and it showed up as "python" and "git"."""
    rows = {}
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+([\d.]+)\s+(.+)", line)
        if m:                                    # not the heading
            rows[m[1]] = (m[2], float(m[3]), m[4].strip())
    use = {}
    for pid, (_, cpu, path) in rows.items():
        app = re.search(r"/([^/]+)\.app/", path)
        name = "the iOS Simulator" if "/CoreSimulator/" in path else app[1] if app else path.rsplit("/", 1)[-1]
        seen, at = set(), pid
        while at in rows and at not in seen:
            seen.add(at)
            if re.search(r"/claude\.app/", rows[at][2], re.I):
                name = CLAUDE
                break
            at = rows[at][0]
        use[name] = use.get(name, 0) + cpu
    return [n for n, c in sorted(use.items(), key=lambda x: -x[1])[:2] if c >= 50]


def ready():
    """The evening before (2026-12-30): that day an overloaded Mac hung the email's run for hours, and in the afternoon
    it sat plugged in at 4% without charging. The only alert came at 8:15 the next morning, after the email
    was missed. Silent when all is well; it changes nothing on the Mac."""
    said = [power(bounded(["/usr/bin/pmset", "-g", "batt"], HERE, 10)[1],
                  battery(bounded(["/usr/sbin/ioreg", "-rn", "AppleSmartBattery", "-w0"], HERE, 10)[1] or ""))]
    if os.getloadavg()[1] >= BUSY * (os.cpu_count() or 1):
        top = busiest(bounded(["/bin/ps", "-Ao", "pid,ppid,pcpu,comm"], HERE, 10)[1])
        # The email runs inside the Claude app, so the advice is never to quit that (2026-12-31).
        do = "Stop the sessions you don't need, but keep the Claude app open." if CLAUDE in top else "Quit what you don't need tonight."
        said.append("The Mac is overloaded%s. %s" % (", mostly by " + " and ".join(top) if top else "", do))
    said = [x for x in said if x]
    if not said:
        print("READY")
        return 0
    text = " ".join(said) + " Otherwise tomorrow's email may not come."
    print("NOT READY: " + text, flush=True)
    # The text goes in as an argument, so nothing in a program's name can run as AppleScript.
    bounded(["/usr/bin/osascript", "-e", "on run argv", "-e",
             'display notification (item 1 of argv) with title "BleedingEdge"', "-e", "end run", text], HERE, 20)
    return 0


def sync():
    root = project()
    work = checkout(root)
    notes = []
    try:
        git(root, "fetch", "origin", "main")
    except RuntimeError as e:
        notes.append("couldn't fetch, so using the last copy of main (%s)" % e)
    if not work.exists():
        git(root, "worktree", "prune")
        git(root, "worktree", "add", "--detach", str(work), "HEAD")
    if Path(git(work, "rev-parse", "--show-toplevel")).resolve() != work.resolve() or work.resolve() == root:
        raise RuntimeError("%s isn't the daily checkout" % work)
    if git(work, "rev-parse", "--abbrev-ref", "HEAD") != "HEAD":
        raise RuntimeError("%s is on a branch; it should only ever follow main" % work)
    # Until main has this runner, following main would delete it. So stay put until the merge.
    if bounded([GIT, "cat-file", "-e", MAIN + ":" + RUNNER], root, 60)[0] == 0:
        git(work, "reset", "--hard", MAIN)
    else:
        notes.append("main doesn't have the runner yet, so the code stays where it was set up")
        if not (work / RUNNER).exists():
            (work / RUNNER).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(HERE / RUNNER), str(work / RUNNER))
    link(root, work)
    # The email now leaves from GitHub (scripts/relay.py, 2027-01-01). Its memory of what was sent comes home
    # here, so this Mac's task sends nothing on a day GitHub already did, and the Today page has the day.
    relay = work / "scripts" / "relay.py"
    if relay.exists():
        code, out = bounded([sys.executable, str(relay), "home", str(root)], work, 180)
        notes.append(out.strip().replace("note: ", "") if code == 0 and out.strip() else
                     "GitHub's memory of what was sent wasn't read (%s)" % ("timed out" if code is None else out.strip()[-200:]))
    store = root / "data" / "cache" / "daily" / "weekly"
    carry(root, store)
    laid = carry(store, work)
    print("checkout: %s at %s" % (work, git(work, "log", "-1", "--format=%h %s")))
    print("weekly files main lacks: %s" % (", ".join(laid) or "none"))
    steps = sorted(p.stem for p in (work / "data/steps").glob("20*.json"))
    print("newest steps: %s" % (steps[-1] if steps else "none"))
    for n in notes:
        print("note: " + n)
    return 0


def cause(output, cwd):
    """Why a try ran out of time, in words the owner can act on."""
    code, _ = bounded(["uv", "--version"], cwd, PROBE)
    if code is None:
        return "programs hang when they start on this Mac (uv didn't answer in %ds). Restarting the Mac is the likely fix" % PROBE
    last = output.strip().splitlines()[-1:] or ["nothing"]
    return "uv starts, so the command itself is slow or waiting on a site. Its last output: " + last[0][:200]


def run(args, cwd, limit=LIMIT, tries=TRIES, gap=GAP, prefix=("uv", "run", "python", "-m"), wait=WAIT):
    """Retries a try that ran out of time, and waits for the internet when the command says there is none (a
    Mac that has just woken). Any other failure says why itself, and would fail again."""
    cmd = [*prefix, "bleedingedge." + args[0], *args[1:]]
    waits = 0
    for k in range(1, tries + 1):
        code, out = bounded(cmd, cwd, limit)
        while code == OFFLINE and waits < WAITS:
            waits += 1
            time.sleep(wait)
            code, out = bounded(cmd, cwd, limit)
        if code == OFFLINE:
            print("GAVE UP: no internet after %d looks, %ds apart." % (waits + 1, wait), flush=True)
            return code
        if code is not None and waits:
            print("note: waited for the internet (%d looks)" % waits, flush=True)
        if code is not None:
            print(out, end="", flush=True)
            return code
        print("try %d of %d stopped after %ds: %s" % (k, tries, limit, cause(out, cwd)), flush=True)
        if k < tries:
            time.sleep(gap)
    print("GAVE UP: %s didn't finish in %d tries." % (" ".join(args[:2]), tries), flush=True)
    return 124


def main(argv):
    if argv[:1] == ["sync"]:
        stay_awake()
        try:
            return sync()
        except (RuntimeError, OSError) as e:
            print("SYNC FAILED: %s" % e)
            return 1
    if argv[:1] == ["ready"]:
        return ready()
    if argv[:1] == ["run"] and len(argv) > 1:
        return run(argv[1:], HERE)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
