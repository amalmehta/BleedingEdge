# BleedingEdge

A personal radar for an applied AI engineer: what labs, tools and builders put out this week, and 1 to 3 cited things to start doing now, each checked after 90 days. A second track looks for robotics research topics heating up before everyone notices, and backtests that method on 2021–25 history before trusting it.

**Robotics track status:** the backtest **fails**. It flags known topics 20–68 weeks early, but on held-out data almost none of its flags turned into real trends: 1 of 19 for robotics, about what picking at random gives. The bar was half. A 4-week robotics-only trial runs from 27 Oct 2026 as a test of the format (does a firm weekly pick get acted on), not of the detector. See [why](docs/BACKTEST.md).

![Vision-language-action models: papers, new repos, funding rounds and Hacker News stories per 4-week window. The first flag (blue line, Jun 2024) comes 48 weeks before the research crowd arrives (red line, May 2025).](docs/img/backtest-vla.png)

*Vision-language-action models, 2021–25. Blue dashed line: BleedingEdge's first flag (Jun 2024). Red dashed line: the research crowd arrives (May 2025).*

## Links

- **Run it:** [Setup and instructions](docs/INSTRUCTIONS.md) (one `uv run` command; the first run fetches about 2 hours of data, then re-runs are free)
- **Results:** [What the backtest found](docs/BACKTEST.md) · [Every count, query and chart](docs/BacktestResults.md)
- **Tailor it:** [your profile](data/Profile.json) (role and focus areas) and [the sources it reads](data/Sources.csv) ([how](docs/INSTRUCTIONS.md#applied-ai-first-the-latest-feed-and-start-doing-now)) · [your moves and their check dates](data/Moves.csv) · [one way to use Claude better each week](data/ClaudeTips.csv) ([how](docs/INSTRUCTIONS.md#applied-ai-first-the-latest-feed-and-start-doing-now))
- **Reading it:** each daily email links to a private page with that morning's papers, abstracts and each topic's 3-year trend ([how](docs/INSTRUCTIONS.md#read-the-day-on-one-page)). Each Monday brief also links a 15-minute [deep dive](briefs/deepdives/) on the newest flagged topic and lists the week's company and funding news ([how](docs/INSTRUCTIONS.md#deep-dives-and-company-news))
- **How it works:** [System design](docs/SYSTEM-DESIGN.md) · [What's where](docs/FILE-STRUCTURE.md)

## How it was built

How this was built and how it works, with diagrams: [docs/HOW-IT-WAS-BUILT.md](docs/HOW-IT-WAS-BUILT.md)
