import csv
import urllib.error
from datetime import date, timedelta

import pytest

from bleedingedge import brief
from bleedingedge.windows import counts

DAY = date(2026, 10, 27)


def _p(i, d, title):
    return {"id": f"x{i}", "created": d.isoformat(), "title": title, "abstract": "", "cats": ["cs.RO"]}


def _corpus():
    ps = []
    d = date(2023, 6, 1)
    while d < DAY:  # one filler paper a day, all stopwords, so arXiv's total stays flat
        ps.append(_p(len(ps), d, "on the of a"))
        d += timedelta(days=1)
    for i in range(10):  # new in 2025, then quiet, then a burst in the last 4 weeks
        ps.append(_p(len(ps), date(2025, 3, 1) + timedelta(days=i), f"Magnetic skin gripper {i}"))
    for k, n in ((3, 2), (2, 2), (1, 2), (0, 12)):
        end = DAY - timedelta(days=28 * k)
        ps += [_p(len(ps), end - timedelta(days=j + 1), "magnetic skin gripper again") for j in range(n)]
    return ps


def test_counts_on_a_moved_grid():
    start = date(2026, 1, 5)
    assert counts([date(2026, 1, 5), date(2026, 2, 1), date(2026, 2, 2), date(2025, 12, 31)], start, 2) == [2, 1]


def test_brief_flags_a_new_bursting_phrase_and_skips_recent_picks(tmp_path, monkeypatch):
    for name in ("BRIEFS", "DATA"):
        monkeypatch.setattr(brief, name, tmp_path / name.lower())
    monkeypatch.setattr(brief, "TRENDS", tmp_path / "Trends.csv")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief.arxiv_bulk, "papers", _corpus)
    gh = [DAY - timedelta(days=28 * k + 3) for k in (1, 2, 3)] + [DAY - timedelta(days=j + 1) for j in range(12)]
    monkeypatch.setattr(brief.github, "dates", lambda phrases, start, end: gh)

    out = brief.main(DAY, update=False, log=lambda *_: None)
    text = out.read_text()
    assert "flagged topics" in text and "failed the 50% bar" in text and "<!-- pick:start -->" in text
    assert "**magnetic skin gripper**" in text.split("## Early")[1]
    assert "magnetic skin gripper" in text.split("<!-- pick:end -->")[0]  # on the shortlist
    rows = list(csv.DictReader((tmp_path / "Trends.csv").open()))
    assert [r["early"] for r in rows if r["topic"] == "magnetic skin gripper"] == ["True"]

    # Picked last week: still listed as early, but not offered again as the study pick.
    (tmp_path / "Picks.csv").write_text("date,topic,first_step\n2026-10-20,magnetic skin gripper,x\n")
    text = brief.main(DAY, update=False, log=lambda *_: None).read_text()
    pick = text.split("<!-- pick:start -->")[1].split("<!-- pick:end -->")[0]
    assert "Left out as repeats of recent picks: magnetic skin gripper" in pick
    assert "No early robotics topic this week" in pick
    assert len(list(csv.DictReader((tmp_path / "Trends.csv").open()))) == len(rows)  # re-run replaced its day


def test_listed_fragments_never_reach_the_shortlist(tmp_path, monkeypatch):
    from bleedingedge import daily
    for name in ("BRIEFS", "DATA"):
        monkeypatch.setattr(brief, name, tmp_path / name.lower())
    monkeypatch.setattr(brief, "TRENDS", tmp_path / "Trends.csv")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief.arxiv_bulk, "papers", _corpus)
    gh = [DAY - timedelta(days=28 * k + 3) for k in (1, 2, 3)] + [DAY - timedelta(days=j + 1) for j in range(12)]
    monkeypatch.setattr(brief.github, "dates", lambda phrases, start, end: gh)
    daily.FRAGMENTS.write_text("phrase,added,reason\nmagnetic skin gripper,2026-10-20,test\n")
    text = brief.main(DAY, update=False, log=lambda *_: None).read_text()
    pick = text.split("<!-- pick:start -->")[1].split("<!-- pick:end -->")[0]
    assert "Left out as fragments, not topics (data/Fragments.csv): magnetic skin gripper" in pick
    assert "No early robotics topic this week" in pick
    assert "**magnetic skin gripper**" in text.split("## Early")[1]  # still shown in the table


def test_rerun_keeps_a_written_pick_and_refreshes_the_rest(tmp_path, monkeypatch):
    for name in ("BRIEFS", "DATA"):
        monkeypatch.setattr(brief, name, tmp_path / name.lower())
    monkeypatch.setattr(brief, "TRENDS", tmp_path / "Trends.csv")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief.arxiv_bulk, "papers", _corpus)
    monkeypatch.setattr(brief.github, "dates", lambda phrases, start, end: [])

    out = brief.main(DAY, update=False, log=lambda *_: None)
    draft = out.read_text()
    pick = "**Pick: magnetic skin gripper.** Written by the weekly task."
    written = draft.split(brief.PICK_START)[0] + brief.PICK_START + "\n" + pick + "\n" + brief.PICK_END \
        + draft.split(brief.PICK_END)[1].replace("### Early / speculative", "### Early / speculative (stale)")
    out.write_text(written)

    text = brief.main(DAY, update=False, log=lambda *_: None).read_text()
    assert pick in text and "_Not written yet." not in text
    assert "(stale)" not in text  # everything outside the markers is regenerated


def test_keep_pick_replaces_an_unwritten_draft():
    new = f"a\n{brief.PICK_START}\nnew shortlist\n{brief.PICK_END}\nb\n"
    old = f"x\n{brief.PICK_START}\n_Not written yet._ old shortlist\n{brief.PICK_END}\ny\n"
    assert brief.keep_pick(old, new) == new
    assert brief.keep_pick("no markers", new) == new


def test_render_labels_ratios_and_reads_the_all_categories_figure():
    text = brief.render(DAY, 1, [], {}, DAY, [], [], None)
    assert "repo ratios are raw GitHub counts" in text
    assert "scored about random in the backtest (on held-out phrases, 1 of 14 flagged topics took off, 7%, against 6% at random)" in text


def test_opportunities_slot_sits_below_the_pick_and_survives_a_rerun():
    draft = brief.render(DAY, 2, [], {}, DAY, [], [], None)
    # Applied AI leads (2026-12-15): moves and the feed, then opportunities, then the robotics radar.
    assert draft.index(brief.MOVES_END) < draft.index(brief.LATEST_END) < draft.index(brief.OPPS_START) \
        < draft.index("## Robotics radar") < draft.index(brief.PICK_START) < draft.index("### Early / speculative")
    assert brief.keep_pick(draft, draft) == draft  # unwritten drafts stay replaceable

    line = "- Fellowship: [Sample Residency](https://example.org), deadline 2026-12-01, checked 2026-11-02"
    written = draft.replace(brief.OPPS_DRAFT, line)
    kept = brief.keep_pick(written, draft)
    assert line in kept and brief.OPPS_DRAFT not in kept
    assert "_Not written yet." in kept  # the unwritten pick is still replaceable


def test_keep_pick_handles_a_brief_from_before_opportunities():
    old = f"a\n{brief.PICK_START}\nwritten pick\n{brief.PICK_END}\nb\n"
    kept = brief.keep_pick(old, brief.render(DAY, 2, [], {}, DAY, [], [], None))
    assert "written pick" in kept and brief.OPPS_DRAFT in kept


def test_week_header_after_the_trial():
    start = date(2026, 11, 2)
    assert "Week 4 of 4 of the trial." in brief.render(DAY, 4, [], {}, start, [], [], None)
    five = brief.render(DAY, 5, [], {}, start, [], [], None)
    assert "Week 5. The 4-week trial is over and you chose to keep the brief" in five and "of 4 of the trial" not in five


def _rec(topic, first_flag, early=True, score=2.0, n=10):
    return {"topic": topic, "first_flag": first_flag, "early": early, "heating": True, "score": score,
            "arxiv": [0] * 37 + [n, 0, 0]}


def test_deepdive_offer_is_newest_first_and_skips_covered_picked_and_unflagged(tmp_path, monkeypatch):
    monkeypatch.setattr(brief, "BRIEFS", tmp_path)
    recs = [_rec("old early", "2026-04-27"), _rec("new early", "2026-11-09"), _rec("mid early", "2026-10-12", score=3),
            _rec("newer consensus", "2026-11-30", early=False), _rec("picked", "2026-11-30"),
            {"topic": "not flagged", "arxiv": [0] * 40}]
    offer = brief.deepdive_offer(recs, {"picked"})
    # early first (newest flag first), then consensus; picked and unflagged topics never offered
    assert [r["topic"] for r in offer] == ["new early", "mid early", "old early", "newer consensus"]
    monkeypatch.setattr(brief, "DEEP_OFFER", 2)
    assert [r["topic"] for r in brief.deepdive_offer(recs, {"picked"})] == ["new early", "mid early"]
    monkeypatch.setattr(brief, "DEEP_OFFER", 5)
    (tmp_path / "deepdives").mkdir()
    (tmp_path / "deepdives" / "2026-11-30-new-early.md").write_text("# x\n")
    assert [r["topic"] for r in brief.deepdive_offer(recs, {"picked"})] == ["mid early", "old early", "newer consensus"]
    assert brief.deep_slug("Vision-language action (VLA)") == "vision-language-action-vla"


def test_render_has_deepdive_and_stories_slots_that_survive_a_rerun():
    deep = [_rec("action tokenization", "2026-10-12")]
    draft = brief.render(DAY, 6, [], {}, DAY, [], [], None, deep=deep)
    assert draft.index(brief.OPPS_START) < draft.index(brief.STORIES_START) < draft.index(brief.PICK_END) \
        < draft.index(brief.DEEP_START) < draft.index("### Early / speculative")
    assert "**action tokenization** (first flagged 2026-10-12, 10 papers in 12 weeks, early)" in draft
    assert "companies and funding above are news" in draft and "never advice to buy, sell or hold" in draft
    assert brief.keep_pick(draft, draft) == draft

    story = "- **Kaon** raised $50M led by Andreessen Horowitz ([source](https://example.org)), 9 Dec 2026."
    link = "**[Action tokenization](deepdives/2026-12-07-action-tokenization.md)**, a 15-minute read."
    written = draft.replace(brief.STORIES_DRAFT, story).split(brief.DEEP_START)
    written = written[0] + brief.DEEP_START + "\n" + link + "\n" + brief.DEEP_END + written[1].split(brief.DEEP_END)[1]
    kept = brief.keep_pick(written, brief.render(DAY, 6, [], {}, DAY, [], [], None))
    assert story in kept and link in kept and brief.STORIES_DRAFT not in kept and brief.DEEP_DRAFT not in kept


def test_render_without_candidates_says_so():
    assert "No flagged topic without a deep dive this week" in brief.render(DAY, 6, [], {}, DAY, [], [], None)


def test_deep_facts_give_counts_links_and_the_dead_end_test():
    r = _rec("construction robots", "2026-12-07", n=5) | {"github": [0] * 37 + [22, 6, 4]}
    f = brief.deep_facts(r, date(2026, 12, 7))
    assert f["file"] == "briefs/deepdives/2026-12-07-construction-robots.md"
    assert (f["papers_12w"], f["repos_12w"]) == (5, 32)
    assert "created%3A2026-09-14..2026-12-06" in f["github_search"] and "construction+robots" in f["arxiv_search"]
    assert f["dead_end"].startswith("Its 12-week paper count (bulk) never passes 20 by 7 Dec 2027 (the floor of 20")
    assert "passes 108 by" in brief.deep_facts(_rec("x", "2026-12-07", n=27), date(2026, 12, 7))["dead_end"]


def test_moves_and_feed_slots_lead_and_survive_a_rerun():
    draft = brief.render(DAY, 6, [], {}, DAY, [], [], None)
    assert draft.index(brief.MOVES_START) < draft.index(brief.PICK_START)
    assert "Applied AI first" in draft and "## Robotics radar" in draft
    written = draft.replace(brief.MOVES_DRAFT, "**1. Write evals.**").replace(brief.LATEST_DRAFT, "- [A](https://a)")
    kept = brief.keep_pick(written, draft)
    assert "**1. Write evals.**" in kept and "- [A](https://a)" in kept
    assert "_Not written yet." in kept  # the unwritten robotics pick stays replaceable


def test_the_30_second_box_repeats_the_briefs_own_sections():
    draft = brief.render(DAY, 9, [], {}, DAY, [], [], None)
    assert draft.index(brief.GLANCE_START) < draft.index("## Start doing now")
    empty = brief.glance(draft)
    assert "| **Do** | No move this week |" in empty and "| **Apply** | None this week |" in empty
    full = draft.replace(brief.MOVES_DRAFT, "**1. Test your tests** (Evals)").replace(
        brief.LATEST_DRAFT, "- [Tool v1](https://t) (T, release). Line.\n- [Second](https://u) (U). Line.").replace(
        brief.OPPS_DRAFT, "- **Job:** [Engineer | Lab](https://j). Rolling.")
    full = full.split(brief.PICK_START)[0] + brief.PICK_START + "\n**robot hands**\n\n**What it is.** x\n" + brief.PICK_END + full.split(brief.PICK_END)[1]
    box = brief.glance(full).split(brief.GLANCE_END)[0]
    assert "| **Do** | Test your tests |" in box and "| **Try or read** | [Tool v1](https://t) |" in box
    assert "| **Apply** | [Engineer / Lab](https://j) |" in box and "| **Study** | robot hands (robotics, a long shot) |" in box
    assert brief.glance(brief.glance(full)) == brief.glance(full)


def test_the_box_prefers_an_opportunity_open_to_anyone():
    phd = "- **Fellowship:** [PhD award](https://p). Deadline 15 Jan. Only for: full-time PhD students. Fits: evals."
    job = "- **Job:** [Engineer](https://j). Rolling. Check: no degree stated."
    assert brief.apply_to(f"{phd}\n{job}") == "[Engineer](https://j)"
    assert brief.apply_to(phd) == "[PhD award](https://p) (only for full-time PhD students)"
    assert brief.apply_to("None this week") == ""


def test_topic_tables_lead_with_growth_and_fold_the_rest():
    r = {"topic": "robot hands", "score": 2.5, "mode": "trend", "arxiv": [1, 2, 3], "github": [1, 1, 1], "early": True,
         "g_burst_arxiv": 1.0, "g_burst_github": 1.0, "g_trend_arxiv": 7.0, "g_trend_github": 3.0, "first_flag": "2026-07-06"}
    t = brief.render(DAY, 9, [r], {}, DAY, [], [], None)
    assert "| **robot hands** | 7.0× | [6](" in t
    assert t.index("7.0× | [6]") < t.index("<details>") < t.index("| **robot hands** | 2.50 |") < t.index("</details>")


def _down(*_a, **_k):
    raise urllib.error.URLError("timed out")


def _sandbox(tmp_path, monkeypatch):
    for name in ("BRIEFS", "DATA"):
        monkeypatch.setattr(brief, name, tmp_path / name.lower())
    monkeypatch.setattr(brief, "TRENDS", tmp_path / "Trends.csv")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief.arxiv_bulk, "papers", _corpus)


def test_an_outage_costs_robotics_not_the_brief(tmp_path, monkeypatch):
    from bleedingedge import notify
    _sandbox(tmp_path, monkeypatch)
    said = []
    monkeypatch.setattr(brief.arxiv_bulk, "update", _down)
    out = brief.main(DAY, log=said.append)
    text = out.read_text()
    assert text.count("Not checked this week: arXiv didn't answer") == 4 and "None this week." not in text
    assert "No early robotics topic" not in text and "Candidates:" not in text
    assert "- Paper counts:" not in text and "- New repos:" not in text and text.count("The rest of the brief") == 1
    assert any("ROBOTICS NOT CHECKED" in s for s in said)
    assert not (tmp_path / "Trends.csv").exists() and not list((tmp_path / "data").glob("*.json"))  # nothing partial is kept
    assert not notify.finished(out)
    for draft in (brief.MOVES_DRAFT, brief.LATEST_DRAFT, brief.CLAUDE_DRAFT, brief.OPPS_DRAFT, brief.STORIES_DRAFT):
        text = text.replace(draft, "**1. Written.**")
    out.write_text(text)
    assert not notify.finished(out)            # the 30-second box is still empty
    out.write_text(brief.glance(text))
    assert notify.finished(out) and "No robotics pick this week" in brief.glance(text)

    # GitHub down says so too, and a later good run fills robotics in and keeps what was written.
    monkeypatch.setattr(brief.github, "dates", _down)
    assert "GitHub didn't answer" in brief.main(DAY, update=False, log=said.append).read_text()
    gh = [DAY - timedelta(days=28 * k + 3) for k in (1, 2, 3)] + [DAY - timedelta(days=j + 1) for j in range(12)]
    monkeypatch.setattr(brief.github, "dates", lambda phrases, start, end: gh)
    good = brief.main(DAY, update=False, log=said.append).read_text()
    assert "Not checked this week" not in good and "**magnetic skin gripper**" in good and "**1. Written.**" in good

    # An outage on a re-run leaves the good brief alone.
    monkeypatch.setattr(brief.arxiv_bulk, "update", _down)
    assert brief.main(DAY, log=said.append).read_text() == good


def test_a_lost_connection_is_not_blamed_on_arxiv(tmp_path, monkeypatch):
    _sandbox(tmp_path, monkeypatch)
    tries, waits, up = [], [], [False]

    def update(log):
        tries.append(1)
        if not up[0]:
            raise urllib.error.URLError("no route")
    monkeypatch.setattr(brief.arxiv_bulk, "update", update)
    monkeypatch.setattr(brief, "online", lambda: up[0])
    monkeypatch.setattr(brief, "wait_online", lambda log: waits.append(1) or (len(waits) > 1 and up.__setitem__(0, True)))
    monkeypatch.setattr(brief.github, "dates", lambda phrases, start, end: [DAY - timedelta(days=j + 1) for j in range(12)])
    assert "Not checked this week" not in brief.main(DAY, log=lambda *_: None).read_text() and len(tries) == 2


def test_waiting_for_the_internet_ends(monkeypatch):
    from bleedingedge import http
    slept, said, answers = [], [], iter([False, False, True])
    monkeypatch.setattr(http.time, "sleep", slept.append)
    monkeypatch.setattr(http, "online", lambda: next(answers))
    http.wait_online(said.append)
    assert slept == [60, 60] and len(said) == 1
    monkeypatch.setattr(http, "online", lambda: False)
    with pytest.raises(SystemExit) as stop:
        http.wait_online(said.append)
    assert stop.value.code == http.OFFLINE and len(slept) == 32 and "OFFLINE" in said[-1]


def test_the_weekly_top_up_gives_up_in_minutes_and_keeps_its_place(tmp_path, monkeypatch):
    from bleedingedge.sources import arxiv_bulk as ab
    monkeypatch.setattr(ab, "DIR", tmp_path)
    monkeypatch.setattr(ab, "STATE", tmp_path / "state.json")
    ab.STATE.write_text('{"page": 1, "token": null, "done": true, "updated": "2026-12-21"}')
    spent = []
    monkeypatch.setattr(ab.time, "sleep", spent.append)

    def asked(req, timeout):
        spent.append(timeout)
        raise urllib.error.HTTPError(req.full_url, 503, "busy", {"Retry-After": "86400"}, None)
    monkeypatch.setattr(ab.urllib.request, "urlopen", asked)
    with pytest.raises(urllib.error.HTTPError):
        ab.update(log=lambda *_: None)
    assert spent.count(90) == 4 and max(spent) <= 300        # a day-long Retry-After is capped
    assert "2026-12-21" in ab.STATE.read_text()              # next week starts from the same date
