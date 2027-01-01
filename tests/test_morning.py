"""The daily email's runner: time limit, retries, its own checkout, and the weekly files main lacks."""
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "morning.py"


def load(path=SRC):
    spec = importlib.util.spec_from_file_location("morning", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


m = load()


def test_a_hung_command_is_stopped_at_the_limit_even_if_it_ignores_a_polite_stop(tmp_path):
    t = time.monotonic()
    code, out = m.bounded([sys.executable, "-c", "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
                           "print('started',flush=True);time.sleep(60)"], tmp_path, 2)
    assert code is None and "started" in out and time.monotonic() - t < 10


def test_only_a_timeout_is_retried_and_the_cause_is_named(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(m, "cause", lambda out, cwd: "CAUSE")
    answers = [(None, ""), (0, "send: true\n")]
    monkeypatch.setattr(m, "bounded", lambda *a: calls.append(a) or answers[len(calls) - 1])
    assert m.run(["daily", "compose"], tmp_path, gap=0) == 0 and len(calls) == 2
    assert "try 1 of 3 stopped" in (o := capsys.readouterr().out) and "CAUSE" in o and "send: true" in o
    calls.clear(); answers[:] = [(1, "boom\n")]
    assert m.run(["daily", "compose"], tmp_path, gap=0) == 1 and len(calls) == 1      # a real error isn't retried
    calls.clear(); answers[:] = [(None, "")] * 3
    assert m.run(["daily", "compose"], tmp_path, gap=0) == 124 and "GAVE UP" in capsys.readouterr().out


def test_no_internet_is_waited_out_and_never_forever(tmp_path, monkeypatch, capsys):
    calls = []
    answers = [(m.OFFLINE, "OFFLINE\n")] * 4 + [(0, "send: true\n")]
    monkeypatch.setattr(m, "bounded", lambda *a: calls.append(a) or answers[min(len(calls), len(answers)) - 1])
    assert m.run(["daily", "compose"], tmp_path, gap=0, wait=0) == 0 and len(calls) == 5   # more looks than TRIES
    assert "note: waited for the internet" in (o := capsys.readouterr().out) and "send: true" in o
    calls.clear(); answers[:] = [(m.OFFLINE, "OFFLINE\n")]
    assert m.run(["daily", "compose"], tmp_path, gap=0, wait=0) == m.OFFLINE and len(calls) == m.WAITS + 1
    assert "GAVE UP: no internet" in capsys.readouterr().out


def test_the_cause_tells_a_stuck_mac_from_a_slow_command(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "bounded", lambda *a: (None, ""))
    assert "Restarting the Mac" in m.cause("", tmp_path)
    monkeypatch.setattr(m, "bounded", lambda *a: (0, "uv 1"))
    assert "waiting on arXiv" in m.cause("x\nwaiting on arXiv\n", tmp_path)


def sh(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A project cloned from an origin whose main has steps for the 14th, but not the runner."""
    origin, root = tmp_path / "origin.git", tmp_path / "Proj"
    sh(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    sh(tmp_path, "clone", "-q", str(origin), str(root))
    sh(root, "checkout", "-q", "-B", "main")
    (root / "data" / "steps").mkdir(parents=True)
    (root / "data" / "steps" / "2026-12-14.json").write_text("{}")
    (root / "data" / "Picks.csv").write_text("date,topic\n2026-12-14,a\n")
    (root / ".gitignore").write_text("data/cache/\ndata/private/\nsite/\n")
    sh(root, "add", "-A"); sh(root, "commit", "-qm", "one"); sh(root, "push", "-q", "origin", "main")
    (root / "scripts").mkdir()
    (root / "scripts" / "morning.py").write_text(SRC.read_text())
    return root


def test_the_checkout_follows_main_but_keeps_unmerged_weekly_files(repo, capsys):
    monday = repo / "data" / "steps" / "2026-12-21.json"
    monday.write_text(json.dumps({"pick": "p"}))
    (repo / "data" / "Picks.csv").write_text("date,topic\n2026-12-14,a\n2026-12-21,b\n")
    work = repo.parent / "Proj-daily"
    assert load(repo / "scripts" / "morning.py").sync() == 0
    assert "main doesn't have the runner yet" in capsys.readouterr().out and (work / "scripts" / "morning.py").exists()
    assert (work / "data" / "steps" / monday.name).exists() and "2026-12-21,b" in (work / "data" / "Picks.csv").read_text()
    assert (work / "site").resolve() == (repo / "site").resolve()

    # The runner merges; the project then switches to a branch without Monday's files. The step survives.
    sh(repo, "add", "scripts"); sh(repo, "commit", "-qm", "runner"); sh(repo, "push", "-q", "origin", "main")
    monday.unlink(); sh(repo, "checkout", "-q", "--", "data/Picks.csv"); sh(repo, "switch", "-qc", "other")
    (work / "data" / "steps" / "2026-12-14.json").write_text("stray edit")
    assert load(work / "scripts" / "morning.py").sync() == 0
    assert sh(work, "rev-parse", "HEAD") == sh(repo, "rev-parse", "origin/main")
    assert json.loads((work / "data" / "steps" / monday.name).read_text()) == {"pick": "p"}
    assert "2026-12-21,b" in (work / "data" / "Picks.csv").read_text()
    assert (work / "data" / "steps" / "2026-12-14.json").read_text() == "{}"
    assert sh(repo, "branch", "--show-current") == "other"                    # the project itself isn't touched


def test_a_sync_first_asks_the_mac_to_stay_awake_and_never_fails_over_it(repo, monkeypatch, capsys):
    m = load(repo / "scripts" / "morning.py")
    asked, order = [], []
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd, **kw: asked.append((cmd, kw)))
    monkeypatch.setattr(m, "bounded", lambda *a: (0, "Now drawing from 'Battery Power'"))
    m.stay_awake()
    cmd, kw = asked[0]
    assert cmd == ["/usr/bin/caffeinate", "-s", "-t", str(m.AWAKE)] and kw["start_new_session"]      # ends by itself, outlives the sync
    assert "on battery" in capsys.readouterr().out
    monkeypatch.setattr(m, "bounded", lambda *a: (0, "Now drawing from 'AC Power'"))
    m.stay_awake()
    assert capsys.readouterr().out == ""
    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(m.subprocess, "Popen", missing)
    m.stay_awake()
    monkeypatch.setattr(m, "stay_awake", lambda: order.append("awake"))
    monkeypatch.setattr(m, "sync", lambda: order.append("sync") or 0)
    assert m.main(["sync"]) == 0 and order == ["awake", "sync"]


def test_a_checkout_someone_put_on_a_branch_is_left_alone(repo, capsys, monkeypatch):
    run = load(repo / "scripts" / "morning.py")
    monkeypatch.setattr(run, "stay_awake", lambda: None)
    assert run.main(["sync"]) == 0
    sh(repo.parent / "Proj-daily", "switch", "-qc", "mine")
    assert run.main(["sync"]) == 1 and "is on a branch" in capsys.readouterr().out


def test_the_evening_check_warns_only_when_the_morning_is_at_risk(monkeypatch, capsys):
    batt = lambda src, pct, state: f"Now drawing from '{src}'\n -InternalBattery-0 (id=1)\t{pct}%; {state}; present: true"
    ps = ("  PID  PPID  %CPU COMM\n 10 1 540.1 /Library/Developer/CoreSimulator/Volumes/x/mediaanalysisd\n 11 1 90.0 /Applications/Spark Forge.app/Contents/MacOS/Forge\n"
          " 12 11 70.0 /Applications/Spark Forge.app/Contents/MacOS/Helper\n 13 1 3.0 /usr/bin/zsh")
    now = {"batt": "", "load": 1.0}
    sent = []
    def bounded(cmd, cwd, limit):
        if "osascript" in cmd[0]:
            sent.append(cmd[-1])
        return 0, now["batt"] if "pmset" in cmd[0] else "" if "ioreg" in cmd[0] else ps
    monkeypatch.setattr(m, "bounded", bounded)
    monkeypatch.setattr(m.os, "getloadavg", lambda: (0, now["load"], 0))
    monkeypatch.setattr(m.os, "cpu_count", lambda: 16)
    for fine in (batt("AC Power", 4, "charging; 2:10 remaining"), batt("AC Power", 60, "charging; 9:49 remaining"), batt("AC Power", 30, "charging; (no estimate)"), batt("AC Power", 80, "AC attached"), batt("AC Power", 100, "charged"), "Now drawing from 'AC Power'"):
        now["batt"] = fine
        assert m.main(["ready"]) == 0 and capsys.readouterr().out == "READY\n" and not sent, fine
    now["batt"] = batt("AC Power", 5, "AC attached")
    m.main(["ready"])
    assert "plugged in but not charging (5%)" in sent[-1] and "overloaded" not in sent[-1]
    for slow, says in ((batt("AC Power", 5, "charging; 13:05 remaining"), "at 5% and charging slowly (13 hours to full)"), (batt("AC Power", 5, "charging; (no estimate)"), "at 5% and charging slowly.")):
        now["batt"] = slow
        m.main(["ready"])
        assert says in sent.pop()
    now["batt"] = batt("Battery Power", 90, "discharging")
    m.main(["ready"])
    assert "on battery (90%)" in sent[-1]
    now.update(batt=batt("AC Power", 60, "charging"), load=192.0)
    m.main(["ready"])
    assert sent[-1].startswith("The Mac is overloaded, mostly by the iOS Simulator and Spark Forge.") and "tomorrow's email may not come" in sent[-1]
    assert "NOT READY: " + sent[-1] in capsys.readouterr().out and len(sent) == 3


def test_an_overload_from_claude_sessions_never_tells_you_to_quit_claude(monkeypatch):
    ps = ("  PID  PPID  %CPU COMM\n 20 1 30.0 /Applications/Claude.app/Contents/MacOS/Claude\n"
          " 21 20 5.0 /Users/x/claude-code/2.1/claude.app/Contents/MacOS/claude\n 22 21 0.0 /bin/zsh\n"
          " 23 22 200.0 /opt/Python.framework/Python.app/Contents/MacOS/Python\n 24 23 90.0 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
          " 25 20 60.0 (git)\n 30 1 80.0 /Applications/Ollama.app/Contents/Resources/llama-server\n 41 42 1.0 a\n 42 41 1.0 b")       # a loop of parents ends
    assert m.busiest(ps) == ["Claude sessions", "Ollama"]
    sent = []
    monkeypatch.setattr(m, "bounded", lambda cmd, *a: (0, sent.append(cmd[-1]) or "" if "osascript" in cmd[0] else "" if "pmset" in cmd[0] else ps))
    monkeypatch.setattr(m.os, "getloadavg", lambda: (0, 192.0, 0))
    monkeypatch.setattr(m.os, "cpu_count", lambda: 16)
    m.main(["ready"])
    assert "mostly by Claude sessions and Ollama. Stop the sessions you don't need, but keep the Claude app open." in sent[0] and "Quit" not in sent[0]


def test_a_charger_too_weak_for_the_load_is_named(monkeypatch):
    def io(flow, watts='"AdapterDetails" = {"Watts"=60,"Current"=3000}'):
        return f'      "AppleRawCurrentCapacity" = 1300\n      "AppleRawMaxCapacity" = 6300\n      "Amperage" = {flow % 2 ** 64}\n      {watts}\n'
    says = lambda pct, real, state="charging; (no estimate)": m.power(f"Now drawing from 'AC Power'\n -InternalBattery-0\t{pct}%; {state}", m.battery(real))
    assert m.battery(io(-240)) == {"hours": None, "watts": 60} and m.battery(io(2500))["hours"] == 2.0 and m.battery("") == {}
    assert says(21, io(-240)) == "The Mac is plugged in but its battery is not filling (21%). The 60 W charger can't keep up: use a stronger one or stop what you don't need."
    assert "barely filling (21%)" in says(21, io(100)) and says(21, io(-240, "")).endswith("Try another outlet, cable or charger.")
    assert says(21, io(2500), "AC attached; not charging") == ""                          # it is filling, whatever pmset says
    assert says(80, io(-240)) == ""                                                       # plenty for the night
    assert "not charging (21%)" in says(21, "", "AC attached; not charging")              # unreadable: as before
