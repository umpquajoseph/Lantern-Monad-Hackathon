# Brief: the landmark loop, and Scouts stuck on dense ground (handle `routefix`)

Branch `lantern-routefix`, folder `.claude/worktrees/routefix`. Mail to `leader`.

Joseph's words: "put verification on top priority for it, it needs to see
its fixes work on a basic sortie test that otherwise fails and sees their
path and stuff."

## Why

The paper batch `paper1` (108 one-Scout camera sorties) finished, but its
results cannot go in the paper until two things are settled. The batch is
rerun once they are.

## Task 1: the landmark loop (a confirmed planning fault; fix it)

After a half-circle fix the Scout drives back to where it left its route.
That leg counts toward the next fix, so at 80 m spacing the route resumes
with 63 to 78 m already used. No landmark lies ahead within what is left,
and the chooser takes the nearest landmark other than the last one, which
is behind the Scout. It then alternates between two landmarks without
progress. In `paper1-w1-c106-d1-n1-f80-on-r0` it does so nine times
(fixes 22 to 38, landmarks 690 and 549), and earlier between 397 and 66.
Diagnosis: `ops/mailboxes/leader/archive/20261217-003904_fixbias_report.md`.

Joseph approved fixing it so the Scout takes its next landmark ahead on
its route. Find the right rule (it must still fix on time where a
landmark ahead exists, and must not strand a Scout where none does),
change `docs/spec.md` step 4 in the same commit, and tell the leader the
wording.

Do not change which craters qualify as landmarks. Shallow craters giving
poor fixes is real behaviour and stays as it is.

## Task 2: Scouts stuck on dense ground (unexplained; diagnose first)

Eight sorties ended `stuck`, seven on the densest ground (1,540 craters
per km2): `paper1-w1-c1540-d3-n1-f80-on-r0`, `w1-c1540-d3-n1-f348`,
`w1-c1540-d4-n1-f108`, `w2-c336-d4-n1-f80`, `w2-c1540-d2-n1-f108`,
`w2-c1540-d4-n1-f80`, `w3-c1540-d2-n1-f80`, `w3-c1540-d3-n1-f348`
(all `paper1-...-on-r0`). Find what `stuck` means in the code, where each
Scout stopped and why. Say whether it is a planning fault or a real
effect of crowded ground (a Scout that has lost its position on ground
with no way through is real). Fix it only if it is a fault.

## Verification comes first

For each fix, in this order:

1. **Reproduce.** Run the failing sortie on the unchanged code with the
   command below and confirm it fails the same way. Open its path picture
   (`data/runs/<run>/look/S1-01_path.png`, downscaled) and its
   `S1-01_path.txt`. Write `Reproduced` or `NOT reproduced`.
2. **Fix.**
3. **Rerun the same command** on the fixed code. Open the new path
   picture and compare: the loop is gone, or the Scout is no longer
   stuck. Give the numbers side by side (largest position error, fixes
   per landmark, distance driven, outcome).
4. **Check nothing else broke**: one sortie that was fine before
   (`--set fix_spacing_m=348`, seed 1, ground c336, drift 0.01) still
   gets home with every rule passing.

A fix without steps 1 and 3 seen by you is not done. An exit code or a
count is not a look.

    python -u -m sim.campaign --id routefix-<tag> --nav camera --ground dev-s89_134e-w0000<seed>-c<density> --seed <seed> --scouts 1 --sorties 1 --set fix_spacing_m=<spacing> --set true_drift_frac=<drift as a fraction>

Loop case: seed 1, density 106, spacing 80, drift 0.01.

## Limits

- Name runs `routefix-*`. Never write under `data/runs/paper1-*` or
  `data/runs/batches/`.
- At most two camera sorties at a time (16 GB machine).
- Realism, not outcomes (CLAUDE.md): a change is right when it makes the
  sim more faithful, never because results improve.
- No subagents. Push only `lantern-routefix`. Follow `ops/PROTOCOL.md`.

## Done

One `report` mail to `leader` with the before and after for each task and
the paths of the pictures you compared. Questions go in one `question`
mail.
