"""The daily email's memory, for a morning that runs on GitHub (.github/workflows/daily.yml).

    python3 scripts/relay.py restore     # GitHub, first: what was sent before, and Monday's unmerged files
    python3 scripts/relay.py keep FILE   # GitHub, last: the memory, encrypted, for the workflow to store
    python3 scripts/relay.py home DIR    # the Mac: bring the memory into the project at DIR
    python3 scripts/relay.py seed DIR    # the Mac, once: print DIR's memory for the DAILY_STATE_SEED secret

Why (2027-01-01): the email came from a task on the Mac, so it waited for the Mac to be awake, online, plugged in
and not overloaded, with the Claude app open; that morning it left at 10:29 instead of 6:37. GitHub's runners need
none of that and can reach every source. Two other designs were tried the same day and dropped: a cloud Claude
task can't reach arXiv or the feeds, and can't write to this repo; and handing it the fetched pages on a branch
was refused by GitHub's secret scanner, since web pages carry other people's keys.

A runner starts empty, so the memory has to live somewhere: ids already emailed, the last email's open question,
the last 14 sent days (the Today page is built from them) and when each site page was first seen. The repo is
public, and so is anything a workflow stores, to anyone signed in to GitHub. So the memory is stored as a
workflow artifact named "daily-state", encrypted with a key that only the repo's secrets and the Mac's .env hold
(DAILY_STATE_KEY). Losing the key or the artifact costs one morning in which everything counts as new.
The first morning has no artifact yet, so it starts from the Mac's memory instead, put in the secret
DAILY_STATE_SEED with `seed` (without the sent days, which only the Mac's page needs and a secret can't hold).
Votes and anything else in data/private never leave the Mac.

Standard library only, and it runs on Apple's /usr/bin/python3 (3.9), like scripts/morning.py.
"""
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "scripts"))
import morning  # noqa: E402  (its git call, time limit and the list of Monday's files)

NAME = "daily-state"
KEY = "DAILY_STATE_KEY"
SEED = "DAILY_STATE_SEED"
SEEN = "data/cache/daily/seen.json"
THREAD = "data/cache/daily/thread.json"
DAYS = "data/cache/daily/days"
FIRST_SEEN = "data/cache/latest/first_seen.json"
KEEP_DAYS = 14               # the Today page steps back this far (bleedingedge/site.py)
RECENT = 10                  # days: a branch older than this can't hold this week's files
LOOK = 20                    # newest artifacts to look through for one that is ours and opens
ZONE = "America/Los_Angeles"
# A scheduled task on the Mac starts with a short PATH, so look where gh usually is.
GH = shutil.which("gh") or next((p for p in (str(Path.home() / ".local/bin/gh"), "/opt/homebrew/bin/gh", "/usr/local/bin/gh")
                                 if Path(p).exists()), "gh")
OPENSSL = "/usr/bin/openssl" if Path("/usr/bin/openssl").exists() else "openssl"
CIPHER = ["enc", "-aes-256-cbc", "-pbkdf2", "-md", "sha256", "-iter", "100000", "-pass", "env:" + KEY]


def today():
    """The email's day: the Pacific date, wherever this runs."""
    out = subprocess.run(["date", "+%Y-%m-%d"], env=dict(os.environ, TZ=ZONE), stdout=subprocess.PIPE, check=True)
    return out.stdout.decode().strip()


def key(project=None):
    """The key, from the environment (GitHub's secret) or the project's .env (the Mac). "" if there is none."""
    if os.environ.get(KEY):
        return os.environ[KEY]
    try:
        for line in (Path(project or HERE) / ".env").read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == KEY:
                return v.strip()
    except OSError:
        pass
    return ""


def repo(root):
    """owner/name, from GitHub's own variable or the checkout's remote."""
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", morning.git(root, "remote", "get-url", "origin"))
    if not m:
        raise RuntimeError("origin isn't a GitHub repository")
    return m[1]


def gh(root, *args, limit=120):
    """`gh api`'s output as bytes. It signs in with GH_TOKEN on a runner and as you on the Mac."""
    with tempfile.TemporaryFile() as out:
        p = subprocess.run([GH, "api", *args], cwd=str(root), stdin=subprocess.DEVNULL, stdout=out,
                           stderr=subprocess.PIPE, timeout=limit)
        if p.returncode != 0:
            raise RuntimeError("gh api %s: %s" % (args[0], p.stderr.decode("utf-8", "replace").strip()[:200]))
        out.seek(0)
        return out.read()


def pack(root, secret, keep=KEEP_DAYS):
    """The memory as encrypted bytes."""
    days = sorted((root / DAYS).glob("20*.json"))[-keep:] if keep and (root / DAYS).exists() else []
    plain = io.BytesIO()
    with tarfile.open(fileobj=plain, mode="w:gz") as tar:
        for p in [root / SEEN, root / THREAD, root / FIRST_SEEN, *days]:
            if p.exists():
                tar.add(str(p), arcname=str(p.relative_to(root)))
    return subprocess.run([OPENSSL, *CIPHER, "-salt"], input=plain.getvalue(), stdout=subprocess.PIPE, check=True,
                          env=dict(os.environ, **{KEY: secret}), timeout=60).stdout


def unpack(blob, secret, to):
    """Write the memory's files under `to`. False if the key doesn't open it or it isn't ours."""
    p = subprocess.run([OPENSSL, *CIPHER, "-d"], input=blob, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       env=dict(os.environ, **{KEY: secret}), timeout=60)
    if p.returncode != 0:
        return False
    try:
        with tarfile.open(fileobj=io.BytesIO(p.stdout), mode="r:gz") as tar:
            names = tar.getnames()
            # Only the memory's own files, whatever the archive says: nothing above `to`, nothing else in it.
            if any(n not in (SEEN, THREAD, FIRST_SEEN) and not re.fullmatch(re.escape(DAYS) + r"/20[\d-]+\.json", n) for n in names):
                return False
            for n in names:
                (Path(to) / n).parent.mkdir(parents=True, exist_ok=True)
                (Path(to) / n).write_bytes(tar.extractfile(n).read())
    except (tarfile.TarError, OSError, EOFError, AttributeError):
        return False
    return True


def stored(root, secret, to, api=gh):
    """Fetch the newest stored memory into `to`. Returns the day it was stored, or "" if there is none that
    opens. Only artifacts from runs on main count: a pull request's workflow could store one by the same name."""
    listed = json.loads(api(root, "repos/%s/actions/artifacts?name=%s&per_page=%d" % (repo(root), NAME, LOOK)))
    for a in listed.get("artifacts", []):
        if a.get("expired") or (a.get("workflow_run") or {}).get("head_branch") != "main":
            continue
        with zipfile.ZipFile(io.BytesIO(api(root, "repos/%s/actions/artifacts/%d/zip" % (repo(root), a["id"])))) as z:
            blob = z.read(z.namelist()[0])
        if unpack(blob, secret, to):
            return a.get("created_at", "")[:10] or "unknown"
    return ""


def unmerged(root):
    """Monday's files reach main when the brief's pull request merges. Until then they're on its branch, so
    take from every recent branch what this checkout lacks (morning.carry: never overwrites a file, and a
    table only with a newer one)."""
    now, laid = datetime.now().timestamp(), []
    refs = morning.git(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname) %(committerdate:unix)",
                       "refs/remotes/origin")
    want = (*morning.KEPT_DIRS, *morning.KEPT_TABLES)
    for line in refs.splitlines():
        ref, _, when = line.rpartition(" ")
        if ref.endswith(("/main", "/HEAD")) or now - float(when or 0) > RECENT * 86400:
            continue
        have = [p for p in want if morning.bounded([morning.GIT, "cat-file", "-e", "%s:%s" % (ref, p)], root, 30)[0] == 0]
        if not have:
            continue
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as tar:
            subprocess.run([morning.GIT, "archive", "--format=tar", ref, *have], cwd=str(root), stdout=tar, check=True, timeout=120)
            tar.seek(0)
            subprocess.run(["tar", "-xf", "-", "-C", tmp], stdin=tar, check=True, timeout=120)
            laid += morning.carry(Path(tmp), root)
    return laid


def last_email(root):
    try:
        return json.loads((root / THREAD).read_text()).get("date") or ""
    except (OSError, ValueError, AttributeError):
        return ""


def restore(root, api=gh):
    """Its last line is ALREADY SENT or READY; on a runner the same goes to the workflow as `sent`."""
    secret = key()
    if not secret:
        raise RuntimeError("%s isn't set, so the memory can't be read: add it to the repo's secrets" % KEY)
    when = stored(root, secret, root, api)
    if not when and os.environ.get(SEED) and unpack(base64.b64decode(os.environ[SEED]), secret, root):
        when = "on the Mac, before the first run here"
    print("memory: %s" % ("stored %s, last email %s" % (when, last_email(root) or "unknown") if when
                          else "none yet, so everything counts as new"))
    print("Monday's files main lacks: %s" % (", ".join(unmerged(root)) or "none"))
    sent = last_email(root) == today()
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write("sent=%s\n" % ("yes" if sent else "no"))
    print("ALREADY SENT: today's email went out in an earlier run" if sent else "READY")
    return 0


def keep(root, path):
    secret = key()
    if not secret:
        raise RuntimeError("%s isn't set" % KEY)
    Path(path).write_bytes(pack(root, secret))
    print("packed the memory (last email %s)" % (last_email(root) or "unknown"))
    return 0


def merged(mine, theirs):
    """first_seen.json, per source and URL: the earlier day wins, and "before" is earlier than any day."""
    out = {s: dict(urls) for s, urls in mine.items()}
    for source, urls in theirs.items():
        known = out.setdefault(source, {})
        for u, day in urls.items():
            known[u] = min(known.get(u, day), day, key=lambda d: "" if d == "before" else d)
    return out


def home(root, project, api=gh):
    """The Mac's copy of the memory: the Today page is built from it, the Monday brief reads first_seen, and the
    Mac's own daily task sends nothing once it shows today's email went out. Adds, never removes: ids are joined,
    a day's file is copied when the Mac lacks it or GitHub's differs, and the later email's open question wins."""
    secret = key(project)
    if not secret:
        print("note: no %s in %s/.env, so GitHub's memory of what was sent wasn't read" % (KEY, project))
        return 0
    def read(base, path, default):
        try:
            return json.loads((Path(base) / path).read_text())
        except (OSError, ValueError):
            return default
    def write(path, value, **how):
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_text(json.dumps(value, **how))
    with tempfile.TemporaryDirectory() as tmp:
        if not stored(root, secret, tmp, api):
            print("note: GitHub has no stored memory that this Mac's key opens")
            return 0
        write(SEEN, sorted(set(read(project, SEEN, [])) | set(read(tmp, SEEN, []))))
        theirs = read(tmp, THREAD, {})
        if (theirs.get("date") or "") > (read(project, THREAD, {}).get("date") or ""):
            write(THREAD, theirs)
        first = read(tmp, FIRST_SEEN, None)
        if first:
            write(FIRST_SEEN, merged(read(project, FIRST_SEEN, {}), first), indent=0, sort_keys=True)
        new = []
        for f in sorted((Path(tmp) / DAYS).glob("20*.json")):
            to = project / DAYS / f.name
            if not to.exists() or to.read_bytes() != f.read_bytes():
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(f.read_bytes())
                new.append(f.stem)
    print("brought home from GitHub: %s; last email %s" % (", ".join(new) or "no new days", theirs.get("date") or "unknown"))
    return 0


def main(argv):
    try:
        if argv == ["restore"]:
            return restore(HERE)
        if argv[:1] == ["keep"] and len(argv) == 2:
            return keep(HERE, argv[1])
        if argv[:1] == ["home"] and len(argv) == 2:
            return home(HERE, Path(argv[1]))
        if argv[:1] == ["seed"] and len(argv) == 2 and key(argv[1]):
            print(base64.b64encode(pack(Path(argv[1]), key(argv[1]), keep=0)).decode())
            return 0
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as e:   # binascii.Error is a ValueError
        print("RELAY FAILED: %s" % e)
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
