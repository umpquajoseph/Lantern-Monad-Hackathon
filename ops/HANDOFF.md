# Lantern handoff

6 Dec 2026. One leader's notes for the next: check each claim against the
code, the runs and the sources before relying on it.
`docs/campaign-spec.md` wins over this file.

## Rules first

- **No run starts without Joseph's explicit go.** That covers `sim.batch`,
  `sim.live_runs`, `sim.calibrate`, replays that drive a sortie, and render
  jobs. Reading records, `python -m sim.rule_check`, and calling one
  function on saved values are fine.
- **Check free RAM before any run** and say the figure to Joseph:
  `(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB`.
  15.7 GB total, shared with his other projects. A camera run needs about
  1.4 GB; two at once is the most. Never stop a Python process that is not
  Lantern's. 5.2 GB was free on 6 Dec.
- `main` takes nothing without his word. Work on `lantern-workflow`.

## Where it stands

- `lantern-workflow` at the spec commit of 6 Dec, pushed.
- **The workflow is agreed and recorded** in the spec, section "The
  workflow (approved in chat on 5 Dec 2026)". Read it before anything
  else. In short: preplanned half-circle fixes by distance, no stops,
  lidar for hazards, camera always on in principle but rendered only when
  a crater is in view; then map, discover, corroborate with a second
  Scout, drill only confirmed finds.
- **Fix exposures no longer stop the Scout** (`fix_exposure_stop_s` 60 to
  0). Basis: a lamp-lit exposure of ground 20 m out needs about 0.04 s,
  under 1 px of blur at 15 cm/s. The setting's comment gives the inputs.
- Every known bug is fixed and merged (22 over 3 and 4 Dec). **No sortie
  has been driven on the fixed code.** The 2-3 Dec batch ran on pre-fix
  code; none of its numbers can go in the paper.

## Next, in order

1. **Test run, on Joseph's go.** Site s89_134e, seed 32, 2 Scouts x 3
   sorties, planned at 1.2-1.7 h before the stops came off. Command and
   checklist: `ops/mailboxes/leader/archive/20261203-184525_hunt_fyi.md`.
   Use a new batch id: `sim.batch` resumes by settings key.
2. **Watch a sortie play in Mission Control** and read its records step by
   step before saying anything is ready. Joseph has found faults this way.
   Watch for: search readings 1-5 m outside the search circle (seen in
   pre-fix runs, cause unconfirmed), and how Mission Control draws the
   newer events (absorbed finds, drill targets, dropped searches), never
   yet seen in a browser.
3. **Overnight batch** for the paper, on his go. Figure 1 and the tables
   are due 15 Jan 2027, the site and video 10 Feb, the proposal 24 Feb.
   Unanswered: whether the launcher should stop itself when a run fails
   the rule check, strands a Scout or spins for hours.

## For the paper (the team rewrites area 3; we supply facts)

- The draft (`docs/sources/area3-navigation-draft.pdf`, 16 Nov) predates
  the workflow and is wrong in places:
  - Item 11 (does a fix need a stop) is answered: no, by the exposure
    estimate.
  - Sec. 4.6 says Lantern is not a source of figures; the spec overrides
    that.
  - Sec. 4.7 credits real night images to [2]; they are in [8].
- [2] is Cauligi 2023 (the first ShadowNav paper: Blender images only).
  [8] is Atha 2024 (the follow-up: Cinder Lakes night field test, the
  half-circle result, flight-computer timing). The draft barely uses [8];
  Lantern's fix settings rely on it.
- Neither paper drives a rover. Their "drives" are fixed camera paths with
  drift added as a formula. Lantern's contribution is full sorties and
  campaigns.
- Lantern's traverse errors sit above ShadowNav's mostly because of the
  assumed 2 m map error; with an exact map they come close. State it
  beside the comparison.
- Stated limits: false crater sightings from unrendered frames are not
  modelled; the camera is not used for hazards (compute); rim detection
  beyond 15 m is a quarter of Atha's, likely from rendering 640 px wide
  against their 5120 (settling it needs a render job).
- `docs/paper-findings.md` needs its status lines updated after a clean
  run on the fixed code.

## Open, not Joseph's

- The 6 m confirm limit waits on area 1's deposit size and sensor
  footprint (draft items 4 and 14).
- Assumed with no source: deposit size and shape, crater size range,
  every lidar number, the 2 m map error, dock registration range, site
  screening thresholds, the 3 h launch stagger, the camera's aperture and
  pixel size. `docs/audit.md` ranks them.
- Rocks are off; the draft's item 23 asks for them on.

## Workers

`fixer` (`lantern-fixer`) and `checker` (`lantern-checker`) are idle with
nothing queued; briefs in `docs/briefs/`. Mail goes through
`ops/PROTOCOL.md`.

## Working with Joseph

- Very short replies; answer his question first, in plain words, no
  internal names. He asks for a TLDR when a reply runs long.
- Verify before answering. Read a source in full before quoting it; he
  has caught answers built from fragments.
- Settle what the draft and sources can settle. Machine time, run length
  and his other work are his calls.
- Runs cost him a night of his machine: find bugs from records and code
  first.
- Do not start work he has not asked for.
