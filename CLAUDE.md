# Lantern: a simulation of the paper's rover workflow (RASC-AL 2027)

Lantern simulates the workflow the team's paper proposes: Scouts map,
discover and corroborate resources from one dock in a shadowed crater,
each navigating by its live camera. It produces the paper's numbers and
figures, and Mission Control replays any run.

## Start here

1. `ops/HANDOFF.md`: where things stand and what is next.
2. `docs/spec.md`: what Lantern does. It wins over anything else.
3. Your brief in `docs/briefs/`, if you are a worker.
4. `ops/PROTOCOL.md`: how sessions talk through the mailboxes.
5. `docs/handoffs.md`: the interfaces between parts. Read it before
   writing a function another part calls.

Never take scope, tasks or formats from git history or old mail.

## What exists

- **Terrain**, approved in `docs/terrain/position.md`: `sim/psr_sites.py`
  (the three PSR sites), `sim/terrain.py` (seeded worlds), `sim/orbital_map.py`
  (the Scouts' starting map), `sim/site_ground.py` (the 1 m run ground),
  `sim/footprint.py` (the slope test), `sim/terrain_display.py` (cm-scale
  texture). `bench/terrain/` holds the checks behind the approved position.
- **Mission Control** in `web/`: the look and views are kept. The code that
  reads runs is from the old run format and gets rewritten with the new one.
- **Settings**: `sim/settings.py`, every constant with its source or marked
  `assumed`.

Everything else in the spec is to be built.

## Reference

- `docs/paper/area3-navigation-draft.docx`: the current area 3 draft.
  `docs/paper/build_area3.py` regenerates it; edit the script, not the .docx.
- `docs/SOURCES.md` and `docs/sources/`: every source, with copies.

## Rules

- **Realism, not outcomes.** A change is right when it makes the sim more
  faithful to the paper's workflow or to the Moon. It is wrong when its
  purpose is a better result.
- **Ground every number.** A number from a source cites it in a comment
  (section, table or page). Anything else is a named parameter marked
  `assumed`. Check claims against the source itself, never a summary.
- **Comments say what the code does and where a number comes from.** No
  history, dates or discussion; that goes in the commit message.
- **`main` takes merges only when Joseph says so.** Each worker has its own
  branch. Commit and push early.
- **Worker folders live in `.claude\worktrees\<handle>`**, never beside the
  repo. See `ops/PROTOCOL.md`.
- **No secrets in the repo.** Keys live in `.env` (git-ignored).
- **Hosting is local only** until Joseph says it is right. Never republish
  lantern-teal.vercel.app (the hackathon record).

## Verifying

Run the feature and look at what it produces: the plot, the camera frame,
the run playing in Mission Control. An exit code is not a look. No test
suites today.
