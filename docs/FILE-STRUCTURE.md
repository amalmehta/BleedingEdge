# File Structure

What's where. For how the pieces fit together, see [SYSTEM-DESIGN.md](SYSTEM-DESIGN.md).

```
BleedingEdge/
├── README.md                What it is, one chart, links
├── pyproject.toml           Package name, Python version, dependencies
├── uv.lock                  Exact dependency versions (uv sync reads it)
├── .python-version          Python 3.12
├── .gitignore               Keeps out secrets, the cache, the virtualenv and logs
│
├── bleedingedge/            The code: a small package the weekly brief will reuse
│   ├── backtest.py          Entry point: loads topics, fetches, scores, grades, writes results
│   ├── scoring.py           Growth ratios, score, heating-up and consensus flags (no I/O)
│   ├── windows.py           Splits 2021–25 into 4-week windows starting on Mondays
│   ├── http.py              GET with a disk cache, per-host delays, retries; reads .env keys
│   ├── report.py            Writes docs/BacktestResults.md and the charts
│   ├── notify.py            The Monday desktop notification, missed-brief alert and review reminder
│   ├── deepdive.py          Checks each weekly deep dive before the brief links it
│   ├── ledger.py            Grades each study pick against the test its brief wrote down
│   ├── site.py              Builds the website's data files (site/, not in git)
│   ├── daily.py             Composes the daily email (sent by a scheduled task through Gmail)
│   ├── latest.py            The latest feed: what labs, tools, people and Hacker News published, tailored to the profile
│   ├── moves.py             Checks the Monday "Start doing now" moves and feed lines, writes them into the brief, keeps the moves ledger
│   ├── usage.py             Counts how you used Claude Code lately (names and numbers only), into data/private/
│   ├── tips.py              Checks the Monday "Use Claude better" suggestion against Claude's releases and your counts, writes it into the brief
│   ├── feedback.py          Records your replies to the email as votes; mutes and ranks topics
│   ├── harness.py           Hard checks every improver change must pass
│   ├── mining.py            Mines 2023's new arXiv phrases into a candidate list
│   └── sources/             One module per signal, each returning matching item dates
│       ├── arxiv.py         arXiv search API: paper dates per phrase
│       ├── arxiv_bulk.py    Resumable bulk arXiv metadata harvest (OAI-PMH)
│       ├── github.py        GitHub search: new repos whose name or description matches
│       ├── hackernews.py    Hacker News stories via Algolia (comparison only)
│       └── funding.py       Reads the hand-collected funding rounds
│
├── scripts/morning.py       Runs the daily email's commands from their own checkout, with a time limit and retries
│
├── briefs/                  The Monday briefs, YYYY-MM-DD.md
│   ├── img/                 Each brief's chart of early topics
│   ├── deepdives/           One deep dive a week on the newest flagged topic, YYYY-MM-DD-topic.md
│   └── opportunities/       Opportunities-only weeks (used only if the brief is stopped)
│
├── prompts/
│   ├── WeeklyBrief.md       What the Monday task does
│   ├── DeepDive.md          How the Monday task writes the weekly deep dive
│   ├── Moves.md             How the Monday task writes "Start doing now" and "Tools and labs this week"
│   ├── ClaudeTips.md        How the Monday task writes the one "Use Claude better" suggestion
│   └── DailyHooks.md        How the 6:30 task writes the email's story, the step as a bet, and paper lines
│
├── web/radar.html           The BleedingEdge Radar page (stored in a private claude.ai dashboard)
├── site/                    Not in git: the page's data files, rebuilt each Monday (days.json each morning)
│
├── data/
│   ├── Profile.json         Who it's tailored to: role, background, focus areas in rank order, their keywords
│   ├── Sources.csv          The fixed feeds the latest feed reads (labs, tools, people, Hacker News)
│   ├── latest/              Each Monday's 7-day feed pool, YYYY-MM-DD.json (public feeds only)
│   ├── moves/               The Monday task's moves drafts, YYYY-MM-DD.json, before the check
│   ├── Moves.csv            The moves ledger: each kept move, its check date, and your did_it and verdict
│   ├── tips/                Each Monday's Claude release list (the suggestion's draft stays in data/private/tips/, out of git)
│   ├── ClaudeTips.csv       The suggestions ledger: each kept one, the count it rested on (its name only), its check date, and your did_it and verdict
│   ├── TestTopics.csv       The 3 test topics and their search phrases
│   ├── CandidatesMined2023.csv  Precision-check topics mined from arXiv (backtest reads it)
│   ├── Candidates2023.csv   Earlier precision-check topics, from 2023 workshops
│   ├── Candidates2022-24.csv  The first candidate list, kept for comparison
│   ├── Funding.csv          Announced funding rounds, each with a source URL (backtest rounds, then the brief's weekly stories)
│   ├── Opportunities.csv    Opportunities the brief listed
│   ├── Fragments.csv        Mined phrases that aren't topics, skipped by the email, site and Monday shortlist
│   ├── PlainNames.json      A plain name per topic, shown above the real phrase on the page and in the email
│   ├── Explainers.json      Plain-language, cited explainers per topic (written by the improver)
│   ├── steps/               Each week's first step in four Tue–Fri pieces, for the daily email (from the first move since 2026-12-15)
│   ├── Picks.csv            The study picks, each with its bar, due date and grade (ledger.py fills these)
│   ├── backtest/            Generated: Counts.csv, Summary.json, MinedArxivCounts.json, WithReadme/ comparison
│   └── cache/               Not in git: raw API responses, about 1 GB; daily/days/ holds each sent email for the Today section; latest/first_seen.json dates each Anthropic page
│
├── docs/
│   ├── INSTRUCTIONS.md      Setup, running and reading the results
│   ├── FILE-STRUCTURE.md    This file
│   ├── SYSTEM-DESIGN.md     Architecture, components, data, decisions and trade-offs
│   ├── BACKTEST.md          The backtest's verdict, misses and proposed fixes (by hand)
│   ├── BacktestResults.md   Every count, query and chart (generated)
│   ├── IMPROVE.md           The daily improver's rules, backlog and log
│   └── img/                 Backtest charts, one per test topic (generated)
│
└── tests/                   pytest, offline
    ├── test_*.py            Windows, scoring, sources, mining, the feed, the moves, the email and the brief
    └── fixtures/            Saved API responses the tests read instead of the network
```

## Generated or hand-made

Running the backtest rewrites everything marked *generated*, so edit those through
`bleedingedge/report.py`, not by hand. The CSVs in `data/` (apart from `data/backtest/`) are
hand-made inputs, each row citing its source.

## Not in the repo

| Path | Why | How to get it back |
|---|---|---|
| `.env` | Holds API keys | Create it yourself (see [INSTRUCTIONS.md](INSTRUCTIONS.md)) |
| `data/cache/` | About 1 GB, and APIs change, so it can't be rebuilt exactly | Run the backtest to refetch; back it up separately |
| `.venv/` | Rebuilt from the lock file | `uv sync` |
| `data/private/Applications.csv` | What you applied to; the repo is public | It can't be rebuilt; back it up yourself |
| `data/private/MovesDone.csv` | Whether you did each week's move, from your replies to Friday's email | It can't be rebuilt; back it up yourself |
| `data/private/Board.json`, `CareerShown.json` | Companies you follow, your next step with each, and when each was last shown | Run `career save` again from your board |
| `data/private/Feedback.csv` | Your votes and replies from the daily email | It can't be rebuilt; back it up yourself, or delete it to reset your feedback |
| `*.log` | Run logs | Written by long runs |
