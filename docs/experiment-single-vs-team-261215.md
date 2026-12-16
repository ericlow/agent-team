# Single Agent vs. Agent Team — findings & recommendations (1-page)

**Bottom line: the single agent won, decisively, both times — 1.7×–2.6× faster, 2.2×–5.3×
cheaper, at identical quality (12/12 each).** Adding a PM/TL/worker team only added cost.

We ran an experiment to determine whether an agent **team** beats a **single agent** at
building the same app. The deciding factor turned out to be **project size** — specifically,
**whether the build fits inside one context window.** This app fit easily (it used 63% of
one window), so the single agent won. A team only becomes the better tool once the work
**overflows** one context window *and* splits into weakly-coupled pieces. Thus:

## Recommendations
1. **Default to one agent.** Make a team earn its place with evidence. *Why: it matched the
   team's quality at ⅓–⅙ the tokens and ~half the time — a team is a cost multiplier until
   proven otherwise.*
2. **Go to a team only when BOTH: the build would overflow one context window, AND the work
   splits into weakly-coupled pieces.** *Why: partitioning context is the only real benefit.
   Fits one window → splitting buys nothing. Coupled pieces → agents re-share context and you
   pay for redundant windows. Either alone → the team loses. This task failed both.*
3. **Decide by watching context saturation, not task size on paper.** *Why: the code was 11%
   of the window; the build trace (reads, tests, iteration) was 63%. Tripwires: repeated
   auto-compaction, re-reading solved work, reintroducing fixed bugs, tokens rising while
   output stalls. Predict up front: trace ≈ artifact × ~5 → >~5K lines or high-uncertainty
   work is a candidate.*
4. **Before a team, partition in *time* with one agent** (module → commit → clear context →
   reload only the interface). *Why: most of the benefit, none of the coordination tax. A
   team only beats this when clean pieces run in parallel, or each phase still overflows.*
5. **For a team's real edge, don't fully specify the outcome.** *Why: open scope turns
   quality into judgment — where a team's PM/review roles have a job. A tight spec leaves them
   only cost.*

---

### The data (2 rounds, fresh cold-start agents each round)

| | Time | Working tokens | Price-weighted cost | Quality (12-pt, live-graded) |
|---|---|---|---|---|
| R1 single | 19.0 min | 565k | 2.93M | **12/12** |
| R1 team | 31.6 min | 1.74M | 6.48M | **12/12** |
| R2 single | 15.0 min | 497k | 2.17M | **12/12** |
| R2 team | 38.2 min | 3.08M | 11.4M | **12/12** |

Round 2's team used 5 workers and fell *further* behind — more machinery, same deliverable.

### Why (the mechanism)
A team is a **context-partitioning device**, not a brains multiplier — it converts one
overflowing context window into N windows. It only pays when you'd actually overflow **and**
the pieces barely need to talk. Here the build fit in 63% of one window and was tightly
coupled, so the team paid to re-share one window's worth of context across six agents
(cache-reads ballooned 4.6×). Equal quality every round because a locked spec makes "quality"
mean "conformance," which one capable agent already maxes — the team's extra spend bought
hygiene (more tests, git, a review pass), not a better outcome.
