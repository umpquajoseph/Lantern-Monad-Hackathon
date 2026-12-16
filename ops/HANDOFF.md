# Where things stand

Lantern is rebuilt on `lantern-rebuild` against `docs/spec.md`. The workflow
runs end to end on camera navigation, and `sim/rules.py` runs after every
sortie.

**Pathfinding is broken.** Scouts re-drive old ground and fix on the same
landmarks over and over. `python -m sim.pathcheck <run>` measures this and
draws `look/<sortie>_path.png`. Before picture:
`cam-check-c336-n2-f108-on-r0`, both sorties: 34-45% of the ground away
from home re-driven, 53-54 repeat fixes, one landmark used 13 times.
`blind1-f348` and `lanes0-sb` show the same.

The fix rule in `docs/spec.md` step 4 changed: any landmark the route passes
is a fix, and a half-circle detour happens only when none is passed within
the spacing. Joseph's direction: change the workflow until it works, then
bring the paper in line with the sim.

- **Leader** (`lantern-rebuild`, folder `.claude/worktrees/rebuild`):
  merges worker branches, checks every report itself, keeps this note.
- **survey** (`claude/lantern-survey-3f78ff`): fixes the pathfinding. Done
  when pathcheck shows no flags and every rule passes on seed 1 at spacings
  108 and 348, stand-in and camera, with each path picture opened.
- **rimfix** (`claude/lantern-rimfix-cfdb33`): makes rim detection as
  accurate as ShadowNav's. Done when the mean rim-point distance at the
  true position is within 2 m (A24 sec. V-B), the half-survey error table
  is compared with A24 Table 2, and one camera sortie passes pathcheck.

Workers' tasks are in their first prompts; there are no brief files for
them. `lantern-figures` and `lantern-rims` are stopped and not merged.

## Next

1. Merge survey and rimfix once each is checked: a single sortie run, its
   pathcheck read, its path picture looked at.
2. The leader watches a sortie in Mission Control (`python web/serve.py
   8071`, then `run.html?run=<run id>&sortie=S1-01`), then Joseph does.
3. Only on his go: the paper batch (seeds 1-3, the five Table 1 spacings,
   densities 106 / 336 / 1,540 per km², 1 and 3 Scouts, 2 sorties,
   refinement on; refinement off at 108 m only), then `sim/figures.py`.

Test on single sorties until the basics work. The machine has 16 GB of RAM.

## Findings for the paper

- **Camera Scouts get lost, and it is not a bug.** A fix's half circle is
  planned 10 m outside the rim around the believed position. When the
  error points toward the landmark, the true path passes within about 9 m
  of the rim, where a 1.6 m mast sees no near-rim discontinuity (A24 sec.
  V-B; A24 tested 7-13 m, sec. V-C1). The fix then fits wrong points, and
  the error grows. Higher wheel drift makes it more frequent (A24 sec.
  V-C2: divergence risk at 3% and above). Every camera sortie so far was
  lost on its first sortie, at 1.28% and 3.85% slip. "Lost" means over
  20 m from the dock, an assumed value.
- **The filter's 95% bound is overconfident** once it locks onto wrong
  points: it held 5-51% of the time on lost sorties.
- **Fix cost.** With routes through landmarks and Table 1's spacing held,
  fixes take about 59% of a sortie at 80-108 m, and 57-59% at 348-358 m.
- **Table 1 assumes 2% drift.** Draft 4.6 allows 1-4%. At 4% the same
  formula gives about 180 m (10 m limit) and 55 m (5 m limit).
- **Camera texture.** Raised 2.5x to match A24 Table 1's 0-10 m stereo
  (Joseph approved 15 Dec). A fit to A24, not a lunar measurement.

## Kept off

`fix_offset_adds_r95` (wider survey by the 95% bound, capped at A24's 20 m
gate) brought the lost sortie home in one test. It is off: the paper's 10 m
survey is the workflow, and losses with no bug are a finding.
