# Brief: fix (worker)

Handle `fix`, branch `lantern-fix`, folder
`C:\Monad-Hackathon-Project\.claude\worktrees\fix`. Base: `lantern-workflow`
at the commit that adds this brief. Mail: `ops/mailboxes/fix/`.

## What this is for

Joseph: "you need to fix all open bugs as leader. you can have one worker
fix and one see if theres more." Each run costs a night of his machine, so
the next run must be on code with every known bug fixed. You fix. A second
worker, `hunt`, looks for more; the leader sends you each bug it confirms.

## Hard limits

- **No simulation runs.** Joseph: "you cant start any more runs until my
  explicit go ahead." No `sim.batch`, `sim.live_runs`, `calibrate`, and no
  script that drives a sortie or a replay. Allowed: reading code and
  records, `python -m sim.rule_check <batch>`, and small scripts that call
  one function on values taken from a record. If a fix cannot be checked
  without a run, say so in your report; the leader asks Joseph.
- The machine shuts down around 09:00 on 3 Dec. Commit and push as you go.
  Another project shares the machine: check free RAM before any heavy
  script, and never stop a Python process that is not yours.
- `CLAUDE.md` and `ops/PROTOCOL.md` hold. Realism, not outcomes: a fix is
  right when it makes the Scout do what the real one would, not when it
  improves a number. Push `lantern-fix` only; the leader merges.

## The runs to work from

Data stays in the main checkout, not in your folder: read runs from
`C:\Monad-Hackathon-Project\data\campaigns\`.

`data/campaigns/paper-haynes`, `paper-s89_134e`, `paper-s89_014e`
(last night, code `71f9298`). `ops/HANDOFF.md`, "Where it stands", maps run
codes to check spacing and lists what they show. Each run folder has
`record.json` (events, sorties, corridor, dock), `poses.npz` (columns in
`sim/campaign.py` `POSE_COLS`) and `steps.npz`.

## Bug 1: the Scout counts the dock as already reached (cause found)

`sim/campaign_camera.py` `CameraSortie._passed_by_survey` counts a waypoint
as passed when the Scout's believed position is beyond it along the
stretch, however far to the side. Mid-route the next waypoint pulls the
Scout back. On the way home the last corridor waypoint is the dock end, and
nothing follows it. When a position check falls on that last stretch, the
half survey can end up to 45 m to the side; the dock waypoint counts as
passed, and `_can_home` (dock within `bound` + `dock_sight_m`, 25 m)
strands the Scout.

Evidence: 9 of 38 sorties had the dock waypoint skipped as
`passed_by_fix`. Four ended about 45 m out and were lost (haynes world 2,
runs `w00002-44f849e3` S1-01 and S2-01, `w00002-fcb91d5c` S1-02 and S2-02,
all at a 13.3 m crater about 46 m south of the dock). Five ended 12 to 24 m
out and docked (`paper-haynes/w00001-fcb91d5c` S2-01, and all four sorties
of `paper-s89_134e/w00004-ee2f3651`). The navigation was fine: about 2 m
error at the end.

Fix the class, not the instance: list every waypoint that ends a route with
nothing after it to pull the Scout back (the dock end of the return, and
check the others: a search's end, a drill site, the floor entry, a lane's
end), decide each, and change them together. Then show, from the records,
which of the 9 sorties would now drive to the dock.

## Bug 2: the rule check's broken steps

`python -m sim.rule_check data/campaigns/<batch>` on the three batches
lists, in about 147,000 steps: 5 keep-out crossings, 21 steps ending in a
back-and-forth cell, 8 unsettled lidar no-go starts, 1 curved step over the
slope limit, and 9 position checks later than the spacing with no stated
reason. Each line names its worst case. For each kind find the cause: a
sim fault (fix it), or a fault in the rule check itself (say so, fix it if
it is plain).

## Later bugs

From the leader, one mail each. Same rules.

## Report

One `report` mail to `leader` per bug fixed, with `ops/PROTOCOL.md`'s
headings, as soon as it is done. Not a batch at the end.
