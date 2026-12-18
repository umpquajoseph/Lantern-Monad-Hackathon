# Brief: fix the route-restart loop, trace the rest, pass a nine-sortie gate (handle `routeaudit`)

Your audit of batch `paper2` (`C:\ops\docs\reports\routeaudit-paper2.md`)
found a route-restart loop on dense ground and about 68 km of other
re-driven track there that was not traced. The batch is the paper's data
and costs 8 hours a run, so it must not be the place faults are found
again. Working means: nine single sorties, spread over the conditions,
that pass `python -m sim.pathcheck` with no flags, with path pictures
that look like sensible driving. Only then is the 108-sortie batch rerun,
tonight, by the leader.

The requester's words: "how many iterations must there be. I told the last
agent to verify with a harness the travel and path finding is correct".

## 1. Fix the loop

Fix the fault from your report's section 2 as a class: any way a fix,
detour or re-plan can reset progress so the Scout makes no headway on its
route. Reproduce first on `paper2-w1-c1540-d1-n1-f348-on-r0` (same
command, new id), then show the same sortie after.

## 2. Trace the other re-driving on dense ground

Say what the remaining re-driven and going-nowhere distance on dense
ground is made of, to causes, with distances. Fix what is a sim fault.
Leave what is realistic for a Scout on crowded ground and say why it is
realistic. Project rule: realism, not outcomes. Do not loosen a pathcheck
limit or tune a setting to get a pass.

## 3. The gate

Run these nine after your fixes, two at a time at most, ids `gate-<tag>`,
camera navigation, one Scout, one sortie, `--set true_drift_frac=<drift>`:

| terrain seed | density | drift % | spacing m |
|---|---|---|---|
| 1 | 1540 | 1 | 348 |
| 1 | 1540 | 2 | 348 |
| 3 | 1540 | 4 | 80 |
| 3 | 1540 | 2 | 80 |
| 2 | 1540 | 1 | 108 |
| 1 | 336 | 1 | 80 |
| 2 | 336 | 1 | 348 |
| 1 | 106 | 1 | 108 |
| 2 | 106 | 2 | 108 |

Run `sim.pathcheck` and the rule checks on each. Open every path picture,
downscaled. A sortie passes with no flags. A flag you judge to be
realistic behaviour is reported as a flag with its picture and your
reasoning, not as a pass. If the gate fails, fix and rerun only what
failed plus one that passed.

## Limits

- Branch: your own, cut from `lantern-rebuild`. Commit and push early.
  Never touch `main`.
- Every new number cites a source or is a named setting marked `assumed`.
  A changed workflow step updates `docs/spec.md` in the same commit.
- Do not run the 108-sortie batch.
- Report by mail to `leader` with a table of the nine: outcome, re-driven
  share, longest dwell, going-nowhere share, flags, picture path. Save
  before and after pictures in
  `C:\Monad-Hackathon-Project\data\runs\loopfix-evidence\`.
