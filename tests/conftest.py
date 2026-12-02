import pytest

from bleedingedge import daily, feedback, site


@pytest.fixture(autouse=True)
def _no_real_private_files(tmp_path, monkeypatch):
    """Tests never read your votes in data/private/ or the real fragment list."""
    monkeypatch.setattr(feedback, "FEEDBACK", tmp_path / "private" / "Feedback.csv")
    monkeypatch.setattr(daily, "FRAGMENTS", tmp_path / "Fragments.csv")
    monkeypatch.setattr(daily, "DAYS", tmp_path / "days")       # nor the saved days of real emails
    monkeypatch.setattr(site, "DAYS", tmp_path / "days")
