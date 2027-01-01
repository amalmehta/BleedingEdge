"""The daily email's memory on GitHub: packed and encrypted, found again, and brought home to the Mac."""
import importlib.util
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "relay.py"
spec = importlib.util.spec_from_file_location("relay", SRC)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

DAY = "2027-01-05"


def put(root, path, value):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(value if isinstance(value, str) else json.dumps(value))


def zipped(blob):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("state.enc", blob)
    return out.getvalue()


def github(artifacts):
    """A stand-in for `gh api`: the artifact list, newest first, and each one's download."""
    def api(root, path, limit=120):
        if "/zip" in path:
            return zipped(artifacts[int(path.split("/")[-2])]["blob"])
        return json.dumps({"artifacts": [{"id": i, "expired": a.get("expired", False), "created_at": a.get("at", DAY) + "T14:20:00Z",
                                          "workflow_run": {"head_branch": a.get("branch", "main")}}
                                         for i, a in enumerate(artifacts)]}).encode()
    return api


@pytest.fixture(autouse=True)
def _a_repo_and_a_day(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/radar")
    monkeypatch.delenv(r.KEY, raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(r, "today", lambda: DAY)


def sent(root, day=DAY, days=20):
    put(root, r.SEEN, ["2701.00001"])
    put(root, r.THREAD, {"date": day, "question": "q"})
    put(root, r.FIRST_SEEN, {"Lab": {"u": day}})
    for k in range(days):
        put(root, "%s/2026-12-%02d.json" % (r.DAYS, k + 1), {"date": k})
    put(root, "%s/%s.json" % (r.DAYS, day), {"date": day})


def test_the_memory_opens_only_with_its_key_and_holds_only_the_last_days(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    sent(a)
    put(a, "data/private/Feedback.csv", "your words")
    put(a, "site/email.json", {"html": "the private page's link"})
    blob = r.pack(a, "right key")
    assert b"2701.00001" not in blob and b"Lab" not in blob
    assert not r.unpack(blob, "wrong key", b) and not b.exists()
    assert r.unpack(blob, "right key", b)
    assert json.loads((b / r.SEEN).read_text()) == ["2701.00001"] and json.loads((b / r.THREAD).read_text())["date"] == DAY
    assert len(list((b / r.DAYS).glob("*.json"))) == r.KEEP_DAYS and (b / r.DAYS / (DAY + ".json")).exists()
    assert not (b / "data/private").exists() and not (b / "site").exists()        # never your votes, never the email


def test_an_archive_with_any_other_file_in_it_is_refused(tmp_path, monkeypatch):
    plain = io.BytesIO()
    with tarfile.open(fileobj=plain, mode="w:gz") as tar:
        for name in (r.SEEN, "../outside.txt"):
            info = tarfile.TarInfo(name)
            info.size = 2
            tar.addfile(info, io.BytesIO(b"[]"))
    monkeypatch.setenv(r.KEY, "k")
    blob = subprocess.run([r.OPENSSL, *r.CIPHER, "-salt"], input=plain.getvalue(), stdout=subprocess.PIPE, check=True).stdout
    assert not r.unpack(blob, "k", tmp_path / "to")
    assert not (tmp_path / "outside.txt").exists() and not (tmp_path / "to").exists()


def test_the_newest_memory_from_main_that_opens_is_the_one_used(tmp_path):
    old, new, to = tmp_path / "old", tmp_path / "new", tmp_path / "to"
    sent(old, "2027-01-04", days=0)
    sent(new, DAY, days=0)
    api = github([{"blob": b"not ours", "branch": "someones-pull-request"},
                  {"blob": r.pack(new, "another key")},
                  {"blob": r.pack(new, "k"), "expired": True},
                  {"blob": r.pack(old, "k"), "at": "2027-01-04"}])
    assert r.stored(tmp_path, "k", to, api) == "2027-01-04"
    assert json.loads((to / r.THREAD).read_text())["date"] == "2027-01-04"
    assert r.stored(tmp_path, "k", tmp_path / "none", github([])) == ""


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def runner(tmp_path):
    """A runner's checkout of main, with Monday's brief still on its own branch on GitHub."""
    hub, seed, run = tmp_path / "hub.git", tmp_path / "seed", tmp_path / "runner"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    git(tmp_path, "clone", "-q", str(hub), str(seed))
    put(seed, ".gitignore", "data/cache/\nsite/\n")
    put(seed, "data/Picks.csv", "date,topic\n2026-12-28,old\n")
    git(seed, "add", "-A"); git(seed, "commit", "-qm", "main"); git(seed, "push", "-q", "origin", "HEAD:main")
    git(seed, "checkout", "-qb", "amal/brief")
    put(seed, "data/steps/2027-01-04.json", {"pick": "x"})
    put(seed, "data/Picks.csv", "date,topic\n2026-12-28,old\n2027-01-04,new\n")
    git(seed, "add", "-A"); git(seed, "commit", "-qm", "brief"); git(seed, "push", "-q", "origin", "amal/brief")
    git(tmp_path, "clone", "-q", str(hub), str(run))
    return run


def test_a_morning_starts_from_yesterdays_memory_and_mondays_unmerged_files(runner, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(r.KEY, "k")
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert r.restore(runner, github([])) == 0                                   # the very first morning
    said = capsys.readouterr().out
    assert "none yet" in said and said.strip().endswith("READY") and out.read_text() == "sent=no\n"
    assert (runner / "data/steps/2027-01-04.json").exists() and "new" in (runner / "data/Picks.csv").read_text()

    yesterday = tmp_path / "y"
    sent(yesterday, "2027-01-04", days=0)
    assert r.restore(runner, github([{"blob": r.pack(yesterday, "k"), "at": "2027-01-04"}])) == 0
    assert "last email 2027-01-04" in (said := capsys.readouterr().out) and said.strip().endswith("READY")
    assert json.loads((runner / r.SEEN).read_text()) == ["2701.00001"]

    # Before any run has stored one, the memory the Mac put in the repo's secrets is used: without its days.
    monkeypatch.setenv(r.SEED, __import__("base64").b64encode(r.pack(yesterday, "k", keep=0)).decode())
    (runner / r.SEEN).unlink(); (runner / r.THREAD).unlink()
    assert r.restore(runner, github([])) == 0 and "last email 2027-01-04" in capsys.readouterr().out
    assert json.loads((runner / r.SEEN).read_text()) == ["2701.00001"]
    monkeypatch.delenv(r.SEED)

    sent(runner, DAY, days=0)                                                    # the run sends and `daily sent` writes
    assert r.keep(runner, str(tmp_path / "state.enc")) == 0
    out.write_text("")
    assert r.restore(runner, github([{"blob": (tmp_path / "state.enc").read_bytes()}])) == 0      # the morning's second run
    assert capsys.readouterr().out.strip().endswith("ALREADY SENT: today's email went out in an earlier run")
    assert out.read_text() == "sent=yes\n"


def test_without_the_key_a_morning_stops_rather_than_send_everything_again(runner, capsys):
    assert r.main(["restore"]) == 1 and r.KEY in capsys.readouterr().out


def test_the_mac_adds_githubs_memory_to_its_own_and_loses_nothing(tmp_path, capsys):
    cloud, mac = tmp_path / "cloud", tmp_path / "mac"
    sent(cloud, DAY, days=0)
    put(mac, ".env", "OTHER=1\n%s = k\n" % r.KEY)
    put(mac, r.SEEN, ["2612.00009"])
    put(mac, r.THREAD, {"date": "2027-01-04", "question": "older"})
    put(mac, r.FIRST_SEEN, {"Lab": {"u": "before", "v": "2026-12-30"}})
    put(mac, "%s/2026-11-30.json" % r.DAYS, {"date": "kept"})
    assert r.home(mac, mac, github([{"blob": r.pack(cloud, "k")}])) == 0
    assert "brought home from GitHub: " + DAY in capsys.readouterr().out
    assert json.loads((mac / r.SEEN).read_text()) == ["2612.00009", "2701.00001"]
    assert json.loads((mac / r.THREAD).read_text())["question"] == "q"
    assert json.loads((mac / r.FIRST_SEEN).read_text()) == {"Lab": {"u": "before", "v": "2026-12-30"}}
    assert (mac / r.DAYS / "2026-11-30.json").exists() and (mac / r.DAYS / (DAY + ".json")).exists()
    # An older memory never takes the Mac back, and a Mac without the key only says so.
    put(mac, r.THREAD, {"date": "2027-01-09", "question": "the Mac sent this one"})
    r.home(mac, mac, github([{"blob": r.pack(cloud, "k")}]))
    assert json.loads((mac / r.THREAD).read_text())["date"] == "2027-01-09"
    (mac / ".env").unlink()
    assert r.home(mac, mac, github([])) == 0 and "no " + r.KEY in capsys.readouterr().out
