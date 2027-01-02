import pytest

from bleedingedge import brief, career, daily, feedback, jobs, latest, moves, site, stack, tips, usage


@pytest.fixture(autouse=True)
def _no_real_private_files(tmp_path, monkeypatch):
    """Tests never read your votes in data/private/ or the real fragment list."""
    monkeypatch.setattr(feedback, "FEEDBACK", tmp_path / "private" / "Feedback.csv")
    monkeypatch.setattr(feedback, "DONE", tmp_path / "private" / "MovesDone.csv")
    monkeypatch.setattr(feedback, "STEPS", tmp_path / "steps")
    monkeypatch.setattr(career, "BOARD", tmp_path / "private" / "Board.json")
    monkeypatch.setattr(career, "SHOWN", tmp_path / "private" / "CareerShown.json")
    monkeypatch.setattr(jobs, "PREFS", tmp_path / "private" / "JobPrefs.json")
    monkeypatch.setattr(stack, "OUT", tmp_path / "private" / "Tools.json")
    monkeypatch.setattr(stack, "FOLDER", tmp_path / "projects")   # nor look through your real projects
    monkeypatch.setattr(daily, "FRAGMENTS", tmp_path / "Fragments.csv")
    monkeypatch.setattr(daily, "DAYS", tmp_path / "days")       # nor the saved days of real emails
    monkeypatch.setattr(site, "DAYS", tmp_path / "days")
    monkeypatch.setattr(latest, "FIRST_SEEN", tmp_path / "first_seen.json")   # nor the real feed state
    monkeypatch.setattr(latest, "POOL", tmp_path / "latest")
    monkeypatch.setattr(moves, "LEDGER", tmp_path / "Moves.csv")
    monkeypatch.setattr(moves, "MOVES", tmp_path / "moves")
    monkeypatch.setattr(tips, "LEDGER", tmp_path / "ClaudeTips.csv")
    monkeypatch.setattr(tips, "TIPS", tmp_path / "tips")
    monkeypatch.setattr(tips, "DRAFTS", tmp_path / "private" / "tips")
    monkeypatch.setattr(usage, "OUT", tmp_path / "private" / "ClaudeUsage.json")   # nor your real usage counts
    monkeypatch.setattr(usage, "HOME", tmp_path / "claude-home")
    monkeypatch.setattr(brief, "online", lambda: True)          # nor whether this Mac is online right now
    monkeypatch.setattr(brief, "wait_online", lambda log: None)
    monkeypatch.setattr(latest, "wait_online", lambda log: None)
