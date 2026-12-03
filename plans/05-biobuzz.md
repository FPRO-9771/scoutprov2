# Phase 5 — BioBuzz (FTC 2026–27) game definition

**Stream:** game, after phase 3 (and 4 for real event data). **Status:** waiting on scouting notes.

The test of the whole design: this phase should be about one file.

## Inputs needed (coach)

Scouting notes, split into:

- **a) Team / robot scouting** (pit scouting, once per team): robot capabilities,
  mechanisms, drivetrain, anything you'd ask at the pit.
- **b) Match scouting** (per team per match): what to record in auton, teleop and
  endgame, and how (yes/no, a level, a 1–N rating, or a count).

Helpful format for each item: what it's called, when it happens (auton /
teleop / endgame, or pit), and how a scout records it — yes/no, pick one of
a few options, a level (e.g. none/L1/L2), a 1–N rating, or a count. Also say
which few numbers matter most when comparing teams (those drive the dashboard
and match-prep summaries).

Game elements per the FIRST game postcard: hive, flower, pollen, nectar, cell.
Point values: see the Competition Manual.

## Work

1. `web/games/biobuzz_2026.py` — `GameDefinition(key='biobuzz_2026', league='ftc', season=2026, …)`
   from the notes, using library widgets (add a widget in the library if something
   doesn't fit — not a one-off).
2. Register it in `web/games/registry.py`.
3. Admin: create Game "BioBuzz" (FTC) → definition `biobuzz_2026`.
4. Import FPROTO's events via FTCScout; scout a fake match end to end.
5. Screenshot the forms on a phone-width viewport for the coach to review.

## Done when

FPROTO scouts can log in, pick an FTC event, scout robots and matches, and see
match prep and analytics, without any FTC-specific code outside the adapter
and the game definition.
