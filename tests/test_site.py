import json
import re

import pytest

from bleedingedge import brief, daily, site

GRID = "2023-10-23"


def _rec(topic, score, early, heating=True, papers=(1, 2, 3)):
    arxiv = [0] * 37 + list(papers)
    return {"topic": topic, "arxiv": arxiv, "github": [1] * 40, "score": score, "early": early,
            "heating": heating, "g_trend_arxiv": 3.0, "g_trend_github": 2.0, "first_flag": "2026-06-01"}


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(brief, "DATA", tmp_path / "data_briefs")
    monkeypatch.setattr(brief, "BRIEFS", tmp_path / "briefs")
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief, "TRENDS", tmp_path / "Trends.csv")
    (tmp_path / "data_briefs").mkdir()
    (tmp_path / "briefs").mkdir()
    old = _rec("old topic", 2.0, True)
    small = _rec("small new", 2.5, True)
    big = _rec("big crowd", 4.0, False, papers=(10, 10, 15))
    mature = _rec("small mature", 1.5, False)
    (tmp_path / "data_briefs" / "2026-11-09.json").write_text(json.dumps(
        {"date": "2026-11-09", "grid_start": GRID, "heating": [old], "early": [old]}))
    (tmp_path / "data_briefs" / "2026-11-16.json").write_text(json.dumps(
        {"date": "2026-11-16", "grid_start": GRID, "heating": [big, small, mature], "early": [small]}))
    (tmp_path / "Picks.csv").write_text(
        "date,topic,first_step,papers_12w,bar,due,peak_12w,peak_on,status,checked_on\n"
        "2026-11-16,small new,https://arxiv.org/abs/1,6,24,2027-11-16,7,2026-11-17,open,2026-11-18\n")
    (tmp_path / "briefs" / "2026-11-16.md").write_text(
        "**What it is.** Robots that learn small things. A second sentence that is left out.\n")
    (tmp_path / "Trends.csv").write_text(
        "date,topic,arxiv_12w,score\n2026-11-16,small new,6,2.5\n2026-11-16,unflagged,3,\n2026-11-16,elsewhere,9,1.2\n")
    return tmp_path


def test_status_follows_the_brief_rules(paths):
    t = {r["topic"]: r for r in site.build()["topics"]}
    assert t["small new"]["status"] == "Early"
    assert t["big crowd"]["status"] == "Consensus"       # 35 papers in 12 weeks: past the line of 30
    assert t["small mature"]["status"] == "Heating"
    assert t["old topic"]["status"] == "Not flagged this week" and t["old topic"]["last_flagged"] == "2026-11-09"


def test_this_weeks_topics_come_first_by_score(paths):
    assert [r["topic"] for r in site.build()["topics"]] == ["big crowd", "small new", "small mature", "old topic"]


def test_series_windows_end_the_day_before_the_brief(paths):
    s = [r for r in site.build()["series"] if r["topic"] == "small new"]
    assert len(s) == 40 and s[0]["window_end"] == "2023-11-19" and s[-1]["window_end"] == "2026-11-15"
    assert s[-1]["papers"] == 3 and s[-1]["new_repos"] == 1


def test_picks_carry_the_brief_words_and_the_grade(paths):
    p = site.build()["picks"][0]
    assert p["what_it_is"] == "Robots that learn small things."
    assert (p["bar"], p["peak_12w"], p["status"]) == (24, 7, "open")
    assert p["brief"].endswith("/briefs/2026-11-16.md")
    assert next(r for r in site.build()["topics"] if r["topic"] == "small new")["picked_on"] == "2026-11-16"


def test_scores_only_for_covered_topics_with_a_score(paths):
    assert [r["topic"] for r in site.build()["scores"]] == ["small new"]


def test_written_files_carry_their_code_and_inputs(paths, tmp_path):
    out = site.write(tmp_path / "site")
    d = json.loads(out["topics"].read_text())
    assert d["meta"][0]["label"] == "site.py" and "def build" in d["meta"][0]["value"]
    assert set(out) == {"topics", "series", "scores", "picks", "record", "days"}


def test_record_matches_the_brief(paths):
    r = site.record()[0]
    assert f"**{r['took_off']} of {r['flagged']} flagged topics" in brief.record()


def test_fragments_are_left_out_unless_picked(paths, monkeypatch):
    from bleedingedge import daily
    (paths / "Fragments.csv").write_text("phrase,added,reason\nbig crowd,2026-11-19,x\nsmall new,2026-11-19,x\n")
    monkeypatch.setattr(daily, "FRAGMENTS", paths / "Fragments.csv")
    topics = [r["topic"] for r in site.build()["topics"]]
    assert "big crowd" not in topics and "small new" in topics      # a pick always stays


def test_explainers_ride_along_with_their_topic(paths, monkeypatch):
    monkeypatch.setattr(brief, "ROOT", paths)
    (paths / "data").mkdir()
    (paths / "data" / "Explainers.json").write_text(json.dumps({"small new": {
        "what": "W", "why": "Y", "sources": [{"url": "https://arxiv.org/abs/1", "title": "t"}]}}))
    t = {r["topic"]: r for r in site.build()["topics"]}
    assert (t["small new"]["plain_what"], t["small new"]["plain_why"]) == ("W", "Y")
    assert t["small new"]["plain_sources"][0]["title"] == "t" and t["big crowd"]["plain_what"] == ""


def _day(d, topic="flow policies", n=2, deadlines=()):
    return {"date": d, "pick": topic, "lead": "", "lead_paper": "", "step": "Read.", "question": "", "next": "",
            "topics": [{"topic": topic, "is_pick": True, "search": "https://export.arxiv.org/x",
                        "papers": [{"id": f"2612.{d[-2:]}{k}", "title": f"Paper {k}", "line": "", "abstract": "A.",
                                    "url": "https://arxiv.org/abs/x", "submitted": d} for k in range(n)]}],
            "deadlines": [{"name": x, "url": "https://a", "deadline": "2026-12-10", "days": 7} for x in deadlines]}


def test_days_keep_the_last_14_and_flatten_to_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(site, "DAYS", tmp_path)
    for d in ("2026-11-18", "2026-11-19", "2026-12-02", "2026-12-03"):
        (tmp_path / f"{d}.json").write_text(json.dumps(_day(d, deadlines=("RSS",) if d == "2026-12-02" else ())))
    from datetime import date
    rows = site.days(date(2026, 12, 2))
    assert sorted({r["date"] for r in rows}) == ["2026-11-19", "2026-12-02"]     # 18 Nov is 15 days back; 3 Dec is later
    day = next(r for r in rows if r["kind"] == "day" and r["date"] == "2026-12-02")
    assert (day["papers"], day["topics"], day["deadlines"]) == (2, 1, 1)
    papers = [r for r in rows if r["kind"] == "paper" and r["date"] == "2026-12-02"]
    assert [p["title"] for p in papers] == ["Paper 0", "Paper 1"] and papers[0]["is_pick"]


def test_the_steps_bet_link_and_answer_reach_the_page_and_old_days_have_none(tmp_path, monkeypatch):
    from datetime import date
    monkeypatch.setattr(site, "DAYS", tmp_path)
    new = _day("2026-12-02") | {"choices": ["Files", "People"], "how": "Open a.csv.", "step_url": "https://github.com/a/b",
                                "answer": {"question": "Which?", "text": "① Files\nAll of them do.", "first": "Write 10."}}
    (tmp_path / "2026-12-02.json").write_text(json.dumps(new))
    (tmp_path / "2026-12-01.json").write_text(json.dumps(_day("2026-12-01")))
    old, day = [r for r in site.days(date(2026, 12, 2)) if r["kind"] == "day"]
    keys = ("choices", "how", "step_url", "bet", "answer", "first")
    assert [day[k] for k in keys] == ["① Files\n② People", "Open a.csv.", "https://github.com/a/b", "Which?", "① Files\nAll of them do.", "Write 10."]
    assert [old[k] for k in keys] == [""] * 6


def test_no_days_yet_is_an_empty_list(tmp_path, monkeypatch):
    monkeypatch.setattr(site, "DAYS", tmp_path / "missing")
    assert site.days() == []


def test_updates_become_rows_and_old_days_without_them_still_load(tmp_path, monkeypatch):
    from datetime import date
    monkeypatch.setattr(site, "DAYS", tmp_path)
    new = _day("2026-12-02") | {"story": {"title": "A move", "url": "https://s"},
                                "releases": [{"kind": "tool", "source": "vLLM", "title": "v1", "plain": "A faster server", "url": "https://v", "points": "", "line": "L"},
                                             {"kind": "forum", "source": "HN", "title": "Old", "url": "https://o", "published": "2026-11-28", "earlier": True},
                                             {"kind": "forum", "source": "HN", "title": "New", "url": "https://n", "published": "2026-12-02", "earlier": ""}],
                                "insight": "Test your prompts again.", "point": "Test again"}
    (tmp_path / "2026-12-02.json").write_text(json.dumps(new))
    (tmp_path / "2026-12-01.json").write_text(json.dumps(_day("2026-12-01")))
    rows = site.days(date(2026, 12, 2))
    assert [r["updates"] for r in rows if r["kind"] == "day"] == [0, 3]
    assert [r["point"] for r in rows if r["kind"] == "day"] == ["", "Test again"]
    assert [r["insight"] for r in rows if r["kind"] == "day"] == ["", "Test your prompts again."]      # days before 28 Dec have none
    assert [r["from_day"] for r in rows if r["kind"] == "update"] == ["", "2026-11-28", ""]
    up = next(r for r in rows if r["kind"] == "update")
    assert (up["from"], up["title"], up["plain"], up["line"]) == ("tool", "v1", "A faster server", "L")
    assert {r["plain"] for r in rows if r["kind"] == "paper"} == {""} and [r["plain"] for r in rows if r["kind"] == "update"] == ["A faster server", "", ""]      # old days have none
    assert next(r for r in rows if r["kind"] == "day" and r["date"] == "2026-12-02")["lead_url"] == "https://s"


def test_a_plain_name_is_shown_beside_the_topic_never_instead_of_it(paths, monkeypatch):
    monkeypatch.setattr(site, "plain_names", lambda: {"small new": "Robots that learn small things"})
    d = site.build()
    t = {r["topic"]: r["name"] for r in d["topics"]}
    assert t["small new"] == "Robots that learn small things"
    assert t["big crowd"] == "big crowd"                 # none written: the topic itself
    assert (d["picks"][0]["topic"], d["picks"][0]["name"]) == ("small new", "Robots that learn small things")


def test_the_page_and_the_email_agree_on_which_steps_are_for_making():
    import re
    from bleedingedge import daily
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    words = re.search(r"const MAKING = /\^\(([a-z|]+)\)", page)[1]
    assert words in daily.MAKING.pattern


def test_the_page_opens_with_the_days_insight_then_its_task():
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    at = [page.index(f'id="{x}"') for x in ("td-insight", "td-point", "td-step", "td-updates", "td-papers", "td-dl", "td-bet", "radar", "record", "pick")]
    assert at == sorted(at)


def test_the_page_shows_the_days_plain_task_line():
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    assert page.index('id="td-today"') < page.index('data-draw="td-question"') and "r.today ? 'today' : 'pick'" in page


def test_the_first_view_is_labelled_blocks_with_the_details_folded():
    """2026-12-31: "impossible to look at ... dense tiny / not easily categorized info"."""
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    today = page[page.index('id="today"'):page.index('id="radar"')]
    for label in ("Learn", "Do <span>", "News <span", "New papers <span", "Deadlines"):
        assert f'class="br-label">{label}' in today
    for folded in ("td-insight", "td-step", "td-question", "td-answer", "td-next"):         # long text sits inside a <details>
        before = today[:today.index(f'data-draw="{folded}"')]
        assert before.count("<details") > before.count("</details>"), folded


def test_each_kind_of_block_has_its_own_colour_and_the_lower_half_is_blocks_too():
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    hues = re.findall(r"^#td-(updates|papers|dl|bet)[^{]*\{ --c: (#\w+); --c-deep: #\w+; \}", page, re.M)
    assert len(hues) == 4 and len({c for _, c in hues}) == 4
    email = {"updates": "News", "papers": "New papers", "dl": "Deadlines", "bet": "Yesterday's guess"}
    assert all(c.lower() == daily.HUES[email[k]][0] for k, c in hues)                       # the page and the email share their colours
    assert "border-top: 6px" not in page                                                    # "still a bit jarring": no thick caps
    assert "--cds-text-" not in page                     # chart labels use the page's own text colour, so they read in dark too
    for part in ("pick", "history", "cooling", "picks-section"):
        assert f'<section class="br-block" id="{part}"' in page
    low = page[page.index('id="radar"'):page.index('id="definitions"')]
    for folded in ("pick-plain", "plain", "chart-repos", "sel-scores", "chg-new-names"):
        before = low[:low.index(f'data-draw="{folded}"')]
        assert before.count("<details") > before.count("</details>"), folded


def test_past_picks_are_rows_with_a_bar_and_your_marks_open_with_a_tap():
    page = (site.br.ROOT / "web" / "radar.html").read_text()
    block = page[page.index('id="picks-section"'):]
    assert "<table" not in block[:block.index("</section>")] and 'data-draw="picks-score"' in block
    draw = page[page.index("dash.draw('picks-rows'"):]
    draw = draw[:draw.index("</script>")]
    assert "saveMark(p.date, { taste:" in draw and "saveMark(p.date, { acted:" in draw      # both marks still save
    assert "...justSaved[date] };" in page                                                   # a second quick mark keeps the first
    assert "row.open = open.has(" in draw                                                    # saving one doesn't close the row


def test_the_page_and_the_email_use_one_font():
    from bleedingedge import daily
    css = (site.br.ROOT / "web" / "radar.html").read_text().split("</style>")[0]
    assert "--font-anthropic" not in css and set(re.findall(r"font-family: ([^;]+);", css)) == {"var(--br-font)"}
    clean = lambda v: re.sub(r"\s", "", v)
    assert clean(re.search(r"--br-font: ([^;]+);", css)[1]) == clean(daily.SANS)
    assert "Georgia" not in open(daily.__file__).read()
