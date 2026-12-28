import pytest

from bleedingedge import brief, daily, feedback, latest, moves, site


@pytest.fixture(autouse=True)
def _no_real_private_files(tmp_path, monkeypatch):
    """Tests never read your votes in data/private/ or the real fragment list."""
    monkeypatch.setattr(feedback, "FEEDBACK", tmp_path / "private" / "Feedback.csv")
    monkeypatch.setattr(feedback, "DONE", tmp_path / "private" / "MovesDone.csv")
    monkeypatch.setattr(feedback, "STEPS", tmp_path / "steps")
    monkeypatch.setattr(daily, "FRAGMENTS", tmp_path / "Fragments.csv")
    monkeypatch.setattr(daily, "DAYS", tmp_path / "days")       # nor the saved days of real emails
    monkeypatch.setattr(site, "DAYS", tmp_path / "days")
    monkeypatch.setattr(latest, "FIRST_SEEN", tmp_path / "first_seen.json")   # nor the real feed state
    monkeypatch.setattr(latest, "POOL", tmp_path / "latest")
    monkeypatch.setattr(moves, "LEDGER", tmp_path / "Moves.csv")
    monkeypatch.setattr(moves, "MOVES", tmp_path / "moves")
    monkeypatch.setattr(brief, "online", lambda: True)          # nor whether this Mac is online right now
    monkeypatch.setattr(brief, "wait_online", lambda log: None)
    monkeypatch.setattr(latest, "wait_online", lambda log: None)
