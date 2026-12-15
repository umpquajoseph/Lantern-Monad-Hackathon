# Brief: are the lost Scouts real? (handle `rims`)

Branch `lantern-rims` (cut from `lantern-camera`), folder
`C:\Monad-Hackathon-Project\.claude\worktrees\rims`. Leader: `leader`.
Mail rules: `ops/PROTOCOL.md`. Scope: `docs/spec.md`.

## What it is for

The paper will say how often Scouts navigating by ShadowNav get lost. Today
the camera filter loses them: in the two-Scout camera campaign
(`dev-camp-camera`) two of three sorties ended 90 m and 37 m off while the
filter's 95% bound said about 10 m. ShadowNav's own worst traverse (Cauligi
et al. 2023, traverse 1, false matches) ended 3.84 ± 2.78 m off. Lantern's
losses are ten to twenty times that. Your job is to say which of these it is,
with evidence:

1. **Our implementation** sees false rims, or matches them, where the
   published method would not (a bug).
2. **Our ground** is unrealistic at the scale the camera sees, so it makes
   false rims real ground would not (a sim artifact).
3. **It is realistic**: the published method on realistic ground loses
   Scouts at this crater density and fix spacing (a finding for the paper).

The camera worker traced the mechanism: A24's update discards each image's
absolute match score, so once the filter locks onto wrong craters it cannot
tell. Augmented MCL was tried behind `CameraModel.filter_recovery` (off) and
was worse. Read its reports in `ops/mailboxes/leader/archive/` and the bench
outputs in `bench/camera/out/` (`rim_study_fp`, `fp_reject_check`,
`filter_map`) before measuring anything again.

## What to do

1. Find where the false rim points come from on the run ground: the fractal
   roughness (`docs/terrain/position.md` row 3, 0.035 m rms), craters under
   7.5 m (not modelled, so not on the map), craters missing from the orbital
   map, the camera texture, the lamp shading, or the stereo step. Show it in
   camera frames you open and look at, with false rims marked.
2. Measure the false rim rate per image at roughness 0, 0.021, 0.035 and
   0.048 m (the approved value and the ends of its bracket), and set it
   against what A24 and C23 report for detection and false matches. Quote
   the page or table.
3. Rerun the `dev-camp-camera` campaign, same seeds, at 0.021 and 0.048 m.
   Say whether the losses follow the roughness.
4. Check our rim detector and filter against A24 and C23 step by step where
   step 1 points. A difference from the papers is a bug to fix.

## Limits

- Realism, not outcomes. A change is right when it makes the camera or the
  ground more faithful to the papers or the Moon, never because Scouts get
  home.
- A bug fix against the papers goes on the main path, with the page cited.
- Do not change the approved terrain values (`docs/terrain/position.md`) or
  the published filter's update rule. Anything of that kind goes behind a
  switch, off, and in a `question` mail to `leader`. Joseph decides.
- Files: `sim/camera/`, `bench/camera/`, and the `CameraModel` dataclass in
  `sim/settings.py`. Mail `leader` for any change elsewhere.
- Long runs go in the background. No paper runs.

## Your report

The `report` mail of `ops/PROTOCOL.md`. Lead with which of 1, 2 or 3 it is,
the evidence in one or two sentences, and the frames or plots that show it.
Commit and push `lantern-rims` as you go.
