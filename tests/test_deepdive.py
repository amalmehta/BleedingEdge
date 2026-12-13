from bleedingedge import deepdive as dd

PAPERS = " ".join(f"[Paper {i}](https://arxiv.org/abs/2611.0000{i})" for i in range(1, 4))


def _good(words_per_section=200):
    body = ("word " * words_per_section).strip()
    parts = ["# Action tokenization, explained", "", dd.CAVEAT, ""]
    for head in dd.SECTIONS:
        src = PAPERS if head == "The key papers" else "[source](https://example.org/a)"
        parts += [f"## {head}", "", body + (" " + src if head != "In short" else ""), ""]
    return "\n".join(parts)


def _write(tmp_path, text, name="2026-12-07-action-tokenization.md"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_a_well_formed_deep_dive_passes(tmp_path):
    assert dd.check(_write(tmp_path, _good()), offline=True) == []


def test_shape_problems_are_each_reported(tmp_path):
    text = _good().replace(dd.CAVEAT, "> A caveat in other words.").replace("## Open problems", "## Problems")
    text = text.replace(PAPERS, "[one](https://arxiv.org/abs/2611.00001)") + "\nA groundbreaking result."
    problems = " | ".join(dd.check(_write(tmp_path, text, "Action Tokenization.md"), offline=True))
    for want in ("file name", "caveat", "sections", "links 1 arXiv papers", "hype word 'groundbreaking'"):
        assert want in problems


def test_length_and_missing_sources(tmp_path):
    short = dd.check(_write(tmp_path, _good(20)), offline=True)
    assert any("words (want 1500–3000" in p for p in short)
    unsourced = _good().replace("[source](https://example.org/a)", "", 1)  # first sourced section: Why it's new now
    assert dd.check(_write(tmp_path, unsourced), offline=True) == ["'Why it's new now' has no source link"]


def test_links_dont_count_as_words(tmp_path):
    assert len(dd.sections(_good())) == len(dd.SECTIONS)
    assert dd.main([str(_write(tmp_path, _good())), "--offline"]) == 0
    assert dd.main([str(_write(tmp_path, "# x\n")), "--offline"]) == 1
