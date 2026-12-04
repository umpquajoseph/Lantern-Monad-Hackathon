# Brief: fix2 (worker)

Handle `fix2`, branch `lantern-fix2`, folder
`C:\Monad-Hackathon-Project\.claude\worktrees\fix2`. Base:
`lantern-workflow` at the commit that adds this brief. Mail:
`ops/mailboxes/fix2/`.

## What this is for

Joseph: "you need to fix all open bugs as leader." Each run costs a night
of his machine, so the next run must be on code with every known bug
fixed. `fix` fixes the find chain (Bugs 8 to 11) in `sim/campaign.py`.
You fix the outputs (Bugs 13 and 14) and the sighting gate (Bug 15).
`hunt` checks each fix; it does not edit `sim/`.

## Hard limits

- **No simulation runs.** Joseph: "you cant start any more runs until my
  explicit go ahead." No `sim.batch`, `sim.live_runs`, `calibrate`, and no
  script that drives a sortie or a replay. Allowed: reading code and
  records, `python -m sim.rule_check <batch>`, rebuilding summaries and
  figures from saved records, and small scripts that call one function on
  values taken from a record. If a fix cannot be checked without a run,
  say so in your report; the leader asks Joseph.
- The machine can be shut down at any time. Commit and push as you go.
  Another project shares the machine: check free RAM before any heavy
  script, and never stop a Python process that is not yours.
- `CLAUDE.md` and `ops/PROTOCOL.md` hold. Realism, not outcomes. Push
  `lantern-fix2` only; the leader merges.
- `fix` edits `sim/campaign.py` too (search, `Sortie.run`, `Campaign.run`,
  `_apply`). Keep your edits there to `summary`, `SWEPT` and what writes
  summary.csv, so the merge stays clean. If you must touch more, mail the
  leader first. Both of you may edit `docs/handoffs.md`: keep to your own
  sections.

## The runs to work from

Read runs from `C:\Monad-Hackathon-Project\data\campaigns\`, never from
your folder: `paper-haynes`, `paper-s89_134e`, `paper-s89_014e` (code
`71f9298`, pre-fix). Each run folder has `record.json`, `poses.npz`,
`steps.npz`; each batch `summary.csv`, `by_sortie.csv`, `report.md`.
Never write into these folders.

## Your bugs

One mail each in your inbox, with the evidence path. Order: Bug 15 first
(it changes the sim; outputs do not), then 13 and 14 together.

## Report

One `report` mail to `leader` per bug, with `ops/PROTOCOL.md`'s headings,
as soon as it is done.
