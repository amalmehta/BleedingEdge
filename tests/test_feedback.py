from datetime import date

import pytest

from bleedingedge import brief, feedback


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(feedback, "FEEDBACK", tmp_path / "private" / "Feedback.csv")


def test_link_subjects_parse_and_others_dont():
    assert feedback.parse_subject("BleedingEdge feedback: less · Grasp  Planning") == ("less", "grasp planning")
    assert feedback.parse_subject("Re: BleedingEdge feedback: more · flow policies") == ("more", "flow policies")
    assert feedback.parse_subject("Re: BleedingEdge, 24 Nov: 3 new papers") is None
    assert feedback.parse_subject("BleedingEdge feedback: maybe · x") is None


def test_same_message_counts_once():
    assert feedback.add("2026-11-24", "m1", "more", "x")
    assert not feedback.add("2026-11-24", "m1", "more", "x")
    assert feedback.net() == {"x": 1}


def test_bad_votes_are_refused():
    with pytest.raises(ValueError):
        feedback.add("2026-11-24", "m1", "love", "x")
    with pytest.raises(ValueError):
        feedback.add("2026-11-24", "m1", "more", "")
    assert feedback.add("2026-11-24", "m1", "note", "", "fewer survey papers please")
    assert feedback.net() == {}


def test_net_votes_mute_unmute_and_boost():
    feedback.add("2026-11-20", "a", "less", "x")
    assert feedback.muted() == {"x"}
    feedback.add("2026-11-22", "b", "more", "x")
    feedback.add("2026-11-23", "c", "more", "x")
    assert feedback.muted() == set() and feedback.wanted() == ["x"]
    assert feedback.boost("x") == 0.5
    assert feedback.boost("x", date(2026, 11, 21)) == 0 and feedback.muted(date(2026, 11, 21)) == {"x"}


def test_shortlist_drops_muted_and_reranks_by_boost_without_changing_scores():
    feedback.add("2026-11-23", "a", "less", "top")
    feedback.add("2026-11-23", "b", "more", "fourth")
    feedback.add("2026-11-23", "c", "more", "fourth")
    cands = [{"topic": t, "score": s} for t, s in [("top", 3), ("second", 2.5), ("third", 2.2), ("fourth", 1.6)]]
    top, n_muted, n_boosted = brief.taste_order(cands, date(2026, 11, 23))
    assert [r["topic"] for r in top] == ["fourth", "second", "third"]
    assert [r["score"] for r in top] == [1.6, 2.5, 2.2] and (n_muted, n_boosted) == (1, 1)
    # votes after the brief's day don't count
    assert brief.taste_order(cands, date(2026, 11, 22))[0][0]["topic"] == "top"


def weeks(tmp_path, *mondays, kind="move"):
    import json
    from datetime import timedelta
    (tmp_path / "steps").mkdir(exist_ok=True)
    for m in mondays:
        d = date.fromisoformat(m)
        (tmp_path / "steps" / f"{m}.json").write_text(json.dumps(
            {"kind": kind, "pieces": {str(d + timedelta(days=k)): "x" for k in (1, 2, 3, 4)}}))


def test_a_reply_marks_the_latest_move_that_was_asked_about(tmp_path):
    weeks(tmp_path, "2026-12-21", "2026-12-28", "2027-01-04")
    assert feedback.did("2027-01-01", "m1", "yes", "took  an hour") == "2026-12-28"      # that Friday
    assert feedback.did("2027-01-06", "m2", "partly") == "2026-12-28"                    # late: the new move isn't asked about yet
    assert feedback.did("2027-01-06", "m2", "no") == ""                                  # one message counts once
    assert feedback.moves_done()["2026-12-28"]["answer"] == "partly"                     # the later reply wins
    with pytest.raises(ValueError):
        feedback.did("2027-01-06", "m3", "maybe")


def test_the_tally_counts_moves_already_asked_about_and_only_a_yes(tmp_path):
    weeks(tmp_path, "2026-12-14", kind="pick")
    with pytest.raises(ValueError):
        feedback.did("2026-12-20", "m0", "yes")                                          # a robotics pick isn't a move
    weeks(tmp_path, "2026-12-21", "2026-12-28")
    assert feedback.tally(date(2026, 12, 25)) == ""
    feedback.did("2026-12-26", "m1", "yes")
    assert feedback.tally(date(2027, 1, 1)) == "1 of 1 project done so far"
    feedback.did("2027-01-02", "m2", "partly")
    assert feedback.tally(date(2027, 1, 8)) == "1 of 2 projects done so far"
