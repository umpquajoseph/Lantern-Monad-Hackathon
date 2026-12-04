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

`lantern-workflow` at `c7c2131` plus this handoff, pushed. `main` takes nothing without
Joseph's word.

On 3 Dec Joseph had one worker fix bugs and one hunt for more ("you need
to fix all open bugs as leader. you can have one worker fix and one see
if theres more"). The hunt found 14; 9 are fixed and merged, 5 are open.
At 18:46 both workers were stopped; see "Workers" below.

**The overnight batch of 2-3 Dec ran on pre-fix code (`71f9298`). None of
its numbers can go in the paper.** Its folders `paper-haynes`,
`paper-s89_134e`, `paper-s89_014e` stay as the evidence the bugs were
found in. The next batch must use new batch ids: `sim.batch` resumes by
the settings key, which the code changes do not alter, so rerunning into
the old folders would skip every run as already done.

### The 14 bugs

Evidence for each is in `ops/mailboxes/leader/archive/` (hunt's report,
then fix's report).

| # | bug | state |
|---|---|---|
| 1 | A position check near the dock made the Scout count the dock as reached; 4 Scouts stranded 45 m out (haynes world 2), 5 more docked only by luck | fixed `d880821` |
| 2 | Rule check: 35 of its 44 breaks were rule-check faults (hunt re-checked: holds); 9 unsettled. Records gain `retrace` and `pingpong` keys | fixed `2f672de` |
| 3 | Crater sightings read about half size (circle fit treated stereo range error as radial) | fixed `ff24135`, `c77f60b`: sightline fit, median size 1.02 of true |
| 4 | One dock merge added the same crater up to 9 times | fixed `87ac2df` |
| 5 | A failed check survey was re-planned identically; one Scout turned in place 10.8 h. Cause: the route ignored the Scout's own lidar map | fixed `2168803`, `9f3e39f`, `67a6fc4` (hunt re-checked: holds, about 1.5% run time) |
| 6 | The neutron spectrometer read only on lanes (75% of driving unread); deposits and lanes used different regions | fixed `a640206`, with hunt's six find-rule questions settled |
| 7 | A camera Scout takes no fix during a search or before a drill: drills come at an 11-16 m bound against the 10 m limit | fixed `c7c2131`: a fix before a search or drill when the stored bound would pass `drill_limit_m` by the end of the work. Merged; hunt has not checked it |
| 8 | A lost sortie's results reach the dock at its launch time. The brief's relay beacons (p.6) bear on whether they reach it at all | open |
| 9 | A find moves to a stronger reading with no event; Mission Control draws the find and search ring 6-11 m off | open |
| 10 | A confirmed find drilled on a later sortie is aimed at the finder's reading, not `confirm_est` | open |
| 11 | An assigned search the Scout never starts leaves no event; `searches_abandoned` undercounts | open |
| 12 | The camera skipped fix exposures with no true crater in view; the detector makes false rims there | fixed `de6aede` for fix exposures |
| 13 | `fixed_row` is not in summary.csv, so the figures pool 79 m and 358 m runs; nothing pools the three site folders for Figure 1a | open |
| 14 | report.md prints a 300 s check stop (runs use 60 s a photo) and one spacing for mixed folders; `h_check` undefined | open, with 13 |

Every fix was checked against saved records only. No sortie has been
driven on the fixed code. Hunt has not re-checked `c77f60b`, `a640206` or
`c7c2131`.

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

`fix` (branch `lantern-fix`) and `hunt` (branch `lantern-hunt`, never
edits `sim/`) are stopped. Briefs are in `docs/briefs/`; mail follows
`ops/PROTOCOL.md`. Bugs 8, 9, 10, 11 and 13 were never started; their
mails are still in `ops/mailboxes/fix/inbox/`. Hunt sent no final
report; a late one lands in `ops/mailboxes/leader/inbox/`.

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
