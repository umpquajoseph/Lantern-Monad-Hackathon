# Brief: drive (the Scout loops and spins during position checks)

Handle `drive`. Branch `lantern-drive`. Folder
`C:\Monad-Hackathon-Project\.claude\worktrees\drive`. Read `CLAUDE.md`,
`docs/campaign-spec.md` and `ops/PROTOCOL.md` first. You report to `leader`
by mail. You are the only session allowed to run the sim on this machine.

## What this is for

The product owner watched the 2-Scout proof run and saw a Scout zigzag and
turn in place many times where the map shows no hazard. He no longer trusts
the sim for the paper. The Scout must move between photo stops the way a
rover with the sourced mobility would. The aim is a faithful motion model,
not a better result.

## The reported defect (check it, do not trust it)

Run `data/campaigns/proof-2x2-fix/w00003-513086d3/steps.npz`, Scout S1,
sortie S1-01, first 2.4 hours. Claimed by the previous leader:

- Direction of travel reversed by more than 120 degrees 27 times, all
  during position checks (activity 3).
- 519 m driven on checks against 292 m on the route, and about 10,500
  degrees turned during checks.
- On the first check the Scout came within 3.4 m of the rim of a 14.2 m
  landmark, though the photo stops were planned 10 m outside it.
- Claimed mechanism: `_observe` in `sim/campaign_camera.py` turns the Scout
  in place to face the crater. The next stop is 70 to 110 degrees off.
  `_follow_sensing` in `sim/rover.py` turns in place only above 110 degrees
  and otherwise drives forward turning at most `MAX_TURN_DEG` (20 degrees)
  per 2 m step, so the Scout curls round in a loop.
- `MAX_TURN_DEG` is assumed, unsourced and outside `sim/settings.py`.
  `docs/sources/VIPER-mobility-LSIC-2024.pdf` pp. 4-5 gives wheel steering
  of plus or minus 50 degrees and an omni-directional driving mode.

## Tasks, in order

1. **Reproduce.** Recompute the three measures above from the run file and
   plot the track of the first check with the landmark rim and the planned
   stops drawn. Look at the plot. Write `Reproduced` or `NOT reproduced`.
2. **Name the class and list every site.** Every place the code limits or
   decides how a Scout turns or approaches a stop: the turn-rate cap, the
   turn-in-place threshold, the facing turn at a stop, the stop spacing, the
   3.4 m rim approach. Read the VIPER mobility pages themselves.
3. **Mail the leader a `question` before editing** if the fix needs a
   modelling choice no source settles (for example crab-driving between
   stops against turn-then-drive). Give the options, what each source says,
   and your recommendation. Do not guess.
4. **Fix them together.** Every number moves to `sim/settings.py` with its
   source (section or page) or `assumed`.
5. **Explain the 9.5 hour sortie.** `data/campaigns/check-2026-11-28` was
   run with `--set sortie_h=4` and lasted 9.5 h. Find out why. If it is a
   fault, fix it. If it is intended, say what `sortie_h` means in one line.
6. **Use it.** Rerun the same site and seed (haynes seed 3), one Scout, one
   full sortie. Recompute the measures from task 1 and plot the same check.
   Look at the plot. Then open the run in Mission Control and watch the
   first hours play.

## Done when

The rerun's track between photo stops shows no loop and no repeated
turn-in-place that the motion model does not require, the numbers that
govern turning are in `sim/settings.py` with sources, and your report mail
gives the before and after measures and the two plots' paths.

## Limits

- No new tests or harnesses. No change whose purpose is a better outcome.
- Do not touch `docs/assumptions.md` or `docs/audit.md` (the `audit`
  worker's). A format change in `docs/handoffs.md` needs a mail first.
- Commit and push `lantern-drive` early. Never merge. Never call `Agent`.
- Commit messages describe the code and name nobody.
