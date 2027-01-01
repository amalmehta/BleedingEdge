import copy
import json
from datetime import date

import pytest

from bleedingedge import brief, tips, usage

DAY = date(2027, 1, 4)
REL = {"source": "Claude Code", "version": "v2.1.349", "url": "https://github.com/anthropics/claude-code/releases/tag/v2.1.349",
       "published": "2026-12-16", "notes": ["Added a setting that lets a sub-agent run on a cheaper model, up to 3 at once"]}
SHIPPED = {REL["url"]: REL}
COUNTS = {"made": "2027-01-04", "days": 30, "sessions": 689, "tools": {"Bash": 64682, "Agent": 475},
          "agents": {"general-purpose": 375}, "skills": {}, "tokens": {"cache_read_share": 0.976}, "setup": {"hook_events": ["SessionStart"]}}
TIP = {"do": "Send your searches to a cheaper model",
       "kind": "usage",
       "why": "Claude can now hand a search to a smaller model. Most of your helpers run on the big one. A search rarely needs it.",
       "release": {"url": REL["url"], "date": "2026-12-16", "what": "A setting that picks the model a sub-agent runs on"},
       "usage_key": "agents.general-purpose",
       "wrong_if": "By the check date your searches come back worse, or your weekly limit lasts no longer.",
       "first_step": {"text": "Read the sub-agents page, then give one search-only helper a smaller model and run it once.",
                      "url": "https://code.claude.com/docs/en/sub-agents"}}


def check(tip=TIP, day=DAY, shipped=SHIPPED, counts=COUNTS):
    return tips.check(day, {"tip": tip}, shipped, counts)


def changed(**parts):
    t = copy.deepcopy(TIP)
    for key, value in parts.items():
        where, _, leaf = key.rpartition("__")
        (t[where] if where else t)[leaf] = value
    return t


def test_a_good_suggestion_is_kept_with_a_check_date_30_days_on():
    tip, dropped = check()
    assert not dropped and tip["check_on"] == "2027-02-03" and tip["usage_key"] == "agents.general-purpose"


@pytest.mark.parametrize("change, why", [
    ({"kind": "trick"}, "kind"),
    ({"do": ""}, "do: empty"),
    ({"do": " ".join(["word"] * 21)}, "over 20 words"),
    ({"why": "This is a revolutionary way to work."}, "hype"),
    ({"why": "Delegating exploratory investigations to comparatively inexpensive alternative architectures meaningfully economises consumption."}, "grade"),
    ({"release__date": "2026-12-17"}, "the list dates it 2026-12-16"),
    ({"release__date": "2026-11-01"}, "outside the 30 days"),
    ({"release__date": "soon"}, "isn't YYYY-MM-DD"),
    ({"release__url": "https://someblog.example/claude-tips", "release__date": "2026-12-20"}, "neither in data/tips"),
    ({"why": "Claude can now hand a search to a smaller model, saving 40% of tokens."}, "numbers not in the release's notes: 40"),
    ({"usage_key": "nothing.here"}, "isn't a count"),
    ({"usage_key": ""}, "isn't a count"),
    ({"wrong_if": ""}, "wrong if: empty"),
    ({"first_step__url": "https://someblog.example/how-to"}, "official Claude page"),
    ({"first_step__url": "http://code.claude.com/docs/en/sub-agents"}, "official Claude page"),
])
def test_a_suggestion_that_fails_any_rule_is_dropped(change, why):
    tip, dropped = check(changed(**change))
    assert tip is None and any(why in d for d in dropped), dropped


def test_a_release_outside_the_list_counts_only_on_an_official_site():
    tip, dropped = check(changed(release__url="https://claude.com/changelog", release__date="2026-12-20"))
    assert tip and not dropped
    assert tips.official("https://platform.claude.com/docs/en/release-notes/overview")
    assert tips.official("https://github.com/anthropics/claude-code/releases/tag/v2.1.349")
    assert not tips.official("https://github.com/someone/claude-code-tips")
    assert not tips.official("https://notclaude.com/x") and not tips.official("https://claude.com.evil.example/x")
    assert not tips.official("https://github.com/anthropics/claude-code/issues/1")        # anyone can write an issue
    assert not tips.official("https://claude.com/x) [y](https://evil.example")            # nor break out of the link


@pytest.mark.parametrize("change", [
    {"why": "Your 375 helpers ran on the big model. A search rarely needs it."},          # the count it rests on
    {"wrong_if": "By the check date the count is still 375."},                           # the ledger prints this too
    {"why": "You ran Bash 64,682 times. A search rarely needs the big model."},          # another count
    {"why": "The cache gave you 97.6% of what was read. A search rarely needs more."},   # a share, as a percentage
    {"usage_key": "tools.NotebookEdit", "wrong_if": "By the check date its count is still 0."},   # a small count, when it's the one named
])
def test_none_of_your_counts_goes_into_the_public_text_even_with_a_release_the_script_cant_read(change):
    outside = {"release__url": "https://claude.com/changelog", "release__date": "2026-12-20"}   # no notes to compare numbers with
    tip, dropped = check(changed(**outside, **change))
    assert tip is None and any("one of your own counts" in d for d in dropped), dropped
    assert check(changed(**outside, why="It costs $2 per Mtok and takes 3 tries. A search rarely needs more."))[0]   # small numbers can still be written


def test_the_line_for_no_suggestion_is_checked_too(tmp_path, capsys):
    page = write(tmp_path, {"none": "your Agent count is 475, so nothing fits."})
    assert tips.main(DAY, brief_dir=tmp_path) == 0
    assert "475" not in page.read_text() and "No suggestion this week: none passed the checks" in page.read_text()
    assert "one of your counts" in capsys.readouterr().out


@pytest.mark.parametrize("draft", [
    {"tip": ["a", "list"]}, {"tip": {"release": "a string", "first_step": ["x"], "kind": ["usage"], "usage_key": {"a": 1}}},
    {"tip": TIP | {"usage_key": "tools.Anything `x` | secret project"}}, ["not", "an", "object"]])
def test_a_draft_of_the_wrong_shape_is_dropped_with_a_reason_not_a_crash(tmp_path, draft):
    page = write(tmp_path, draft)
    assert tips.main(DAY, brief_dir=tmp_path) == 0 and "secret project" not in page.read_text()
    assert "No suggestion this week" in page.read_text() and not tips.ledger()


def test_main_says_what_is_missing(tmp_path, capsys):
    page = write(tmp_path, {"tip": TIP})
    page.unlink()
    assert tips.main(DAY, brief_dir=tmp_path) == 1 and "no brief at" in capsys.readouterr().out
    (tips.DRAFTS / f"{DAY}.json").write_text("{not json")
    assert tips.main(DAY, brief_dir=tmp_path) == 1 and "isn't JSON" in capsys.readouterr().out
    (tips.DRAFTS / f"{DAY}.json").write_text(json.dumps({"none": "nothing new fits how you work."}))
    assert tips.main(DAY, only_check=True) == 0                      # a week with none, said plainly, is a fine result


def test_a_suggestion_is_due_once_its_date_comes_until_you_give_a_verdict():
    tips.record(DAY, check()[0])
    assert not tips.due(date(2027, 2, 2)) and [r["tip"] for r in tips.due(date(2027, 2, 3))] == ["Send your searches to a cheaper model"]


def test_it_needs_counts_that_exist_and_are_recent():
    assert any("no counts on this Mac" in d for d in check(counts={})[1])
    assert any("not within 7 days" in d for d in check(counts=COUNTS | {"made": "2026-12-20"})[1])


def test_a_name_never_used_counts_as_zero_but_a_made_up_count_is_missing():
    assert usage.look(COUNTS, "tools.Agent") == 475 and usage.look(COUNTS, "tools.NotebookEdit") == 0
    assert usage.look(COUNTS, "skills.researcher-pal") == 0          # no skills were used at all
    assert usage.look(COUNTS, "setup.hook_events") == ["SessionStart"]
    assert usage.look(COUNTS, "setup.nothing") is usage.MISSING and usage.look(COUNTS, "made.up") is usage.MISSING
    assert check(changed(usage_key="tools.NotebookEdit"))[0]


def test_a_repeated_first_step_is_dropped_but_a_rerun_of_the_same_day_is_not():
    tips.record(DAY, check()[0])
    assert check()[0]                                                 # the same brief, run again
    tip, dropped = check(day=date(2027, 1, 11), counts=COUNTS | {"made": "2027-01-11"})
    assert tip is None and any("used in the last 8 weeks" in d for d in dropped)


def write(tmp_path, draft):
    tips.TIPS.mkdir(parents=True)
    tips.DRAFTS.mkdir(parents=True)
    (tips.DRAFTS / f"{DAY}.json").write_text(json.dumps(draft))
    (tips.TIPS / f"{DAY}.releases.json").write_text(json.dumps({"releases": [REL]}))
    usage.OUT.parent.mkdir(parents=True, exist_ok=True)
    usage.OUT.write_text(json.dumps(COUNTS))
    page = tmp_path / f"{DAY}.md"
    page.write_text(f"# Brief\n\n{brief.CLAUDE_START}\n{brief.CLAUDE_DRAFT}\n{brief.CLAUDE_END}\n\n## Tools\n")
    return page


def test_main_writes_the_section_and_the_ledger_keeping_your_marks(tmp_path):
    page = write(tmp_path, {"tip": TIP})
    assert tips.main(DAY, brief_dir=tmp_path) == 0
    text = page.read_text()
    assert "**Send your searches to a cheaper model** (less usage for the same result)" in text
    assert "bleedingedge.usage agents.general-purpose" in text and "375" not in text and "## Tools" in text
    assert "Checked 3 Feb 2027" in text and brief.CLAUDE_DRAFT not in text
    rows = tips.ledger()
    assert [r["tip"] for r in rows] == ["Send your searches to a cheaper model"] and rows[0]["check_on"] == "2027-02-03"
    rows[0]["did_it"] = "y"
    with tips.LEDGER.open("w", newline="") as f:
        w = tips.csv.DictWriter(f, fieldnames=tips.FIELDS)
        w.writeheader()
        w.writerows(rows)
    assert tips.main(DAY, brief_dir=tmp_path) == 0 and tips.ledger()[0]["did_it"] == "y"


def test_no_suggestion_says_why_and_logs_nothing(tmp_path):
    page = write(tmp_path, {"none": "nothing shipped this month touches how you work."})
    assert tips.main(DAY, brief_dir=tmp_path) == 0
    assert "No suggestion this week: nothing shipped this month touches how you work." in page.read_text()
    assert not tips.LEDGER.exists()


def test_a_brief_made_before_the_section_is_left_alone(tmp_path):
    page = write(tmp_path, {"tip": TIP})
    page.write_text("# An older brief\n")
    assert tips.main(DAY, brief_dir=tmp_path) == 1 and page.read_text() == "# An older brief\n"


API = json.dumps([
    {"tag_name": "v2.1.349", "html_url": REL["url"], "published_at": "2026-12-16T03:00:00Z", "prerelease": False,
     "body": "## What's changed\n\n- Fixed a crash on start\n- Changed the default effort\n- Added a setting for sub-agents\n"},
    {"tag_name": "v2.1.350", "html_url": "https://github.com/anthropics/claude-code/releases/tag/v2.1.350",
     "published_at": "2026-12-17T03:00:00Z", "prerelease": False, "body": "- Bug fixes and reliability improvements\n"},
    {"tag_name": "v2.1.351-beta", "html_url": "https://x.example/b", "published_at": "2026-12-18T03:00:00Z", "prerelease": True, "body": "- Added a thing"},
    {"tag_name": "v2.1.300", "html_url": "https://x.example/old", "published_at": "2026-11-01T03:00:00Z", "prerelease": False, "body": "- Added an old thing"}])


def test_releases_keep_what_was_added_and_leave_out_fixes_betas_and_old_ones(monkeypatch):
    monkeypatch.setattr(tips.latest, "sources", lambda: [{"name": "Claude Code", "kind": "claude", "url": "https://api.example/r"},
                                                         {"name": "vLLM", "kind": "tool", "url": "https://api.example/no"}])
    got, errors = tips.releases(DAY, get=lambda url: API)
    assert not errors and [r["version"] for r in got] == ["v2.1.349"]
    assert got[0]["notes"] == ["Added a setting for sub-agents", "Changed the default effort"] and got[0]["published"] == "2026-12-16"

    def down(url):
        raise OSError("no route")
    assert tips.releases(DAY, get=down) == ([], ["Claude Code: OSError: no route"])
    got, errors = tips.releases(DAY, get=lambda url: '{"message": "API rate limit exceeded"}')
    assert not got and "not a list of releases" in errors[0]
    got, errors = tips.releases(DAY, get=lambda url: json.dumps(json.loads(API)[:1]))    # nothing older came back: the list may be cut
    assert len(got) == 1 and "older ones may be missing" in errors[0]


def test_the_real_source_list_has_a_claude_source_the_feed_never_reads():
    kinds = {s["kind"] for s in tips.latest.sources()}
    assert "claude" in kinds and "claude" not in tips.latest.KIND_ORDER


def test_a_new_brief_has_a_place_for_the_suggestion_under_the_moves_and_a_rerun_keeps_it():
    draft = brief.render(DAY, 11, [], {}, DAY, [], [], None)
    assert draft.index(brief.MOVES_END) < draft.index("### Use Claude better") < draft.index(brief.CLAUDE_START) < draft.index("## Tools and labs this week")
    written = tips.fill(draft, tips.render(check()[0]))
    assert "Send your searches to a cheaper model" in brief.keep_pick(written, draft)
