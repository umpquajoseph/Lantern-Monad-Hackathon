# Brief: fixer (worker)

Handle `fixer`, branch `lantern-fixer`, folder
`C:\Monad-Hackathon-Project\.claude\worktrees\fixer`. Base:
`lantern-workflow` at the commit that adds this brief. Mail:
`ops/mailboxes/fixer/`.

## What this is for

Joseph: "you need to fix all open bugs as leader." Each run costs a night
of his machine, so the next run must be on code with every known bug
fixed. Bugs 1 to 22 are fixed or closed and merged into
`lantern-workflow` (`ops/HANDOFF.md` lists 1 to 14; the rest are in
`ops/mailboxes/leader/archive/`, 4 Dec). A second worker, `checker`,
reads each fix to falsify it and mails you what it finds. You fix it.

## How you two work, and when to report

Joseph wants to hear only when the work is done or when someone needs a
decision. So:

- `checker` mails each confirmed bug straight to your inbox, with its
  evidence. You fix it, push, and mail `checker` the commit and a few
  lines on what changed and how you checked it.
- Settle every rule from the draft
  (`docs/sources/area3-navigation-draft.pdf` and its text copy), the
  brief and `docs/campaign-spec.md`. What they do not settle becomes a
  named setting marked assumed. Mail `leader` only when you cannot
  settle a point that way, or a fix would need a run.
- No per-bug reports to `leader`. One final `report` mail to `leader`
  when `checker` tells you its pass is clean, listing each bug, its
  commit, and what you checked it against.

## Hard limits

- **No simulation runs.** Joseph: "you cant start any more runs until my
  explicit go ahead." No `sim.batch`, `sim.live_runs`, `calibrate`, and no
  script that drives a sortie or a replay. Allowed: reading code and
  records, `python -m sim.rule_check <batch>`, `python -m sim.rebuild`
  into a new folder, and small scripts that call one function on values
  from a record or a stub.
- The machine can be shut down at any time. Commit and push as you go.
  It is shared with another project: check free RAM before a heavy
  script, and never stop a Python process that is not yours.
- `CLAUDE.md` and `ops/PROTOCOL.md` hold. **Realism, not outcomes**: a fix
  is right when the Scout does what a real one would, never because a
  number improves. A gate that would drop the cases a paper figure
  measures is an outcome choice; log the case instead.
- A changed event or field: update `docs/handoffs.md` in the same commit.
- Push `lantern-fixer` only; the leader merges. Never call the Agent tool.

## The runs to read

`C:\Monad-Hackathon-Project\data\campaigns\`: `paper-haynes`,
`paper-s89_134e`, `paper-s89_014e` (pre-fix code `71f9298`), and the
smoke and drive runs. Never write into them. Hunt's scripts are in
`data\figures\hunt\`.
