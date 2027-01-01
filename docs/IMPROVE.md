# The improver: one better thing a day, by pull request

A scheduled task, **BleedingEdge improver**, runs every morning. It makes one improvement to what readers see (the website, the daily email, the plain-language explainers), checks it with the harness and three fresh-eyes reviewers, and opens a pull request. Nothing reaches the site or your inbox until you merge it. The next run ships what you merged.

**Who it's for (your answer, 2026-11-19):** friends and family who are curious but not technical, and students learning AI or robotics. The goal is that they get hooked, without lowering quality: every claim stays cited, and the brief's record (flags score about chance) is never softened.

## What it may change

- `web/radar.html`: the page's words, layout and charts.
- `bleedingedge/daily.py`: the email's words and layout only (not what makes an email send).
- `bleedingedge/site.py`: what the page is given, as long as it only reshapes data.
- `data/Explainers.json`: plain-language explainers (format below).
- `data/PlainNames.json`: a plain name per topic, shown above the real phrase on the page and in the email. Write one from the topic's paper titles; if too few titles make the meaning clear, leave it out. Names are display only: the topic stays the key.
- Tests for any of these, and this file's Log.

## What it must never change

- How topics are found, scored or flagged: `mining.py`, `scoring.py`, `backtest.py`, `brief.py`'s method, thresholds or weights. The pick ledger is a year-long test of a fixed method; changing the method breaks it.
- The ledger's rules (`ledger.py`), `data/Picks.csv`, `data/Trends.csv`, `data/Opportunities.csv`, `data/briefs/`, `briefs/`, `data/private/`.
- The track-record line on the page and in the email, other than making it clearer. Never softer.
- Scheduled tasks, settings, dependencies (`pyproject.toml`, `uv.lock`) or `.gitignore`. Propose those in the PR body instead.
- Anything on `main` directly. It never merges, never force-pushes, never rewrites history.

## Explainers (`data/Explainers.json`)

```json
{"<topic exactly as in the brief>": {
  "what": "In plain words: what it is. 25-90 words.",
  "why": "Why it might matter to someone outside the field. 25-90 words.",
  "sources": [{"url": "https://arxiv.org/abs/2611.12286", "title": "VLA-MOPD"}],
  "written": "YYYY-MM-DD"}}
```

- Only for real topics: never a phrase in `data/Fragments.csv` (the harness fails it).
- Written from the papers themselves: read the abstracts of the topic's recent papers (in `data/briefs/<latest>.json`) before writing.
- No numbers in the prose: numbers live in the data, which the page shows beside it.
- Every factual claim traceable to a listed source. If a claim isn't in a source, cut it.
- Honest about uncertainty: "researchers are trying", not "this will". The harness rejects hype words.
- Grade 10 reading level or below, checked by the harness.

## Each run, in order

1. **Fix what's broken first.** Run `uv run python -m bleedingedge.harness` on `main`, and read the dashboard's `check` and `runs` documents (in `data/users/me`). If either fails, that is today's change.
2. **Ship what you merged.** If `main` has changes to `web/radar.html`, `site.py` or `data/Explainers.json` since the last deploy (`data/cache/improver/deployed.txt` holds that commit), deploy them (steps in the task's instructions) and record the new commit.
3. **One open PR at a time.** If an improver PR is still open, don't start another. If you left comments on it, address them on that branch. Otherwise stop for the day.
4. **Pick one improvement**, in this order:
   - an explainer for this week's pick, if it has none;
   - explainers for the early topics without one, highest score first, up to 3 per PR;
   - the top item under Backlog below;
   - the clearest problem the fresh-eyes reviewers found last time (see Log).
5. **Make it** on a branch `improve/YYYY-MM-DD`, small (under about 300 changed lines).
6. **Check it:** `uv run python -m bleedingedge.harness` must pass. Then three reviewers, each a fresh subagent given only the changed reader-facing text and its sources:
   - a curious friend who doesn't work in tech: what lost them, what made them want to read on;
   - a student learning AI: what they'd still need explained;
   - a robotics researcher: anything wrong, overstated or not supported by the cited abstracts.
   Fix what they find (at most two rounds), then re-run the harness.
7. **Open the PR**, with: what changed and for which reader; the harness output; each reviewer's notes, and what you changed because of them; what you couldn't check (the page's own check only runs once the page is opened after deploy).
8. **Log it** below in the PR: date, PR, one line.

## Signals it learns from

- Which PRs you merge, and which you close unmerged. Read your comments on both before choosing.
- The dashboard's `check` after each deploy.
- Your pick marks on the site (taste, 2+ hours).
- **Not available:** what friends open on the page. The page type keeps each viewer's saved data private to them and lets only editors write shared data, so their visits can't be counted. A small companion page with its own shared store could do it; that's a proposal for you, not something the improver builds.

## What you've said

- 2026-11-19: everyday people should get hooked, not just people in the field, without reducing quality at all. Email and site should be easier to read.

## Backlog

Add ideas here; the improver takes the top one when no explainer is due.

- In the email, the pick's plain-language "why it might matter" under its papers.

### For the owner (the improver can't do these; listed so they aren't lost)

- Share the page. It is owner-only, so friends and family see a sign-in screen and none of the above reaches them.
- A weekly email for friends: the pick, its plain explainer and one chart. It needs a new scheduled task.
- A small companion page with its own shared store, to count visits (see Signals).

## Log

- 2026-11-19: improver set up (harness, explainers, this file). No runs yet.
- 2026-11-19: improve/2026-11-19. Explainers for this week's pick (physical intelligence) and the two top early topics (embodied manipulation, long-horizon embodied). Reviewers: titles like "embodied" and "long-horizon" still lose non-technical readers, so a plainer display name per topic is worth trying.
- 2026-12-22: improve/2026-12-22. Explainers for this week's pick (demonstration generation) and the top early topic without one (bimanual dexterous). #3 was closed unmerged with no comments. Reviewers: the researcher caught two "why" lines that said more than the abstracts (testing mostly in simulation; results varying by task); topic titles like "bimanual dexterous" still lose non-technical readers.
- 2026-12-23: improve/2026-12-23. Explainers for whole-body humanoid and closed-loop driving. Skipped humanoid manipulation (#3 was closed unmerged) and surface inspection (its deep dive calls the flag mostly noise). Reviewers: the researcher caught risky scenes described as closed-loop tests, which the abstract doesn't say; the friend and the student both stumbled on "spoiled camera pictures"; the topic title "whole-body humanoid" lost the friend.
- 2026-12-28: improve/2026-12-28. Explainers for embodied foundation, action tokenization and behavior foundation. Skipped humanoid manipulation and surface inspection again, for the reasons above. Reviewers: the researcher caught two separate stair tests told as one; the friend and the student both got lost where the pieces in action tokenization are learned, not chosen by people, and asked "more often than what?" wherever a comparison was left out.
- 2026-12-29: improve/2026-12-29. Explainers for in-context imitation (with a plain name), whole-body manipulation and residual reinforcement. Skipped humanoid manipulation and surface inspection again, for the reasons above, and policies learn (a fragment). Reviewers: the researcher caught "small fixes" where the corrections did up to half the work, and a result missing the condition that made it work; the paper itself, not its abstract, said the bed-to-wheelchair test sometimes failed; the student asked "changed how?" and "scored on what?" wherever a cause was left out.
- 2026-12-30: improve/2026-12-30. Explainers for embodied world, robot reinforcement and feed-forward 3d. Skipped humanoid manipulation, surface inspection and policies learn again, for the reasons above. Reviewers: the researcher caught one demonstration described as the cure for a robot that rarely succeeds, when the abstract calls it the starting point; the friend asked who "the learner" was, and both the friend and the student asked "too much compared with what?" and got lost at "runs, played out in a simulator".
- 2026-12-31: improve/2026-12-31. Explainers for unified world and humanoid whole-body control. Skipped humanoid manipulation, surface inspection and policies learn again, for the reasons above, and guided reinforcement and control for robot (their titles span unrelated fields, so there is no one topic to explain). Reviewers: the researcher caught three claims told as true of every unified world model that only one paper supports, and one cited program that only predicts and never acts; the friend and the student both asked "safe from what?" (the abstract doesn't say) and why one program beats two.
- 2027-01-01: improve/2027-01-01. No explainer was due, so the top backlog item: "What the numbers mean" in plain words (growth score, how papers are counted, cut-offs), and the score explained where it first appears. Reviewers: the friend and the student both asked "doubled compared with when?"; the researcher caught "the topic doubled" where the score blends papers and code, and "many researchers are already on it" for what is only a paper count. Still open: the friend wanted the score itself in words ("about seven times"), and "the briefs" isn't introduced. Checked against the code before merging: the score is the higher of the jump and the steady rise, not one or the other, and the link to the spec was dead (that file isn't public), so it now goes to the scoring code and the backtest.
