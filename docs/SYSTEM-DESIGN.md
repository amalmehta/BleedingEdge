# BleedingEdge System Design

BleedingEdge is a weekly, cited brief that picks one topic to study next. Before any weekly
brief runs, a backtest checks whether the method would have spotted past trends early.
This doc covers both. Only the backtest is built so far.

## The whole build, in order

```mermaid
flowchart LR
  subgraph Sources
    A[arXiv API] --> F
    G[GitHub search] --> F
    H[Hacker News / Algolia] --> F
    U[Funding.csv, hand-collected] --> F
    S[Semantic Scholar, needs key] -.-> F
    O[OpenAlex lab papers, needs key] -.-> F
  end
  F[Fetchers + disk cache] --> C[4-week counts per topic per signal]
  C --> SC[Scoring: growth ratio, score, flags]
  SC --> BT[Backtest 2021-25: lead times, lead weights, precision]
  BT --> R[docs/BACKTEST.md + charts]
  SC -.later.-> WB[Weekly brief + data/Trends.csv]
```

Since 2026-12-15 the brief and the daily email lead with an applied AI layer that sits beside the detector, not inside it:

```mermaid
flowchart LR
  P[data/Profile.json] --> LT
  S[data/Sources.csv: lab, tool, person, news feeds + Hacker News] --> LT[latest.py: fetch, filter, tag, rank]
  LT --> E[Daily email: From labs and tools, In the news]
  LT --> POOL[data/latest/DATE.json, the week's pool]
  POOL --> M[Monday task writes moves, prompts/Moves.md]
  M --> CK[moves.py: check, write brief sections]
  CK --> B[Brief: Start doing now, Tools and labs]
  CK --> L[data/Moves.csv, checked at 90 days by you]
  CK -.first move's first step.-> ST[data/steps: Tue-Fri step]
```

1. **Backtest** (built; fails. Round 2, on corrected dates: 3% held-out for all categories; robotics 1 of 19 flagged topics took off. See BACKTEST.md): fetch 2021–25 history, score it, measure the lead over the
   consensus signal, set each signal's lead weight, write `docs/BACKTEST.md`.
2. **Weekly brief** (only if the backtest passes): `prompts/WeeklyBrief.md` run by a Claude
   scheduled task. It reuses the same fetchers and scoring for the last 16 weeks and
   appends to `data/Trends.csv`.
3. **4-week trial review**, then tuning weights to your picks. Review done 2026-11-19: 4 of 4 picks acted on, brief kept. Since then the brief runs every Monday (`brief.KEPT`).

The fetchers and scoring are the parts the weekly brief will reuse. That's why they're a small
package rather than a single throwaway script.

## Components

| Piece | Job | Interface |
|---|---|---|
| `bleedingedge/windows.py` | Splits 2021–25 into 4-week windows that start on Mondays | `windows()`, `window_index(date)` |
| `bleedingedge/http.py` | GET with a disk cache, polite per-host delays, retries on 429/5xx | `get_text(url)`, `get_json(url)` |
| `bleedingedge/mining.py` | Mines candidate phrases new in 2023 from the bulk arXiv metadata | `python -m bleedingedge.mining` |
| `bleedingedge/sources/*.py` | One module per source. Each returns the dates of matching items | `dates(phrases, start, end) -> list[date]` |
| `bleedingedge/scoring.py` | Growth ratio, score, heating-up and consensus flags, lead weights | pure functions, no I/O |
| `bleedingedge/backtest.py` | Loads topics, fetches, scores, measures leads and precision | `python -m bleedingedge.backtest` |
| `bleedingedge/latest.py` | The latest feed: reads `data/Sources.csv`, keeps items in the window that match `data/Profile.json`, ranks one kind at a time | `items(day, days, fetch)`, `news(day, days, fetch)`, `save(day)`, `pool(day)` |
| `bleedingedge/moves.py` | Checks the Monday task's moves and feed lines, writes them into the brief, keeps `data/Moves.csv` | `python -m bleedingedge.moves DATE [--check]`, `due(day)` |
| `bleedingedge/report.py` | Writes `docs/BacktestResults.md` and the charts (`docs/BACKTEST.md` is written by hand from them) | `write_report(results)` |

Each source returns **item dates, not counts**. One paginated query per phrase gets every
matching item in the window, and binning happens locally. For example, arXiv gets one query per
phrase instead of one per window: about 3 calls instead of 65.

## Data

- `data/TestTopics.csv`: the three test topics and their search phrases (chosen now, a known
  source of hindsight).
- `data/CandidatesMined2023.csv`: precision-check topics mined from 2023 arXiv titles by `bleedingedge/mining.py`
  (phrases new in 2023), with local arXiv counts in `data/backtest/MinedArxivCounts.json`. Split by hash into
  dev and held-out halves.
- `data/cache/arxiv_bulk/`: bulk arXiv metadata since 2021 (cs.RO/LG/AI/CL), from OAI-PMH, ~200 MB gzipped.
- `data/Candidates2023.csv`: earlier precision-check topics, every relevant 2023 workshop at CoRL/RSS/ICRA/NeurIPS/ICML/ICLR,
  split by hash into a dev half and a held-out half (`--holdout`, run once). The earlier 2022–24 list is
  `data/Candidates2022-24.csv`. Each row cites its source URL.
- `data/Funding.csv`: announced rounds, each with a source URL.
- `data/cache/`: raw API responses, keyed by URL. Re-running is free and gives the same result.
  Delete the folder to refetch.
- `data/backtest/`: computed counts and flags as CSV.
- Secrets: `.env` (never committed) holds `S2_API_KEY`, `OPENALEX_API_KEY`. GitHub uses
  your existing `gh` login.

## Key decisions and trade-offs

- **4-week windows, two growth ratios.** Burst = this window vs the 3 before; trend = the last
  12 weeks vs the same 12 weeks a year earlier. The first run used burst only, and it never
  flagged VLAs: they grew about 8× a year, which shows up as only about 1.2× in any one window.
- **Item dates, cached on disk.** This keeps runs reproducible and keeps API use within free limits.
  The trade-off: the cache goes stale, so you delete it to refresh.
- **GitHub = new repos per window, searched by name and description for full phrases.** Stars
  of chosen repos would need hindsight to choose them. README search was dropped after a check:
  README text is today's, and it put 61 "VLA" repos in 2021, before the term existed. That made
  GitHub look 48 weeks earlier than arXiv on VLAs. Bare acronyms ("GRPO") were dropped because
  they match unrelated repos. Run `--with-readme` to reproduce the comparison.
- **Consensus = the research crowd arrives (grading only).** This is the first window where the
  12-week arXiv count reaches 25% of its peak. HN was the first choice, but no test topic ever
  had more than 1 story with ≥50 points in a window. The crowd date uses hindsight, so it only
  grades the method; the detector's own "early" test (fewer than 50 papers in 12 weeks, and fewer than 10 two years earlier) uses
  only past data.
- **arXiv growth is relative to all papers.** arXiv grew ~30% a year in these categories (39k papers in
  2021, 91k in 2025), so a raw ratio calls every topic "heating up". Totals come from the bulk download.
- **"Small" depends on how papers were counted.** The bulk download counts ~0.6× what arXiv search does for
  the same phrase (`bleedingedge/calibrate.py`), so mined topics use 30 papers per 12 weeks, not 50.
- **"Early" expires.** A topic is early only within 9 windows (36 weeks) of its first heating-up flag
  (`scoring.fresh`). Without this, topics that had plateaued kept getting flagged.
- **Backtests by year.** `backtest --year Y [--ro] [--holdout]` mines phrases new in year Y and judges flags in
  Y+1. The window grid runs to Oct 2026 (75 windows), so 2025 flags have up to 12 months to be graded.
- **First-version dates come from the arXiv id.** oaipmh.arxiv.org gives a later version's date as
  `<created>` for revised papers (~30% of records). `arxiv_bulk.first_version` keeps `<created>` when it
  falls in the id's month and otherwise estimates the day from the id's sequence number.
- **The weekly brief reuses the backtest code unchanged** (`bleedingedge/brief.py`): phrases new in last
  year from cs.RO titles, 4-week windows ending on the run date, GitHub fetched only for topics whose
  arXiv count is rising (heating up needs 2 rising signals). The study pick is written by the weekly task
  (`prompts/WeeklyBrief.md`); the track record is read from the round-2 result files, so it can't drift. The same task lists up to 3 opportunities to apply to from official pages (logged in `data/Opportunities.csv`); they come from web search, not the detector, so they carry no backtest record. What you applied to is kept in gitignored `data/private/`, because the repo is public.
- **Notifications come from a small script, not the model** (`bleedingedge/notify.py`). It reads the brief, picks and trial review, and sends a macOS notification. A stalled run can't report itself, so a second Monday task runs `--only-if-missing` at 11:00. Neither can fire while the app is closed or the Mac is off; they run on the next launch. Once the trial's 4 briefs are out, the Monday notification also says the review is due, until its "Picks acted on" line is filled in. Because the review kept the brief (`brief.KEPT = True`), a full brief is expected every Monday after the trial; with `KEPT` off, only the opportunities file until 28 Dec. Until 2026-11-26 this switch didn't exist, so the 23 Nov run wrote opportunities only and no pick.
- **Picks are graded by a script against the test each brief wrote down** (`bleedingedge/ledger.py`). Each pick says it's wrong if its 12-week bulk paper count never passes max(20, 4 × its count when picked) within a year. The ledger reads that count from the pick day's row in `data/Trends.csv`, so it can't drift from the brief. It then counts the phrase in the same bulk download every Monday and writes the peak and a status ("took off", "didn't take off", "open") into `data/Picks.csv`. The weekly task only appends date, topic and first step, so the model never writes a grade. A daily rolling count is used rather than the brief's 4-week grid, so a peak between two Mondays isn't missed. Late-announced papers keep their own dates, so a past day's count can rise slightly after the fact.
- **The website is a private claude.ai dashboard fed by files, not a server** (`bleedingedge/site.py`, `web/radar.html`). `site.py` reshapes the weekly JSON, `Trends.csv` and `Picks.csv` into five files (topics, 3-year series, weekly scores, picks, the backtest record), each carrying the script's text so a reader can check how a number was made. The page (`web/radar.html`, stored in the dashboard) draws only from those files, so every figure shows its source. The Monday task rebuilds and re-uploads the files (prompt step 8b); the page itself only changes when it's rewritten here. Pick marks (taste, 2+ hours) are saved per viewer in the dashboard's own store, not in the repo, because the repo is public. Only flagged topics are covered: the weekly JSON saves a 3-year series only for them. The dashboard's link lives in the scheduled task's instructions, not the repo. No hosting, no cost; the trade-off is that it only updates when a task runs on this Mac.
- **The day's news lives on the same page, in a Today section on top** (added 2026-12-02; `daily.snapshot`, `site.days`, the Today script in `web/radar.html`). You asked for a link that comes with the email and makes the day easy to read and dive into. The email already decides what's new, so the page shows exactly that and nothing more: compose stores the email's content under `day` in `site/email.json` (every paper with its full abstract, the step, deadlines and the checked hook lines), `daily sent` saves it to `data/cache/daily/days/<date>.json`, and `python -m bleedingedge.site days` flattens the last 14 days into `site/days.json` (rows of kind `day`, `paper` and `deadline`). The 7:30 task uploads it every morning, sent or not, and points the `days` dataset at it (task step 5), so a stale Today section means the task stopped. The section reads like a front page: the lead fact as the headline, today's step, then each topic with a small line of its papers per 4 weeks over about 3 years (from `series.json`, the bulk count) and its papers as rows that open to show the abstract; ‹ › or the arrow keys step back through 14 days. Why on the Radar and not a page of its own: one link, and a topic's name opens its full history right below, which is what an email can't do. Why only sent days: a quiet day has nothing new, so the page keeps showing the last day that did. The email's link moved to the top ("Open today's page"). Only papers from sent emails are kept, on this Mac only; they're public arXiv data, but the folder is gitignored like the rest of the cache. Abstracts make `days.json` about 30 KB a day at most, so 14 days stay well under a megabyte; past a few months of history it would need paging instead of one file.
- **The daily email is composed by a script and only sent by the model** (`bleedingedge/daily.py`). A daily 7:30 scheduled task runs `daily compose`, which decides deterministically whether anything is new: arXiv papers from the last 7 days on the pick and the top 3 early topics (arXiv's search API, never emailed before), today's Tuesday–Friday piece of the first step (`data/steps/`, written by the Monday task, step 4c), or an opportunity deadline exactly 14, 7, 3 or 1 days away. The task sends `site/email.json` through the Gmail connector to your own address only, unchanged, then runs `daily sent`, so a failed send shows the same papers the next day. Phrases in `data/Fragments.csv` (mined fragments like "policies learn") are never watched, and since 2026-11-26 never reach the Monday shortlist either (the brief names them as left out). The dashboard link and your address live in the scheduled task, not the repo.
- **The email's hooks are written by the model and kept by a script** (`prompts/DailyHooks.md`, `daily.check_hooks`, added 2026-12-02). The goal is an email that pulls you in: you said the subject didn't get opened, bare titles didn't say why to care, and the step read like homework. On days with something to send, the first compose saves each paper's abstract (top 3 per topic), today's and tomorrow's step pieces, and yesterday's open question in `site/email.json` under `draft`. The 7:30 task writes `site/hooks.json`: a lead fact (it becomes the subject, after "BleedingEdge: ", so Gmail filters and the feedback search still match), one line per paper on what it found and why it matters, today's step as a question, and the question tomorrow's piece answers. A second compose with `--hooks` keeps a line only if every number in it appears in its source, it's within its length limit and it has no harness hype word. Anything dropped falls back to the plain email, so a bad hook costs some pull, never a wrong fact. The second compose is free because arXiv responses are cached by URL. `daily sent` saves the "tomorrow" question in `data/cache/daily/thread.json`, and the next day's draft passes it on so today's question picks it up. Why a model and not rules: picking the most surprising of ten results and saying why it matters needs reading; a rule such as "the first sentence with a number" can't tell a finding from background. Why a check and not trust: the number check is cheap and catches the most damaging error, a made-up figure. Unverified: whether it gets the email read more. The check is your own read after two weeks (see Known limits). **Redesigned 2026-12-13 ("the step is the story"):** you said it still read like a results table. The "lead" fact is retired. The task now writes a `story`: headline, inbox teaser, a figure picked by number from the paper's own arXiv HTML page (`daily.figures`, which pairs each image with the caption after it), a caption and 2 or 3 paragraphs. On step days the story must be the pick's paper (`daily.paper_by_id`, from the pick's first-step link); on other days, one of today's papers. The step becomes a bet: `question`, 2–4 `choices` and a `how` line. `skip` leaves off-topic matches to today's page. `check_hooks` adds a number budget per part (`MAX_NUMBERS`: 0 in the headline and teaser, 2 per paragraph; pointers such as "Table 3" don't count), and keeps a story only with a headline and at least one passing paragraph. The Today page gets the story's headline as its lead, so it needed no change. Trimmed the same day at your ask ("clean it up even more", "make it even nicer to look at"): a masthead (name, date, page link) in place of the date line; the story set in serif; the figure on a white card; the bet's choices as chips that wrap whole; no date or arXiv id under paper titles (the title is the link); "More · Less" in place of "More like this · Less like this"; and a two-sentence footer. Why a figure from the paper and not a generated image: it's real and cited, and choosing by number means the model can't invent one. Why the pick's paper on step days: it's the one paper you've chosen to study, so the email never leads with an off-topic match.
- **The email is drawn with borders and text** (2026-12-26; `daily.render`). Images and background colours were missing from the sent copies, so the story's sketch, the week strip and the topic trends use table borders and characters, which arrive intact. On a move's step days the story is the move itself (`daily.move_story`, from `data/moves/`, which `scripts/morning.py` carries to the daily checkout), with a different source each day, so one email has one subject. The turned-down version kept a robotics paper above an unrelated step.
- **The daily email runs from its own checkout, through a runner that can give up** (`scripts/morning.py`, added 2026-12-23). Why a runner: `uv` hung at launch in a state that ignores even a forced kill, so the runner never waits for a process to exit, and it uses only the standard library on Apple's own Python, which still started that morning. Why not simply "always on main": the Monday task's steps, picks and brief data reach main only when its pull request merges, so a strict copy of main would send no step that week; the runner keeps the newest weekly files it has seen and lays them over main. The sent-email memory (`data/cache`), votes (`data/private`) and `site/` are links to the project's, so there's one copy. Until main has the runner, the checkout stays at the commit it was set up from. The missed-email alert is a separate cloud task that only reads Gmail, because a check on the same Mac would hang with it.
- **One site being down costs its section, not the email** (`daily.Live`, added 2026-12-26). A rehearsal ran past the runner's 3-minute limit because arXiv had stopped answering: the shared fetcher can wait about 11 minutes on one address, and a failed paper search stopped the whole compose. That patience suits the backtest, not a morning email. So the email's fetches get at most 2 tries of 20 seconds, papers and feeds are read side by side (in the first version arXiv's retries used up the feeds' time too), a site that times out isn't asked again in that run, and after 80 seconds only cached pages are read. If a paper search failed, the email says so; the search looks back 7 days, so those papers come in a later one.
- **Feedback from the email changes what you're shown, never the detector** (`bleedingedge/feedback.py`, added 2026-11-24). Each topic in the email has "More" / "Less" links that open a ready-to-send email to yourself with a fixed subject (`BleedingEdge feedback: less · <topic>`), and you can reply in your own words. Before composing, the 7:30 task reads only mail from you to you with those subjects from the last 3 days: link votes are parsed by script, replies by the model (your words kept as a note). Per topic, net = more − less. Net below 0 mutes it: not watched by the email, not on the Monday shortlist. Net above 0 keeps it watched and ranks it on the shortlist by score + 0.5 × net (the 0.5 is invented). The score itself in `data/Trends.csv` never changes, so the pick ledger still grades the detector; whether a pick was boosted can be recomputed later from the vote dates. Votes stay in gitignored `data/private/Feedback.csv`, and the public brief shows only counts ("1 muted, 1 ranked up"), never which topics. Why links and replies rather than a page: the trial's taste ratings were never filled in, so giving feedback has to take two taps from the email itself. Kill test: if no feedback is recorded by 2026-12-22, remove it. Result (2026-12-26): none was recorded, so the links were removed; replies still work, because reading them costs the email nothing.
- **On days without a step, the story can be an applied AI update** (`daily.story_texts`, added 2026-12-26). Before, only a robotics paper could be the story, though applied AI is the first track. The web pages of the day's top 10 updates are read (one 20-second try each, at the same time, menus removed), the first 4 that could be read are offered, and the story is checked against that text like any other: numbers, length, hype and reading level. A page with under 600 characters of text can't carry a story, so the email never tells a story it has no source for. The email also lists at most 3 papers over all topics instead of 3 per topic; the rest are on today's page. The numbers 4, 600 and 3 are invented.
- **Each Monday move opens in plain words, with its evidence folded** (`moves.PLAIN_GRADE`, added 2026-12-26). The moves lead the brief but were its hardest part to read, and the only writing with no reading-level check. Now a move shows its name, a plain line (at most 45 words, grade 10 or below, no numbers the move doesn't have) and the first step; why now, the sources, what it rests on and what would prove it wrong sit in a fold below. A bad plain line is left out and reported, but the move stays: losing a well-sourced move over its wording would be worse.
- **Friday's email asks whether you did the move** (`feedback.did`, added 2026-12-26). The moves' kill test counts moves you did, but the only way to say so was to edit data/Moves.csv by hand, so they could have been stopped for want of paperwork. Answers go in `data/private/MovesDone.csv`: the morning run's checkout is reset daily, so a mark in its data/Moves.csv would be lost, and data/private is shared and never public. The script, not the model, picks the move: the latest one whose last step had passed by the reply's date.
- **A daily improver works by pull request, checked by a harness** (`docs/IMPROVE.md`, `bleedingedge/harness.py`). A 9:00 scheduled task makes one reader-facing change a day (site, email wording, plain-language explainers in `data/Explainers.json`) for friends, family and students, runs the harness and three fresh-eyes reviewer subagents (non-technical friend, student, robotics researcher), and opens a PR. It never merges; it deploys what was merged on its next run, and never touches the detector, so the pick ledger stays a fair test. The harness checks: tests, page scripts parse, site data builds, the track record shows on page and email, no hype words, explainers short, number-free, cited with arXiv ids that exist and never about a phrase in `data/Fragments.csv`, grade-10 reading level, and no private links in the repo. It can't see the page render: the page's own check runs only when someone opens it, so the improver reads that check at the start of each run and fixes a failure first. Friends' visits can't be counted on this page type (each viewer's data is private to them).
- **A weekly deep dive and company news, written by the model and kept by rules** (added 2026-12-13; `brief.deepdive_offer`, `bleedingedge/deepdive.py`, `prompts/DeepDive.md`, prompt steps 6b, 6c and 7b). You asked for deep dives on the newest topics, written so you get up to speed, and for stories like The Information's 9 Dec 2026 piece on a neurosurgeon's a16z-backed Neuralink rival. *Deep dive:* `brief.py` offers up to 5 flagged topics with no deep dive yet, newest first (early before consensus, then latest first heating-up flag, then score). Past picks, fragments and muted topics are left out. The task skips this week's pick and any fragment, then writes `briefs/deepdives/YYYY-MM-DD-<slug>.md` in a fixed shape. A topic counts as covered once its file exists, so there's no second ledger. Why newest and not the pick: the pick's 2-hour first step already covers it, and you asked for the newest. Why a separate file: the brief stays a 15-minute read. Why a checker and not trust: like the email hooks, the model writes and a script checks what a reader relies on (shape, length, a source per section, arXiv ids that exist, no hype words). The checker can't judge whether a claim is right; the task rereads numbers against sources, and nothing checks that it did. Each deep dive carries a caveat line, because flags take off about as often as chance: it explains the work, it doesn't forecast it. *Stories:* web search under a fixed inclusion rule (past 7 days; founding, disclosed round or acquisition; RL, robotics or neurotech; confirmed by a free source; not already logged), at most 3. They're logged in `data/Funding.csv` with the field as the topic, never a backtest key, so the backtest's funding signal is unchanged. The weekly brief has never read funding. The trial dropped "companies heating up" because company flags scored at random. That still holds: this section is news chosen by a rule, not a scored flag. Why free sources only: the task can't read paywalled outlets, and a fact it can't open can't be cited.
- **Applied AI first: a release feed and checked moves, not a second detector** (added 2026-12-15; `bleedingedge/latest.py`, `bleedingedge/moves.py`, `prompts/Moves.md`, `data/Profile.json`, `data/Sources.csv`). You asked for it to be more up to date (the latest tools, what labs and people are putting out), to recommend things to start doing now, and to be tailored first to you as an applied AI engineer. *Why a feed and not more scoring:* the detector counts arXiv phrases over 12 weeks, so it lags by weeks, and it scored about chance on all categories; a model launch or a major release is an event that a fixed list of sources reports the day it happens. So nothing in this layer is scored or forecast. *Sources:* lab news feeds (Anthropic has no feed, so a page under /news/ or /research/ is new on the first day it appears in the sitemap, because `lastmod` is an edit date: an old page showed a 2026 date); GitHub release feeds, where only a new major, a new minor below 1.0 or a dated spec version counts (some SDKs ship a minor every few days, and pre-releases are noise); people's blogs, always kept because the person was chosen; Hacker News stories with 150+ points, which were too sparse for robotics but are where applied AI tools surface. Lab posts and HN stories must match the profile's keywords in the title: on the first live run, summaries naming "Codex" let customer stories through. Items are deduplicated by title (Google posts the same piece on two blogs) and ranked one kind at a time, so a busy lab blog can't push a 2,000-point story out of the top 5. Feeds expire from the cache after 6 hours (`http.get_text(max_age=)`), since their URL never changes. *Moves:* the model writes, a script keeps, as with the hooks and deep dives. A move must name a profile focus area, cite 2 sources from 2 sites dated within 30 days, at least one from the week's pool with the pool's own date and at least one from outside it (added after the first live test, where all 7 sources came from the feed), say what it rests on and what would prove it wrong, and give a 2-hour first step not used in 8 weeks. Kept moves go into `data/Moves.csv` with a check date 90 days on; you mark `did_it` and `verdict`, and the model never grades. Why not a script-graded test like the picks: a move's outcome ("did this become standard practice") has no count to read. Why the first move becomes the Tue–Fri step: it's the applied AI action, and the firm daily step is what got you to act on 4 of 4 trial picks. The story on a step day stays the step's paper when the step is an arXiv paper; otherwise any of today's papers can be the story. *Profile:* one file, no personal details (the repo is public), so a friend or student could get their own copy later. The four areas you named are ranked by me (agents, evals, post-training, serving), marked as mine in the file. *Robotics:* the detector, its track record, pick, ledger and deep dive are unchanged, under a "Robotics radar" heading below the applied AI sections; the robotics pick is cut to 150 words.
- **Funding adds a bonus, never a drag.** Rounds are rare, so averaging their zeros pulled every
  score toward "no change".
- **Stdlib HTTP, matplotlib for charts, pytest.** Boring, proven tools, with few dependencies.

## Testing

- `tests/test_scoring.py`: the growth ratio and score against the spec's worked example
  (12 vs 6 papers → g ≈ 4.33), plus flags, leads and lead weights on small synthetic series:
  normal, flat, zero-count, never-crosses.
- `tests/test_sources.py`: each parser runs on a saved real response in `tests/fixtures/`, with
  no network, including empty results and pagination.
- `tests/test_windows.py`: window edges and dates outside the range.
- `tests/test_notify.py`: the missed-brief alert, the weekly question, a brief expected every Monday once kept, and the trial-over review reminder (waits for the 4th brief, stops once the review is filled in, never sent by the 11:00 check).
- `tests/test_site.py`: topic status follows the brief's rules (early, consensus at 30 papers, heating, not flagged this week), ordering, window end dates, the pick's first sentence and grade, scores only for covered topics, and the track record matching the brief's.
- `tests/test_feedback.py`: link subjects from old emails still parse, one message counts once, bad votes are refused, net votes mute, unmute and boost, votes after the brief's day don't count, the shortlist drops muted topics and re-ranks without changing scores.
- `tests/test_daily.py`: which topics are watched (fragments and muted topics left out, wanted topics first), feedback is a reply and never a link, at most 3 papers over all topics with written-up ones first, an update as the story only when its page could be read and its numbers match, quiet days send nothing, the Tuesday step and no step at weekends, deadline reminders only at 14/7/3/1 days, papers shown once and only marked after a send, a paper under two topics shown once, long lists cut to three, titles escaped in HTML; hooks: checked lines lead the subject and sit under their papers, lines with numbers not in their source, hype words, too many words or no question mark are dropped, and tomorrow's question carries to the next day only.
- `tests/test_daily.py` and `tests/test_site.py` (Today page): the site link sits in the email's masthead, `sent` saves the day with every abstract and checked line, a composed but unsent email saves nothing, `site.days` keeps only the last 14 days and flattens them in the email's order. Tests never read the real saved days (`tests/conftest.py`).
- `tests/test_brief.py` and `tests/test_deepdive.py` (deep dives and stories): candidates newest first with early topics before consensus ones, covered topics and picks skipped, the deep-dive and stories slots in order and kept on a re-run once written, an empty offer said plainly; the checker passes a well-formed file and reports a bad file name, a changed caveat, wrong sections, too few papers, a hype word, the wrong length and an unsourced section. `tests/test_notify.py`: unwritten stories count as an unfinished brief, and the deep dive is named by its title.
- `tests/test_daily.py` (story email, 2026-12-13): a story leads on a day without a step and its paper isn't listed twice; on a step day only the pick's paper may be the story, with its part number, choices and how line; headlines with numbers and paragraphs over budget are dropped; a story needs a headline and a paragraph; skipped papers go to today's page but still count as emailed; figures are read from the paper's own HTML page (relative and absolute paths, logos and missing pages skipped); a figure the paper doesn't have is refused.
- `tests/test_harness.py`: the reading-level formula on a known example, a good explainer passing, numbers in prose, missing or non-https sources, too-short parts, hype words as whole words, hard text failing, and the real project passing offline.
- `tests/test_ledger.py`: the bar read from Trends.csv (and the floor of 20), "open" at exactly the bar, "took off" once past it, a peak after the due date not counting, a pick missing from Trends.csv flagged rather than guessed, and rows the weekly task appends with only 3 fields.

- `tests/test_latest.py` (2026-12-15): RSS and Atom parse with dates and plain-text summaries; only major releases count (12 real tag shapes, from rc and alpha tags to dated spec versions); keywords match whole words and prefixes, never inside a word ("ChatGPT", "URL"); lab posts must match in the title; duplicates across blogs collapse; off-profile HN stories drop; one kind at a time in the ranking; a failing source is reported and skipped; a sitemap's history is never new and a page counts only from the day it appears.
- `tests/test_moves.py`: a good move is kept with its 90-day date; eleven ways to fail are each dropped with the reason (wrong focus, one source, one site, nothing from the feed, too old, dated after the brief, a date that disagrees with the feed, hype, too long, a non-https step, no "wrong if"); feed lines must be in the pool and keep to its numbers; a repeated first step is dropped but a same-day rerun isn't; the brief's sections and the ledger are written and your marks survive a rerun; moves past their date with no verdict are due. `tests/test_daily.py`: updates make an email and are shown once, update lines are checked against their own title, and a move's step labels the card and frees the story. `tests/test_notify.py`: the first move leads the notification, a due check is named, and an unwritten moves section counts as an unfinished brief.

Run: `uv run pytest`.

## Known limits

- Search phrases for the test topics were chosen in 2026, knowing how things turned out.
- The method was redesigned after seeing the 3 test topics (trend ratio, new consensus), so
  criterion (a) is in-sample. The precision check on the 59 workshop candidates is the
  out-of-sample test.
- arXiv's phrase search matches tokens loosely and doesn't search the full text.
- Funding is a small hand-collected sample.
- Citation and lab signals wait on API keys.
- The hook check catches numbers that aren't in the source, but not a number written as a word, or a line whose numbers are right but whose claim isn't. The task rereads each kept line against its abstract; nothing checks that it did.
- The Today section can't be tested here: the dashboard runs only in a signed-in browser. The page reports its own check when you open it; the improver reads that check each morning.
- The deep-dive check covers shape, not truth: a wrong claim with a real link passes. Stories rest on web search, so a round reported only behind a paywall is missed until a free source confirms it.
- The email's figure depends on the paper having an arXiv HTML version; many don't, and those stories go without one. Gmail's send tool removes every image that isn't an inline attachment (its own description says so; the 17 and 22 Dec emails arrived with empty figure boxes). So `email.json` holds two versions: `html` links to the figure, and `html_figure` shows it when sent with `attachments`. The daily task sends the second when there is one (its instructions, updated 2026-12-26).
- The moves check covers shape and freshness, not truth: a source that doesn't say what the move claims passes, and so does a generic move that's well cited. The task rereads each kept move, and your 90-day verdicts are the real test. They can't be backtested.
- The latest feed sees only its fixed sources. X, Discord and paywalled newsletters are out of reach, and a lab without a feed or a sitemap is missed. Patch releases that add a real feature (common in SDKs) don't count as notable, so those reach you only through Hacker News or a person's post.
- The week strip's ✓ means that day's email was sent. Nothing knows whether you did the step.
- The email's trend bars are each on their topic's own scale, so they show shape, not size.
- Opens and reads can't be measured (the email goes from you to you through Gmail), so whether the hooks pull you in rests on your own read and on how often the step gets done.

## What changes with scale

At ~50 topics the backtest makes a few hundred cached calls, which is fine. The weekly brief
covers ~40 topics × 6 signals, also fine. Past ~500 topics, GitHub's 30-searches-a-minute limit
and arXiv's 3-second delay mean a run takes hours. At that point, switch to the arXiv bulk
metadata (OAI-PMH) and GH Archive, and store counts in SQLite instead of CSV.
