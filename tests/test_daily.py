import json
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
    monkeypatch.setattr(daily, "OPPORTUNITIES", tmp_path / "Opportunities.csv")
    monkeypatch.setattr(daily, "OUT", tmp_path / "email.json")
    monkeypatch.setattr(daily, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(daily, "THREAD", tmp_path / "thread.json")
    monkeypatch.setattr(daily, "STEPS", tmp_path / "steps")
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
    assert e["send"] and "today's step" in e["subject"] and "Read section 1." in e["text"]
    assert "https://site" in e["text"]


def test_no_step_on_saturday_even_if_written(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {str(SAT): "x"}}))
    assert daily.todays_step(SAT) == ""


def test_deadline_reminders_only_on_14_7_3_1_days(paths):
    assert [r["name"] for r in daily.deadlines(date(2026, 11, 24))] == ["Soon"]      # 7 days
    assert daily.deadlines(date(2026, 11, 25)) == []                                  # 6 days
    assert daily.deadlines(date(2026, 11, 30))[0]["days"] == 1


def test_new_papers_once_and_only_after_a_send(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "A flow paper"), ("2611.00002", "Another"))})
    e = daily.compose(SAT, "", f)
    assert e["send"] and "2 new papers" in e["subject"] and "YOUR PICK: FLOW POLICIES" in e["text"]
    assert daily.compose(SAT, "", f)["send"]          # not sent yet, so still new
    daily.mark_sent()
    assert daily.compose(SAT, "", f)["send"] is False


def test_a_paper_under_two_topics_shows_once(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "Shared")), "b": feed(("2611.00001", "Shared"))})
    e = daily.compose(SAT, "", f)
    assert e["paper_ids"] == ["2611.00001"] and e["subject"].endswith("1 new paper")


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


def test_vote_links_under_each_topic_only_with_an_address(paths):
    f = fetch_map({"flow policies": feed(("2611.00001", "A"))})
    e = daily.compose(TUE, "https://site", f, to="me@example.com")
    assert "BleedingEdge%20feedback%3A%20less%20%C2%B7%20flow%20policies" in e["html"]
    assert "mailto:me@example.com" in e["html"] and "Tap More or Less beside a topic" in e["html"]
    assert "mailto:" not in e["text"] and "Reply in your own words" in e["text"]
    bare = daily.compose(TUE, "https://site", f)
    assert "mailto:" not in bare["html"] and "Reply in your own words" in bare["html"]


# Hooks: the task's lines are kept only when their source backs them.
ABS = "Across 124 sites, no policy completed a single humanoid task; success fell from 98.9% to 12%."
HOOKED = {"flow policies": feed(("2611.00001", "A flow paper", ABS), ("2611.00002", "Another", "No numbers here."))}


STORY = {"paper": "2611.00001", "headline": "No robot finished a humanoid task anywhere it was tried",
         "teaser": "and the winners in one place lost in the next",
         "paragraphs": [{"label": "The idea", "text": "Across 124 sites, no policy completed a single humanoid task."},
                        {"text": "Success fell from 98.9% to 12% on humanoids."}]}


def test_a_checked_story_leads_on_a_day_without_a_step(paths):
    hooks = {"story": STORY, "lines": {"2611.00002": "A second take."}}
    e = daily.compose(SAT, "", fetch_map(HOOKED), hooks=hooks)
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: No robot finished a humanoid task anywhere it was tried"
    assert "FLOW POLICIES · A TOPIC YOU WATCH" not in e["text"] and "YOUR PICK · FLOW POLICIES" in e["text"]
    assert "and the winners in one place lost in the next" in e["html"].split("</div>")[0]      # the inbox preview
    html = e["html"]
    assert html.index("No robot finished") < html.index("The idea") < html.index("Also new") < html.index("A second take.")
    assert html.count("A flow paper") == 1                       # the story's paper isn't listed again
    assert e["day"]["lead"] == STORY["headline"] and e["day"]["lead_paper"] == "2611.00001"


def test_on_a_step_day_the_story_must_be_the_picks_paper(paths):
    (paths / "Picks.csv").write_text("date,topic,first_step\n2026-11-23,flow policies,https://arxiv.org/abs/2611.00009\n")
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {str(TUE): "Read section 1 and check Table 3."}}))
    pick_feed = feed(("2611.00009", "The pick paper", "Two hands pass a cube; the full method reaches 42.7%."))
    f = lambda url: pick_feed if "id_list=2611.00009" in url else fetch_map(HOOKED)(url)
    other = daily.compose(TUE, "", f, hooks={"story": STORY})
    assert other["dropped"][0].startswith("story: paper '2611.00001' isn't this week's pick paper")
    story = {"paper": "2611.00009", "headline": "Why a robot hand has to imagine the object",
             "paragraphs": [{"text": "The full method reaches 42.7% with two hands."}]}
    hooks = {"story": story, "question": "Which removed part hurts most?", "choices": ["Geometry", "Tokens", "World model"],
             "how": "Guess first, then read section 1 and check Table 3."}
    e = daily.compose(TUE, "", f, hooks=hooks)
    assert e["dropped"] == [] and e["subject"] == "BleedingEdge: Why a robot hand has to imagine the object"
    assert "THIS WEEK'S PICK · FLOW POLICIES · PART 1 OF 1" in e["text"]
    assert f'<span style="{daily.CHOICE}">③ World model</span>' in e["html"]
    assert "① Geometry" in e["html"] and "Check Table 3" not in e["html"] and "check Table 3." in e["html"]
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
    hooks = {"lines": {"2611.00001": "A groundbreaking result.", "2611.00002": " ".join(["word"] * 26)},
             "question": "Read section 1."}
    e = daily.compose(TUE, "", fetch_map(HOOKED), hooks=hooks)
    assert e["hooks"] == {"lines": {}, "skip": []} and len(e["dropped"]) == 3
    assert e["subject"].startswith("BleedingEdge, 24 Nov:")              # plain subject, as before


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
    assert '<img src="https://arxiv.org/html/2611.00001v1/f.png"' in e["html"] and "Figure 3 of the paper" in e["text"]
    e = daily.compose(SAT, "", f, hooks={"story": STORY | {"figure": 4, "caption": "x"}})
    assert "story figure: no figure 4 in the paper's list" in e["dropped"] and "<img" not in e["html"] and "story" in e["hooks"]


def test_tomorrows_question_is_carried_to_the_next_day(paths):
    (paths / "steps" / "2026-11-23.json").write_text(json.dumps({"pieces": {
        str(TUE): "Read section 1.", "2026-11-25": "Read section 2."}}))
    daily.compose(TUE, "", fetch_map(HOOKED), hooks={"next": "What does section 2 add?"})
    daily.mark_sent()
    assert daily.compose(date(2026, 11, 25), "", lambda url: EMPTY)["draft"]["thread"] == "What does section 2 add?"
    assert daily.thread(date(2026, 11, 27)) == ""                         # only the day after


def test_the_site_link_sits_at_the_top(paths):
    e = daily.compose(TUE, "https://site", lambda url: EMPTY)
    assert e["text"].splitlines()[1] == "Today's page: https://site"
    assert e["html"].index("Today's page") < e["html"].index("Today's step · about 30 minutes")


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
    assert e["send"] is True and e["subject"] == "BleedingEdge, 29 Nov: 1 update"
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
    assert "Write evals for one agent" in e["text"] and "THIS WEEK'S MOVE" not in e["text"]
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
    order = [t.index(x) for x in ("TODAY'S STEP", "Tomorrow: What does section 2 add?", "DEADLINES",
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
    assert "YESTERDAY'S BET" in good["text"] and "Answer: ③ None" in good["text"]
    assert good["text"].index("YESTERDAY'S BET") < good["text"].index("TODAY'S STEP")
    bad = daily.compose(wed, "", f, hooks={"answer": {"choice": 3, "why": "It finished at 40 sites."}})
    assert "answer" not in bad["hooks"] and any("numbers not in its source: 40" in d for d in bad["dropped"])
    assert "answer" not in daily.compose(wed, "", f, hooks={"answer": {"choice": 5, "why": "x"}})["hooks"]
    assert any(d == "answer: no bet yesterday" for d in
               daily.compose(date(2026, 11, 27), "", f, hooks={"answer": {"choice": 1, "why": "x"}})["dropped"])
