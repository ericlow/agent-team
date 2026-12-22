# Test plan: <feature>
#
# Write this AFTER you've investigated the feature (read the issue, asked the Dev/PM,
# and explored directly — curl / DB / UI / logs / provided tools). Plan from real
# behavior, not a guess. The reviewer confirms this file exists before sign-off.
#
# One numbered case per line, in this shape:
#   <n>. <severity> | <what you do> | <what should happen + how you check it from outside>
#
# severity:  P0 blocks the merge  ·  P1 blocks the ship  ·  P2 tracked, doesn't block
# "how you check it" must look at the product from the outside (git / filesystem /
# herdr / the documented test tool) — never the command's own output, never the source.
# For any data/UI claim it must point to SPECIFIC values checked against an expectation you
# establish independently (read from outside, or derived) and SHOW both — every available
# value, not a sample, never a count or tally. 1 value is the floor; the whole set is the goal.
#
# Must cover: the dev's known cases, bad inputs, edge cases, half-finished/cleanup
# states, and at least one failure mode specific to THIS feature.
#
# Example (delete this comment; write real cases, un-commented, below):
#   1. P0 | run the happy path | the documented result appears (checked via <tool>)
#
# --- write your cases below (un-commented, numbered) ---
