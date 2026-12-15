# Brief: the paper's sweeps and figures (handle `figures`)

Branch `lantern-figures` (cut from `lantern-rebuild`), folder
`C:\Monad-Hackathon-Project\.claude\worktrees\figures`. Leader: `leader`.
Mail rules: `ops/PROTOCOL.md`. Scope: `docs/spec.md`, section "What Lantern
produces".

## What it is for

The paper needs Figure 1a, Figure 1b and the section 4.5 numbers from
seeded batches. Today the batch runner (`sim/batch.py`) sweeps Scouts, fix
spacing and map refinement, but not crater density, and nothing draws the
figures. Its only spacing comparison used 79.3 m and 44.3 m, and 44.3 m is
not in the paper. Build the path from batch to figure now, on the stand-in
navigation, so the paper runs can start the day the camera is ready.

## What to do

1. **Spacings.** Sweep the spacings of Table 1 in the current draft
   (`docs/paper/build_area3.py`, Table 1): 108 and 98 m (5 m limit) and
   358, 348 and 80 m (10 m limit). Cite the table where they are set.
2. **Crater density.** Make it settable per run and sweepable in the batch.
   Today it is a world draw (`WorldRanges.crater_n_ge10_per_km2`). The
   approved range is 106 to 1,540 per km², 336 central
   (`docs/terrain/position.md` row 4).
3. **Figures.** A script that reads a batch's run records and draws Figure
   1a and Figure 1b and prints the section 4.5 numbers, exactly as
   `docs/spec.md` defines them. Every output from the stand-in is labelled
   "stand-in navigation, not for the paper".
4. **Prove it.** Run a small stand-in batch across the five spacings and
   three densities. Open the figures and look at them.
5. **Fix overhead.** From that batch, report fixes per sortie and the share
   of distance driven in fixes at each spacing. Then explain why 79.3 m and
   44.3 m gave almost the same fix count (105 and 108). The likely cause is
   `schedule_landmarks` in `sim/plan.py`: the next fix falls due the spacing
   minus the drive back from the circle, so at short spacings every landmark
   on the route gets used. Check this against the paper's "distance driven
   since the last fix" and say whether the rule is faithful. Do not change
   the rule; report it.

## Limits

- Realism, not outcomes. Every number cites its source or is marked
  `assumed` in `sim/settings.py`.
- Files: `sim/batch.py`, a new figures script, the crater density setting.
  Do not touch `sim/camera/`. If you change a run-record format, update
  `docs/handoffs.md` in the same commit and mail `leader`.
- No paper runs: no batch on the camera navigation without Joseph's go.

## Your report

The `report` mail of `ops/PROTOCOL.md`. Lead with the fix share at each
spacing and whether the scheduling rule is faithful. Attach the figure
paths. Commit and push `lantern-figures` as you go.
