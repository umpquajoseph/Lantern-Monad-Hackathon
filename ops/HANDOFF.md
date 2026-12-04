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
At 18:46 both workers were told to wrap up and send a final report; see
"Workers" below for what they sent.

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
driven on the fixed code.

### Joseph's decisions on 3 Dec

- Driving frames with no true crater in view stay unrendered: rendering
  them would add 82% to run time, and they move neither pathfinding (lidar)
  nor the position estimate (preplanned mode). State it in the paper as a
  limit: false crater sightings from those frames are not modelled.
- A test run of about 1.5 h comes before any overnight batch, and hunt
  reads its records step by step. Agreed in principle; it still needs his
  go when the code is ready.
- Not answered: automatic stop switches in the overnight launcher (stop
  the batch when a run fails the rule check, strands a Scout, or turns in
  place for hours), so a new bug costs one run, not a night.

## What the next leader owes Joseph

1. Finish bugs 8 to 14 (fix), each re-checked by hunt against its own
   claim before it is merged. Hunt still owes checks of `c77f60b`,
   `a640206` and `c7c2131`.
2. Ask him about the stop switches.
3. The test run, on his go. Design (hunt,
   `leader/archive/20261203-184525_hunt_fyi.md`, holds on `a640206`):
   s89_134e seed 32, 2 Scouts x 3 sorties (a drill needs three rounds:
   find, the other Scout's search, then a drill), about 1.2 to 1.7 h.
   A strong deposit lies on S1-01's lane 2. Re-run hunt's
   `data/figures/hunt/test_pick.py` if the code changes where lanes or
   deposits go. Then hunt reads it with the 11-step checklist in that
   mail, and Joseph watches one sortie in Mission Control.
4. Only then the overnight batch ("The chosen batch",
   `docs/batch-plan.md`), new batch ids, at most two runs side by side.

Why the test run was missed last time: `smoke-paper2` was read for one
thing (late checks), and it ended before any find could be checked.
At least four of the 14 bugs were visible in it.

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

Leader and workers talk by mail (`ops/PROTOCOL.md`). Both sessions are
detached from the leader session, so their turn ends do not reach it; the
leader's inbox wait does. Joseph talks to workers only through the
leader: their own chat replies are one line.

| handle | does | session | branch, folder |
|---|---|---|---|
| fix | fixes bugs, reports each | `local_7a6cd4f7-85f0-457a-8eb8-53991d14bdac` | `lantern-fix`, `.claude\worktrees\fix` |
| hunt | falsifies claims, never edits `sim/`; scripts in `data\figures\hunt\` | `local_9fb7e027-aefb-4a9a-b5eb-68b538dcadc8` | `lantern-hunt`, `.claude\worktrees\hunt` |

Briefs: `docs/briefs/fix.md`, `docs/briefs/hunt.md`. The open bug handoffs
are still in `ops/mailboxes/fix/inbox/`. Retired: `drive` and `audit`
(worktrees still present, branches merged).

Final reports at the stop:

- fix (`leader/archive/20261203-184652_fix_report.md`): Bug 7 done and
  pushed; nothing half-done or uncommitted. Bugs 8, 9, 10, 11 and 13 not
  started; their handoff mails are still in `fix/inbox/`. Bug 7 never
  ran: a search grid longer than about 250 to 450 m passes the drill
  limit midway, which a fix at the start does not cover.
- hunt: no final report when this was written. Its last mail
  (`leader/archive/20261203-184556_hunt_fyi.md`) says the test design
  holds. A late report lands in `leader/inbox/`; read it first.

## What the sim is for

Lantern tests whether ShadowNav closes a full PROSPECT sortie, and a
campaign of them, at real candidate sites. ShadowNav 2024 tested about 1 km
with two or three landmarks, on simulated images and on real night images
at Cinder Lakes. Lantern's images are simulated too; its contribution is
scale and operations. Outputs: the draft's Figure 1a and 1b, the time a fix
costs, whether a second Scout confirms a find, the fleet and site tables,
and the result against dock registration error. Figure 1 and the tables
are due 15 Jan 2027, the site and video 10 Feb, the proposal 24 Feb.

## The runs that exist (`data/campaigns/`)

| batch | code | state |
|---|---|---|
| `paper-haynes`, `paper-s89_134e`, `paper-s89_014e` | `71f9298` | The 2-3 Dec batch: 10 of 12 runs (358 m on s89_014e and `paper-d` cut by the 08:45 shutdown). Pre-fix; evidence only. |
| `smoke-paper2` | `71f9298` | 2 runs, one find, never checked (one sortie per Scout). |
| `smoke-paper` | before `71f9298` | the strict photo-spot rule the open-points fix replaced. |
| `smoke-cam3` | `0d2989a` | the only run with a find, a confirmation and a drill. Older code. |
| `drive-believed4`, `5` | 29 Nov | older driving checks. |

`data/campaigns/overnight.log` is the batch launcher's log. The launcher
was a scratch script (two runs side by side, an 08:45 cutoff on starting
a step); rebuild it from `docs/batch-plan.md`.

## The rule check

`python -m sim.rule_check <batch>` tests every recorded step against the
driving rules (seconds to a minute per batch, reads records only). The
paper batch must pass it before any number is used. On the 2-3 Dec batch
after `2f672de`: 0 broken, 9 unsettled (retrace steps and slope cells
judged by heading, which old records cannot settle). The 22 h sortie
length is a plan value, so passing it is a forecast miss, not a broken
rule.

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

## Running things

- Check for running sims:
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ? CommandLine -match 'live_runs|calibrate|sim.batch'`.
  Stop one with `taskkill /PID <pid> /T /F` (check the launcher shell
  too: on 2 Dec a kill missed the parent `sh`).
- Batch: `python -m sim.batch --batch-id <id> --worlds N --seed0 S --jobs 2
  --no-hand-run --set site=<site> nav=camera ...`; `--sweep a=x,y`.
- Mission Control: `python app.py --no-open --port 8070`, then
  http://localhost:8070/. About 2 GB. A new camera run's ground:
  `python web/build_assets.py --run-ground <batch>/<run>`, then
  `python -c "import app; app.sync_runs(None)"`.
