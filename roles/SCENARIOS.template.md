# Test plan: <feature>
#
# You cannot run or change anything until this file has at least 3 real cases below.
# (Reading and inspecting the product is allowed before that; running/changing is not.)
#
# One numbered case per line, in this shape:
#   <n>. <severity> | <what you do> | <what should happen + how you check it from outside>
#
# severity:  P0 blocks the merge  ·  P1 blocks the ship  ·  P2 tracked, doesn't block
# "how you check it" must look at the product from the outside (git / filesystem /
# herdr / the documented test tool) — never the command's own output, never the source.
#
# Must cover: the dev's known cases, bad inputs, edge cases, half-finished/cleanup
# states, and at least one failure mode specific to THIS feature.
#
# Example (delete this comment; write real cases, un-commented, below):
#   1. P0 | run the happy path | the documented result appears (checked via <tool>)
#
# --- write your cases below (un-commented, numbered) ---
