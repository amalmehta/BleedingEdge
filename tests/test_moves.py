import copy
import json
from datetime import date

import pytest

from bleedingedge import brief, latest, moves

DAY = date(2026, 12, 21)
PROF = latest.profile()
ITEM = {"id": "r1", "kind": "forum", "source": "Hacker News", "title": "Show HN: Grad - open-source post-training stack",
        "url": "https://grad.example", "discussion": "https://news.ycombinator.com/item?id=3", "points": 220,
        "published": "2026-12-14", "summary": "", "focus": ["post-training"]}
LAB = {"id": "r2", "kind": "lab", "source": "Google DeepMind", "title": "Gemini Decision 2: A frontier decision model",
       "url": "https://deepmind.google/blog/gemini-decision-2", "published": "2026-12-15", "summary": "Scores 71.2 on DecisionBench.",
       "focus": ["models"]}
POOL = {ITEM["url"]: ITEM, LAB["url"]: LAB}
MOVE = {"move": "Run one small RL fine-tune of an open model on your own task",
        "plain": "Teach a small AI model your own task by giving it practice and a score. It may do better than asking nicely.",
        "focus": "post-training",
        "why": "Post-training stacks for developers are appearing, and open models are good enough to tune cheaply.",
        "evidence": [{"url": "https://news.ycombinator.com/item?id=3", "date": "2026-12-14", "what": "A post-training stack for developers"},
                     {"url": "https://www.interconnects.ai/p/latest-open-artifacts-26", "date": "2026-12-14", "what": "New open models this week"}],
        "rests_on": "Small RL fine-tunes on a narrow task beat prompting alone.",
        "wrong_if": "By March 2027 none of the main labs or tools document RL fine-tuning for developers.",
        "first_step": {"text": "Fine-tune a small open model with GRPO on 50 of your own examples using TRL's quickstart.",
                       "url": "https://huggingface.co/docs/trl/grpo_trainer"}}
INSIGHT = "Tuning a model is no longer just for labs. Tools for it now come ready to use, so a small team can try."
POINT = "Try tuning a model before you rule it out"
DRAFT = {"insight": {"from": ITEM["discussion"], "point": POINT, "text": INSIGHT}, "moves": [MOVE], "latest": [{"url": LAB["url"], "line": "A model built for decisions, scoring 71.2 on its benchmark."}]}


def check(draft, day=DAY):
    return moves.check(day, draft, POOL, PROF)


def test_a_good_move_and_line_are_kept_with_a_check_date():
    kept, dropped = check(DRAFT)
    assert dropped == [] and len(kept["moves"]) == 1 and kept["moves"][0]["check_on"] == "2027-03-21"
    assert kept["latest"][0]["source"] == "Google DeepMind"


@pytest.mark.parametrize("change,why", [
    (lambda m: m.update(focus="robots"), "focus: 'robots' isn't one of"),
    (lambda m: m["evidence"].pop(), "needs at least 2 sources from 2 different sites"),
    (lambda m: m["evidence"][1].update(url="https://news.ycombinator.com/item?id=9"), "2 different sites"),
    (lambda m: m["evidence"][0].update(url="https://elsewhere.example/a"), "no source from this week's feed"),
    (lambda m: m["evidence"][1].update(date="2026-10-01"), "outside the 30 days before the brief"),
    (lambda m: m["evidence"][1].update(date="2026-12-22"), "outside the 30 days before the brief"),
    (lambda m: m["evidence"][0].update(date="2026-12-15"), "the feed dates it 2026-12-14"),
    (lambda m: m["evidence"][1].update(url=LAB["url"], date="2026-12-15"), "needs at least one source from outside this week's feed"),
    (lambda m: m.update(why="A groundbreaking shift."), "hype: groundbreaking"),
    (lambda m: m.update(move=" ".join(["word"] * 21)), "move: over 20 words"),
    (lambda m: m["first_step"].update(url="http://insecure.example"), "needs an https link"),
    (lambda m: m.pop("wrong_if"), "wrong_if: empty"),
])
def test_a_move_that_fails_any_rule_is_dropped(change, why):
    draft = copy.deepcopy(DRAFT)
    change(draft["moves"][0])
    kept, dropped = check(draft)
    assert kept["moves"] == [] and any(why in d for d in dropped), dropped


@pytest.mark.parametrize("plain,why", [
    (None, "plain: empty"),
    ("word " * 46, "plain: over 45 words"),
    ("It wins 90 times.", "plain: numbers not in the move: 90"),
    ("Operationalize heterogeneous evaluation infrastructure utilizing sophisticated methodological instrumentation.", "plain: reads at grade"),
])
def test_a_bad_plain_line_is_left_out_but_never_costs_the_move(plain, why):
    draft = copy.deepcopy(DRAFT)
    draft["moves"][0]["plain"] = plain
    kept, dropped = check(draft)
    assert len(kept["moves"]) == 1 and kept["moves"][0]["plain"] == "" and any(why in d for d in dropped), dropped
    assert "In plain words" not in moves.render(kept, PROF)["moves"]


def test_lines_must_name_a_pool_item_and_keep_to_its_numbers():
    draft = {"moves": [], "none": "Nothing new enough.",
             "latest": [{"url": "https://not-in-pool.example", "line": "x"},
                        {"url": LAB["url"], "line": "It scores 90 on everything."},
                        {"url": ITEM["discussion"], "line": "A post-training stack you can run yourself."}]}
    kept, dropped = check(draft)
    assert kept["none"] == "Nothing new enough." and [k["id"] for k in kept["latest"]] == ["r1"]
    assert any("isn't in this week's feed" in d for d in dropped) and any("numbers not in its source: 90" in d for d in dropped)


def test_a_repeated_first_step_is_dropped_but_a_rerun_of_the_same_day_is_not(tmp_path):
    moves.LEDGER.write_text("date,move,focus,first_step,wrong_if,check_on,did_it,verdict\n"
                            f"2026-12-07,Old,post-training,{MOVE['first_step']['url']},x,2027-03-07,,\n")
    assert any("used in the last 8 weeks" in d for d in check(DRAFT)[1])
    moves.LEDGER.write_text("date,move,focus,first_step,wrong_if,check_on,did_it,verdict\n"
                            f"{DAY},Same day,post-training,{MOVE['first_step']['url']},x,2027-03-21,,\n")
    assert check(DRAFT)[1] == []


def test_main_writes_the_brief_sections_and_the_ledger_keeping_your_marks(tmp_path):
    out = tmp_path / "briefs"
    out.mkdir()
    (out / f"{DAY}.md").write_text(brief.render(DAY, 9, [], {}, DAY, [], [], None))
    moves.MOVES.mkdir()
    (moves.MOVES / f"{DAY}.json").write_text(json.dumps(DRAFT))
    latest.POOL.mkdir()
    (latest.POOL / f"{DAY}.json").write_text(json.dumps({"items": list(POOL.values())}))
    assert moves.main(DAY, brief_dir=out) == 0
    text = (out / f"{DAY}.md").read_text()
    assert "**1. Run one small RL fine-tune of an open model on your own task** (Post-training and fine-tuning)" in text
    assert text.index("**In plain words:** Teach a small AI") < text.index("**First step, about 2 hours:**") \
        < text.index("<details><summary>Why now") < text.index("Checked 21 Mar 2027.")
    assert text.index(f"> **This week's insight:** **{POINT}.**\n>\n> {INSIGHT}") < text.index(brief.GLANCE_START)     # the first thing you read
    assert INSIGHT in brief.keep_pick(text, brief.render(DAY, 9, [], {}, DAY, [], [], None))         # and a re-run keeps it
    assert brief.glance(text).split(brief.GLANCE_END)[0].count("Run one small RL fine-tune") == 1
    assert brief.MOVES_DRAFT not in text and brief.LATEST_DRAFT not in text
    assert "[Gemini Decision 2: A frontier decision model](https://deepmind.google/blog/gemini-decision-2) (Google DeepMind, lab, 15 Dec)" in text
    rows = moves.ledger()
    assert len(rows) == 1 and rows[0]["check_on"] == "2027-03-21" and rows[0]["verdict"] == ""
    moves.LEDGER.write_text(moves.LEDGER.read_text().replace(",,\n", ",y,held\n"))
    assert moves.main(DAY, brief_dir=out) == 0                     # a re-run keeps what you marked
    assert moves.ledger()[0]["verdict"] == "held" and len(moves.ledger()) == 1


def test_due_lists_moves_past_their_date_without_a_verdict():
    moves.LEDGER.write_text("date,move,focus,first_step,wrong_if,check_on,did_it,verdict\n"
                            "2026-09-01,A,agents,https://a,x,2026-11-30,y,\n"
                            "2026-09-01,B,agents,https://b,x,2026-11-30,y,held\n"
                            "2026-12-14,C,agents,https://c,x,2027-03-14,,\n")
    assert [r["move"] for r in moves.due(DAY)] == ["A"]


def test_no_moves_says_why_in_the_brief():
    out = moves.render({"moves": [], "latest": [], "none": "Nothing in the feed was new enough."}, PROF)
    assert "No move this week: Nothing in the feed was new enough." in out["moves"]
    assert out["latest"] == "Nothing from the week's feed was picked."


@pytest.mark.parametrize("insight,why", [
    (None, "insight: empty"),
    ("No link given.", '"from" must be a link the brief shows'),
    ({"from": "https://elsewhere.example", "text": INSIGHT}, '"from" must be a link the brief shows'),
    ({"from": LAB["url"], "text": "word " * 26}, "over 25 words"),
    ({"from": LAB["url"], "text": "It is right 90 times."}, "numbers not in its source: 90"),
    ({"from": LAB["url"], "text": "It scores 71.2 now. It scores 71.2 again."}, "more than one number"),
    ({"from": LAB["url"], "text": "Operationalize heterogeneous evaluation infrastructure utilizing sophisticated instrumentation."}, "reads at grade"),
    ({"from": ITEM["discussion"], "text": "Run one small fine-tune of an open model on your own task."}, "repeats the first move"),
])
def test_a_bad_insight_is_left_out_but_costs_nothing_else(insight, why):
    kept, dropped = check(DRAFT | {"insight": insight})
    assert kept["insight"] == "" and len(kept["moves"]) == 1 and len(kept["latest"]) == 1
    assert len(dropped) >= 1 and any(why in d for d in dropped), dropped
    assert moves.render(kept, PROF)["insight"] == brief.INSIGHT_DRAFT             # an invisible comment


@pytest.mark.parametrize("point,why", [
    (None, "missing"), ("word " * 13, "over 60 characters"), ("Tune 3 models", "has a number"), ("Ready to tune?", "a question"),
    ("Run one small fine-tune of an open model", "repeats the first move")])
def test_a_bad_point_is_left_out_and_the_insight_stays(point, why):
    kept, dropped = check(DRAFT | {"insight": DRAFT["insight"] | {"point": point}})
    assert kept["insight"] == INSIGHT and kept["point"] == "" and any("insight point" in d and why in d for d in dropped), dropped
    assert moves.render(kept, PROF)["insight"] == f"> **This week's insight:** {INSIGHT}"


def test_an_insight_cant_rest_on_a_move_that_was_dropped():
    draft = copy.deepcopy(DRAFT)
    draft["moves"][0]["focus"] = "robots"
    assert check(draft)[0]["insight"] == ""


def test_a_brief_made_before_the_insight_still_fills():
    old = brief.render(DAY, 9, [], {}, DAY, [], [], None).replace(f"{brief.INSIGHT_START}\n{brief.INSIGHT_DRAFT}\n{brief.INSIGHT_END}\n", "")
    text = moves.fill(old, moves.render(check(DRAFT)[0], PROF))
    assert "Run one small RL fine-tune" in text and "insight" not in text.lower()


def test_insider_terms_in_a_move_are_named_since_the_weeks_emails_repeat_them(capsys):
    move = MOVE | {"move": "Write a scope rule for your agent", "plain": "Tell your agent what it may touch."}
    kept = {"point": "Checks fail open", "insight": "", "moves": [move], "latest": [{"line": "A plain line."}]}
    assert [t.split(" (")[0] for t in moves.hard(kept)] == ['insight point: "fail open"', 'move 1: "scope rule"']
    moves.MOVES.mkdir()
    (moves.MOVES / f"{DAY}.json").write_text(json.dumps(DRAFT | {"moves": [MOVE | {"move": "Write a scope rule for your agent"}]}))
    latest.POOL.mkdir()
    (latest.POOL / f"{DAY}.json").write_text(json.dumps({"items": list(POOL.values())}))
    assert moves.main(DAY, only_check=True) == 0                   # reported, and the move is kept
    assert 'hard word: move 1: "scope rule" (try: a rule for what it may touch)' in capsys.readouterr().out
