# Lantern handoff

29 Nov 2026, 21:45. One leader's notes for the next: check each claim
against the code, the runs and the sources before relying on it.
`docs/campaign-spec.md` wins over this file.

## Stop: read this first

**Nothing is running and nothing may start without Joseph's word.** He
called an emergency stop at about 21:40: a three-site run started at
21:29 exhausted the machine's memory and locked it up. The run was
killed. Both workers are told to stand down.

**Check the machine before any run, every time.** This box has 15.7 GB of
RAM and a 47.7 GB commit limit, shared with Joseph's other projects and
the Claude app. One site of a camera run needs 2 to 3 GB of commit and
about one core; three sites side by side need three times that. Before
launching anything:

    $o = Get-CimInstance Win32_OperatingSystem
    $o.FreeVirtualMemory / 1MB    # free commit, GB
    $o.FreePhysicalMemory / 1MB   # free RAM, GB

Run one site at a time (`live_runs --serial`) unless free RAM is well
above what the run needs, and say the figures to Joseph first. The last
leader launched the 21:29 run without reading them. Mission Control
(`app.py` on 8070) holds about 2 GB; it is off.

Never stop a Python process that is not Lantern's. Joseph may force-quit
all Python himself; a run that vanishes with no error and no record may
be that (it happened at 17:12 on 29 Nov).

## Where it stands

**3 Dec, 07:09: the overnight batch finished in part** on the
open-points fix (`71f9298`), 22:09 to 07:09, two runs side by side, with
an 08:45 cutoff because the machine shuts down at 09:00. Log:
`data/campaigns/overnight.log`. Done: 79 m on all six worlds
(`paper-haynes`, `paper-s89_134e`, `paper-s89_014e`) and 358 m on
haynes and s89_134e. Skipped by the cutoff: 358 m on s89_014e and the
map test (`paper-d`, Figure 1b). Rerunning the launcher's calls
finishes them; finished runs are skipped. Run codes: at haynes
`44f849e3` is 79 m and `fcb91d5c` 358 m; at s89_134e `ee2f3651` is 79 m
and `b4c475db` 358 m; s89_014e `42e5cbdf` is 79 m.

What it shows, before inspection:
- 34 of 38 sorties docked. The 4 lost are every lost Scout in haynes
  world 2, at both spacings, all `stranded` at one spot about 45 m from
  the dock with charge and time left. One spot for four Scouts points at
  a fault near the dock in that world, not at navigation. Not yet
  explained.
- No finds. One deposit fell in a surveyed area in 10 runs, and it was
  missed, so the second Scout's confirmation is not tested here.
- True position error while surveying (95th percentile), on the four
  worlds with drift at 2.1 percent or less: 2.6 to 4.0 m at 79 m, 3.7 to
  9.5 m at 358 m. On the two worlds with drift at 2.75 and 3.85 percent:
  25 to 54 m at 79 m, 55 to 115 m at 358 m.
- The rule check finds 35 broken steps in about 147,000 and 9 checks
  later than the spacing with no stated reason. 9 sorties pass 22 h, the
  worst by 3.8 h.

Everything is merged on `lantern-workflow` at `f480d85`
(`C:\Monad-Hackathon-Project`), pushed. `main` takes nothing without
Joseph's word. Workers `drive` and `audit` have folders in
`.claude\worktrees\` and branches `lantern-drive` (`32f4c26`) and
`lantern-audit`; both are merged.

**No paper number is final.** The batch above waits on Joseph's
inspection and on the haynes world 2 stranding.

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
| `drive-believed4` | `418a5d5` | 12 sorties home. No odd-looking driving, but the rule check finds 138 keep-out crossings, 18 curved steps over the slope limit, 9 photos off their point. Joseph inspected this one and saw a Scout cross red ground. |
| `drive-believed5` | `5316a9e` | 12 sorties home. Rule check clean except 58 turning steps over the slope limit (median 1 percent, worst 15). One Scout shuttled between two spots for 31 minutes (haynes S1-01). |
| `smoke-cam3` | `0d2989a` | haynes, drift drawn at 2.75 percent. A find, a confirmation and a drill; 3 of 6 sorties lose position. Older code. |
| `drive-believed6` | `32f4c26` | killed at the start. No record. |

Inspection material (plots, event lists, a one-page guide) is in
`data\figures\drive\inspect\`; it points at `drive-believed5`.

## What 29 Nov changed, and what is proven

Each line: the change, then whether a full run has shown it.

- A curved step is judged on the arc driven, sampled every degree of turn
  (`DriveModel.turn_sample_deg`). Arc: in `drive-believed5`. One-degree
  sampling: replays only.
- The step check tests everything the route planner closes, keep-outs
  included. In `drive-believed5`: no keep-out breaks. It also created dead
  ends the planner could not see (the shuttle).
- A planning cell takes the worst orbital slope sample it overlaps. In
  `drive-believed5`.
- A photo point the Scout gives up gets no exposure. In `drive-believed5`.
- The back-and-forth guard closes the cell the route leads into; a goal is
  given up after 3 guard firings (`cam_rocking_max`, assumed) or one full
  turn in place with no route. Partial runs only.
- An arc must end nearer the aim. Replays only.
- A position check closes only passed waypoints of its own leg. In
  `drive-believed4` and `5`.
- Finds and confirmations are scored over the 5 m reading footprint. Shown
  by rescoring old records.
- The record gained: the turn-back forecast, lidar slope cells split into
  no heading / some headings, photo points reached and skipped, `past_due`
  and `fix_at_m` on each check. `docs/handoffs.md` is current.
- **Tried and taken out:** counting fix spacing to where the fix is taken
  (`e02e5d0`, undone by `32f4c26`). It made nearly every check late and
  Scouts ran checks back to back past 22 h. That rule was the last
  leader's ruling and it was wrong.

Pattern to know: five rounds of fix-then-rerun on 29 Nov, and three of the
new faults were caused by the fixes. Do not start a sixth without Joseph.

## The rule check

`python -m sim.rule_check <batch>` tests every recorded step against the
driving rules (about 10 s to a minute per batch, reads records only).
`docs/batch-plan.md` says the paper batch must pass it before any number
is used. It cannot judge lidar slope cells crossable at some headings, or
retrace steps. The 22 h figure is the brief's sortie length (p. 6), a
plan value, so it is reported as a forecast miss, not a broken rule.

## Findings so far (provisional; `docs/paper-findings.md`, 11 to 20)

- A Scout more than about 5 m off loses its landmarks: it aims its photo
  stops from its belief.
- Dock registration error decides whether a site stays under that 5 m.
- The draft's Table 1 spacing rule ignores that limit and is circular.
- At 79 m spacing about half of all driving is position checks, and more
  than half the checks come later than the spacing asks.
- At a drawn drift of 2.75 percent, haynes loses position on 3 of 6
  sorties after one 240 m stretch with no landmark. The draft plans on
  2 percent and tests 1 to 4, so the stored bound understates above 2.
- At a planned check the filter is given the planned landmark alone, and
  no minimum of rim points applies. Both follow ShadowNav 2024 and stay.
- The Scout's forecast of its trip home misses by -3.0 to +0.24 h; one
  sortie in 12 passes 22 h.
- On ShadowNav's own metric Lantern detects about half as much front rim
  to 15 m and about a quarter beyond. State it as a limit.
- On ShadowNav's three traverses Lantern ends 3.3 to 5.9 m off against 1.7
  to 3.8 m. Unexplained.

## What the next leader owes Joseph

1. A plain answer to his question: is the sim good enough to use for the
   paper? The last leader's view, unproven: close, but there is no clean
   run of the current code, and the day's pattern says expect another
   fault. A narrower claim may be the honest route: report the navigation
   results with the rule check's compliance numbers stated, on one frozen
   code version.
2. Before any run: the memory figures, at most two runs side by side,
   and his go. First run: the smoke test again (`smoke-paper2`) on the
   open-points fix (2 Dec, `docs/paper-findings.md` top list), waiting on
   his go. `smoke-paper` ran before the fix: it worked end to end, and
   showed the rule that the fix replaces.
3. The batch is chosen: "The chosen batch" in `docs/batch-plan.md`
   (approved 1 Dec), about 70 Scout-sorties, about 13 h with two runs
   side by side. It runs straight through overnight, all four steps
   ("id go as much as you can overnight", 1 Dec), with everything but
   Claude closed. Then the rule check and the event lists, then report
   and wait: "once its done dont do anything more just report back and
   wait."
4. Then his inspection.

## How Joseph wants to be worked with

- Short reports. What works, what does not, the ask, in the first lines.
- No arbitrary decisions brought to him; settle from the draft and the
  sources. But machine load, long runs and anything that touches his other
  work are his to decide.
- He found the day's first real fault himself in one minute of watching a
  sortie. Watch a sortie play before telling him one is ready; plots and
  event lists missed it.
- He is tired of this project draining his time. Do not start work he has
  not asked for.

## Open, not Joseph's

- The 6 m confirm limit waits on area 1's deposit size and footprint
  (draft items 4 and 14).
- Assumed with labelled cases set up, none run: deposit size and shape,
  crater size range, every lidar number, map error, dock registration
  range, site screening thresholds. `docs/audit.md` ranks them.
- Rocks are off; the draft's item 23 asks for them on.
- `live_runs` pins drift at 2.0 percent; `sim.batch` draws 1 to 4.

## Running things

- **One sim at a time on this machine, after checking memory** (above).
  Check for running sims:
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ? CommandLine -match 'live_runs|calibrate|sim.batch'`.
  Stop a run with `taskkill /PID <pid> /T /F`.
- Test sortie: `python -m sim.live_runs --sites haynes --scouts 1 --sorties 1
  --batch-id <name> --serial --progress 500`. Several overrides go in one
  `--set a=1 b=2`.
- Mission Control: `python app.py --no-open --port 8070`, then
  http://127.0.0.1:8070/ (IPv4 only). About 2 GB. A new camera run's
  ground: `python web/build_assets.py --run-ground <batch>/<run>`, then
  `python -c "import app; app.sync_runs(None)"`.
- Workers: `ops/PROTOCOL.md`. Briefs in `docs/briefs/`. Worker sessions:
  drive `local_a2ea0135-3edf-4a1c-b36a-2a33ce17827a`, audit
  `local_1fc08276-f0b7-49a3-ba5c-8e388c7d9865`. Mail archive:
  `ops/mailboxes/leader/archive/`. Worker figures in `data/figures/drive/`
  and `data/figures/audit/`.
