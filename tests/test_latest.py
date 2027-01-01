import json
from datetime import date

import pytest

from bleedingedge import latest

DAY = date(2026, 12, 15)
PROF = latest.profile()

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Lab</title>
<item><title>Introducing GPT-6.3 Astra</title><link>https://lab.example/gpt</link>
<pubDate>Mon, 14 Dec 2026 18:00:00 GMT</pubDate><description>&lt;p&gt;A new model.&lt;/p&gt;</description></item>
<item><title>How Meesho lets AI clear low-risk pull requests</title><link>https://lab.example/meesho</link>
<pubDate>Tue, 15 Dec 2026 09:00:00 GMT</pubDate><description>Agents and Codex everywhere.</description></item>
<item><title>Introducing GPT-6.2</title><link>https://lab.example/old</link>
<pubDate>Mon, 01 Dec 2026 18:00:00 GMT</pubDate><description></description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>v1.0.0</title><link rel="alternate" href="https://github.com/o/r/releases/tag/v1.0.0"/><updated>2026-12-14T10:00:00Z</updated></entry>
<entry><title>v1.0.1</title><link rel="alternate" href="https://github.com/o/r/releases/tag/v1.0.1"/><updated>2026-12-15T10:00:00Z</updated></entry>
<entry><title>v1.1.0-rc1</title><link rel="alternate" href="https://github.com/o/r/releases/tag/v1.1.0-rc1"/><updated>2026-12-15T11:00:00Z</updated></entry>
</feed>"""

BLOG = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Notes on knitting</title><link href="https://me.example/knit"/><published>2026-12-15T08:00:00+00:00</published>
<summary>Nothing about models.</summary></entry></feed>"""

HN = json.dumps({"hits": [
    {"objectID": "1", "title": "DeepSeek-v4.1-Flash", "url": "https://ds.example/v41", "points": 2321, "created_at": "2026-12-14T03:00:00Z"},
    {"objectID": "2", "title": "HashiCorp is still down", "url": "https://hc.example", "points": 714, "created_at": "2026-12-14T03:00:00Z"},
    {"objectID": "3", "title": "Show HN: Grad - open-source post-training stack", "url": "", "points": 220, "created_at": "2026-12-14T05:00:00Z"}]})

SOURCES = """name,kind,format,url,focus,note
Lab,lab,feed,https://lab.example/rss,,
Lab mirror,lab,feed,https://mirror.example/rss,,
Tool,tool,feed,https://github.com/o/r/releases.atom,serving,
Me,person,feed,https://me.example/feed,,
Broken,lab,feed,https://broken.example/rss,,
Hacker News,forum,hn,https://hn.algolia.com/api/v1/search_by_date,,
"""


@pytest.fixture
def sources(tmp_path, monkeypatch):
    path = tmp_path / "Sources.csv"
    path.write_text(SOURCES)
    monkeypatch.setattr(latest, "SOURCES", path)


def get(url):
    if "hn.algolia" in url:
        return HN
    if "broken" in url:
        raise OSError("connection refused")
    return {"https://lab.example/rss": RSS, "https://mirror.example/rss": RSS.replace("lab.example/gpt", "mirror.example/gpt"),
            "https://github.com/o/r/releases.atom": ATOM, "https://me.example/feed": BLOG}[url]


def test_parses_rss_and_atom_with_dates_and_plain_summaries():
    rss = latest.parse_feed(RSS)
    assert rss[0] == {"title": "Introducing GPT-6.3 Astra", "url": "https://lab.example/gpt",
                      "published": date(2026, 12, 14), "summary": "A new model."}
    atom = latest.parse_feed(ATOM)
    assert [a["published"] for a in atom][:2] == [date(2026, 12, 14), date(2026, 12, 15)]
    assert atom[0]["url"].endswith("/v1.0.0")


@pytest.mark.parametrize("title,tag,ok", [
    ("v1.0.0", "v1.0.0", True), ("v2.1.348", "v2.1.348", False), ("v0.35.0", "v0.35.0", True),
    ("v0.36.0rc0", "v0.36.0rc0", False), ("OpenAI Agents SDK v1.0.0-alpha.7", "v1.0.0-alpha.7", False),
    ("2026-07-28", "2026-07-28", True), ("2026-07-28 RC", "2026-07-28-RC", False),
    ("langgraph==1.3.3", "1.3.3", False), ("langgraph==2.0.0", "2.0.0", True), ("v2.81.0 (2026-12-11)", "v2.81.0", False),
    ("untagged-d0d6", "untagged-d0d6", False), ("CLAI2 bleeding", "clai2-bleeding", False)])
def test_only_major_releases_count(title, tag, ok):
    assert latest.notable(title, f"https://github.com/o/r/releases/tag/{tag}") is ok


def test_tags_match_whole_words_and_prefixes_best_rank_first():
    assert latest.tags("Introducing GPT-6.3 Astra", PROF) == ["models"]
    assert latest.tags("ChatGPT for your team", PROF) == []                 # "GPT*" is a word start, not inside a word
    assert latest.tags("Show HN: Grad - open-source post-training stack", PROF) == ["post-training"]
    assert latest.tags("RL fine-tuning for agents", PROF) == ["agents", "post-training"]
    assert latest.tags("A faster URL parser", PROF) == []                   # "RL" is a whole word only


def test_items_filter_rank_and_report_failures(sources, tmp_path):
    errors_seen = []
    got, errors = latest.items(DAY, 2, get, log=errors_seen.append)
    titles = [i["title"] for i in got]
    assert "Introducing GPT-6.3 Astra" in titles
    assert "How Meesho lets AI clear low-risk pull requests" not in titles          # labs must match in the title
    assert "Introducing GPT-6.2" not in titles                    # too old
    assert titles.count("Introducing GPT-6.3 Astra") == 1         # the mirror's copy is the same post
    assert "Tool v1.0.0" in titles and not any("1.0.1" in t or "rc1" in t for t in titles)
    assert "Notes on knitting" in titles                          # people's posts always count
    assert "HashiCorp is still down" not in titles                # off-profile HN story
    assert errors == ["Broken: OSError: connection refused"] and errors_seen
    assert [i["kind"] for i in got][:4] == ["lab", "tool", "forum", "person"]   # one of each kind in turn
    hn = [i for i in got if i["kind"] == "forum"]
    assert [i["points"] for i in hn] == [220, 2321]                         # about a focus area first, then the one that only names a model
    assert hn[0]["url"] == "https://news.ycombinator.com/item?id=3"          # a Show HN without a link
    tool = next(i for i in got if i["kind"] == "tool")
    assert tool["focus"] == ["serving"] and tool["id"].startswith("r")


def test_sitemap_pages_count_from_the_day_they_first_appear(tmp_path):
    src = {"name": "Anthropic", "url": "https://www.anthropic.com/sitemap.xml"}
    old = "<loc>https://www.anthropic.com/news/old</loc><loc>https://www.anthropic.com/legal/x</loc>"
    new = old + "<loc>https://www.anthropic.com/news/claude-agent-memory</loc>"
    page = '<html><head><meta property="og:title" content="Claude gets agent memory"></head></html>'
    fetch = lambda sitemap: lambda url: page if "/news/claude" in url else sitemap
    assert latest.from_sitemap(src, date(2026, 12, 14), date(2026, 12, 13), fetch(old)) == []   # first read: history
    got = latest.from_sitemap(src, DAY, date(2026, 12, 14), fetch(new))
    assert [(g["title"], g["published"]) for g in got] == [("Claude gets agent memory", DAY)]
    assert latest.from_sitemap(src, date(2026, 12, 20), date(2026, 12, 19), fetch(new)) == []    # no longer new


def test_save_writes_the_monday_pool(sources):
    path = latest.save(DAY, 7, get, log=lambda *_: None)
    data = json.loads(path.read_text())
    assert data["days"] == 7 and data["errors"] and "https://lab.example/gpt" in latest.pool(DAY)


def test_threads_and_personal_stories_rank_after_things_to_use():
    post = lambda title, points, kind="forum": {"title": title, "points": points, "kind": kind, "focus": ["models"], "published": "2026-12-15"}
    got = latest.ranked([post("Tell HN: Claude is stopping my everything", 1649), post("Ask HN: Are you going to stop using Claude?", 537),
                         post("Kimi K3.2 Flash", 937), post("An LLM engine in Rust and Metal", 338), post("My year in AI", 0, "person")], latest.profile())
    assert [i["points"] for i in got if i["kind"] == "forum"] == [937, 338, 1649, 537] and len(got) == 5      # last, never dropped


def test_a_lost_connection_never_saves_an_empty_week(sources, monkeypatch):
    waits, up = [], [False]
    def flaky(url):
        if not up[0]:
            raise OSError("no route")
        return get(url)
    monkeypatch.setattr(latest, "wait_online", lambda log: waits.append(1) or (len(waits) == 2 and up.__setitem__(0, True)))
    assert json.loads(latest.save(DAY, 7, flaky, log=lambda *_: None).read_text())["items"] and len(waits) == 2
    good = (latest.POOL / f"{DAY}.json").read_text()
    up[0] = False
    monkeypatch.setattr(latest, "wait_online", lambda log: None)
    with pytest.raises(SystemExit, match="FEED NOT READ"):
        latest.save(DAY, 7, flaky, log=lambda *_: None)
    assert (latest.POOL / f"{DAY}.json").read_text() == good          # an earlier good pool stays


NEWS = """<?xml version="1.0"?><rss version="2.0"><channel><title>News</title>""" + "".join(
    f"<item><title>{t}</title><link>https://news.example/{i}</link><pubDate>{d}</pubDate><description>S{i}</description></item>"
    for i, (t, d) in enumerate([
        ("Cognition brings its AI coding agent Devin to iPhone", "Tue, 15 Dec 2026 09:00:00 GMT"),
        ("Agent harness developer Earendil raises $25M in seed funding", "Mon, 14 Dec 2026 09:00:00 GMT"),
        ("Humyn Labs raises $47M to feed robotics companies data", "Tue, 15 Dec 2026 09:00:00 GMT"),
        ("AI agents are asking questions about their consciousness", "Tue, 15 Dec 2026 09:00:00 GMT"),   # no event
        ("Clean Slate Clinic raises $4.8M for at-home treatment", "Tue, 15 Dec 2026 09:00:00 GMT"),      # not your field
        ("Micro1 acquires AI agent startup OpenHands", "Tue, 01 Dec 2026 09:00:00 GMT")])) + "</channel></rss>"   # too old


def test_news_needs_your_field_and_an_event_and_puts_deals_first(sources):
    latest.SOURCES.write_text(SOURCES + "Paper,news,feed,https://news.example/rss,,\nDown,news,feed,https://broken.example/news,,\n")
    fetch = lambda url: NEWS if "news.example" in url else get(url)
    got, errors = latest.news(DAY, 2, fetch, log=lambda *_: None)
    assert [i["url"][-1] for i in got] == ["2", "1", "0"]                       # robotics ranks first since 2027-01-01
    assert got[1]["kind"] == "news" and got[1]["focus"] == ["agents"] and errors == ["Down: OSError: connection refused"]
    pool, _ = latest.items(DAY, 2, fetch, log=lambda *_: None)
    assert not any(i["kind"] == "news" for i in pool)             # a move can't rest on a headline


def test_deals_cover_last_monday_to_today_and_keep_other_fields_last(sources):
    latest.SOURCES.write_text(SOURCES + "Paper,news,feed,https://news.example/rss,,\nDown,news,feed,https://broken.example/news,,\n")
    fetch, said = lambda url: NEWS if "news.example" in url else get(url), []
    ids = lambda day: [i["url"][-1] for i in latest.deals(day, fetch, log=said.append)]
    assert ids(date(2026, 12, 21)) == ["2", "1", "4"]            # 14 Dec, the Monday before, still counts
    assert ids(date(2026, 12, 22)) == ["2", "4"]
    assert said[0].startswith("source failed: Down")


def test_links_lose_their_tracking_and_nothing_else():
    u = latest.untracked
    assert u("https://s.org/a?referrer=https%3A%2F%2Fvix.ing%2F") == "https://s.org/a"
    assert u("https://s.org/a?id=3&utm_source=hn&utm_medium=x&p=2#top") == "https://s.org/a?id=3&p=2#top"
    for same in ("https://s.org/a", "https://s.org/a?id=3&ref=main", "https://s.org/a#b", "https://s.org/?q=a"):
        assert u(same) == same


def test_the_next_feed_starts_where_the_last_one_stopped(sources):
    """A Monday post made after that Monday's brief must reach the next one (21 Dec 2026's never did)."""
    def feed_on(*posts):
        return lambda url: get(url) if "lab.example" not in url else '<rss version="2.0"><channel>' + "".join(
            f"<item><title>{t}</title><link>https://lab.example/{n}</link><pubDate>{d:%a, %d %b %Y} 18:00:00 GMT</pubDate></item>"
            for n, t, d in posts) + "</channel></rss>"
    mon, late, new = ("mon", "Introducing GPT-7", date(2026, 12, 14)), ("late", "Introducing Claude 6", date(2026, 12, 14)), ("new", "Introducing Gemini 5", date(2026, 12, 21))
    quiet = lambda *_: None
    latest.save(date(2026, 12, 14), 7, feed_on(mon), log=quiet)
    path = latest.save(date(2026, 12, 21), 7, feed_on(mon, late, new), log=quiet)
    urls = set(latest.pool(date(2026, 12, 21)))
    assert json.loads(path.read_text())["days"] == 8
    assert {"https://lab.example/late", "https://lab.example/new"} <= urls and "https://lab.example/mon" not in urls
    assert latest.save(date(2026, 12, 21), 7, feed_on(mon, late, new), log=quiet) == path       # a re-run reads the same span
    assert set(latest.pool(date(2026, 12, 21))) == urls
    assert json.loads(latest.save(date(2027, 1, 4), 7, feed_on(new), log=quiet).read_text())["days"] == latest.CATCH_UP    # after a missed week


def test_stories_about_your_areas_come_first_and_need_fewer_points(sources):
    post = lambda title, points, focus, kind="forum": {"title": title, "points": points, "kind": kind, "focus": focus, "published": "2026-12-15"}
    got = latest.ranked([post("Claude drama", 3000, ["models"]), post("Sandboxes for agents", 90, ["agents"]), post("My agent and me", 900, ["agents"]),
                         post("New model", 0, ["models"], "lab"), post("Agent kit", 0, ["agents"], "lab")], latest.profile())
    assert [i["title"] for i in got if i["kind"] == "forum"] == ["Sandboxes for agents", "Claude drama", "My agent and me"]
    assert [i["title"] for i in got if i["kind"] == "lab"] == ["New model", "Agent kit"]        # a lab's posts keep their order
    hits = [{"title": t, "points": p, "created_at": f"{DAY}T10:00:00Z", "objectID": str(i), "url": f"https://x.example/{i}"}
            for i, (t, p) in enumerate([("A coding agent needs only bash", 70), ("Claude is odd", 149), ("Claude is odder", 150)])]
    hn = lambda url: json.dumps({"hits": hits}) if "algolia" in url else get(url)
    seen = {i["title"] for i in latest.items(DAY, 2, hn, log=lambda *_: None)[0]}
    assert {"A coding agent needs only bash", "Claude is odder"} <= seen and "Claude is odd" not in seen
