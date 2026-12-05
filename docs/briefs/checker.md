# Brief: checker (worker)

Handle `checker`, branch `lantern-checker`, folder
`C:\Monad-Hackathon-Project\.claude\worktrees\checker`. Base:
`lantern-workflow` at the commit that adds this brief. Mail:
`ops/mailboxes/checker/`. You never edit `sim/`.

## What this is for

Joseph: "you need to fix all open bugs as leader." Each run costs a night
of his machine. Bugs 1 to 22 are fixed or closed and merged into
`lantern-workflow`. Your job is to falsify the fixes not yet checked, then
read the find chain end to end, so the next run is on clean code. A
second worker, `fixer`, fixes what you find.

## How you two work, and when to report

Joseph wants to hear only when the work is done or when someone needs a
decision. So:

- Mail each confirmed bug straight to `fixer`'s inbox: what the Scout
  does, what a real one would do and the source that says so, the code
  (file and function), and the evidence (script and output). `fixer`
  mails you back each fix; re-check it once.
- Mail `leader` only when you need a decision the draft and sources do
  not settle.
- One final `report` mail to `leader` when your list below is done and
  every fix you sent is re-checked. In it: what holds, what was fixed,
  and anything left open with why. Then tell `fixer` the pass is clean.
- Something that changes no sortie and no paper number (a label, a
  non-default setting, a cosmetic order) goes in your final report, not
  to `fixer`.

## Your list, in order

All on `lantern-workflow` head (your branch starts there; merge
`lantern-fixer` as `fixer` pushes).

1. **7f8f2b9**: after a fix inside a search grid, the way back to the
   grid point is a transit, with ordinary readings and the search log
   closed. Fixer's note: the `scheduled` fix mode still drives it as
   search; check whether that mode is used by any batch design.
2. **ff48a57**: a drill begins only if the turn-back rule passes with the
   drill's hour and energy added; stops not tested (fix exposures, the
   600 s batch stop, sampled checks) and why; `find_restored`, and
   whether it can loop between two held finds; with `lost_data_relayed`
   false, the overdue rule and `lane_owner` with two Scouts out.
3. **5427869, Bug 20**: `rule_check` takes a drill's confirmation from
   every sortie; run it on the saved batches and say what changed.
4. **Small, outputs**: 5ffff89 and 2bfecbf (`h_check_with_drive`, the
   rebuild guard, Figure 1a points only, the near-range sighting note).
5. **The find chain end to end**: find, find_update, find_absorbed,
   find_restored, search (start at the grid, fixes inside it, the way
   back), confirm, drill, every abandon. Read it as one Scout and the
   dock would live it, against draft 4.4 and 4.2.
6. **The test-run world pick**, on the final code:
   `data\figures\hunt\test_pick.py` and the checklist in
   `ops\mailboxes\leader\archive\20261203-184525_hunt_fyi.md`. Put the
   pick in your final report. Nothing runs until Joseph says go.

The evidence behind each fix is in `ops\mailboxes\leader\archive\`
(4 Dec, `fix_report` and `hunt_*` mails).

## Hard limits

- **No simulation runs.** Joseph: "you cant start any more runs until my
  explicit go ahead." No `sim.batch`, `sim.live_runs`, `calibrate`, and no
  script that drives a sortie or a replay. Allowed: code, records,
  sources, `python -m sim.rule_check <batch>`, and your own scripts on
  saved records or single function calls.
- The machine can be shut down at any time: mail each finding the moment
  it is confirmed. It is shared with another project: check free RAM
  before a heavy script, and never stop a Python process that is not
  yours.
- `CLAUDE.md` and `ops/PROTOCOL.md` hold. Judge against the draft
  (`docs/sources/area3-navigation-draft.pdf` and its text copy), the
  sources in `docs/SOURCES.md` and `docs/campaign-spec.md`, never against
  a summary or a comment.
- Scripts go in `C:\Monad-Hackathon-Project\data\figures\hunt\`. Never
  call the Agent tool.
