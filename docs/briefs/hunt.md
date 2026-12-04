# Brief: hunt (worker)

Handle `hunt`, branch `lantern-hunt`, folder
`C:\Monad-Hackathon-Project\.claude\worktrees\hunt`. Base:
`lantern-workflow` at the commit that adds this brief. Mail:
`ops/mailboxes/hunt/`.

## What this is for

Joseph: "you need to fix all open bugs as leader. you can have one worker
fix and one see if theres more." Each run costs a night of his machine. Your
job is to find the bugs still in the sim before the next run, so they are
fixed first. Another worker, `fix`, fixes; you do not edit `sim/`.

Your target is a claim to falsify: **"Last night's 10 runs show each Scout
doing what the real one would do under the paper's workflow."** Find where
that is false.

## Hard limits

- **No simulation runs.** Joseph: "you cant start any more runs until my
  explicit go ahead." No `sim.batch`, `sim.live_runs`, `calibrate`, and no
  script that drives a sortie or a replay. Allowed: reading code, records
  and sources; `python -m sim.rule_check <batch>`; your own analysis scripts
  on saved records.
- The machine shuts down around 09:00 on 3 Dec. Mail each bug the moment it
  is confirmed, so shutdown loses nothing. Another project shares the
  machine: check free RAM before a heavy script, and never stop a Python
  process that is not yours.
- `CLAUDE.md` and `ops/PROTOCOL.md` hold. Judge against the paper's draft
  (`docs/sources/area3-navigation-draft.pdf` and its text copy), the
  sources in `docs/SOURCES.md`, and `docs/campaign-spec.md`, never against
  a summary or a comment.

## The runs

Data stays in the main checkout, not in your folder: read runs from
`C:\Monad-Hackathon-Project\data\campaigns\`.

`data/campaigns/paper-haynes`, `paper-s89_134e`, `paper-s89_014e`
(code `71f9298`). `ops/HANDOFF.md`, "Where it stands", maps run codes to
check spacing. Each run folder: `record.json` (events, sorties, corridor,
dock, finds, truth, summary), `poses.npz` (columns in `sim/campaign.py`
`POSE_COLS`), `steps.npz`. Each batch: `summary.csv`, `by_sortie.csv`,
`report.md`. The event formats are in `docs/handoffs.md`.

## Already known, do not re-report

- The Scout counts the dock as already reached after a check near it
  (`_passed_by_survey`); 4 Scouts lost at haynes world 2. `fix` has it.
- The rule check's broken steps (keep-out, back-and-forth, lidar, slope,
  late checks). `fix` has them.

## Where to look first (suspects, not yet confirmed)

1. Map refinement: craters added are nearly all `added_misplaced` (13 of
   13 in `paper-s89_134e/w00004-ee2f3651`, 2 of 2, 3 of 4, 1 of 1
   elsewhere). A fault, or a measure that counts wrong?
2. No finds: deposits fell in a surveyed area once in 10 runs. Where are
   deposits placed, and is that what the spec and draft intend?
3. `paper-s89_134e/w00004-ee2f3651` skipped 874 waypoints.
4. `paper-haynes/w00001-fcb91d5c` (358 m, drift 3.85 percent): wrong match
   rate 0.89, position error up to 115 m, yet all 4 sorties docked. Is
   docking judged right when the Scout is badly off?
5. Return forecasts: 9 sorties pass 22 h, the worst by 3.8 h, and the
   return driven misses its forecast by up to +3.55 h.
6. Anything else you see. Watch for a Scout doing something a real one
   would not: driving back and forth, stopping for no reason, checking
   position right after a check, ignoring its own plan.

## How to report

One `report` mail to `leader` per confirmed bug, as soon as it is
confirmed. Each says: what the Scout did (run, sortie, time), what the real
one would do and the source that says so, the code that causes it
(file and function), how many sorties it touches, and whether it changes a
paper number. A suspect you cleared gets one line in an `fyi` mail, so no
one checks it again. Scripts and plots go in
`C:\Monad-Hackathon-Project\data\figures\hunt\` (git-ignored, shared, kept
across shutdown); name the files in your mails.
