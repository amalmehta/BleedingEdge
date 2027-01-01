import json
import re
from datetime import date

import pytest

from bleedingedge import brief, daily, feedback

TUE, SAT = date(2026, 11, 24), date(2026, 11, 29)  # SAT: a quiet Sunday, 2 days before "Soon"


def feed(*papers):
    entries = "".join(
        f"<entry><id>http://arxiv.org/abs/{p[0]}v1</id><title>{p[1]}</title>"
        f"<summary>{p[2] if len(p) > 2 else ''}</summary>"
        f"<published>2026-11-22T10:00:00Z</published></entry>" for p in papers)
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'


EMPTY = feed()


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(brief, "PICKS", tmp_path / "Picks.csv")
    monkeypatch.setattr(brief, "DATA", tmp_path / "briefs")
    monkeypatch.setattr(daily, "plain_names", lambda: {})     # the real file names "flow policies"
    monkeypatch.setattr(daily, "OPPORTUNITIES", tmp_path / "Opportunities.csv")
    monkeypatch.setattr(daily, "OUT", tmp_path / "email.json")
    monkeypatch.setattr(daily, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(daily, "THREAD", tmp_path / "thread.json")
    monkeypatch.setattr(daily, "STEPS", tmp_path / "steps")
    monkeypatch.setattr(daily, "MOVES", tmp_path / "moves")
    monkeypatch.setattr(daily, "DAYS", tmp_path / "days")
    monkeypatch.setattr(daily, "FRAGMENTS", tmp_path / "Fragments.csv")
    monkeypatch.setattr(feedback, "FEEDBACK", tmp_path / "private" / "Feedback.csv")
    (tmp_path / "briefs").mkdir()
    (tmp_path / "steps").mkdir()
    (tmp_path / "Picks.csv").write_text("date,topic,first_step\n2026-11-23,flow policies,https://arxiv.org/abs/1\n")
    (tmp_path / "briefs" / "2026-11-23.json").write_text(json.dumps({"early": [
        {"topic": "flow policies", "score": 3}, {"topic": "b", "score": 2.5}, {"topic": "c", "score": 2},
        {"topic": "d", "score": 1.8}, {"topic": "e", "score": 1}]}))
    (tmp_path / "steps" / "2026-11-23.json").write_text(json.dumps(
        {"pick": "flow policies", "pieces": {str(TUE): "Read section 1."}}))
    (tmp_path / "Opportunities.csv").write_text(
        "date,type,name,deadline,url,checked_on\n"
        "2026-11-23,fellowship,Soon,2026-12-01,https://a,2026-11-23\n"
        "2026-11-23,job,Rolling,rolling,https://b,2026-11-23\n"
        "2026-11-23,grant,Far,2027-03-01,https://c,2026-11-23\n")
    return tmp_path


def fetch_map(by_phrase):
    return lambda url: next((f for p, f in by_phrase.items() if p.replace(" ", "%20") in url), EMPTY)


def test_watches_the_pick_then_the_top_early_topics(paths):
    assert daily.watched(TUE) == ["flow policies", "b", "c", "d"]


def test_quiet_day_sends_nothing(paths):
    e = daily.compose(SAT, "https://site", lambda url: EMPTY)
    assert e["send"] is False and e["subject"] == ""


def test_tuesday_gets_its_step_and_the_site_link_rides_along(paths):
    e = daily.compose(TUE, "https://site", lambda url: EMPTY)
    assert e["send"] and e["subject"] == "BleedingEdge: Today's 30 minutes: flow policies" and "Read section 1." in e["text"]
    assert "https://site" in e["text"]


def test_no_step_on_saturday_even_if_written(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {str(SAT): "x"}}))
    assert daily.todays_step(SAT) == ""


def test_deadline_reminders_only_on_14_7_3_1_days(paths):
    assert [r["name"] for r in daily.deadlines(date(2026, 11, 24))] == ["Soon"]      # 7 days
    assert daily.deadlines(date(2026, 11, 25)) == []                                  # 6 days
    assert daily.deadlines(date(2026, 11, 30))[0]["days"] == 1


def test_a_reminder_says_who_can_apply(paths, monkeypatch):
    monkeypatch.setattr(daily.br, "BRIEFS", paths)
    brief = paths / "2026-11-23.md"
    brief.write_text("- **Fellowship:** [Soon](https://a). Deadline 1 Dec. Only for: full-time PhD students. Fits: x.\n")
    assert daily.deadlines(TUE)[0]["name"] == "Soon (only for full-time PhD students)"
    e = daily.compose(TUE, "", lambda url: EMPTY)
    assert "Soon (only for full-time PhD students): closes 1 Dec" in e["text"]
    assert e["day"]["deadlines"][0]["name"] == "Soon (only for full-time PhD students)"
    assert ">Soon</a>" in e["html"] and "by 1 Dec, only for full-time PhD students</span>" in e["html"]     # the condition goes in the small line
    brief.write_text("- **Fellowship:** [Other](https://z). Only for: someone else.\n- **Fellowship:** [Soon](https://a). Fits: x.\n")
    assert daily.deadlines(TUE)[0]["name"] == "Soon"


def test_new_papers_once_and_only_after_a_send(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "A flow paper"), ("2611.00002", "Another"))})
    e = daily.compose(SAT, "", f)
    assert e["send"] and e["subject"] == "BleedingEdge: A flow paper" and "2 new papers" in e["html"] and "YOUR PICK: FLOW POLICIES" in e["text"]
    assert daily.compose(SAT, "", f)["send"]          # not sent yet, so still new
    daily.mark_sent()
    assert daily.compose(SAT, "", f)["send"] is False


def test_a_paper_under_two_topics_shows_once(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "Shared")), "b": feed(("2611.00001", "Shared"))})
    e = daily.compose(SAT, "", f)
    assert e["paper_ids"] == ["2611.00001"] and e["subject"] == "BleedingEdge: Shared"


def test_long_lists_are_cut_to_three(paths):
    f = fetch_map({"flow policies": feed(*[(f"2611.0000{i}", f"P{i}") for i in range(5)])})
    e = daily.compose(SAT, "", f)
    assert "and 2 more" in e["text"] and len(e["paper_ids"]) == 5


def test_titles_are_escaped_in_html(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "x &lt;script&gt;"))})
    assert "<script>" not in daily.compose(SAT, "", f)["html"]


def test_no_pick_still_watches_early_topics_and_keeps_the_weeks_step(paths):
    (paths / "Picks.csv").write_text("date,topic,first_step\n")
    # Since 2026-12-15 the step can come from a move, so it doesn't need a robotics pick.
    assert daily.watched(TUE) == ["flow policies", "b", "c", "d"] and daily.todays_step(TUE) == "Read section 1."
    assert daily.todays_step(date(2026, 12, 1)) == ""             # last week's steps file has expired


def test_fragments_are_never_watched(paths):
    (paths / "Fragments.csv").write_text("phrase,added,reason\nb,2026-11-19,fragment\n")
    assert daily.watched(TUE) == ["flow policies", "c", "d", "e"]


def test_muted_topics_are_not_watched_and_wanted_ones_come_first(paths):
    feedback.add("2026-11-23", "m1", "less", "b")
    feedback.add("2026-11-23", "m2", "more", "old favourite")
    assert daily.watched(TUE) == ["flow policies", "old favourite", "c", "d"]


def test_muting_the_pick_stops_its_papers(paths):
    feedback.add("2026-11-23", "m1", "less", "flow policies")
    assert "flow policies" not in daily.watched(TUE)


def test_feedback_is_a_reply_not_a_link(paths):
    e = daily.compose(TUE, "https://site", fetch_map({"flow policies": feed(("2611.00001", "A"))}))
    assert "mailto:" not in e["html"] and all("Reply in your own words" in e[k] for k in ("html", "text"))


def test_at_most_three_papers_over_all_topics_and_those_with_a_line_first(paths):
    f = fetch_map({"flow policies": feed(*[(f"2611.0000{i}", f"P{i}") for i in range(4)]),
                   "%22b%22": feed(("2611.00010", "B0", "It learns."), ("2611.00011", "B1"))})
    e = daily.compose(SAT, "https://site", f)
    assert [t in e["text"] for t in ("P0", "P1", "P2", "B0", "B1")] == [True, True, False, True, False]     # topics take turns
    assert e["text"].count("and 3 more on today's page") == 1 and len(e["paper_ids"]) == 6
    e = daily.compose(SAT, "https://site", f, hooks={"lines": {"2611.00003": "P3 says this.", "2611.00011": "B1 says this."}})
    assert [t in e["text"] for t in ("- P3", "- B1", "- P0", "- P1", "- B0")] == [True, True, False, False, False]     # no bare titles beside them
    assert "and 4 more on today's page" in e["text"] and len(e["paper_ids"]) == 6


# Hooks: the task's lines are kept only when their source backs them.
ABS = "Across 124 sites, no policy completed a single humanoid task; success fell from 98.9% to 12%."
HOOKED = {"flow policies": feed(("2611.00001", "A flow paper", ABS), ("2611.00002", "Another", "No numbers here."))}


STORY = {"paper": "2611.00001", "headline": "No robot finished a humanoid task anywhere it was tried",
         "teaser": "and the winners in one place lost in the next",
         "paragraphs": [{"label": "The idea", "text": "Across 124 sites, no policy completed one humanoid task. Not one."},
                        {"text": "Success fell from 98.9% to 12% on humanoids."}]}


def test_a_checked_story_leads_on_a_day_without_a_step(paths):
    hooks = {"story": STORY, "lines": {"2611.00002": "A second take."}}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks=hooks)
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: No robot finished a humanoid task anywhere it was tried"
    assert "FLOW POLICIES · A TOPIC YOU WATCH" not in e["text"] and "YOUR PICK · FLOW POLICIES" in e["text"]
    assert "and the winners in one place lost in the next" in e["html"].split("</div>")[0]      # the inbox preview
    html = e["html"]
    t = e["text"]
    assert t.index("No robot finished") < t.index("THE IDEA") < t.index("ALSO NEW") < t.index("A second take.")
    assert html.index(">Learn<") < html.index("No robot finished") < html.index(">New papers") < html.index("Another")
    assert "The idea" not in html and "A flow paper" not in html                              # the long parts are on the page
    assert "A second take." not in html                                                       # a paper is one headline since 2027-01-01
    assert e["day"]["lead"] == STORY["headline"] and e["day"]["lead_paper"] == "2611.00001"


def test_a_story_heading_never_repeats_one_of_the_emails_own(paths):
    for label in ("Today's step", "today’s step", "Yesterday's bet", "Yesterday's guess"):
        story = STORY | {"paragraphs": [STORY["paragraphs"][0] | {"label": label}, STORY["paragraphs"][1]]}
        e = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": story})
        assert len(e["dropped"]) == 1 and f"paragraph 1 label: {label!r} is a heading the email already uses" in e["dropped"][0]
        assert "no policy completed" in e["text"] and label.upper() not in e["text"]      # the paragraph stays, without the heading


def test_on_a_step_day_the_story_must_be_the_picks_paper(paths):
    (paths / "Picks.csv").write_text("date,topic,first_step\n2026-11-23,flow policies,https://arxiv.org/abs/2611.00009\n")
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {str(TUE): "Read section 1 and check Table 3."}}))
    pick_feed = feed(("2611.00009", "The pick paper", "Two hands pass a cube; the full method reaches 42.7%."))
    f = lambda url: pick_feed if "id_list=2611.00009" in url else fetch_map(HOOKED)(url)
    other = daily.compose(TUE, "", f, hooks={"story": STORY})
    assert other["dropped"][0].startswith("story: paper '2611.00001' isn't this week's pick paper")
    story = {"paper": "2611.00009", "headline": "Why a robot hand has to imagine the object",
             "paragraphs": [{"text": "The full method reaches 42.7% with two hands."}]}
    hooks = {"story": story, "today": "Read section 1 and check a table", "question": "Which removed part hurts most?", "choices": ["Geometry", "Tokens", "World model"],
             "how": "Guess first, then read section 1 and check Table 3."}
    e = daily.compose(TUE, "", f, hooks=hooks)
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: Why a robot hand has to imagine the object"
    assert "THE STORY BEHIND THIS WEEK'S PROJECT" in e["text"] and "\nFlow policies" in e["text"]
    assert "① Geometry   ② Tokens   ③ World model" in e["text"] and "① Geometry" not in e["html"]
    assert "Read section 1 and check a table" in e["html"] and "check Table 3." in e["html"]
    assert e["draft"]["story_paper"]["title"] == "The pick paper"


def test_headlines_carry_no_numbers_and_parts_keep_their_budget(paths):
    s = STORY | {"headline": "Success fell to 12% on humanoids", "teaser": "Across 124 sites"}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": s})
    assert "story headline: too many numbers (at most 0)" in e["dropped"]
    assert any(d.startswith("story: needs a headline") for d in e["dropped"]) and "story" not in e["hooks"]
    many = STORY | {"paragraphs": [{"text": "Across 124 sites success fell from 98.9% to 12%."}]}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": many})
    assert "story paragraph 1: too many numbers (at most 2)" in e["dropped"]
    assert daily.compose(SAT, "", fetch_map(HOOKED), hooks={"lead": {"paper": "x", "text": "y"}})["dropped"][0].startswith("lead: no longer used")


def test_hooks_with_numbers_not_in_the_source_are_dropped(paths):
    hooks = {"story": STORY | {"paragraphs": [{"text": "Doubles success at 200 sites."}]},
             "lines": {"2611.00002": "Doubles success to 90%.", "9999.99999": "Not in the email."},
             "question": "What is the teacher?", "next": "What comes next?"}
    e = daily.compose(TUE, "", fetch_map(HOOKED), hooks=hooks)
    assert e["subject"] == "BleedingEdge: What is the teacher?"           # story dropped, question kept
    assert "200" not in e["text"] and "90%" not in e["text"]
    assert any("9999.99999" in d for d in e["dropped"]) and any(d.startswith("next: no step") for d in e["dropped"])


def test_hype_long_and_non_questions_are_dropped(paths):
    hooks = {"lines": {"2611.00001": "A groundbreaking result.", "2611.00002": " ".join(["word"] * 29)},
             "question": "Read section 1."}
    e = daily.compose(TUE, "", fetch_map(HOOKED), hooks=hooks)
    assert e["hooks"] == {"lines": {}, "skip": []} and len(e["dropped"]) == 3
    assert e["subject"] == "BleedingEdge: Today's 30 minutes: flow policies"
    assert any("over 25 words (it has 29)" in d for d in e["dropped"])
    hooks["lines"]["2611.00002"] = " ".join(["word"] * 28)                 # a few words over isn't worth losing the line
    assert "2611.00002" in daily.compose(TUE, "", fetch_map(HOOKED), hooks=hooks)["hooks"]["lines"]


def test_skipped_papers_go_to_todays_page_not_the_email(paths):
    e = daily.compose(SAT, "https://site", fetch_map(HOOKED), hooks={"skip": ["2611.00002", "nope"]})
    assert e["hooks"]["skip"] == ["2611.00002"] and "Another" not in e["html"] and "and 1 more on today's page" in e["text"]
    assert "2611.00002" in e["paper_ids"]                                 # still counted as emailed


def test_figures_come_from_the_papers_own_html_page():
    page = ('<figure><img src="2611.00001v2/teaser.png"><figcaption>Figure 1: The robot &amp; the cube.</figcaption></figure>'
            '<figure><img src="https://static.arxiv.org/logo.svg"></figure>'
            '<figure><img src="x2.png"><figcaption><span>Figure 2:</span> Results.</figcaption></figure>')
    p = {"id": "2611.00001", "version": "v2"}
    figs = daily.figures(p, lambda url: page if url == "https://arxiv.org/html/2611.00001v2" else "")
    assert figs == [{"url": "https://arxiv.org/html/2611.00001v2/teaser.png", "caption": "Figure 1: The robot & the cube."},
                    {"url": "https://arxiv.org/html/2611.00001v2/x2.png", "caption": "Figure 2: Results."}]
    assert daily.figures({"id": "1", "version": ""}) == []
    def missing(url):
        raise OSError("404")
    assert daily.figures(p, missing) == []


def test_a_story_figure_is_one_the_paper_has(paths):
    page = '<figure><img src="2611.00001v1/f.png"><figcaption>Figure 3: Success at each of 124 sites.</figcaption></figure>'
    f = lambda url: page if url.startswith("https://arxiv.org/html/2611.00001") else fetch_map(HOOKED)(url)
    good = STORY | {"figure": 0, "caption": "Each bar is one of 124 sites."}
    e = daily.compose(SAT, "", f, hooks={"story": good})
    assert "Figure 3 of the paper" in e["text"] and "<img" not in e["html"] and e["html_figure"] == "" and e["attachments"] == []
    e = daily.compose(SAT, "", f, hooks={"story": STORY | {"figure": 4, "caption": "x"}})
    assert "story figure: no figure 4 in the paper's list" in e["dropped"] and "<img" not in e["html"] and "story" in e["hooks"]


def test_tomorrows_question_is_carried_to_the_next_day(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {
        str(TUE): "Read section 1.", "2026-11-25": "Read section 2."}}))
    daily.compose(TUE, "", fetch_map(HOOKED), hooks={"next": "What does section 2 add?"})
    daily.mark_sent()
    assert daily.compose(date(2026, 11, 25), "", lambda url: EMPTY)["draft"]["thread"] == "What does section 2 add?"
    assert daily.thread(date(2026, 11, 27)) == ""                         # only the day after


def test_the_email_links_to_todays_page(paths):
    e = daily.compose(TUE, "https://site", lambda url: EMPTY)
    assert e["text"].splitlines()[1] == "Today's page: https://site"
    assert "Today's page: the details →" in e["html"] and "Today's page" not in daily.compose(TUE, "", lambda url: EMPTY)["html"]


def test_sent_saves_the_day_for_the_website(paths, monkeypatch):
    monkeypatch.setattr(daily, "DAYS", paths / "days")
    f = fetch_map({"flow policies": feed(("2611.00001", "A flow paper", "We reach 93% success."))})
    hooks = {"lines": {"2611.00001": "Reaches 93% success."},
             "story": {"paper": "2611.00001", "headline": "A flow policy that works on real robots",
                       "paragraphs": [{"text": "It reaches 93% success."}]}}
    daily.compose(TUE, "", f, hooks=hooks)
    daily.mark_sent()
    d = json.loads((paths / "days" / f"{TUE}.json").read_text())
    assert d["lead"] == "" and d["step"] == "Read section 1."    # a step day's story must be the pick's paper
    t = d["topics"][0]
    assert t["topic"] == "flow policies" and t["is_pick"]
    assert t["papers"][0]["line"] == "Reaches 93% success." and t["papers"][0]["abstract"] == "We reach 93% success."
    assert d["deadlines"][0]["name"] == "Soon"


def test_a_quiet_compose_saves_no_day(paths, monkeypatch):
    monkeypatch.setattr(daily, "DAYS", paths / "days")
    daily.compose(TUE, "", lambda url: EMPTY)          # composed but never sent
    assert not (paths / "days").exists()


HN_HITS = json.dumps({"hits": [
    {"objectID": "7", "title": "DeepSeek-v4.1-Flash", "url": "https://ds.example/v41", "points": 2321, "created_at": "2026-11-28T03:00:00Z"},
    {"objectID": "8", "title": "A bakery opens", "url": "https://bread.example", "points": 900, "created_at": "2026-11-28T03:00:00Z"}]})


def with_hn(base):
    return lambda url: HN_HITS if "hn.algolia" in url else base(url)


def test_updates_from_labs_and_tools_make_an_email_and_are_marked_sent(paths):
    e = daily.compose(SAT, "", with_hn(lambda url: EMPTY))
    assert e["send"] is True and e["subject"] == "BleedingEdge: DeepSeek-v4.1-Flash"
    assert "FROM LABS AND TOOLS" in e["text"] and "DeepSeek-v4.1-Flash (Hacker News · 2321 points)" in e["text"]
    assert "bakery" not in e["text"]                                  # off-profile
    assert e["day"]["releases"][0]["title"] == "DeepSeek-v4.1-Flash"
    daily.mark_sent()
    assert daily.compose(SAT, "", with_hn(lambda url: EMPTY))["send"] is False   # shown once


def test_an_update_line_is_checked_against_its_own_title(paths):
    rid = __import__("bleedingedge.latest", fromlist=["item_id"]).item_id("https://ds.example/v41")
    ok = daily.compose(SAT, "", with_hn(lambda url: EMPTY), hooks={"lines": {rid: "A new open model from DeepSeek, version 4.1."}})
    assert ok["hooks"]["lines"][rid] and "version 4.1." in ok["text"]
    bad = daily.compose(SAT, "", with_hn(lambda url: EMPTY), hooks={"lines": {rid: "Beats GPT by 30 points."}})
    assert rid not in bad["hooks"]["lines"] and any("numbers not in its source: 30" in d for d in bad["dropped"])


def test_a_move_step_labels_the_card_and_lets_todays_paper_be_the_story(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps(
        {"pick": "write evals for one agent", "kind": "move", "first_step": "https://inspect.example/quickstart",
         "pieces": {str(TUE): "Install Inspect and run its first example."}}))
    e = daily.compose(TUE, "", fetch_map(HOOKED), hooks={"story": STORY})
    assert "story" in e["hooks"] and e["draft"]["story_paper"] is None    # the step isn't a paper
    assert "Write evals for one agent" in e["text"] and "THE STORY BEHIND" not in e["text"]
    assert e["draft"]["step_kind"] == "move"
    assert e["day"]["pick"] == "write evals for one agent"    # the page names the move, not the robotics pick
    assert [t["is_pick"] for t in e["day"]["topics"]] == [t["topic"] == "flow policies" for t in e["day"]["topics"]]
    assert daily.compose(SAT, "", fetch_map(HOOKED))["day"]["pick"] == "flow policies"    # no step: still the pick


# Clean sections (2026-12-21): a fixed order, a contents line, plain words, and yesterday's bet answered.
def test_sections_keep_their_order_and_tomorrow_sits_with_the_step(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {
        str(TUE): "Read section 1.", "2026-11-25": "Read section 2."}}))
    (paths / "Opportunities.csv").write_text("date,type,name,deadline,url,checked_on\n"
                                             "2026-11-23,fellowship,Soon,2026-12-01,https://a,2026-11-23\n")
    e = daily.compose(TUE, "", fetch_map(HOOKED), hooks={"next": "What does section 2 add?"})
    t = e["text"]
    order = [t.index(x) for x in ("TODAY'S TASK", "Tomorrow: What does section 2 add?", "DEADLINES",
                                  "NEW PAPERS")]
    assert order == sorted(order)


def test_a_story_day_lists_whats_in_the_email(paths):
    e = daily.compose(SAT, "", with_hn(fetch_map(HOOKED)), hooks={"story": STORY})
    assert "In this email: The story · 1 update from labs and tools · 1 new paper" in e["text"]
    assert e["text"].index("FROM LABS AND TOOLS") < e["text"].index("ALSO NEW")
    assert "In this email" not in daily.compose(SAT, "", fetch_map(HOOKED))["text"]   # no story: the headline is the list


def test_hard_reading_is_dropped(paths):
    dense = ("Heterogeneous multimodal representations necessitate sophisticated architectural considerations "
             "regarding computational optimization methodologies.")
    s = STORY | {"paragraphs": [{"text": dense}, {"text": "Success fell from 98.9% to 12% on humanoids."}]}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": s})
    assert any(d.startswith("story paragraph 1: reads at grade") for d in e["dropped"])
    assert e["hooks"]["story"]["paragraphs"] == [{"label": "", "text": "Success fell from 98.9% to 12% on humanoids."}]


def test_yesterdays_bet_is_answered_from_its_paper(paths):
    (paths / "Picks.csv").write_text("date,topic,first_step\n2026-11-23,flow policies,https://arxiv.org/abs/2611.00001\n")
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {
        str(TUE): "Read section 1.", "2026-11-25": "Read section 2."}}))
    f = fetch_map(HOOKED | {"id_list=2611.00001": feed(("2611.00001", "A flow paper", ABS))})
    daily.compose(TUE, "", f, hooks={"question": "Which sites did the policy finish?", "choices": ["All", "Some", "None"]})
    daily.mark_sent()
    wed = date(2026, 11, 25)
    good = daily.compose(wed, "", f, hooks={"answer": {"choice": 3, "why": "None: across 124 sites, no policy finished a humanoid task."}})
    assert good["hooks"]["answer"]["label"] == "None"
    assert "YESTERDAY'S GUESS" in good["text"] and "Answer: ③ None" in good["text"]
    assert good["text"].index("TODAY'S TASK") < good["text"].index("YESTERDAY'S GUESS")
    bad = daily.compose(wed, "", f, hooks={"answer": {"choice": 3, "why": "It finished at 40 sites."}})
    assert "answer" not in bad["hooks"] and any("numbers not in its source: 40" in d for d in bad["dropped"])
    assert "answer" not in daily.compose(wed, "", f, hooks={"answer": {"choice": 5, "why": "x"}})["hooks"]
    assert any(d == "answer: no bet yesterday" for d in
               daily.compose(date(2026, 11, 27), "", f, hooks={"answer": {"choice": 1, "why": "x"}})["dropped"])


# Easier to read (2026-12-26): one subject per email, fewer updates, a week strip and text trends.
MOVE = {"move": "Try to cheat your own tests", "focus": "evals", "why": "Public graders leak.",
        "evidence": [{"url": f"https://s{i}.example/post", "date": "2026-11-20", "what": f"Source {i} says so."} for i in (1, 2)],
        "rests_on": "Graders have bugs.", "wrong_if": "No cheat passes.", "first_step": {"text": "x", "url": "https://h.example/start"}}


def with_move(paths, **extra):
    days = [f"2026-11-{d}" for d in (24, 25, 26, 27)]
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps(
        {"pick": "cheat your tests", "kind": "move", "first_step": "https://h.example/start",
         "pieces": {d: "Do a piece." for d in days}} | extra))
    (paths / "moves").mkdir()
    (paths / "moves" / "2026-11-23.json").write_text(json.dumps({"moves": [MOVE]}))


def test_a_moves_step_day_tells_the_moves_story_one_angle_a_day(paths):
    with_move(paths)
    f = lambda url: "<p>Audit of 41 graders.</p>" if "s1.example" in url else fetch_map(HOOKED)(url)
    d = [daily.compose(date(2026, 11, n), "", f)["draft"]["story_paper"] for n in (24, 25, 26, 27)]
    assert [x["url"][8:10] for x in d] == ["s1", "s2", "s2", "s1"]
    assert d[0]["angle"] == "why start this now" and d[3]["angle"] == "what would prove this move wrong"
    assert daily.compose(TUE, "", f, hooks={"story": STORY})["dropped"][0].startswith("story: paper '2611.00001' isn't this week's move")
    story = {"paper": "move", "headline": "Your tests may be easy to cheat", "sketch": ["Write a test", "Cheat it", "Fix it"],
             "paragraphs": [{"text": "An audit looked at 41 graders."}]}
    story_hooks = {"story": story, "today": "Do the first piece"}
    e = daily.compose(TUE, "", f, hooks=story_hooks)
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: Your tests may be easy to cheat"
    assert "THE STORY BEHIND THIS WEEK'S PROJECT" in e["text"] and ">30 min<" in e["html"] and "day 1 of 4" in e["html"] and "Read the source: s1.example" in e["text"]
    assert "Write a test  →  Cheat it  →  Fix it" in e["text"] and ">Cheat it</td>" not in e["html"]      # the task below has its own numbered steps
    daily.mark_sent()
    assert json.loads((paths / "thread.json").read_text())["paper"] == ""      # never looked up on arXiv
    long = daily.compose(TUE, "", f, hooks=story_hooks | {"story": story | {"sketch": ["one two three four five six", "b"]}})
    assert "sketch" not in long["hooks"]["story"] and long["dropped"] == ["story sketch 1: over 5 words (it has 6)"]


def test_the_short_step_must_name_the_file_to_open(paths):
    assert daily.files_in("Read the README and five rows of data/my-pairs.csv, then tests/test.sh. See v1.2 of arXiv 2611.1.") == ["my-pairs.csv", "test.sh"]
    piece = "Read five rows of data/my-pairs.csv. Have two lines on each."
    with_move(paths, pieces={"2026-11-24": piece})
    compose = lambda how: daily.compose(TUE, "", lambda url: EMPTY, hooks={"question": "Which part breaks?", "how": how})
    bad, good = compose("Guess, then compare five rows."), compose("Guess, then compare five rows of my-pairs.csv.")
    assert bad["dropped"] == ["how: name the file to open (my-pairs.csv); the email shows the whole step instead"]
    assert piece in bad["text"] and "Which part breaks?" in bad["text"]
    assert good["dropped"] == [] and "five rows of my-pairs.csv." in good["text"] and piece not in good["text"]


def test_a_bet_comes_from_the_steps_own_files_and_so_does_its_answer(paths, monkeypatch):
    repo = "https://github.com/a/pairs"
    raw = "https://raw.githubusercontent.com/a/pairs/HEAD/"
    files = {raw + "README.md": "# Pairs\nEach row adds a rule.", raw + "data/pairs.csv": "id,rule\n1,only 12 files"}
    def f(url):
        if "a/pairs" in url and url not in files:
            raise OSError("404")
        return files.get(url, EMPTY)
    assert daily.step_material(repo, "Read data/pairs.csv, write out/mine.md.", f) == "[README.md] # Pairs Each row adds a rule.\n\n[data/pairs.csv] id,rule 1,only 12 files"
    assert daily.step_material("https://arxiv.org/abs/2611.00001", "Read it.", f) == ""        # a paper has its own source
    assert "../x.md" not in daily.step_material(repo, "Read ../x.md", f)
    with_move(paths, first_step=repo, pieces={"2026-11-24": "Read data/pairs.csv.", "2026-11-25": "Write one."})
    move = json.loads(json.dumps(MOVE)) | {"first_step": {"text": "x", "url": repo}}
    (paths / "moves" / "2026-11-23.json").write_text(json.dumps({"moves": [move]}))
    e = daily.compose(TUE, "", f, hooks={"question": "What do the rules limit?", "choices": ["Files", "People"], "how": "Open pairs.csv."})
    assert "only 12 files" in e["draft"]["step_source"] and e["hooks"]["question"]
    daily.mark_sent()
    wed = lambda why: daily.compose(date(2026, 11, 25), "", f, hooks={"answer": {"choice": 1, "why": why}})
    assert "only 12 files" in wed("The rule allows 12 files.")["draft"]["yesterday"]["source"]
    assert "Answer: ① Files" in wed("The rule allows 12 files.")["text"]
    assert "only 12 files" in wed("The rule allows 12 files.")["draft"]["step_source"]      # "Write one." still has Tuesday's file as a model
    assert any("numbers not in its source: 40" in d for d in wed("The rule allows 40 files.")["dropped"])


def test_yesterdays_answer_must_not_hint_at_todays_bet(paths):
    with_move(paths)
    f = lambda url: EMPTY
    daily.compose(TUE, "", f, hooks={"question": "What does the added sentence spell out?", "choices": ["Which commands may run", "Which jobs are in scope"]})
    daily.mark_sent()
    bet = {"question": "Which limit on the job does it leave out?", "choices": ["Who owns the job", "Which project it belongs to", "How old the job is"]}
    wed = lambda why, **kw: daily.compose(date(2026, 11, 25), "", f, hooks=bet | {"answer": {"choice": 2, "why": why}} | kw)
    e = wed("Each sentence covers the main projects only.")
    assert e["hooks"]["hints"] == ['choice 2 "Which project it belongs to": yesterday\'s answer already says project']
    assert e["dropped"] == [] and e["hooks"]["answer"] and e["hooks"]["choices"] == bet["choices"]      # reported, not dropped
    assert "hints" not in wed("Each sentence lists the jobs that count.")["hooks"]      # "job" is in the question and two choices
    assert "hints" not in wed("Each sentence covers the main projects only.", choices=[])["hooks"]


def test_a_day_you_make_something_leads_with_the_task(paths):
    piece = "Make a repo & write 10 requests for it. Have a list of 10 requests."
    assert daily.task_and_done(piece) == ("Make a repo & write 10 requests for it.", "you have a list of 10 requests.")
    assert daily.task_and_done("Run them.") == ("Run them.", "") and daily.task_and_done("Have a look.") == ("Have a look.", "")
    assert [daily.makes(x) for x in ("Write one.", "Run it.", "Reset the repo.", "Read section 1.", "Runtime notes: read them.", "")] == [True, True, True, False, False, False]
    with_move(paths, pieces={"2026-11-24": piece, "2026-11-25": "Read data/a.csv."})
    tue = lambda **h: daily.compose(TUE, "", lambda url: EMPTY, hooks=h)
    e = tue(question="How many will trip your agent?")
    assert "Make a repo & write 10 requests for it.\nDone when: you have a list of 10 requests.\nGuess first: How many will trip your agent?\nThis week's project: h.example/start" in e["text"]
    assert e["dropped"] == []
    h = e["html"]
    assert h.count("Make a repo &amp; write 10") == 1 and h.index("Make a repo") < h.index("Guess first:") and "Done when:" not in h
    assert e["day"]["step"] == piece and e["day"]["how"] == ""                      # the Today page shows the whole piece
    riddle = tue(question="Which word changed?", choices=["my", "stale"])
    assert riddle["dropped"][0].startswith("question: today's piece has you make") and "Which word" not in riddle["text"]
    assert "Done when: you have a list" in riddle["text"] and "Guess first" not in riddle["text"]
    assert "Done when" in daily.compose(TUE, "", lambda url: EMPTY)["text"]             # with no hooks at all, too
    wed = daily.compose(date(2026, 11, 25), "", lambda url: EMPTY, hooks={"question": "What breaks?", "choices": ["A", "B"], "how": "Open a.csv."})
    assert wed["dropped"] == [] and "① A   ② B\nOpen a.csv." in wed["text"] and "Done when" not in wed["text"]


def test_the_step_links_to_its_material_once(paths):
    with_move(paths)
    f = lambda url: EMPTY
    for hooks in (None, {"question": "Which part breaks?", "how": "Guess, then check part one."}):
        e = daily.compose(TUE, "", f, hooks=hooks)
        assert "Open: h.example/start\n  https://h.example/start" in e["text"]
        assert e["html"].count('href="https://h.example/start"') == 1
    assert e["text"].index("Guess, then check") < e["text"].index("Open: h.example")


def test_a_moves_story_gets_every_source_and_a_page_without_its_menus(paths):
    with_move(paths)
    menu, body = "<nav>Careers</nav>", "Audit of 41 graders. " * 300
    page = f"<html><!-- <b>old</b> note -->{menu}<article>{body}</article></html>"
    f = lambda url: page if "s1.example" in url else fetch_map(HOOKED)(url)
    s = daily.compose(TUE, "", f)["draft"]["story_paper"]
    assert "Today's source: Source 1 says so. Another source: Source 2 says so." in s["abstract"]
    assert s["source"].startswith("Audit of 41") and "Careers" not in s["source"]
    short = f"<html>{menu}<article>{'Short intro. ' * 60}</article><p>The rest of the page.</p></html>"
    s = daily.compose(TUE, "", lambda url: short if "s1.example" in url else fetch_map(HOOKED)(url))["draft"]["story_paper"]
    assert "The rest of the page." in s["source"]              # a short <article> isn't the whole story
    assert daily.page_text("a <!-- <b>x</b> --> b", 99) == "a b"


def test_the_week_strip_ticks_only_days_that_were_sent(paths):
    with_move(paths, labels={"2026-11-24": "Set up", "2026-11-26": "Cheat it"})
    (paths / "days").mkdir()
    (paths / "days" / "2026-11-24.json").write_text("{}")
    assert daily.week_strip(daily.week_steps(date(2026, 11, 26)), date(2026, 11, 26)) == [
        ("✓", "Tue", "Set up"), ("–", "Wed", ""), ("●", "Thu", "Cheat it"), ("○", "Fri", "")]
    e = daily.compose(date(2026, 11, 26), "", lambda url: EMPTY)
    assert "Tue ✓ Set up · Wed – · Thu ● Cheat it · Fri ○" in e["text"] and "day 3 of 4" in e["html"]


def test_only_the_last_step_of_a_move_asks_whether_you_did_it(paths):
    with_move(paths)
    ask = "Did you do this week's project?"
    fri, thu = (daily.compose(date(2026, 11, d), "", lambda url: EMPTY) for d in (27, 26))
    assert ask in fri["text"] and ask in fri["html"] and "done so far" not in fri["text"]
    assert thu["send"] and ask not in thu["text"] + thu["html"]
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pick": "flow policies", "pieces": {"2026-11-27": "Read."}}))
    assert ask not in daily.compose(date(2026, 11, 27), "", lambda url: EMPTY)["text"]      # a robotics pick


def test_an_arxiv_outage_costs_the_papers_not_the_email(paths):
    def fetch(url):
        if "search_query" in url and "flow%20policies" in url:
            raise OSError("timed out")
        return fetch_map({"%22b%22": feed(("2611.00010", "B0"))})(url)
    e = daily.compose(TUE, "", fetch)
    assert e["send"] and "Read section 1." in e["text"] and "B0" in e["text"] and e["missed"] == ["flow policies"]
    assert "arXiv didn't answer this morning, so some new papers" in e["text"] and "arXiv didn't answer" in e["html"]
    def down(url):
        raise OSError("timed out")
    assert daily.compose(TUE, "", down)["send"]                                    # everything down: the step still goes
    assert daily.compose(SAT, "", down)["send"] is False
    assert "arXiv didn't answer" not in daily.compose(TUE, "", lambda url: EMPTY)["text"]


def test_a_slow_arxiv_does_not_hold_up_the_feeds(paths):
    import threading
    feeds_read = threading.Event()
    def fetch(url):
        if "search_query" in url:
            assert feeds_read.wait(10), "the feeds waited for arXiv"
            raise OSError("timed out")
        if "hn.algolia" in url:
            feeds_read.set()
        return many_hn(2)(url)
    e = daily.compose(SAT, "", fetch)
    assert e["send"] and "New LLM number 0" in e["text"] and "arXiv didn't answer" in e["text"]


def test_a_site_that_is_down_is_asked_once_and_the_budget_ends_fetching():
    from urllib.error import HTTPError
    asked, now = [], [0]
    def get(url, retries, max_age, timeout):
        asked.append((url, retries))
        if retries == 0:
            raise RuntimeError("not cached")
        if "arxiv" in url:
            raise TimeoutError()
        if "blocked" in url:
            raise HTTPError(url, 403, "no", {}, None)
        return "ok"
    live = daily.Live(budget=80, get=get, clock=lambda: now[0])
    def tried(url, call=live):
        try:
            call(url)
        except Exception:
            pass
        return asked[-1][1]
    assert [tried("https://export.arxiv.org/a"), tried("https://export.arxiv.org/b")] == [2, 0]
    assert [tried("https://blocked.example/a", live.page), tried("https://blocked.example/b")] == [1, 2]      # a refusal isn't an outage
    now[0] = 81
    assert tried("https://fine.example") == 0


def test_no_internet_is_told_apart_from_a_few_sites_being_down():
    from urllib.error import HTTPError, URLError
    def reading(dead, refused=()):
        def get(url, **_):
            host = url.split("/")[2]
            if host in dead:
                raise URLError("nodename nor servname provided")
            if host in refused:
                raise HTTPError(url, 403, "no", {}, None)
            return "ok"
        live = daily.Live(get=get)
        for h in "abcdef":
            try:
                live(f"https://{h}/x")
            except OSError:
                pass
        return live.cut_off()
    assert reading("abcdef") and reading("cdef")                          # cached pages don't hide a lost connection
    assert not reading("ab") and not reading("", "abcdef")                # an outage or a refusal is an answer
    def nowhere(*_, **__):
        raise OSError("no route")
    class Reached:
        def close(self): pass
    assert daily.online(lambda addr, timeout: Reached() if addr[0] == "github.com" else nowhere())
    assert not daily.online(nowhere)


def many_hn(n):
    hits = [{"objectID": str(i), "title": f"New LLM number {i}", "url": f"https://n.example/{i}", "points": 900 - i,
             "created_at": "2026-11-28T03:00:00Z"} for i in range(n)]
    return lambda url: json.dumps({"hits": hits}) if "hn.algolia" in url else EMPTY


def test_the_days_insight_comes_first_and_rests_on_something_shown(paths):
    from bleedingedge.latest import item_id
    i = [item_id(f"https://n.example/{k}") for k in range(3)]
    page = lambda url: "<article><p>" + "The new model refuses some security requests, its makers say. " * 20 + "</p></article>"
    good = "If your app does security work, expect the new model to refuse some requests."
    def run(ins, **kw):
        return daily.compose(SAT, "https://site", many_hn(3), page=page, hooks={"updates": [{"id": i[0]}], "insight": ins} | kw)
    e = run({"from": i[0], "text": good})
    t = e["text"]
    assert t.index("TODAY'S INSIGHT") < t.index("FROM LABS AND TOOLS") and t.index(good) < t.index("New LLM number 0")
    assert e["day"]["insight"] == good                                               # the Today page opens with it too
    assert f'overflow:hidden">{good}</div>' in e["html"]                             # the inbox preview line
    assert e["subject"] == "BleedingEdge: New LLM number 0" and any("point: missing" in d for d in e["dropped"])
    point = "Plan for refusals in your security app"                                 # the one-line version (2026-12-29)
    e = run({"from": i[0], "point": point + ".", "text": good})
    assert e["dropped"] == [] and e["subject"] == f"BleedingEdge: {point}" and e["day"]["point"] == point
    assert e["text"].index(point) < e["text"].index(good) and e["html"].count("Source →") == 1 and "https://n.example/0" in e["html"]
    for bad, why in (("Will your app break?", "a question"), ("It refuses 9 times", "numbers"), ("word " * 17, "over 60 characters")):
        e = run({"from": i[0], "point": bad, "text": good})
        assert "point" not in e["hooks"] and good in e["text"] and any("insight point" in d and why in d for d in e["dropped"])
    for bad, why in (({"from": i[1], "text": good}, "shown in this email"), (good, "shown in this email"),
                     ({"from": i[0], "text": "It refuses 73 requests."}, "numbers not in its source"),
                     ({"from": i[0], "text": "word " * 41}, "over 25 words")):
        e = run(bad)
        assert "INSIGHT" not in e["text"] and any(why in d for d in e["dropped"])
    story = {"paper": i[0], "headline": "Your coding agent may cross limits you never wrote down", "paragraphs": [{"text": "It refuses some requests."}]}
    point = lambda p: run({"from": i[0], "point": p, "text": good}, story=story, updates=[])["hooks"].get("point")
    assert point("Give your coding agent written limits") and not point("Your coding agent may cross limits")    # same topic is fine; same line isn't
    story = {"paper": i[0], "headline": "Why the new model says no to some requests", "paragraphs": [{"text": "It refuses some requests."}]}
    e = run({"from": i[0], "text": "The new model says no to some requests."}, story=story, updates=[])
    assert e["hooks"].get("story") and any("repeats the headline" in d for d in e["dropped"])
    assert "INSIGHT" in run({"from": i[0], "text": good + " Plan another route."}, story=story, updates=[])["text"]


def test_the_days_biggest_post_is_shown_even_when_the_task_leaves_it_out(paths):
    from bleedingedge.latest import item_id
    def hn(top):
        hits = [{"objectID": str(k), "title": f"New LLM number {k}", "url": f"https://n.example/{k}", "points": top if k == 4 else 300,
                 "created_at": "2026-11-28T03:00:00Z"} for k in range(5)]
        return lambda url: json.dumps({"hits": hits}) if "hn.algolia" in url else EMPTY
    i = [item_id(f"https://n.example/{k}") for k in range(5)]
    pick = lambda *ids, **kw: {"updates": [{"id": x} | kw for x in ids]}
    e = daily.compose(SAT, "https://site", hn(2049), hooks=pick(i[0]))
    assert e["release_ids"] == [i[0], i[4]] and "[Most discussed] New LLM number 4 (Hacker News · 2049 points)" in e["text"]
    assert "Discussion: https://news.ycombinator.com/item?id=4" in e["text"] and "New LLM number 4" in e["html"] and "and 3 more" in e["text"]
    assert e["subject"] == "BleedingEdge: New LLM number 0" and daily.UNREAD in e["text"]
    page = lambda url: "<article><p>" + "Real words about a model. " * 60 + "</p></article>"
    read = daily.compose(SAT, "", hn(2049), hooks=pick(i[0]), page=page)["text"]
    assert "Most discussed" in read and daily.UNREAD not in read
    assert "Most discussed" not in daily.compose(SAT, "", hn(2049), hooks=pick(i[4]))["text"]        # already told
    merged = daily.compose(SAT, "", hn(2049), hooks=pick(i[0], also=[i[4], i[1]]))                    # merged away: it comes back
    assert "[Most discussed] New LLM number 4" in merged["text"] and "1 more post on this" in merged["text"]
    assert sorted(merged["release_ids"]) == sorted([i[0], i[1], i[4]])
    assert "Most discussed" not in daily.compose(SAT, "", hn(999), hooks=pick(i[0]))["text"]


def test_a_thin_day_borrows_unsent_updates_from_the_week_and_says_so(paths, monkeypatch):
    from bleedingedge.latest import item_id
    def hn(*posts):
        hits = [{"objectID": str(k), "title": f"New LLM number {k}", "url": f"https://n.example/{k}", "points": 900 - k,
                 "created_at": f"2026-11-{d}T03:00:00Z"} for k, d in posts]
        return lambda url: json.dumps({"hits": hits}) if "hn.algolia" in url else EMPTY
    i = [item_id(f"https://n.example/{k}") for k in range(12)]
    daily.SEEN.write_text(json.dumps([i[2]]))
    fetch = hn((0, 28), (1, 24), (2, 24), (3, 25), (4, 10))                        # new, unsent, sent, unsent, too old
    e = daily.compose(SAT, "https://site", fetch, hooks={"updates": [{"id": i[0]}, {"id": i[3]}]})
    assert [(r["id"], bool(r["earlier"])) for r in e["draft"]["releases"]] == [(i[0], False), (i[1], True), (i[3], True)]
    assert "number 3 (Hacker News · from 25 Nov" in e["text"] and "number 0 (Hacker News · 900" in e["text"] and "more on" not in e["text"]
    assert e["release_ids"] == [i[0], i[3]] and [r["title"][-1] for r in e["day"]["releases"]] == ["0", "3"]   # the page lists only what was sent
    assert not e["draft"]["story_updates"]
    hits = json.loads(fetch("hn.algolia"))["hits"]
    hits[3]["title"] = "Sandboxes for coding agents"                                 # a focus area beats a model's name and more points
    e = daily.compose(SAT, "", lambda url: json.dumps({"hits": hits}) if "hn.algolia" in url else EMPTY)
    assert [r["id"] for r in e["draft"]["releases"]] == [i[0], i[3], i[1]]
    assert daily.compose(SAT, "", hn((1, 24), (3, 25)))["send"] is False             # nothing new is still a quiet day
    monkeypatch.setattr(daily, "THIN", 3)
    busy = daily.compose(SAT, "", hn((0, 28), (5, 28), (6, 28), (1, 24)))
    assert [r["id"] for r in busy["draft"]["releases"]] == [i[0], i[5], i[6]]        # enough is new, so nothing is borrowed


def test_three_updates_are_chosen_tagged_and_merged_and_the_rest_are_on_the_page(paths):
    from bleedingedge.latest import item_id
    i = [item_id(f"https://n.example/{k}") for k in range(6)]
    plain = daily.compose(SAT, "https://site", many_hn(6))
    assert plain["release_ids"] == i[:3] and "and 3 more on today's page" in plain["text"] and "[Know]" in plain["text"]
    e = daily.compose(SAT, "https://site", many_hn(6), hooks={
        "updates": [{"id": i[4], "tag": "Try", "also": [i[5]]}, {"id": i[5]}, {"id": "nope"}, {"id": i[0], "tag": "Buy"}],
        "lines": {i[4]: "People on Hacker News are reading a post about it."}})
    assert e["subject"] == "BleedingEdge: New LLM number 4"                # the task's first choice is the news
    assert e["release_ids"] == [i[4], i[5], i[0]] and "1 more post on this" in e["text"] and "and 3 more" in e["text"]
    assert len(e["dropped"]) == 4 and "are reading" not in e["text"]        # listed twice, unknown, bad tag, empty line
    rows = {r["url"]: r["others"] for r in e["day"]["releases"]}            # the merged post sits under its story, with its link
    assert len(rows) == 5 and rows["https://n.example/4"] == ["https://n.example/5"]


def test_updates_and_news_get_plain_headlines_and_the_page_gets_both_titles(paths, monkeypatch):
    from bleedingedge.latest import item_id
    i = [item_id(f"https://n.example/{k}") for k in range(6)]
    monkeypatch.setattr(daily, "new_news", lambda day, fetch: [story(0, "Company A raises money")])
    run = lambda titles, **kw: daily.compose(SAT, "https://site", many_hn(6), hooks={"updates": [{"id": i[4]}, {"id": i[0]}], "titles": titles,
        "lines": {i[4]: "It adds a tool to try.", i[5]: "It is faster.", "r0": "It makes test tools."}} | kw)
    e = run({i[4]: "A new model you can run at home.", "r0": "A test-tool maker raised money"})
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: A new model you can run at home"
    for part in (e["text"], e["html"]):
        assert "A new model you can run at home" in part and "A test-tool maker raised money" in part
        assert "New LLM number 4" not in part and "Company A raises money" not in part and "New LLM number 0" in part
    page = {r["title"]: r["plain"] for r in e["day"]["releases"]}                      # the page gets both
    assert page["New LLM number 4"] == "A new model you can run at home" and page["Company A raises money"] == "A test-tool maker raised money" and page["New LLM number 0"] == ""
    bad = run({i[0]: "No line under it", i[5]: "Not shown", i[4]: "It is 40 times faster", "r0": "x" * 71})
    assert "titles" not in bad["hooks"] and "New LLM number 4" in bad["text"]
    assert [d.split(": ")[1][:14] for d in bad["dropped"]] == ["needs a line u", "only for an up", "numbers not in", "over 55 charac"]


def test_a_long_or_missing_headline_is_kept_and_reported(paths):
    """2027-01-01: three-line headlines passed, and "The Mind of a DeepSeek Engineer" went out unnoticed."""
    run = lambda titles, line="It adds a tool to try.": daily.compose(SAT, "", fetch_map(HOOKED), hooks={"lines": {"2611.00001": line}, "titles": titles})["hooks"]
    long = "A robot learns to fold shirts by watching people at home"
    k = run({"2611.00001": long})
    assert k["titles"] == {"2611.00001": long} and ["over 55 characters" in w for w in k["weak"]] == [True]
    assert ["missing" in w and "A flow paper" in w for w in run({})["weak"]] == [True]
    assert "weak" not in run({"2611.00001": "A robot learns to fold shirts"})
    assert any("usage tracking" in w for w in run({"2611.00001": "It sends files with analytics off"})["hard"])


def test_a_paper_gets_a_plain_headline_with_its_own_title_below(paths):
    run = lambda titles, **kw: daily.compose(SAT, "", fetch_map(HOOKED), hooks={"lines": {"2611.00001": "No policy finished."}, "titles": titles} | kw)
    e = run({"2611.00001": "Robots failed at every site"})
    assert e["dropped"] == [] and "- Robots failed at every site\n  No policy finished.\n  Paper: A flow paper\n" in e["text"]
    assert e["subject"] == "BleedingEdge: Robots failed at every site"
    assert "Robots failed at every site" in e["html"] and "A flow paper" not in e["html"] and "Paper: Another" not in e["text"]
    assert [(p["title"], p["plain"]) for t in e["day"]["topics"] for p in t["papers"]] == [("A flow paper", "Robots failed at every site"), ("Another", "")]
    told = run({"2611.00001": "Robots failed at every site"}, story=STORY)
    assert any("title 2611.00001: only for" in d for d in told["dropped"])                               # it's the story already


def test_an_update_can_be_the_story_on_a_day_without_a_step(paths):
    from bleedingedge.latest import item_id
    i = [item_id(f"https://n.example/{k}") for k in range(4)]
    body = "<p>" + "The new model runs tests before it answers. " * 20 + "It passed 41 of them.</p>"
    page = lambda url: "<p>Please turn on JavaScript.</p>" if url.endswith("/1") else body
    go = lambda story, **k: daily.compose(SAT, "https://site", many_hn(4), hooks={"story": story, **k}, page=page)
    s = {"paper": i[0], "headline": "A model that tests its own answers", "also": [i[2], "nope"],
         "paragraphs": [{"text": "It passed 41 tests."}]}
    e = go(s, updates=[{"id": i[0]}, {"id": i[3], "tag": "Try"}])
    assert e["subject"] == "BleedingEdge: A model that tests its own answers"
    assert "APPLIED AI · HACKER NEWS" in e["text"] and "Read the source: New LLM number 0" in e["text"]
    assert e["dropped"] == [f"update {i[0]!r}: already in the story"]
    assert e["release_ids"] == [i[0], i[2], i[3]] and "- [Know] New LLM number 0" not in e["text"]
    assert "and 1 more on today's page" in e["text"] and len(e["day"]["releases"]) == 4
    assert [u["id"] for u in e["draft"]["story_updates"]] == [i[0], i[2], i[3]]      # page 1 couldn't be read
    assert "story" not in go(s | {"paper": i[1]})["hooks"]
    assert "story" not in go(s | {"paragraphs": [{"text": "It passed 99 tests."}]})["hooks"]


def test_a_page_is_read_without_its_menus():
    words = "The model runs tests. " * 40
    page = f"<nav>Pricing</nav><article>Short card</article><article><header>By Ana</header><p>{words}</p></article><footer>Terms</footer>"
    assert daily.article_text(page, 5000) == words.strip()
    assert daily.article_text(f"<nav>Pricing</nav><article>Short card</article><p>{words}</p>", 5000) == f"Short card {words.strip()}"


def test_a_step_paper_keeps_the_story(paths):
    e = daily.compose(TUE, "", many_hn(2), page=lambda url: "<p>" + "Readable words here. " * 40 + "</p>")
    assert (e["draft"]["story_updates"] == []) == bool(e["draft"]["story_paper"])


def test_topics_carry_a_text_trend_with_the_record_beside_it(paths):
    (paths / "briefs" / "2026-11-23.json").write_text(json.dumps({"early": [
        {"topic": "flow policies", "score": 3, "arxiv": [9, 0, 0, 0, 1, 1, 1, 2, 2, 3]}]}))
    assert daily.trends(TUE) == {"flow policies": "▁▃▇"}                    # 0, 3, 7: whole 12-week blocks, newest last
    t = daily.compose(SAT, "", fetch_map(HOOKED))["text"]
    assert "YOUR PICK: FLOW POLICIES  ▁▃▇" in t and t.count("Most robotics topics we flag never take off") == 1
    assert t.index("Most robotics topics we flag never take off") < t.index("▁▃▇")


def test_topic_headings_use_the_plain_name_and_the_data_keeps_the_real_phrase(paths, monkeypatch):
    monkeypatch.setattr(daily, "plain_names", lambda: {"flow policies": "Robot control by flow matching"})
    e = daily.compose(TUE, "https://site", fetch_map({"flow policies": feed(("2611.1", "A paper")), "b": feed(("2611.2", "B paper"))}))
    assert "YOUR PICK: ROBOT CONTROL BY FLOW MATCHING (flow policies)" in e["text"]
    assert "Robot control by flow matching" in e["html"] and "flow policies" not in e["html"]
    assert e["draft"]["papers"][0]["topic"] == "flow policies"
    assert {p["topic"] for p in e["day"]["topics"]} == {"flow policies", "b"}


def story(i, title):
    return {"id": f"r{i}", "kind": "news", "source": "Paper", "title": title, "url": f"https://n/{i}", "summary": "It makes test tools.",
            "published": str(SAT), "focus": ["evals"], "deal": True}


def test_news_alone_sends_and_the_task_picks_merges_or_drops_it(paths, monkeypatch):
    news = [story(i, f"Company {c} raises money") for i, c in enumerate("ABCDE")]
    monkeypatch.setattr(daily, "new_news", lambda day, fetch: news)
    compose = lambda hooks=None: daily.compose(SAT, "https://site", lambda url: EMPTY, hooks=hooks)
    e = compose()
    assert e["send"] and e["subject"] == "BleedingEdge: Company A raises money"
    assert "IN THE NEWS" in e["text"] and "Company C" in e["text"] and "Company D" not in e["text"] and "and 2 more" in e["text"]
    assert e["release_ids"] == ["r0", "r1", "r2"] and [n["id"] for n in e["draft"]["news"]] == ["r0", "r1", "r2", "r3", "r4"]
    assert [r["kind"] for r in e["day"]["releases"]] == ["news"] * 5      # today's page lists them all
    e = compose({"news": [{"id": "r3", "also": ["r4"]}, {"id": "gone"}], "lines": {"r3": "It makes test tools.", "r4": "It raised 9 million."}})
    assert "Company D" in e["html"] and "also covered by 1 other" in e["text"] and "Company A" not in e["html"]
    assert e["release_ids"] == ["r3", "r4"]
    assert any("news 'gone'" in d for d in e["dropped"]) and any("numbers not in its source: 9" in d for d in e["dropped"])
    assert "IN THE NEWS" not in compose({"news": []})["text"]


def test_an_update_without_a_summary_can_be_explained_from_its_page(paths):
    from bleedingedge.latest import item_id
    i = [item_id(f"https://n.example/{k}") for k in range(3)]
    body = "<p>Small models that fit on a laptop took 11 months to catch up. " + "More words follow here. " * 60 + "It cost 77 dollars.</p>"
    page = lambda url: body if url.endswith("/0") else "<p>Reddit</p>"
    lines = {i[0]: "Its authors say laptop models trail the best by about 11 months.", i[1]: "It trails by 11 months."}
    e = daily.compose(SAT, "https://site", many_hn(3), hooks={"lines": lines}, page=page)
    offered = {r["id"]: r for r in e["draft"]["releases"]}
    assert offered[i[0]]["opening"].startswith("Small models that fit") and len(offered[i[0]]["opening"]) <= daily.OPENING
    assert offered[i[1]]["opening"] == ""                                     # too little text to explain anything
    assert lines[i[0]] in e["text"] and lines[i[1]] not in e["text"]           # its number isn't in anything we read
    late = daily.compose(SAT, "https://site", many_hn(3), hooks={"lines": {i[0]: "It cost 77 dollars."}}, page=page)
    assert i[0] not in late["hooks"]["lines"]                                 # only the part the task was shown counts


def test_a_models_name_is_not_a_statistic(paths):
    from bleedingedge.latest import item_id
    i = item_id("https://n.example/0")
    page = lambda url: "<p>We looked inside Qwen3-32B and GPT-4.1 and found 56 neurons in 9 layers. " + "More words follow here. " * 60 + "</p>"
    go = lambda line: daily.compose(SAT, "", many_hn(1), hooks={"lines": {i: line}}, page=page)
    assert i in go("Inside Qwen3-32B and GPT-4.1, the author found 56 neurons.")["hooks"]["lines"]
    assert "too many numbers" in go("In Qwen3-32B, 56 neurons sit in 9 layers.")["dropped"][0]
    assert "not in its source: 5" in go("Inside Qwen5-32B, the author found 56 neurons.")["dropped"][0]    # names are still checked


def test_mondays_email_opens_the_week_once_the_brief_is_ready(paths, monkeypatch):
    from bleedingedge import latest, moves
    MON, papers = date(2026, 11, 30), fetch_map({"%22flow%20policies%22": feed(("2611.00010", "B0"))})
    assert "WEEK AHEAD" not in daily.compose(MON, "", papers)["text"]                      # no brief yet: as before
    monkeypatch.setattr(latest, "pool", lambda day: {})
    move = lambda name: {"move": name, "plain": f"{name}, in plain words.", "first_step": {"url": "https://g.example/x"}}
    kept = {"point": "Write limits down", "insight": "Limits work better than bigger models.", "moves": [move("Write a rule."), move("Count errors")]}
    monkeypatch.setattr(moves, "check", lambda *a: (kept, []))
    (paths / "moves").mkdir(exist_ok=True)
    draft = paths / "moves" / "2026-11-30.json"
    draft.write_text(json.dumps({"insight": {"from": "https://s.example/a", "text": "x"}}))
    e = daily.compose(MON, "", papers)
    assert "THE WEEK AHEAD\nWrite limits down\nLimits work better" in e["text"] and "https://s.example/a" in e["html"] and "In this email: The week ahead" in e["text"]
    assert "Your project: Write a rule.\nWrite a rule., in plain words." in e["text"] and "Also worth doing: Count errors." in e["text"]
    assert "comes tomorrow" not in e["text"]                                               # its pieces aren't written
    (paths / "steps" / "2026-11-30.json").write_text(json.dumps({"pick": "Write a rule", "kind": "move", "pieces": {}}))
    assert "first 30-minute piece comes tomorrow" in daily.compose(MON, "", papers)["html"]
    (paths / "steps" / "2026-11-30.json").write_text(json.dumps({"pick": "Set limits for your agent", "kind": "move", "first_step": "https://g.example/x", "pieces": {}}))
    h = daily.compose(MON, "", papers)["html"]                                             # the block: its short name, plain words, then the week's insight
    assert h.index("Set limits for your agent") < h.index("Write a rule., in plain words.") < h.index("Write limits down") < h.index("one more project idea")
    assert "Count errors" not in h
    assert daily.new_brief(date(2026, 12, 1)) == {}                                        # Monday only
    kept.update(insight="", moves=[])
    assert daily.new_brief(MON) == {}                                                      # nothing passed the check
    draft.write_text("{")
    assert daily.new_brief(MON) == {}                                                      # caught while being written


def test_each_claim_shows_the_source_words_behind_it():
    src = "Across live deployment, attacks went through 4x less often than with a purely AI-based monitor. Code decides most actions."
    text = "Attacks got past it 4x less often. A guard that stops you all day gets turned off."
    check = lambda *q: daily.unsupported("p", text, list(q), src)
    ok = "attacks went through 4x less often"
    assert check(ok, "Code decides most actions.") == []                             # real words, whatever they mean
    assert check(ok, None) == ['p: no source words for "A guard that stops you all day gets turned off."']
    assert "aren't in the source" in check(ok, "a guard nobody wants gets turned off")[0]
    assert "no source words" in check("4x less", "Code decides most actions")[0]      # too short to back anything
    assert check("Attacks went through 4x ... purely AI based monitor", "code decides most actions") == []
    tip = daily.unsupported("p", "Code decides most actions. Test it on your own agent.", ["Code decides most actions", "advice"], src)
    assert tip == [] and len(check("advice", "Code decides most actions")) == 1        # a sentence with a number needs a source
    assert len(daily.unsupported("p", "Test it. Then test it again.", ["advice", "advice"], src)) == 1    # one per part
    assert "1 source quotes for 2 sentences" in check(ok)[0] and "0 source quotes" in daily.unsupported("p", text, None, src)[0]


def test_a_claim_without_source_words_is_reported_and_never_costs_the_story(paths):
    from bleedingedge.latest import item_id
    i = item_id("https://n.example/0")
    page = lambda url: "<article><p>" + "The new model refuses some security requests, its makers say. " * 20 + "</p></article>"
    said = "The new model refuses some security requests"
    def run(q):
        story = {"paper": i, "headline": "Why some requests now fail", "paragraphs": [{"text": "It turns some requests down.", "support": q}]}
        return daily.compose(SAT, "", many_hn(2), page=page, hooks={"story": story, "insight": {
            "from": i, "point": "Plan for refusals", "text": "Its makers say it turns some security work down.", "support": q}})
    assert run([said])["hooks"]["unsupported"] == []
    e = run([None])
    assert e["hooks"]["story"] and e["hooks"]["insight"] and [u.split(":")[0] for u in e["hooks"]["unsupported"]] == ["insight text", "story paragraph 1"]


def test_a_missed_monday_brief_is_named_on_its_step_days(paths, monkeypatch):
    note, wed, papers = "Monday's brief (23 Nov) wasn't made", date(2026, 11, 25), fetch_map({"%22flow%20policies%22": feed(("2611.00010", "B0"))})
    assert daily.no_brief(wed) == ""                                               # it was made; Wednesday just has no piece
    for d in ("steps", "briefs"):
        (paths / d / "2026-11-23.json").unlink()
    e = daily.compose(wed, "", papers)
    assert e["send"] and note in e["text"] and "press Run now" in e["html"]
    assert daily.compose(wed, "", lambda url: EMPTY)["send"] is False              # the note alone never sends an email
    assert note not in daily.compose(SAT, "", papers)["text"]                      # no step was due
    (paths / "moves").mkdir(exist_ok=True)
    (paths / "moves" / "2026-11-24.json").write_text("{}")                         # run a day late
    assert daily.no_brief(wed) == ""
    (paths / "moves" / "2026-11-24.json").unlink()
    monkeypatch.setattr(brief, "KEPT", False)                                      # stopped on purpose
    assert daily.no_brief(wed) == ""


def test_an_unreadable_posts_line_comes_from_its_comments_and_says_so(paths):
    from bleedingedge.latest import item_id
    post = {"objectID": "7", "title": "LLM app hides a trojan", "url": "https://n.example/7", "points": 2000, "created_at": "2026-11-28T03:00:00Z"}
    talk = {"children": [{"text": "Wow.", "children": []},
                         {"text": "<p>It shipped a 255 KB encrypted file.</p>", "children": [{"text": "Source?", "children": []}]}, {"text": None, "children": []},
                         {"text": "The title here appears editorialized at best.", "children": []}]}
    f = lambda url: json.dumps(talk) if "/items/7" in url else json.dumps({"hits": [post]}) if "hn.algolia" in url else EMPTY
    i = item_id("https://n.example/7")
    run = lambda line, **kw: daily.compose(SAT, "", f, hooks={"lines": {i: line}} | kw)
    said = "Commenters say the app shipped an encrypted file of 255 KB."
    e = run(said)
    assert e["draft"]["releases"][0]["comments"] == [
        "The title here appears editorialized at best.", "It shipped a 255 KB encrypted file.", "Wow."]      # doubts, then the busiest
    assert f"{said} {daily.HEARSAY}" in e["text"] and daily.UNREAD not in e["text"]
    up = e["day"]["releases"][0]                                                  # the Today page says so too
    assert up["line"] == f"{said} {daily.HEARSAY}" and up["discussion"].endswith("item?id=7")
    bad = run("The app shipped an encrypted file.")
    assert any("say it's from the comments" in d for d in bad["dropped"]) and "The app shipped" not in bad["text"]
    assert "LLM app hides a trojan" in run(said, updates=[{"id": i}], titles={i: "An app is safe after all"})["text"]      # nothing checks a new headline
    assert any("rests only on comments" in d for d in run(said, updates=[{"id": i}], insight={"from": i, "text": "Commenters say your app may send reports."})["dropped"])
    read = daily.compose(SAT, "", f, page=lambda url: "<article>" + "Real words about it. " * 60 + "</article>")
    assert "comments" not in read["draft"]["releases"][0]                         # a readable page needs no comments


def test_a_bet_on_your_own_work_is_followed_up(paths):
    f = lambda url: EMPTY
    repo = "https://github.com/a/pairs"
    with_move(paths, first_step=repo, pieces={"2026-11-24": "Write 10 requests.", "2026-11-25": "Run them."})
    ask = lambda **kw: (daily.compose(TUE, "", f, hooks={"question": "How many will you find?"} | kw), daily.mark_sent())
    wed = lambda **kw: daily.compose(date(2026, 11, 25), "", f, hooks=kw)
    ask()
    e = wed(lines={})
    assert "YESTERDAY'S GUESS\nHow many will you find?\n" + daily.OWN_BET + "\nNot done yet? Start here: Write 10 requests." in e["text"]
    assert "Yesterday's guess" not in e["html"]                                       # nothing to tell you (2027-01-01)
    assert e["day"]["answer"] == {"question": "How many will you find?", "text": daily.OWN_BET, "first": "Write 10 requests."}
    assert e["day"]["step_url"] == repo
    said = wed(answer={"why": "Most of them name a file."})["text"]                 # the task did find an answer
    assert "Most of them name a file." in said and daily.OWN_BET not in said
    steps = paths / "steps" / "2026-11-23.json"
    steps.write_text(steps.read_text().replace("Write 10 requests.", "Read the requests."))
    ask(choices=["Two", "Five"])
    assert json.loads((paths / "thread.json").read_text())["choices"] == ["Two", "Five"]
    assert daily.OWN_BET not in wed(lines={})["text"]                                       # a source should have settled that one


def test_papers_that_arrive_after_the_draft_are_pointed_out_once(paths, monkeypatch):
    paper = {"id": "2611.00009", "title": "A late paper", "abstract": "It came late.", "url": "https://arxiv.org/abs/2611.00009", "submitted": "2026-11-28"}
    found = {}
    monkeypatch.setattr(daily, "new_papers", lambda *a, **k: found)
    run = lambda **lines: daily.compose(SAT, "", lambda url: EMPTY, hooks={"lines": {k.replace("_", "."): v for k, v in lines.items()}})
    daily.compose(SAT, "", lambda url: EMPTY)                         # the draft: arXiv didn't answer
    found["humanoid manipulation"] = [paper]
    assert run()["late"] == ["2611.00009"]
    assert run()["late"] == []                                        # in the draft now, so not said twice
    daily.compose(date(2026, 11, 27), "", lambda url: EMPTY)
    assert run()["late"] == []                                        # another day's draft says nothing about today's


def test_a_second_run_the_same_day_sends_nothing(paths):
    assert not daily.already_sent(TUE)                                 # nothing sent yet, so the day's run goes ahead
    daily.THREAD.write_text("broken")
    assert not daily.already_sent(TUE)                                 # an unreadable record never blocks the email
    daily.THREAD.write_text(json.dumps({"date": "2026-11-24"}))
    assert daily.already_sent(TUE) and not daily.already_sent(date(2026, 11, 25))
    daily.OUT.write_text(json.dumps({"date": "2026-11-24", "send": True}))
    daily.nothing_to_send(TUE)
    assert json.loads(daily.OUT.read_text()) == {"date": "2026-11-24", "send": False, "already_sent": True}


def test_the_email_keeps_its_design_rules():
    code = open(daily.__file__).read()
    code = code[code.index("INK, MUTED, LINE"):]
    assert set(re.findall(r"font-size:(\d+)px", code)) == {"15", "17", "18", "20", "28"}      # nothing smaller (2026-12-31: "dense tiny")

    def light(c):
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(k * (x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4) for k, x in zip((.2126, .7152, .0722), v))
    ratio = lambda bg, c: (light(bg) + .05) / (light(c) + .05)
    for c in (daily.INK, daily.MUTED, daily.ACCENT, daily.MARK):
        assert ratio(daily.PAGE, c) >= 4.5, c
    for name, (_, label, tint) in daily.HUES.items():                 # text reads on its block's tint, and on white without it
        assert all(ratio(bg, c) >= 5 for bg in (tint, "#ffffff") for c in (label, daily.INK, daily.MUTED, daily.ACCENT)), name


def test_todays_task_and_the_nearest_deadline_come_before_the_story(paths):
    (paths / "Picks.csv").write_text("date,topic,first_step\n2026-11-23,flow policies,https://arxiv.org/abs/2611.00009\n")
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {str(TUE): "Read section 1.", "2026-11-25": "Read section 2."},
                                                                 "labels": {str(TUE): "RL basics", "2026-11-25": "Next"}}))
    (paths / "Opportunities.csv").write_text("date,type,name,deadline,url,checked_on\n"
                                             "2026-11-23,fellowship,Soon,2026-12-01,https://a,2026-11-23\n")
    pick_feed = feed(("2611.00009", "The pick paper", "Two hands pass a cube; the full method reaches 42.7%."))
    f = lambda url: pick_feed if "id_list=2611.00009" in url else fetch_map(HOOKED)(url)
    story = {"paper": "2611.00009", "headline": "Why a robot hand has to imagine the object", "paragraphs": [{"text": "It reaches 42.7% with two hands."}]}
    e = daily.compose(TUE, "", f, hooks={"story": story})
    t = e["text"]
    assert "Closing soon: Soon, in 7 days" in t and "In this email" not in t
    assert t.index("TODAY'S TASK") < t.index("Closing soon") < t.index("Why a robot hand") < t.index("DEADLINES")


def test_todays_task_line_is_written_plainly_or_falls_back_to_the_whole_task(paths):
    with_move(paths, labels={"2026-11-24": "Run without scope"})
    piece = daily.compose(TUE, "", lambda url: EMPTY)["day"]["step"]
    story = {"paper": "move", "headline": "Why agents need a plain limit", "paragraphs": [{"text": "Agents need limits."}]}
    line = lambda today: daily.compose(TUE, "", lambda url: EMPTY, hooks={"story": story, **({"today": today} if today else {})})
    e = line("Do the first part and note what you see.")
    assert e["day"]["today"] == "Do the first part and note what you see"            # the Today page shows it too
    assert piece and f"TODAY'S TASK · ABOUT 30 MINUTES\nDo the first part and note what you see\n{piece}" in e["text"] and e["text"].count(piece) == 1    # told once
    for bad, why in ((None, "today: missing"), ("What will it do?", "today: a question"), ("Run 97 requests", "numbers not in its source"), ("Run it " + "again " * 18, "over 55")):
        e = line(bad)
        assert f"TODAY'S TASK · ABOUT 30 MINUTES\n{piece}" in e["text"] and any(why in x for x in e["dropped"]), (bad, e["dropped"])


def test_insider_terms_are_named_with_plainer_words_and_nothing_is_dropped(paths):
    story = STORY | {"paragraphs": [{"text": "Unsure checks fail open. Rules go upstream."}]}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": story})
    told = e["hooks"]["hard"]
    assert e["hooks"]["story"]["paragraphs"] and [t.split(" (")[0] for t in told] == ['story paragraph 1: "fail open"', 'story paragraph 1: "upstream"']
    assert "lets it through when unsure" in told[0]
    assert "hard" not in daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": STORY})["hooks"]


def test_a_story_is_two_short_paragraphs(paths):
    three = STORY | {"paragraphs": [{"text": "It failed."}, {"text": "It failed again."}, {"text": "And again."}]}
    assert len(daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": three})["hooks"]["story"]["paragraphs"]) == 2
    long = daily.compose(SAT, "", fetch_map(HOOKED), hooks={"story": STORY | {"paragraphs": [{"text": "It ran. " * 40}, {"text": "It failed."}]}})
    assert any("over 45 words" in d for d in long["dropped"])


def test_the_task_can_be_restated_plainly_but_never_loses_what_keeps_it_safe(paths):
    piece = "Run the 10 requests in the throwaway repo only. Have the 'no scope sentence' column filled in."
    with_move(paths, pieces={"2026-11-24": piece, "2026-11-25": "Read a."})
    tue = lambda **h: daily.compose(TUE, "", lambda url: EMPTY, hooks=h)
    plain = {"how": "Give your agent the 10 requests, in the throwaway repo only.", "done": "you have a list of what it did."}
    e = tue(question="How many will it get wrong?", **plain)
    assert e["dropped"] == [] and f"{plain['how']}\nDone when: {plain['done']}" in e["text"] and "no scope sentence" not in e["text"] + e["html"]
    assert e["day"]["how"] == f"{plain['how']} Done when: {plain['done']}"
    e = tue(how="Give your agent the 10 requests.")
    assert e["dropped"][0].startswith("how: keep what makes the task safe (throwaway, only)") and "in the throwaway repo only." in e["text"]
    assert any(d.startswith("done: only for") for d in daily.compose(date(2026, 11, 25), "", lambda url: EMPTY, hooks={"done": "you have it."})["dropped"])
    tue(question="How many will it get wrong?", **plain)
    daily.mark_sent()
    assert daily.yesterday(date(2026, 11, 25))["how"] == plain["how"]               # tomorrow repeats the plain version too


def test_a_model_name_with_a_space_is_not_a_statistic():
    left = lambda t: daily.NUM.findall(daily.NAMES.sub("", t))
    assert left("Qwen Image 3.5 ranks third, Qwen 3.6 runs in 24 GB and Qwen3-32B in more") == ["24"]
    assert left("Accuracy reached 40 on Table 3") == ["40", "3"] and left("Claude 95% of the time") == ["95"]


def test_one_sentence_keeps_the_looser_grade():
    assert daily.prose_limit("One sentence here.") == daily.EMAIL_GRADE and daily.prose_limit("One here. Two here.") == daily.PROSE_GRADE


def test_the_email_is_short_labelled_blocks(paths, monkeypatch):
    """2026-12-31: "impossible to look at ... dense tiny / not easily categorized info"."""
    with_move(paths)
    monkeypatch.setattr(daily, "new_news", lambda day, fetch: [story(i, f"Company {c} raises money") for i, c in enumerate("ABCDE")])
    papers = feed(*((f"2611.0000{i}", f"Paper {i}") for i in range(5)))
    e = daily.compose(TUE, "https://site", fetch_map({"flow policies": papers}), hooks={
        "story": {"paper": "move", "headline": "Your tests may be easy to cheat", "paragraphs": [{"text": "A long paragraph of the story."}]}, "today": "Do the first piece"})
    h = e["html"]
    at = [h.index(f">{x}") for x in ("Learn<", "Do <", "News<", "Do: how <", "News <", "New papers <")]      # the main points, then the detail
    assert at == sorted(at) and "A long paragraph" not in h and "A long paragraph" in e["text"]
    assert h.count("raises money") == daily.ROWS + 1 and "2 more →" in h.split("New papers <")[0] and h.count(">Paper ") == daily.ROWS
    assert e["day"]["story"]["paragraphs"][0]["text"] == "A long paragraph of the story."       # the page shows it under "Why"


def test_a_sources_own_title_is_tidied_and_one_story_gets_one_row():
    for raw, want in {
        "[AINews] AI Engineer Europe: the Major Themes of 2027": "AI Engineer Europe: the Major Themes of 2027",
        "Do AI Models Know When They’re Cheating? — Daniel Balsam, Goodfire CTO": "Do AI Models Know When They’re Cheating?",
        "How AI Agents are Transforming Healthcare | Dhruv Parthasarathy, Commure": "How AI Agents are Transforming Healthcare",
        "Tell HN: Claude is stopping my everything": "Tell HN: Claude is stopping my everything",       # one person's claim says so
        "[AINews] #DeClaude — Developer sentiment toward Anthropic hits a new low": "#DeClaude — Developer sentiment toward Anthropic hits a new low",
    }.items():
        assert daily.tidy(raw) == want
    titles = ["Anthropic engineer: \"Claude should be allowed to kill in some circumstances\"", "Anthropic Claude Desktop Privacy Class Action Complaint",
              "Anthropic Employee: Claude 'Should Be Allowed to Kill in Some Circumstances'", "Anthropic engineer confirms putting a trojan in Claude Desktop", "Merged by the task"]
    items = [{"id": f"r{k}", "title": t, "url": f"https://e.org/{k}"} for k, t in enumerate(titles)]
    rows = daily.folded(items, [{"id": "r3", "also": ["r4"]}])
    assert [(r["id"], r["others"]) for r in rows] == [("r0", ["https://e.org/2"]), ("r1", []), ("r3", ["https://e.org/4"])]
    both = daily.folded(items, [{"id": "r0"}, {"id": "r2"}])            # what the email shows keeps its own row
    assert [r["id"] for r in both] == ["r0", "r1", "r2", "r3", "r4"]


def test_a_style_slip_keeps_the_insight_and_a_failed_morning_still_has_something_to_learn(paths, tmp_path, monkeypatch):
    papers = {"t": [{"id": "1", "title": "A guard", "abstract": "It cut attacks by 40 percent.", "url": "https://e.org"}]}
    run = lambda text, point="Write the limits down": daily.check_hooks({"lines": {"1": "It cut attacks."}, "insight": {"from": "1", "point": point, "text": text}}, papers, "", "")
    kept, dropped = run("It cut the bad ones by a lot and " + "so on " * 11)                # 30 words: kept, and told to shorten
    assert kept["insight"] and kept["point"] and any("over 25 words" in w for w in kept["weak"]) and not dropped
    kept, dropped = run("It cut attacks by 90 percent and " + "so on " * 11)                 # long and wrong: a wrong number always goes
    assert "insight" not in kept and any("numbers not in its source: 90" in d for d in dropped)
    monkeypatch.setattr(daily, "MOVES", tmp_path)
    m = {"plain": "Some tools approve their own actions. Tell yours what it may touch. Yours may differ.", "first_step": {"url": "u"}, "evidence": [{"url": "https://e.org/a"}]}
    (tmp_path / "2026-12-28.json").write_text(json.dumps({"moves": [m]}))
    assert daily.spare_insight({"date": "2026-12-28", "first_step": "u"}) == {
        "point": "Some tools approve their own actions", "insight": "Tell yours what it may touch. Yours may differ.", "insight_url": "https://e.org/a"}
    assert daily.spare_insight({"date": "2026-12-28", "first_step": "other"}) == daily.spare_insight({}) == {}


def test_a_day_without_a_project_falls_back_to_the_weeks_topic_in_plain_words(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "Explainers.json").write_text(json.dumps({"whole-body humanoid": {
        "what": "It is a robot. " + "It moves with all of its body at once. " * 6, "why": "Homes are cluttered.", "sources": [{"url": "https://e.org/p"}]}}))
    monkeypatch.setattr(daily.br, "ROOT", tmp_path)
    monkeypatch.setattr(daily, "plain_names", lambda: {"whole-body humanoid": "humanoids that use their whole body"})
    sat, sun = (daily.spare_topic(date(2027, 1, d), "whole-body humanoid") for d in (2, 3))
    assert sat["point"] == "Humanoids that use their whole body" and sat["insight"].startswith("It is a robot.") and len(sat["insight"].split()) <= 40
    assert sun["insight"] == "Homes are cluttered." and sun["insight_url"] == "https://e.org/p"
    assert daily.spare_topic(date(2027, 1, 2), "unknown") == {}


def test_only_the_first_story_of_a_block_says_what_happened():
    items = [("https://a.example/1", "First headline", "Lab"), ("https://a.example/2", "Second headline", "Lab")]
    h = "".join(daily.rows([(*items[0], "What happened & why."), items[1]], 2, ""))
    assert h.index("First headline") < h.index("What happened &amp; why.") < h.index("Lab") < h.index("Second headline")
    assert h.count("What happened") == 1
    ups = [{"id": k, "url": f"https://a.example/{k}", "title": f"Story {k}", "source": "Lab"} for k in "ab"]
    papers = {"small new": [{"id": k, "url": f"https://p.example/{k}", "title": f"Paper {k}"} for k in "cd"]}
    said = {"b": "B happened.", "d": "D was found."}                                       # the explained one leads its block
    h = daily.as_blocks(TUE, papers, "", [], "", "", {"lines": said}, {}, ups, ups)
    assert h.index("Story b") < h.index("B happened.") < h.index("Story a") < h.index("Paper d") < h.index("Paper c") and "D was found." not in h
    assert "happened" not in daily.as_blocks(TUE, papers, "", [], "", "", {"lines": {}}, {}, ups, ups)


def test_each_story_names_your_area_and_the_top_areas_lead():
    assert daily.area({"focus": ["models", "serving", "evals"]}) == (2, "Evals") and daily.area({"focus": ["models"]}) == daily.area({}) == (9, "")
    ups = [{"id": k, "url": f"https://a.example/{k}", "title": f"Story {k}", "source": "Lab", "focus": f}
           for k, f in (("a", []), ("b", ["serving"]), ("c", ["models", "agents"]))]
    show = lambda lines: daily.as_blocks(TUE, {}, "", [], "", "", {"lines": lines}, {}, ups, ups)
    h = show({})
    assert h.index("Story c") < h.index("Agents · Lab") < h.index("Story b") < h.index("Serving · Lab") < h.index("Story a") and h.count("· Lab") == 2
    told = show({"a": "It happened."})
    assert told.index("Story a") < told.index("Story c") < told.index("Story b")          # an explained story still leads


def test_the_idea_is_drawn_only_beside_its_own_insight():
    story = {"paper": "2611.39420", "url": "https://arxiv.org/abs/2611.39420", "sketch": ["Leave a limit unsaid", "Bad action passes"]}
    same = {"insight": "x", "insight_url": "https://arxiv.org/abs/2611.39420v2", "story": story}
    assert daily.diagram(same) == story["sketch"]
    assert daily.diagram(same | {"insight_url": "https://arxiv.org/abs/2612.00001"}) == []
    assert daily.diagram(same | {"insight_url": "https://example.com/a"}) == []
    assert daily.diagram({"story": story}) == story["sketch"] and daily.diagram({}) == []


def test_pictures_are_tables_without_images_or_backgrounds():
    flow, bars, steps = daily.flow(["A <b>", "B"]), daily.progress(2, 4), daily.numbered("Undo it. Add <b>. Run it.")
    for x in (flow, bars, steps):
        assert "<img" not in x and "<svg" not in x and "background" not in x
    assert "A &lt;b&gt;" in flow and flow.count("↓") == 1
    edge = daily.HUES["Do"][0]
    assert bars.count(f"solid {edge}") == 2 and bars.count(f"solid {daily.LINE}") == 2 and "Day 2 of 4" in bars
    assert steps.count("<tr>") == 3 and "Add &lt;b&gt;." in steps and "<table" not in daily.numbered("Just one thing.")


def test_a_link_takes_its_blocks_colour():
    for name, (_, ink, _) in daily.HUES.items():
        out = "".join(daily.block(name, [f'<a href="https://a.b" style="{daily.LINK}">Source</a>', *daily.rows([("https://a.b", "T", "s")] * 3, 5, "https://a.b")]))
        assert out.count(f'style="color:{ink};text-decoration:none') == 2 and daily.LINK not in out.replace(daily.LINK if ink == daily.ACCENT else "\0", ""), name


def test_a_blocks_last_line_has_no_gap_under_it():
    one = [("https://a.b", "T", "s")]
    assert "padding:0px 0 0px" in daily.rows(one, 1, "https://a.b")[0]
    assert "padding:0px 0 14px" in daily.rows(one, 4, "https://a.b")[0]               # the link to the rest follows


def test_the_email_reads_well_with_only_the_styles_that_arrive():
    sent = daily.as_sent("\n".join([daily.band("Learn", "A point"), *daily.block("Learn", [daily.flow(["A", "B"]), daily.numbered("A. B."), daily.row("https://a.b", "T", "small")])]))
    edge, ink, tint = daily.HUES["Learn"]
    assert f"background-color:{tint}" in sent                                         # Gmail drops `background`, and keeps this
    assert "background:" not in daily.as_sent('<p style="background:#fff;color:#000">') and "background:" not in daily.BOX
    assert sent.count(f"color:{edge}\">●") == 2 and f"border-top:1px solid {edge}" in sent                                     # the block's colour
    assert 'width="34" height="30"' in sent and sent.count('<td width="24"') == 2      # sizes that don't need a style
    for cell in re.findall(r"<td[^>]*>[^<]+</td>", sent):                             # a table doesn't always inherit its text colour
        assert "color:#" in cell, cell


def test_the_project_count_shows_only_once_one_is_done(paths, monkeypatch):
    with_move(paths)
    fri = date(2026, 11, 27)
    for count, shown in (("0 of 1 project done so far", False), ("1 of 2 projects done so far", True), ("", False)):
        monkeypatch.setattr(daily.fb, "tally", lambda day, c=count: c)
        e = daily.compose(fri, "", lambda url: EMPTY)
        assert daily.ASK in e["html"] and ("done so far" in e["html"]) == shown and ("done so far" in e["text"]) == shown


def test_the_main_points_come_first_and_are_only_headlines():
    """2027-01-01: "it is still hard to quickly parse main points"."""
    up = [{"id": "a", "url": "https://a.example/a", "title": "Grok 5", "source": "HN", "tag": "Most discussed"}, {"id": "b", "url": "https://a.example/b", "title": "A lab lets agents find data", "source": "Lab"}]
    due = [{"name": n, "days": d, "deadline": "2026-12-01", "url": f"https://d.example/{d}"} for n, d in (("Near prize", 7), ("Far prize", 14))]
    hooks = {"point": "Write limits down", "insight": "A test showed why.", "insight_url": "https://s.example", "today": "Run it again", "how": "Undo it. Run it.",
             "lines": {"a": "A maker says it beats the rest.", "b": "It covers public data."}}
    h = daily.as_blocks(TUE, {}, "Run it.", due, "", "", hooks, {}, up, up)
    first, detail = h.split(">Learn: why<")
    assert [x for x in ("Write limits down", "Run it again", "A lab lets agents find data", "Near prize", "7 days left") if x not in first] == []
    assert not any(x in first.split("overflow:hidden")[1] for x in ("A test showed why", "Undo it", "It covers", "Grok 5", "Far prize"))
    assert "Write limits down" not in detail and "Run it again" not in detail and "Near prize" not in detail and "Far prize" in detail      # nothing said twice
    assert detail.index("It covers") < detail.index("Grok 5") < detail.index("beats the rest")          # a bare name never leads, and says its news


def test_no_colour_in_the_email_is_louder_than_another():
    """2027-01-01: "the colors are still a bit jarring". Each kind differs in hue alone."""
    light = lambda c: sum(k * (int(c[i:i + 2], 16) / 255) ** 2.2 for k, i in ((.2126, 1), (.7152, 3), (.0722, 5)))
    spread = lambda c: max(int(c[i:i + 2], 16) for i in (1, 3, 5)) - min(int(c[i:i + 2], 16) for i in (1, 3, 5))
    for part, most in ((0, 55), (1, 50), (2, 14)):
        cs = [h[part] for h in daily.HUES.values()]
        assert max(map(light, cs)) - min(map(light, cs)) < .06 and max(map(spread, cs)) <= most, cs


def test_a_story_from_earlier_in_the_week_shows_its_date_and_follows_todays():
    """2027-01-01: a rehearsed Saturday email had a story from 27 December among its main points, with no date."""
    up = [{"id": i, "url": f"https://a.example/{i}", "title": f"Story {i} has a full headline", "source": "Lab"} for i in "ab"]
    up[0] |= {"earlier": True, "published": "2026-12-27"}
    lines = {"a": "It found a thing.", "b": "It found another."}
    assert [r["id"] for r in daily.news_order(up, [], lines)] == ["b", "a"]
    h = daily.as_blocks(date(2027, 1, 2), {}, "", [], "", "", {"lines": lines}, {}, up, up)
    assert h.count("from 27 Dec") == 1 and "Lab · from 27 Dec" in h


def test_the_writers_table_of_limits_is_the_scripts():
    rules = (daily.br.ROOT / "prompts" / "DailyHooks.md").read_text()
    got = [(int(n), unit, int(most)) for n, unit, most in re.findall(r"^\| [^|]+ \| (\d+) (characters|words) \| (\d+) \|$", rules, re.M)]
    chars = ("point", "today", "headline", "teaser", "title")
    assert sorted(got) == sorted((n, "characters" if k in chars else "words", daily.MAX_NUMBERS[k]) for k, n in daily.LIMITS.items())


def test_the_page_lists_its_news_in_the_emails_order(paths, monkeypatch):
    monkeypatch.setattr(daily, "new_news", lambda day, fetch: [story(i, t) for i, t in enumerate(("Acme buys a chip maker", "Banks test voice agents", "Coder startup hires judges"))])
    first = story(2, "x")["id"]
    e = daily.compose(date(2026, 11, 28), "", lambda url: EMPTY, hooks={"news": [{"id": first}], "lines": {first: "It sells tools to builders."}})
    assert [r["title"][0] for r in e["day"]["releases"]] == ["C", "A", "B"]


def test_a_day_with_no_task_fills_its_main_points_with_news():
    """2027-01-01: Saturday had two main points, with a good third story two screens down."""
    up = [{"id": i, "url": f"https://a.example/{i}", "title": f"Story {i} has a full headline", "source": "Lab"} for i in "abcd"]
    hooks = {"point": "Write limits down", "insight": "A test showed why.", "lines": {i: f"What {i} found." for i in "abc"}}
    show = lambda items, due=(), step="", **k: daily.as_blocks(date(2027, 1, 2), {}, step, due, "", "", hooks | k, {}, items, items)
    first, detail = show(up).split(">Learn: why<")
    assert [i for i in "abcd" if f"Story {i}" in first] == ["a", "b"] and "What" not in first
    assert "What a found" in detail and "What b found" in detail and "What c found" not in detail          # only main points are explained
    assert ">4</span>" in detail and ">3</span>" not in show(up[:3])                                       # a count only when some are left out
    near = [{"name": "Near prize", "days": 3, "deadline": "2027-01-05", "url": "https://d.example"}]
    assert "Story b" not in show(up, near).split(">Learn: why<")[0]                                        # a near deadline takes the place
    assert "Story b" not in show(up, step="Run it.", today="Run it again").split(">Learn: why<")[0]
    hooks["lines"].pop("b"), hooks["lines"].pop("c")
    assert "Story b" not in show(up).split(">Learn: why<")[0]                                              # nothing to say about it: not a main point
