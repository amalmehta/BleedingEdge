"""The hand-off from GitHub to the cloud task: the day's build, what was sent, and the Mac's copy."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "relay.py"
spec = importlib.util.spec_from_file_location("relay", SRC)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

DAY = "2027-01-05"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def put(root, path, value):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(value if isinstance(value, str) else json.dumps(value))


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """GitHub (a bare repo) with a main branch, and a clone for each machine: the runner, the cloud and the Mac."""
    hub = tmp_path / "hub.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(hub), str(seed))
    put(seed, ".gitignore", "data/cache/\nsite/\n")
    put(seed, "data/Picks.csv", "date,topic\n2026-12-28,old\n")
    git(seed, "add", "-A"); git(seed, "commit", "-qm", "main"); git(seed, "push", "-q", "origin", "HEAD:main")
    clones = {}
    for name in ("runner", "cloud", "mac"):
        git(tmp_path, "clone", "-q", str(hub), str(tmp_path / name))
        clones[name] = tmp_path / name
    monkeypatch.setattr(r, "today", lambda: DAY)
    return seed, clones


def test_a_build_reaches_the_cloud_and_what_it_sent_reaches_the_next_build_and_the_mac(repos, capsys):
    seed, c = repos
    # Monday's brief is on its own branch, not merged.
    git(seed, "checkout", "-qb", "amal/brief")
    put(seed, "data/steps/2027-01-04.json", {"pick": "x"})
    put(seed, "data/Picks.csv", "date,topic\n2026-12-28,old\n2027-01-04,new\n")
    git(seed, "add", "-A"); git(seed, "commit", "-qm", "brief"); git(seed, "push", "-q", "origin", "amal/brief")
    run = c["runner"]
    git(run, "fetch", "-q", "origin")
    assert r.restore(run) == 0
    assert "none yet" in capsys.readouterr().out
    assert (run / "data/steps/2027-01-04.json").exists() and "new" in (run / "data/Picks.csv").read_text()
    put(run, "data/cache/example.org/abc.txt", "a fetched page")
    put(run, "data/cache/latest/first_seen.json", {"Lab": {"u": DAY}})
    put(run, r.EMAIL, {"date": DAY, "send": True})
    assert r.pack(run) == 0
    assert git(run, "status", "--porcelain", "--untracked-files=no") == "M data/Picks.csv"    # its own index is untouched

    cloud = c["cloud"]
    assert r.open_(cloud) == 0
    assert capsys.readouterr().out.strip().endswith("READY")
    assert (cloud / "data/cache/example.org/abc.txt").read_text() == "a fetched page"
    assert (cloud / "data/steps/2027-01-04.json").exists() and json.loads((cloud / r.EMAIL).read_text())["send"]
    # The cloud task sends, and `daily sent` writes the memory.
    put(cloud, r.SEEN, ["2701.00001"])
    put(cloud, r.THREAD, {"date": DAY, "question": "q"})
    for k in range(20):
        put(cloud, "%s/2026-12-%02d.json" % (r.DAYS, k + 1), {"date": k})
    put(cloud, "%s/%s.json" % (r.DAYS, DAY), {"date": DAY})
    put(cloud, r.EMAIL, {"date": DAY, "send": True, "html": "the private page's link"})
    assert r.save(cloud) == 0
    assert r.read(cloud, r.fetch(cloud, r.SENT), r.EMAIL) is None                      # the sent email isn't published
    assert r.open_(cloud) == 0 and "ALREADY SENT" in capsys.readouterr().out          # the second run of the morning

    git(run, "clean", "-qfdx"); git(run, "checkout", "-q", ".")                       # tomorrow's runner starts clean
    assert r.restore(run) == 0
    assert "last email " + DAY in capsys.readouterr().out
    assert json.loads((run / r.SEEN).read_text()) == ["2701.00001"]
    assert json.loads((run / r.FIRST_SEEN).read_text()) == {"Lab": {"u": DAY}}
    assert len(list((run / r.DAYS).glob("*.json"))) == r.KEEP_DAYS

    mac = c["mac"]
    put(mac, r.SEEN, ["2612.00009"])
    put(mac, r.THREAD, {"date": "2027-01-04", "question": "older"})
    put(mac, r.FIRST_SEEN, {"Lab": {"u": "before", "v": "2026-12-30"}})
    put(mac, "%s/2026-11-30.json" % r.DAYS, {"date": "kept"})
    assert r.home(mac, mac) == 0
    assert json.loads((mac / r.SEEN).read_text()) == ["2612.00009", "2701.00001"]
    assert json.loads((mac / r.THREAD).read_text())["question"] == "q"
    assert json.loads((mac / r.FIRST_SEEN).read_text()) == {"Lab": {"u": "before", "v": "2026-12-30"}}
    assert (mac / r.DAYS / "2026-11-30.json").exists() and (mac / r.DAYS / (DAY + ".json")).exists()


def test_the_cloud_task_is_told_when_there_is_no_build_for_today(repos, capsys, monkeypatch):
    _, c = repos
    assert r.open_(c["cloud"]) == 3 and "NO BUILD" in capsys.readouterr().out
    run = c["runner"]
    r.restore(run)
    put(run, r.EMAIL, {"date": DAY, "send": False})
    r.pack(run)
    capsys.readouterr()
    monkeypatch.setattr(r, "today", lambda: "2027-01-06")
    assert r.open_(c["cloud"]) == 3 and "STALE: the newest build is for " + DAY in capsys.readouterr().out
    assert not (c["cloud"] / r.EMAIL).exists()                 # yesterday's email is never laid down
    assert r.main(["built"]) in (0, 1)


def test_an_email_for_another_day_is_never_published(repos, capsys):
    _, c = repos
    run = c["runner"]
    r.restore(run)
    put(run, r.EMAIL, {"date": "2027-01-04", "send": True})
    with pytest.raises(RuntimeError):
        r.pack(run)
    assert r.fetch(run, r.BUILD) == ""
