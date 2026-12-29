"""The request that keeps the Mac awake during unattended runs."""
import re
from pathlib import Path

from bleedingedge import awake

SRC = Path(awake.__file__).parent


def test_it_asks_for_a_limited_time_and_never_stops_the_run(monkeypatch):
    asked = []
    monkeypatch.setattr(awake.subprocess, "Popen", lambda cmd, **kw: asked.append((cmd, kw)))
    awake.hold(60)
    cmd, kw = asked[0]
    assert cmd == ["/usr/bin/caffeinate", "-s", "-t", "3600"] and kw["start_new_session"]
    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(awake.subprocess, "Popen", missing)
    awake.hold(60)


def test_only_the_command_line_asks_so_tests_and_imports_never_do():
    for name in ("brief.py", "harness.py"):
        before, after = (SRC / name).read_text().split('if __name__ == "__main__":')
        assert "awake.hold(" not in before and len(re.findall(r"awake\.hold\(", after)) == 1
