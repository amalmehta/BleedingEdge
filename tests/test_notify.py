import csv
from datetime import date

import pytest

from bleedingedge import brief, moves, notify

DAY = date(2026, 11, 2)
WRITTEN = "# Brief\n<!-- pick:start -->\n**Pick.**\n<!-- pick:end -->\n"


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(brief, "BRIEFS", tmp_path / "briefs")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(notify, "OPPORTUNITIES", tmp_path / "Opportunities.csv")
    monkeypatch.setattr(notify, "REVIEW", tmp_path / "TrialReview.md")
    monkeypatch.setattr(notify, "OPPS_ONLY", tmp_path / "briefs" / "opportunities")
    monkeypatch.setattr(moves, "LEDGER", tmp_path / "Moves.csv")
    monkeypatch.setattr(brief, "DATA", tmp_path / "data")
    monkeypatch.setattr(notify, "FEED", tmp_path / "latest")
    monkeypatch.setattr(notify, "MOVES", tmp_path / "moves")
    monkeypatch.setattr(notify, "STEPS", tmp_path / "steps")
    (tmp_path / "briefs").mkdir()
    (tmp_path / "Picks.csv").write_text("date,topic,first_step\n2026-10-27,robot foundation,https://x\n")
    (tmp_path / "TrialReview.md").write_text(
        "| Brief | Study pick | Taste (1–5) | Acted on (y/n) | Notes |\n|---|---|---|---|---|\n"
        "| [2026-10-27](x) | robot foundation |  |  | a note |\n")
    (tmp_path / "briefs" / "2026-10-27.md").write_text(WRITTEN)
    return tmp_path


def _sent(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", sent.append)
    return sent


def test_missing_brief_alerts_even_with_only_if_missing(paths, monkeypatch):
    sent = _sent(monkeypatch)
    notify.main(DAY, only_if_missing=True)
    assert len(sent) == 1 and "The brief for 2 Nov never started" in sent[0] and "press Run now" in sent[0]


def test_unwritten_draft_counts_as_missing(paths, monkeypatch):
    sent = _sent(monkeypatch)
    (paths / "briefs" / f"{DAY}.md").write_text(f"{brief.PICK_START}\n_Not written yet._\n{brief.PICK_END}\n")
    notify.main(DAY, only_if_missing=True)
    assert "isn't finished" in sent[0]
    (paths / "briefs" / f"{DAY}.md").write_text(f"{WRITTEN}{brief.OPPS_DRAFT}\n")
    assert not notify.finished(paths / "briefs" / f"{DAY}.md")


def test_finished_brief_gives_the_pick_and_last_weeks_question(paths, monkeypatch):
    sent = _sent(monkeypatch)
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN)
    with (paths / "Picks.csv").open("a", newline="") as f:
        csv.writer(f).writerow([DAY, "flow policies", "https://y"])
    (paths / "Opportunities.csv").write_text(f"date,type,name,deadline,url,checked_on\n{DAY},job,A,rolling,https://a,{DAY}\n")
    notify.main(DAY)
    assert "Robotics topic: Robot control by flow matching." in sent[0] and "1 new opportunity." in sent[0]
    assert "2 hours on robot foundation" in sent[0] and "10 Nov" in sent[0]


def test_finished_brief_is_silent_for_the_later_check(paths, monkeypatch):
    sent = _sent(monkeypatch)
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN)
    notify.main(DAY, only_if_missing=True)
    assert sent == []


def test_a_marked_pick_isnt_asked_about_again(paths):
    review = paths / "TrialReview.md"
    review.write_text(review.read_text().replace("|  |  | a note", "| 4 | y | a note"))
    assert notify.last_pick_question(DAY) == ""


def test_a_pick_past_its_window_isnt_asked_about(paths):
    with (paths / "Picks.csv").open("a", newline="") as f:
        csv.writer(f).writerow(["2026-11-02", "flow policies", "https://y"])
    assert "robot foundation" in notify.last_pick_question(date(2026, 11, 10))        # its last day still counts
    assert "flow policies" in notify.last_pick_question(date(2026, 11, 11))           # then the next one is asked about
    assert notify.last_pick_question(date(2026, 11, 17)) == ""


def test_no_pick_week_says_so(paths):
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN)
    assert notify.message(DAY).startswith("No project this week. No robotics topic this week. 0 new opportunities.")


def test_after_the_trial_a_kept_brief_is_expected_every_monday(paths):
    for d in ("2026-11-02", "2026-11-09", "2026-11-16"):
        (paths / "briefs" / f"{d}.md").write_text(WRITTEN)
    later = date(2026, 11, 30)
    assert notify.expected(later) == paths / "briefs" / f"{later}.md"
    assert "never started" in notify.message(later)
    assert notify.expected(date(2027, 1, 4)) == paths / "briefs" / "2027-01-04.md"


def test_after_the_trial_it_expects_the_opportunities_file_then_nothing(paths, monkeypatch):
    monkeypatch.setattr(brief, "KEPT", False)          # if the brief is ever stopped
    for d in ("2026-11-02", "2026-11-09", "2026-11-16"):
        (paths / "briefs" / f"{d}.md").write_text(WRITTEN)
    later = date(2026, 11, 23)
    assert notify.expected(later) == paths / "briefs" / "opportunities" / f"{later}.md"
    assert "never started" in notify.message(later)
    (paths / "briefs" / "opportunities").mkdir()
    (paths / "briefs" / "opportunities" / f"{later}.md").write_text("None this week\n")
    assert notify.message(later).startswith("Weekly opportunities are ready")
    assert notify.expected(date(2026, 12, 28)) is None and notify.message(date(2026, 12, 28)) is None


@pytest.fixture
def not_kept(monkeypatch):
    """The opportunities-only weeks: the trial is over and the brief isn't kept."""
    monkeypatch.setattr(brief, "KEPT", False)


def _trial_over(paths, review_done=False):
    for d in ("2026-11-02", "2026-11-09", "2026-11-16"):
        (paths / "briefs" / f"{d}.md").write_text(WRITTEN)
    with (paths / "Picks.csv").open("a", newline="") as f:
        csv.writer(f).writerows([["2026-11-02", "b", "x"], ["2026-11-09", "c", "x"], ["2026-11-16", "d", "x"]])
    review = paths / "TrialReview.md"
    review.write_text(review.read_text().replace("|  |  | a note", "| 3 | n | a note")
                      + ("- Picks acted on: 1 of 4." if review_done else "- Picks acted on: _ of 4. Success means 2 or more.\n"))


def test_review_reminder_waits_for_the_fourth_brief(paths):
    (paths / "TrialReview.md").write_text((paths / "TrialReview.md").read_text() + "- Picks acted on: _ of 4.\n")
    assert notify.review_reminder(date(2026, 11, 16)) == ""


def test_trial_over_says_the_review_is_due_with_the_opportunities(not_kept, paths):
    _trial_over(paths)
    later = date(2026, 11, 23)
    (paths / "briefs" / "opportunities").mkdir()
    (paths / "briefs" / "opportunities" / f"{later}.md").write_text("None this week\n")
    msg = notify.message(later)
    assert msg.startswith("Weekly opportunities are ready") and "Trial over: 1 of 4 picks marked." in msg


def test_review_reminder_also_rides_on_a_missing_alert_and_outlasts_the_opportunities(not_kept, paths):
    _trial_over(paths)
    assert "Trial over" in notify.message(date(2026, 11, 23)) and "never started" in notify.message(date(2026, 11, 23))
    assert notify.message(date(2027, 1, 4)).startswith("Trial over: 1 of 4")


def test_a_filled_in_review_stops_the_reminder(not_kept, paths):
    _trial_over(paths, review_done=True)
    assert notify.message(date(2027, 1, 4)) is None


def test_the_later_check_stays_silent_about_the_review(not_kept, paths, monkeypatch):
    sent = _sent(monkeypatch)
    _trial_over(paths)
    notify.main(date(2027, 1, 4), only_if_missing=True)
    assert sent == []


def test_the_notification_opens_with_the_weeks_insight(paths):
    """Uses the brief's own writer, so a change to how the insight is written can't quietly lose it here."""
    said = "Tuning a model is no longer just for labs."
    line = moves.render({"insight": said, "moves": [], "latest": [], "none": "x"}, {"focus": []})["insight"]
    path = paths / "briefs" / f"{DAY}.md"
    path.write_text(f"{brief.INSIGHT_START}\n{line}\n{brief.INSIGHT_END}\n{WRITTEN}")
    assert notify.message(DAY).startswith(f"{said} No project this week.")
    line = moves.render({"point": "Try tuning a model", "insight": said, "moves": [], "latest": [], "none": "x"}, {"focus": []})["insight"]
    path.write_text(f"{brief.INSIGHT_START}\n{line}\n{brief.INSIGHT_END}\n{WRITTEN}")
    assert notify.message(DAY).startswith("Try tuning a model. No project this week.")         # only the one line
    path.write_text(f"{brief.INSIGHT_START}\n{brief.INSIGHT_DRAFT}\n{brief.INSIGHT_END}\n{WRITTEN}")
    assert notify.message(DAY).startswith("No project this week.")


def test_send_passes_text_as_an_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(notify.subprocess, "run", lambda cmd, check: calls.append(cmd))
    notify.send('x" & do shell script "boom')
    assert calls[0][-1] == 'x" & do shell script "boom'
    assert all("boom" not in part for part in calls[0][:-1])


def test_unwritten_stories_count_as_missing(paths):
    (paths / "briefs" / f"{DAY}.md").write_text(f"{WRITTEN}{brief.STORIES_DRAFT}\n")
    assert not notify.finished(paths / "briefs" / f"{DAY}.md")


def test_the_deep_dive_is_named_by_its_title(paths):
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN)
    assert "Deep dive" not in notify.message(DAY)
    (paths / "briefs" / "deepdives").mkdir()
    (paths / "briefs" / "deepdives" / f"{DAY}-action-tokenization.md").write_text("# Action tokenization, explained\n")
    assert notify.message(DAY).startswith("No project this week. No robotics topic this week. Deep dive: Action tokenization, explained. 0 new")


def test_moves_lead_the_message_and_a_due_check_is_named(paths):
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN)
    (paths / "Moves.csv").write_text(
        "date,move,focus,first_step,wrong_if,check_on,did_it,verdict\n"
        f"{DAY},Write evals for one agent,evals,https://a,x,2027-01-31,,\n"
        f"{DAY},Try one RL fine-tune,post-training,https://b,x,2027-01-31,,\n"
        "2026-07-01,Old move,agents,https://c,x,2026-09-29,y,\n"
        "2026-07-01,Graded move,agents,https://d,x,2026-09-29,y,held\n")
    m = notify.message(DAY)
    assert m.startswith("This week's project: Write evals for one agent (+1 more).")
    assert notify.short_name(DAY, {"move": "Long words", "first_step": "https://a"}) == "Long words"
    (paths / "steps").mkdir(exist_ok=True)
    (paths / "steps" / f"{DAY}.json").write_text('{"pick": "Test one agent", "first_step": "https://a"}')
    assert notify.message(DAY).startswith("This week's project: Test one agent (+1 more).")
    (paths / "steps" / f"{DAY}.json").write_text('{"pick": "Another project", "first_step": "https://z"}')
    assert notify.message(DAY).startswith("This week's project: Write evals for one agent")       # a different project's name is never used
    assert m.endswith("1 project is due for its check: mark did_it and verdict in data/Moves.csv.")


def test_unwritten_moves_count_as_an_unfinished_brief(paths):
    (paths / "briefs" / f"{DAY}.md").write_text(WRITTEN + brief.MOVES_DRAFT)
    assert "isn't finished" in notify.message(DAY)


@pytest.mark.parametrize("first", ["latest", "moves", "data"])
def test_only_a_brief_with_no_files_at_all_is_called_not_started(paths, monkeypatch, capsys, first):
    """The check task may restart the brief on NOT STARTED, so a run that has saved anything must never say it."""
    _sent(monkeypatch)
    notify.main(DAY, only_if_missing=True)
    assert capsys.readouterr().out.startswith("NOT STARTED\n")
    (paths / first).mkdir()
    (paths / first / f"{DAY}.json").write_text("{}")
    notify.main(DAY, only_if_missing=True)
    out = capsys.readouterr().out
    assert "NOT STARTED" not in out and "may still be working" in out


def test_the_weekly_tasks_own_alert_doesnt_ask_for_a_restart(paths, monkeypatch, capsys):
    _sent(monkeypatch)
    notify.main(DAY)                               # its step 10, run even after a failure
    assert "NOT STARTED" not in capsys.readouterr().out
