# Trial review: 4 weekly robotics briefs

**Why this trial is running at all.** The backtest failed its 50% precision bar. You chose, after seeing the result, to run the trial on robotics only. The brief states its record every week: 1 of 19 flagged topics took off within a year, against 1% at random. That's indistinguishable from chance, because the trial was chosen on a 4-of-15 record that a date bug inflated.

So this is a test of the format, not the detector: does a small, firm weekly pick get you to act? It succeeds if you act on at least 2 of the 4 study picks.

**How to fill this in:**
- **Taste:** for each pick, rate 1–5 for "how stimulating and novel does this feel". Do it when you read the brief, before you decide anything.
- **Acted on:** within 14 days of the brief, mark "y" if you spent 2 hours or more on the pick (a researcher-pal session, notes, code, or reading the paper end to end). Otherwise mark "n".

## Briefs

| Brief | Study pick | Taste (1–5) | Acted on (y/n) | Notes |
|---|---|---|---|---|
| [2026-10-27](../briefs/2026-10-27.md) | robot foundation (first step: [arXiv 2610.20750](https://arxiv.org/abs/2610.20750)) |  | y | "robot foundation" is close to "VLA", a test topic the miner filters out. The filter missed the synonym. |
| [2026-11-02](../briefs/2026-11-02.md) | long-horizon embodied (first step: [arXiv 2610.30043](https://arxiv.org/abs/2610.30043)) |  | y |  |
| [2026-11-09](../briefs/2026-11-09.md) | embodied manipulation (first step: [arXiv 2611.01112](https://arxiv.org/abs/2611.01112)) |  | y |  |
| [2026-11-16](../briefs/2026-11-16.md) | physical intelligence (first step: [arXiv 2611.12286](https://arxiv.org/abs/2611.12286)) |  | y |  |
| [2026-11-30](../briefs/2026-11-30.md) | trajectory evaluation (first step: [arXiv 2611.05072](https://arxiv.org/abs/2611.05072)) |  |  |  |
| [2026-12-07](../briefs/2026-12-07.md) | bimanual dexterous (first step: [arXiv 2612.00916](https://arxiv.org/abs/2612.00916)) |  |  |  |
| [2026-12-14](../briefs/2026-12-14.md) | humanoid manipulation (first step: [arXiv 2612.05026](https://arxiv.org/abs/2612.05026)) |  |  |  |
| [2026-12-21](../briefs/2026-12-21.md) | demonstration generation (first step: [arXiv 2612.00846](https://arxiv.org/abs/2612.00846)) |  |  |  |
| [2026-12-28](../briefs/2026-12-28.md) | whole-body humanoid (first step: [arXiv 2612.01678](https://arxiv.org/abs/2612.01678)) |  |  |  |

**Format change (2026-11-01):** from week 2, briefs also list up to 3 opportunities to apply to. Week 1 didn't, so weeks 1 and 2–4 aren't the same format. Keep that in mind when judging the picks.

## After the 4th brief

- Picks acted on: 4 of 4 (recorded 2026-11-19). Success means 2 or more: **passed**.
- Did the picks you rated 4–5 match the ones you acted on? If yes, future picks are ranked by score and your rating together. If no, the rating is dropped.
- What was noise: flags that were fragments or obviously old topics.
- Each pick's own test ("never passes N by a year later") is graded every Monday in `data/Picks.csv` (status column). Most stay "open" for a year, so this checks the detector later, not the format now.
- The call: keep, change, stop, or build an app. If fewer than 2 picks were acted on, the default is **stop**.
  - **Your call (2026-11-19): keep**, and add a persistent private website and a daily email. 4 of 4 shows the format gets you to act; it says nothing about whether the picks were early. The pick ledger in `data/Picks.csv` grades that over the next year.
- Taste: left blank. With every pick acted on, the taste-vs-acted check has nothing to tell apart, so under the rule above the rating is dropped.

## Opportunities: kept, next review on 22 Feb 2027

**Decision, 26 Dec 2026:** you kept the section. The same test applies again on 22 Feb 2027 (8 weeks on). The first test is left below as it was written.

Add a row to `data/private/Applications.csv` each time you apply. That file is gitignored because this repo is public, so it stays on this Mac. If you've applied to nothing the brief listed by 28 Dec 2026 (8 weeks from the first list), remove the section. This test was set before the first list.
