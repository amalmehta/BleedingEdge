import json
import subprocess
from datetime import date

import pytest

from bleedingedge import career, daily
from bleedingedge import latest as lt

DAY = date(2027, 1, 2)
ITEMS = [{"name": "Acme Robots", "status": "Applied", "next": "Sam put you forward; waiting on a first round", "contact": "Sam"},
         {"name": "Bolt Labs", "status": "Recruiter screen", "next": "Rebook the intro call"},
         {"name": "Cog", "status": "Applied", "next": "Sam put you forward; send Sam the go-ahead; ask about the team"},
         {"name": "Dyno AI", "status": "Not contacted", "next": "Send the application"},
         {"name": "BigCo robotics", "status": "Not contacted", "next": ""},
         {"name": "Huge (contract)", "status": "Applied", "next": "Resume shortlisted"},
         {"name": "Gone", "status": "Closed", "next": "Ask again"}]


def board(move="Send Dyno AI app", items=ITEMS):
    return career.save({"pipeline": {"items": items}, "moves": {"career": {"text": move, "done": False}}, "url": "https://board.example"}, DAY)


def test_the_board_keeps_no_contacts_and_an_empty_read_never_wipes_it():
    board()
    assert '"contact"' not in career.BOARD.read_text() and "Sam" not in json.dumps([c["name"] for c in career.load()["companies"]])
    with pytest.raises(SystemExit, match="NOT SAVED"):
        career.save({"pipeline": {"items": []}}, DAY)
    assert len(career.load()["companies"]) == 7
    career.BOARD.write_text("{broken")
    assert career.load() == {} and career.action(DAY) == {} and career.watch() == []


def test_each_company_takes_its_turn_and_only_your_own_steps_count():
    board("Send Dyno AI app")
    order = []
    for d in range(2, 8):
        x = career.action(date(2027, 1, d))
        order.append((x["company"], x["do"], x["note"]))
        career.mark_shown(x["company"], f"2027-01-0{d}")
    assert order == [("Dyno AI", "Send the application", ""), ("Bolt Labs", "Rebook the intro call", ""), ("Cog", "send Sam the go-ahead", "ask about the team"),
                     ("BigCo robotics", "Find one person to message", ""), *[("Dyno AI", "Send the application", ""), ("Bolt Labs", "Rebook the intro call", "")]]


def test_a_step_that_is_due_comes_first():
    board(items=[*ITEMS[:2], {"name": "Late", "status": "Applied", "next": "Email Jo", "due": "2027-01-01"}, ITEMS[3]])
    assert career.action(DAY)["company"] == "Late"


def test_company_names_match_whole_and_big_ones_need_their_part():
    board()
    names = career.watch()
    hit = lambda t: career.company(t, names)
    assert hit("Cog raises $20M") == "Cog" and not hit("A cog in the machine") and not hit("Cognition ships") and not hit("Huge launches a model")
    assert hit("BigCo opens its robot lab") == "BigCo robotics" and not hit("BigCo earnings beat") and not hit("Gone for good")


FEED = """<rss><channel>{}</channel></rss>"""
ENTRY = "<item><title>{}</title><link>https://x.example/{}</link><pubDate>Fri, 01 Jan 2027 09:00:00 GMT</pubDate></item>"


def test_only_the_daily_email_looks_for_your_companies(tmp_path, monkeypatch):
    """The Monday pool is committed to a public repo."""
    board()
    src = tmp_path / "Sources.csv"
    src.write_text("name,kind,format,url,focus,note\nLab,lab,feed,https://lab.example/f,,\nPress,press,feed,https://press.example/f,robotics,\nPaper,news,feed,https://news.example/f,,\n")
    monkeypatch.setattr(lt, "SOURCES", src)
    feeds = {"lab": FEED.format(ENTRY.format("Cog opens an office", "a")), "press": FEED.format(ENTRY.format("Video Friday: hello", "b") + ENTRY.format("A hand that feels", "c")),
             "news": FEED.format(ENTRY.format("Bolt Labs moves to Ohio", "d"))}
    get = lambda url: next(v for k, v in feeds.items() if k in url)
    pool, _ = lt.items(DAY, 2, get)
    assert [i["title"] for i in pool] == ["A hand that feels"] and pool[0]["focus"] == ["robotics"] and "company" not in pool[0]
    assert lt.news(DAY, 2, get)[0] == []
    got, _ = lt.items(DAY, 2, get, names=career.watch())
    assert {i["title"]: i.get("company") for i in got} == {"Cog opens an office": "Cog", "A hand that feels": None}
    assert lt.news(DAY, 2, get, names=career.watch())[0][0]["company"] == "Bolt Labs"
    lt.save(DAY, 7, get)
    assert "Cog" not in (lt.POOL / f"{DAY}.json").read_text()


def test_robots_txt_is_not_about_robots():
    prof = lt.profile()
    assert "robotics" not in lt.tags("Crawlers ignore robots.txt", prof) and lt.tags("A robot that folds laundry", prof)[0] == "robotics"


def test_your_companies_lead_and_the_career_step_is_one_line():
    up = [{"id": "a", "url": "https://a.example", "title": "A story with a line and a full headline", "source": "Lab", "kind": "lab", "focus": []},
          {"id": "b", "url": "https://b.example", "title": "Cog opens a factory in Ohio", "source": "Lab", "kind": "lab", "focus": [], "company": "Cog"}]
    lines = {"a": "It found a thing."}
    assert [r["id"] for r in daily.news_order(up, [], lines)] == ["b", "a"]
    assert daily.about_yours(up, {"a"}) == [up[1]] and daily.about_yours(up, {"b"}) == []
    board()
    act = career.action(DAY)
    h = daily.as_blocks(DAY, {}, "", [], "", "", {"lines": lines}, {}, up, up, act=act)
    assert "On your list · Lab" in h and "Dyno AI: send the application" in h and "from your board, 2 Jan" in h and 'href="https://board.example"' in h
    assert h.index("Dyno AI") < h.index("Cog opens") and h.count("Dyno AI") == 1
    t = daily.as_text(DAY, None, {}, "", [], "", "", [], {"lines": lines}, releases=up, shown=[r | {"tag": "Know", "also": []} for r in up], act=act)
    assert "TODAY'S CAREER STEP\nDyno AI: send the application" in t
    assert "Career" not in daily.as_blocks(DAY, {}, "", [], "", "", {"lines": lines}, {}, up, up)


def test_the_writer_is_told_when_it_passed_over_every_robotics_story():
    offered = [{"id": "a", "focus": ["robotics"]}, {"id": "b", "focus": ["agents"]}]
    assert [r["id"] for r in daily.no_robotics(offered, {"updates": [{"id": "b"}]})] == ["a"]
    assert daily.no_robotics(offered, {"updates": [{"id": "a"}]}) == [] and daily.no_robotics(offered, {"story": {"paper": "a"}}) == []


def test_the_saved_day_and_the_repo_never_name_your_companies():
    r = {"id": "b", "kind": "lab", "source": "Lab", "title": "Full headline here", "url": "https://b.example", "published": "2027-01-01", "company": "Cog"}
    assert "Cog" not in json.dumps(daily.snapshot(DAY, None, {}, "", [], {"lines": {}}, [r]))
    assert career.BOARD.parent.name == career.SHOWN.parent.name == "private"


REAL = career.BOARD                                             # read before conftest points it elsewhere


def test_no_company_on_your_real_board_is_named_in_this_features_files():
    """2027-01-01: a comment had used real ones as examples. Runs only on the Mac that has the board; big names are public sources too."""
    if not REAL.exists():
        pytest.skip("no board here")
    names = [c["name"] for c in json.loads(REAL.read_text())["companies"]]
    found = subprocess.run(["git", "grep", "-lF", "--untracked", *(x for n in names for x in ("-e", n)), "--", "bleedingedge", "tests", "prompts", "docs", "web"],
                           cwd=career.ROOT, capture_output=True, text=True).stdout.split("\n")
    assert not [f for f in found if f and ("career" in f or f in ("bleedingedge/daily.py", "bleedingedge/latest.py", "prompts/DailyHooks.md"))]
