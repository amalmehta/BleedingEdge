"""2027-01-01: "it should be giving up-to-date relevant news/skills/tools etc relevant to me"."""
import json
from datetime import date

import pytest

from bleedingedge import career, daily, jobs, stack
from bleedingedge import latest as lt

DAY = date(2027, 1, 5)                                          # a Tuesday


def board(*items, move=""):
    career.save({"pipeline": {"items": list(items)}, "moves": {"career": {"text": move}}, "url": "https://board.example"}, DAY)


def opening(company, title="Robot Learning Engineer", posted="2027-01-03", n=1):
    return {"company": company, "title": title, "url": f"https://jobs.example/{company}/{n}", "place": "Austin", "posted": posted, "fit": 2}


def test_only_a_story_with_a_use_or_about_your_company_gets_the_emails_place():
    up = [{"id": i, "url": f"https://a.example/{i}", "title": f"Story {i} has a full headline", "source": "Lab"} for i in "abc"]
    lines = {i: f"What {i} found." for i in "abc"}
    show = lambda ups, **h: daily.as_blocks(DAY, {}, "", [], "https://site", "", {"lines": lines} | h, {}, ups, ups)
    h = show(up, uses={"c": {"for": "build", "text": "Time your model with it."}})
    assert "Story c" in h and "For you:</b> Time your model with it." in h and "Story a" not in h and "2 more on today's page" in h
    assert "Story" not in show(up, uses={}) and "3 more on today's page" in show(up, uses={})              # none is useful: no news card
    assert "Story a" in show(up)                                                                            # a morning without a writer
    mine = show([*up, up[0] | {"id": "d", "title": "Cog opens a plant in Ohio", "company": "Cog"}], uses={"c": {"for": "build", "text": "Try it."}}, lines=lines | {"d": "It will hire 50 people."})
    assert "Cog opens" in mine and "Story c" not in mine
    bare = show([up[2], up[0] | {"id": "d", "title": "Cog opens a plant in Ohio", "company": "Cog"}], uses={"c": {"for": "build", "text": "Try it."}})
    assert "Story c" in bare and "Cog opens" not in bare                                                     # a bare headline never beats one you can use


def test_a_use_must_say_something_to_do():
    rel = [{"id": f"r{i}", "title": "PyTorch v2.16", "summary": "A faster compiler.", "kind": "tool", "url": "https://x.example"} for i in range(5)]
    hooks = {"updates": [{"id": r["id"]} for r in rel[:3]], "lines": {r["id"]: "It has a faster compiler." for r in rel[:3]}, "titles": {},
             "uses": {"r0": {"for": "tool", "text": "Time your slowest model with it."}, "r1": {"for": "build", "text": "Keep an eye on this one."},
                      "r2": {"for": "fun", "text": "Try it."}, "r4": {"for": "tool", "text": "Try it."}}}
    kept, dropped = daily.check_hooks(hooks, {}, "", "", releases=rel)
    assert list(kept["uses"]) == ["r0"] and sum(d.startswith("use ") for d in dropped) == 3
    hooks["uses"] = {"r0": {"for": "tool", "text": "Make it 40 times faster."}}
    assert "numbers not in its source: 40" in " ".join(daily.check_hooks(hooks, {}, "", "", releases=rel)[1])
    del hooks["uses"]
    kept, _ = daily.check_hooks(hooks, {}, "", "", releases=rel)
    assert "uses" not in kept and any(w.startswith("uses: missing") for w in kept["weak"])


def test_your_tools_come_from_your_projects_and_only_names_are_kept(tmp_path):
    for path, text in {"a/pyproject.toml": 'dependencies = ["torch>=2.1", "torchvision"]', "b/web/package.json": '{"dependencies": {"vite": "^8", "@anthropic-ai/sdk": "1"}}',
                       "c/node_modules/x/package.json": '{"name": "playwright"}', "d/requirements-dev.txt": "numpy==2.1\nmy-transformers-fork\n"}.items():
        (tmp_path / "p" / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "p" / path).write_text(text)
    want = ["Claude SDK for JavaScript", "NumPy", "PyTorch", "Vite"]
    assert stack.tools(DAY, tmp_path / "p") == want and stack.tools(DAY, tmp_path / "gone") == want             # looked up once a week
    assert stack.tools(date(2027, 2, 1), tmp_path / "gone") == want                                            # finding nothing never wipes it
    assert json.loads(stack.OUT.read_text()) == {"read": "2027-02-01", "tools": want}
    assert set(stack.PACKAGES.values()) == {s["name"] for s in lt.sources() if s["kind"] == "yours"}


PYPI = """<rss><channel><item><title>2.16.0</title><link>https://pypi.org/project/torch/2.16.0/</link><pubDate>Mon, 04 Jan 2027 15:00:00 GMT</pubDate></item>
<item><title>2.15.1</title><link>https://pypi.org/project/torch/2.15.1/</link><pubDate>Mon, 04 Jan 2027 15:00:00 GMT</pubDate></item></channel></rss>"""


def test_a_new_version_of_your_tool_is_news_only_to_the_daily_email(tmp_path, monkeypatch):
    src = tmp_path / "Sources.csv"
    src.write_text("name,kind,format,url,focus,note,counts\nPyTorch,yours,pypi,https://pypi.example,,,minor\nOld,tool,pypi,https://pypi.example,agents,\n")
    monkeypatch.setattr(lt, "SOURCES", src)
    get = lambda url: PYPI
    assert lt.items(DAY, 2, get)[0] == [] == lt.items(DAY, 2, get, tools=["NumPy"])[0]                            # the pool is public
    got, = lt.items(DAY, 2, get, tools=["PyTorch"])[0]
    assert (got["title"], got["kind"], got["your_tool"], got["url"]) == ("PyTorch v2.16.0", "tool", True, "https://github.com/pytorch/pytorch/releases/tag/v2.16.0")


def test_the_feed_looks_for_your_companies_and_tools(monkeypatch):
    """It didn't pass your companies on until 2027-01-01, so a story about one counted only in the news feeds."""
    board({"name": "Cog", "status": "Applied"})
    asked = {}
    monkeypatch.setattr(daily.lt, "items", lambda *a, **k: asked.update(k) or ([], []))
    monkeypatch.setattr(stack, "tools", lambda day: ["PyTorch"])
    daily.new_releases(date(2027, 1, 4), lambda url: "")
    assert [n for n, _ in asked["names"]] == ["Cog"] and asked["tools"] == ["PyTorch"]


def test_claude_codes_features_come_once_a_week(monkeypatch):
    rel = lambda v, day, body: {"tag_name": v, "html_url": f"https://github.com/anthropics/claude-code/releases/tag/{v}", "published_at": f"{day}T10:00:00Z", "body": body}
    api = json.dumps([rel("v2", "2027-01-05", "- Added a planning view\n- Fixed a crash"), rel("v1", "2027-01-04", "- Added faster search"), rel("v0", "2026-11-01", "- Added x")])
    wed, thu = (daily.claude_code(date(2027, 1, d), lambda url: api) for d in (6, 7))
    assert wed[0]["id"] == thu[0]["id"] and "planning view" in wed[0]["summary"] and "faster search" in wed[0]["summary"] and "crash" not in wed[0]["summary"]
    assert daily.claude_code(DAY, lambda url: api) == [] == daily.claude_code(date(2027, 1, 6), lambda url: "[]")


def test_titles_that_fit():
    for title, want in {"Robotics Engineer - Humanoid Sim-to-Real": 2, "Research Scientist, World Action Model": 2, "Senior Machine Learning Engineer, Unusual Scenes": 1,
                        "Member of Technical Staff, Evals": 1, "Staff+ Research Engineer, RL Data": 0, "Mechanical Engineer - Robot Hand Structures": 0,
                        "Engineering Manager, Machine Learning": 0, "AI Research Engineer Intern": 0, "Applied AI Architect": 0, "Recruiter, Research": 0, "Research Scientist, Life Sciences (Infectious Disease)": 0}.items():
        assert jobs.fits(title) == want, title


def test_every_board_is_read_the_same_way_and_a_broken_one_is_skipped():
    gh = {"jobs": [{"title": "Robot Learning Engineer", "absolute_url": "https://g.example/1", "location": {"name": "Austin"}, "first_published": "2027-01-02T00:00:00Z"},
                   {"title": "Robot Learning Engineer", "absolute_url": "https://g.example/2", "location": None, "first_published": "2026-10-02T00:00:00Z"}]}
    ash = {"jobs": [{"title": "ML Engineer", "jobUrl": "https://a.example/1", "location": "Boston", "publishedAt": "2027-01-04T00:00:00Z", "isListed": True},
                    {"title": "ML Engineer", "jobUrl": "https://a.example/2", "location": "Boston", "publishedAt": "2027-01-04T00:00:00Z", "isListed": False}]}
    lev = [{"text": "Simulation Engineer", "hostedUrl": "https://l.example/1", "categories": {"location": "Paris"}, "createdAt": 1767600000000}]
    asked = []
    def get(url):
        asked.append(url)
        if "apptronik" in url: return json.dumps(gh)
        if "/1x" in url: return json.dumps(ash)
        if "zoox" in url: return json.dumps(lev)
        raise OSError("down")
    board({"name": "Kodiak", "status": "Applied"})
    got = jobs.openings(DAY, get)
    assert [j["url"] for j in got] == ["https://g.example/1", "https://a.example/1"] and len(asked) == len(jobs.boards())      # every board, whoever you follow
    assert jobs.parse("lever", json.dumps(lev))[0]["posted"] == "2026-01-05"
    jobs.PREFS.parent.mkdir(parents=True, exist_ok=True)
    jobs.PREFS.write_text('{"near": ["Boston"]}')
    assert jobs.openings(DAY, get)[0]["place"] == "Boston"


def test_an_opening_is_the_step_only_when_nothing_is_late():
    new = {"name": "Cog", "status": "Not contacted"}
    late = {"name": "Bolt", "status": "Applied", "next": "Waiting", "due": "2027-01-04", "contact": "Sam Lee"}
    own = {"name": "Dyno", "status": "Applied", "next": "Send the form"}
    jobs_ = [opening("Acme"), opening("Cog"), opening("Dyno")]
    board(new, own)
    x = career.action(DAY, (), jobs_)
    assert (x["company"], x["do"], x["note"], x["url"]) == ("Cog", "Apply for Robot Learning Engineer", "new opening, 3 Jan · Austin", "https://jobs.example/Cog/1")
    career.mark_shown(x["names"], DAY.isoformat())
    assert career.action(date(2027, 1, 6), (), jobs_)["company"] == "Dyno"                # Acme isn't on your board: not two days running
    assert career.action(date(2027, 1, 6), (), jobs_).get("job") is None                 # and never an opening where you've applied
    assert career.action(date(2027, 1, 8), (), jobs_)["company"] == "Acme"
    board(new, own, late)
    assert career.action(date(2027, 1, 8), (), [opening("Cog", n=2)])["company"] == "Bolt"
    board(new, own, move="Send Dyno the form")
    career.SHOWN.unlink()
    assert career.action(DAY, (), jobs_)["company"] == "Dyno"                             # your board's own next move comes first
    career.BOARD.unlink()
    assert career.action(DAY, (), jobs_) == {}


def test_the_email_says_an_opening_was_judged_by_its_title():
    board({"name": "Cog", "status": "Not contacted"})
    act = career.action(DAY, (), [opening("Cog")])
    h = daily.as_blocks(DAY, {}, "", [], "", "", {"lines": {}}, {}, act=act)
    assert "Cog: apply for Robot Learning Engineer" in h and "New opening, 3 Jan · Austin" in h and 'href="https://jobs.example/Cog/1"' in h
    t = daily.as_text(DAY, None, {}, "", [], "", "", [], {"lines": {}}, act=act)
    assert "Read the posting first" in t and "From your board" not in t


def test_feeds_are_read_side_by_side_and_one_failure_stays_its_own():
    import threading
    both = threading.Barrier(2, timeout=5)                       # passes only if two are being read at the same time
    def get(url):
        if url == "bad":
            raise OSError("down")
        if url in ("a", "b"):
            both.wait()
        return url.upper()
    give = lt.together(["a", "b", "bad"], get)
    assert (give("a"), give("b"), give("later")) == ("A", "B", "LATER")
    with pytest.raises(OSError):
        give("bad")
