# Review feedback on qe-planning-gate-spec — apply next session

Eric's read (2026-12-21). Still unclear / over-built. Actions:

## Define every term at first use (biggest issue)
- **Sn** — never introduced. It's a test-case id (S1, S2…). Say so, or drop the notation.
- **oracle** — undefined jargon. Collapse with "expected observable" — they're redundant.
- **P0/P1/P2/P3** — used in §4 before being defined in §5, and never spelled out as
  "severity = how bad it is if the case fails, P0 worst." Define at first use.

## §2 Planning — add
- QE tests the black box **through the interface, or through the documented test tools.**

## SCENARIOS table — over-built; simplify
- The `## handed` header seems unnecessary.
- "expected observable" and "oracle" are redundant → one column.
- `sev` should be the **first** column.
- Define severity right there (inline), not only in §5.
- Categories (lines ~82–88: added positive/negative/corner / partial / concurrency /
  residue / feature-specific) are confusing — rethink and cut down.

## RESULTS block — seems unnecessary
- QE could report results directly to the dev, to the screen, or to the Linear ticket
  instead of a block inside the plan file.
- TENSION to resolve: the gate currently reconciles the RESULTS set against the frozen
  plan to stop plan-shrinking. If results go to Linear/screen instead, we need another way
  to confirm the whole plan actually ran. Decide this deliberately.

## §3 The gate — still doesn't land ("??")
- Re-explain it simply, from scratch, before touching anything else.

## Overall
- Still too much jargon and too elaborate an artifact. Simplify the whole document and
  define every term the first time it appears.
