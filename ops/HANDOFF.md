# Where things stand

Lantern is rebuilt on `lantern-rebuild` against `docs/spec.md`. The paper's
workflow runs end to end on the camera navigation, and `sim/rules.py` runs
after every sortie. No known faults remain.

- **Leader** (`lantern-rebuild`): merges worker branches, keeps this note.
- **rims** (`lantern-rims`, `docs/briefs/rims.md`): camera fidelity, and
  the paper batch.
- **figures** (`lantern-figures`, `docs/briefs/figures.md`): batch sweeps,
  `sim/figures.py`, and the sortie, planner and rule fixes.

## Next

1. Joseph verifies a camera sortie in Mission Control (local:
   `python web/serve.py`, then `run.html?run=<run id>&sortie=S1-01`).
2. On his go, the paper batch (commands in the last `rims` handoff mail):
   seeds 1-3 (slip 3.85, 1.28, 2.75%), the five Table 1 spacings, densities
   106 / 336 / 1,540 per km², 1 and 3 Scouts, 2 sorties, refinement on;
   refinement off at 108 m only. About 12 hours at 3 workers.
3. `sim/figures.py` on both batches: Figure 1a, 1b, section 4.5 numbers.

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
