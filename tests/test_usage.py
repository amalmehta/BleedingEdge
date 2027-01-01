import json
from datetime import date

from bleedingedge import usage

DAY = date(2027, 1, 4)
SECRET = "please refactor the billing module for Dana"       # words that must never reach the output


def line(kind, when="2026-12-20T10:00:00Z", **more):
    return json.dumps({"type": kind, "timestamp": when, "sessionId": "s1"} | more, separators=(",", ":"))


def reply(mid, parts, when="2026-12-20T10:00:00Z", model="claude-opus-5-6", out=100):
    return line("assistant", when, effort="high", entrypoint="claude-desktop",
                message={"id": mid, "model": model, "content": parts,
                         "usage": {"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 90}})


def tool(name, **args):
    return {"type": "tool_use", "name": name, "input": args}


def home(tmp_path):
    h = tmp_path / "claude-home"
    proj = h / "projects" / "-Users-someone-secret-project"
    (proj / "s1" / "subagents").mkdir(parents=True)
    (proj / "s1.jsonl").write_text("\n".join([
        line("user", message={"role": "user", "content": SECRET}),
        line("user", message={"role": "user", "content": [{"type": "text", "text": f"<command-name>/model</command-name> {SECRET}"}]}),
        line("user", message={"role": "user", "content": [{"type": "tool_result", "content": SECRET}]}),
        reply("m1", [{"type": "text", "text": SECRET}]),
        reply("m1", [tool("Bash", command=f"echo {SECRET}")]),                    # the same reply, its next part
        reply("m2", [tool("Skill", skill="researcher-pal", args=SECRET), tool("Agent", subagent_type="Explore", prompt=SECRET)]),
        reply("m3", [tool("mcp__claude-in-chrome__navigate", url="https://secret.example")], out=50),
        reply("old", [tool("Write", content=SECRET)], when="2026-11-01T10:00:00Z"),   # before the window
        line("system", subtype="compact_boundary"),
        json.dumps({"type": "api-request-blob", "timestamp": "2026-12-20T10:00:00Z", "body": SECRET}),
        "not json at all"]) + "\n")
    (proj / "s1" / "subagents" / "a1.jsonl").write_text(reply("m9", [tool("Grep", pattern=SECRET)], model="claude-haiku-5-5", out=50) + "\n")
    (h / "settings.json").write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": f"echo {SECRET}"}]}]}}))
    (h / "skills" / "researcher-pal").mkdir(parents=True)
    (h / "skills" / "researcher-pal" / "SKILL.md").write_text(SECRET)
    (h / "CLAUDE.md").write_text(SECRET)
    return h


def test_it_counts_names_and_numbers_from_the_window(tmp_path):
    got = usage.count(DAY, home=home(tmp_path), log=lambda m: None)
    assert (got["sessions"], got["subagent_runs"], got["turns"], got["prompts"], got["compactions"], got["sessions_compacted"]) == (1, 1, 4, 2, 1, 1)
    assert got["tools"] == {"Bash": 1, "Skill": 1, "Agent": 1, "mcp:claude-in-chrome": 1, "Grep": 1}       # the old Write isn't counted
    assert got["skills"] == {"researcher-pal": 1} and got["agents"] == {"Explore": 1} and got["commands"] == {"/model": 1}
    assert got["models"]["claude-opus-5-6"] == {"turns": 3, "input": 30, "output": 250, "cache_read": 2700, "cache_write": 270}   # m1 once
    assert got["tokens"]["output"] == 300 and got["tokens"]["cache_read_share"] == 0.9 and got["tokens"]["subagent_output_share"] == 0.167
    assert got["effort"] == {"high": 4} and got["turns_per_session"]["max"] == 3
    assert got["setup"] == {"hook_events": ["SessionStart"], "skills_installed": ["researcher-pal"], "scheduled_tasks": 0, "custom_agents": [],
                            "custom_commands": [], "allow_rules": 0, "status_line": False, "user_instructions_file": True}


def test_no_prompt_reply_command_or_project_text_is_kept(tmp_path):
    out = json.dumps(usage.count(DAY, home=home(tmp_path), log=lambda m: None))
    for words in (SECRET, "billing", "Dana", "secret", "echo"):
        assert words not in out


def test_nothing_to_count_writes_nothing(tmp_path, capsys):
    assert usage.main(["--date", "2027-01-04"]) == 1 and not usage.OUT.exists()      # conftest points HOME at an empty folder
    assert "NO USAGE FOUND" in capsys.readouterr().out


def test_main_writes_the_private_file_and_prints_one_count(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(usage, "HOME", home(tmp_path))
    assert usage.main(["--date", "2027-01-04"]) == 0 and usage.load()["tools"]["Bash"] == 1
    assert usage.main(["tools.Bash"]) == 0 and "tools.Bash: 1" in capsys.readouterr().out
    assert usage.main(["setup.nope"]) == 1


def test_free_text_in_a_name_field_is_counted_as_other_and_odd_lines_are_skipped(tmp_path):
    h = tmp_path / "claude-home"
    (h / "projects" / "p").mkdir(parents=True)
    (h / "projects" / "p" / "a.jsonl").write_text("\n".join([
        reply("m1", [tool(SECRET), tool("Skill", skill=SECRET), tool("Skill", skill={"x": SECRET}), tool("Agent", subagent_type=SECRET)], model=SECRET),
        reply("m2", "not a list"), reply(None, []), reply(None, []),                       # no id: each one counts
        line("assistant", "2026-12-20T10:00:00", message={"id": "m3", "model": "claude-opus-5-6", "usage": {"output_tokens": "many"}}),   # no timezone, no number
        '["type":"assistant"]', '"type":"user"']) + "\n")
    (h / "projects" / "p" / "b.jsonl").write_text(reply("m1", []) + "\n")                 # a resumed session repeats the reply
    (h / "settings.json").write_text(json.dumps({"hooks": [f"echo {SECRET}"]}))
    got = usage.count(DAY, home=h, log=lambda m: None)
    assert SECRET not in json.dumps(got) and "billing" not in json.dumps(got)
    assert got["tools"] == {"other": 1, "Skill": 2, "Agent": 1} and got["skills"] == {"other": 2} and got["agents"] == {"other": 1}
    assert got["turns"] == 5 and got["sessions"] == 1 and got["models"]["other"]["turns"] == 1 and got["setup"]["hook_events"] == []
    (h / "settings.json").write_text('["not", "an", "object"]')
    assert usage.setup(h)["hook_events"] == []
