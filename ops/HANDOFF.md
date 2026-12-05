# Lantern handoff

3 Dec 2026, 18:50. One leader's notes for the next: check each claim
against the code, the runs and the sources before relying on it.
`docs/campaign-spec.md` wins over this file.

## Read this first

**No run may start without Joseph's explicit go.** His words on 3 Dec:
"you cant start any more runs until my explicit go ahead". That covers
`sim.batch`, `sim.live_runs`, `sim.calibrate`, replays that drive a
sortie, and render jobs. Reading records, `python -m sim.rule_check`, and
calling one planner or fit function on values from a record are fine.

**Check the machine before any run, every time.** 15.7 GB of RAM, shared
with Joseph's other projects (MEWracle runs jobs of up to 3.5 GB). A
camera run needs about 1.4 GB; two side by side is the most. Read
`(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB` and say
the figure to Joseph first. Never stop a Python process that is not
Lantern's.

## Where it stands

4 Dec, 21:30. `lantern-workflow` at `1028a56`, pushed. `main` takes
nothing without Joseph's word.

**Every known bug is fixed and merged.** 22 bugs over 3 and 4 Dec, plus
follow-ups. Each fix was checked against saved records and stub calls by
a second worker. No sortie has been driven on the fixed code. Reports
and evidence: `ops/mailboxes/leader/archive/` (3 and 4 Dec).

The overnight batch of 2-3 Dec ran on pre-fix code (`71f9298`). None of
its numbers can go in the paper. The next batch needs new batch ids:
`sim.batch` resumes by the settings key, so the old folders would skip
every run. `data/campaigns/rebuilt-paper-*` hold that batch's outputs
rebuilt by spacing (`python -m sim.rebuild`), for reference only.

Rules removed on 4 Dec because the paper does not propose them: a fix
before a drill or a search (now only under `check_policy` 'before_work';
the paper runs use 'fixed'), and a find moving to a stronger reading (a
find stays where it was first logged).

Stated limits, not modelled: crater sightings seen from under 8 m read
about 0.95 of true size (the lit edge lies inside the crest); driving
frames with no true crater in view are not rendered.

Open, small:
- The search-radius rule check flags 32 grid readings 1-5 m outside the
  circle in pre-fix runs; cause unconfirmed. Watch for it in the test run.
- Under 'before_work' the camera Scout takes no fix before a find. Unused
  by the paper runs; not built.
- Mission Control's drawing of the new events (find_absorbed, drill
  target, dropped searches) has not been looked at in a browser: no
  record holds them until a run.

**Next: the test run, on Joseph's go.** s89_134e seed 32, 2 Scouts x 3
sorties, about 1.2-1.7 h (seed 40 navigates better, about 2.2-2.5 h).
Command and checklist: `leader/archive/20261203-184525_hunt_fyi.md`.
Check free RAM first. Then watch a sortie play in Mission Control and
read its records step by step before any overnight batch.

### Joseph's decisions on 3 Dec

- Driving frames with no true crater in view stay unrendered: rendering
  them would add 82% to run time, and they move neither pathfinding (lidar)
  nor the position estimate (preplanned mode). State it in the paper as a
  limit: false crater sightings from those frames are not modelled.
- A test run of about 1.5 h comes before any overnight batch, and hunt
  reads its records step by step. Agreed in principle; it still needs his
  go when the code is ready. Hunt's design:
  `ops/mailboxes/leader/archive/20261203-184525_hunt_fyi.md`.
- Not answered: automatic stop switches in the overnight launcher (stop
  the batch when a run fails the rule check, strands a Scout, or turns in
  place for hours), so a new bug costs one run, not a night.

## For the paper

- The traverse gap against ShadowNav (Lantern 5.93 / 5.48 / 3.31 m against
  C23 Table 2's 3.84 / 1.75 / 1.68 on T1 / T2 / T3) is mostly the assumed
  2 m per axis orbital map error: with an exact map Lantern reads 4.31 /
  2.83 / 2.37. No source gives a crater-position error. State it beside
  the comparison. (`drive-crater-flood`, 100 seeds; hunt's
  `leader/archive/20261203-174203_hunt_fyi.md`.)
- Rim detection beyond 15 m is a quarter of A24's. Likely cause: Lantern
  renders 640 px wide against A24's 5120 px rig, and the lamp's shadow
  gets thinner than the detector's 3 px probe. Fix checks look from about
  10 m and lose little. Settling it needs a render job (Joseph's go).
- The driving-frame limit above.
- From the pre-fix batch, indicative only: survey error (95th
  percentile) 2.6 to 4.0 m at 79 m with drift at or under 2.1%, and 25 to
  54 m with drift at 2.75 to 3.85%. Bugs 5 and 12 change navigation, so
  re-measure.
- `docs/paper-findings.md` does not yet carry today's bugs; update its
  status lines when the fixed code has a clean run.

## Workers

`fixer` (branch `lantern-fixer`) and `checker` (branch `lantern-checker`)
are idle with nothing queued; briefs in `docs/briefs/`. The older `fix`,
`fix2` and `hunt` sessions are archived; their branches are merged.

## What the sim is for

Lantern tests whether ShadowNav closes a full PROSPECT sortie, and a
campaign of them, at real candidate sites. ShadowNav 2024 tested about 1 km
with two or three landmarks, on simulated images and on real night images
at Cinder Lakes. Lantern's images are simulated too; its contribution is
scale and operations. Outputs: the draft's Figure 1a and 1b, the time a fix
costs, whether a second Scout confirms a find, the fleet and site tables,
and the result against dock registration error. Figure 1 and the tables
are due 15 Jan 2027, the site and video 10 Feb, the proposal 24 Feb.

## How Joseph wants to be worked with

- Very short replies. He asks for a TLDR when a reply runs long; three
  lines beats three sections. Plain words, no internal names.
- Answer the question he asked, first.
- No arbitrary decisions brought to him; settle from the draft and the
  sources. Machine load, run length and his other work are his.
- Runs are expensive to him: a night of his machine. Find bugs from
  records and code before asking for a run.
- He found faults himself by watching a sortie. Watch one play before
  telling him a run is ready.
- He is tired of this project draining his time. Do not start work he
  has not asked for.

## Open, not Joseph's

- The 6 m confirm limit waits on area 1's deposit size and footprint
  (draft items 4 and 14).
- Assumed, with no source: deposit size and shape, crater size range,
  every lidar number, the 2 m map error, dock registration range, site
  screening thresholds, the 3 h launch stagger. `docs/audit.md` ranks
  them.
- Rocks are off; the draft's item 23 asks for them on.
