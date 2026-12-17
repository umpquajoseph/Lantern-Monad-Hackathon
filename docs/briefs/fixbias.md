# Brief: fixes that make the position worse (handle `fixbias`)

Branch `lantern-fixbias`, folder `.claude/worktrees/fixbias`. Mail to `leader`.

## What was seen

Run `paper1-w1-c106-d1-n1-f80-on-r0` (camera, world seed 1, 106 craters
per km2, true drift 1%, fix spacing 80 m). The Scout gets home, but its
position error climbs from 1 m to 34 m mid-sortie and later recovers.

From t = 14,500 s to 23,700 s it takes nine half-circle fixes in a row,
alternating between two landmarks (map ids 690 and 549). Every one ends
`fixed` with all 5 or 6 images used. After each, the believed position is
further east of the true one: 1, 3, 6, 8, 13, 17, 22, 25, 30 m. Drift
between fixes is about 1 m, so the fixes themselves add the error. The
filter's 95% bound stays near 9 m throughout. The two landmarks' mapped
centres are within 1.0 m and 3.2 m of true craters. By the sixth fix the
Scout truly passes 5 m from the mapped centre of an 8.8 m crater while
believing it is 14 m away, and the fix still reports `fixed`.

The same ground at 108 m spacing (`paper1-w1-c106-d1-n1-f108-on-r0`) stays
under 9 m. `paper1-w1-c106-d2-n1-f80-on-r0` shows the same climb at 80 m.

## The task

Find why a half-circle fix taken from a good position (error 1 to 3 m,
true stand-off 13 to 16 m) moves the belief the wrong way, and why the
error ratchets in one direction. Decide which it is:

1. a fault in Lantern (the fix images, rim detection, the filter update,
   how the half circle is driven or planned), or
2. behaviour ShadowNav would also show (read A24 and C23 in
   `docs/sources/` for what they report; cite section and figure).

Open the fix frames (`data/runs/<run>/frames/S1-01/`, the `fix_image`
events' `true`, `before`, `after`, `matched`) and look at what the filter
matched. An exit code or a count is not a look.

If it is a fault, fix the class, not this run, and show one sortie before
and after with the same command. If it is real behaviour, say so with the
evidence; change nothing to make results better (CLAUDE.md, "Realism, not
outcomes").

Also say why the Scout shuttles between the same two landmarks nine times
at 80 m, and whether that is the spec's workflow or a planning fault. Do
not fix that unless it is the cause.

## Limits

- The paper batch `paper1` is running now, two sorties at a time. Read its
  runs; never write under `data/runs/paper1-*` or `data/runs/batches/`.
  Name your runs `fixbias-*`.
- Run at most one camera sortie at a time (16 GB machine).
- Command for one sortie:
  `python -u -m sim.campaign --id fixbias-<tag> --nav camera --ground dev-s89_134e-w00001-c106 --seed 1 --scouts 1 --sorties 1 --set fix_spacing_m=80 --set true_drift_frac=0.01`
- No subagents. Push only `lantern-fixbias`. Follow `ops/PROTOCOL.md`.

## Done

One `report` mail to `leader`: the cause with the frames or numbers that
show it, fault or real, what changed (if anything), and the before/after
sortie. If the cause is not found within the night, mail what was ruled
out and stop.
