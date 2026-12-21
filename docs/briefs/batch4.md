# Brief: audit batch `paper4` (handle `batch4`)

Lantern simulates Scouts driving sorties into a shadowed lunar crater and
fixing their position with a camera on mapped craters (the ShadowNav
method), for the navigation section of a RASC-AL 2027 paper. Batch
`paper4` is 108 one-Scout sorties over fix spacing (80, 108, 348 m),
crater density (106, 336, 1,540 per km2), true wheel drift (1, 2, 3, 4%)
and three terrains, on the corrected drift model. Only 6 Scouts got home
with reserve, all at 1% drift; 91 were lost and 10 ended stuck. Three
earlier batches were spoiled by faults found afterwards, so the requester
will not trust this one until someone has looked hard. Working means a
verdict on whether these numbers are sound, and a split of the losses by
cause that he can put in the paper. His words: "It's a proposal, it
doesn't have to be foolproof, but we also don't want lazy numbers."

## Read first

1. `CLAUDE.md`, then the "Start here" note at the top of `ops/HANDOFF.md`
   and the three entries it names.
2. `docs/spec.md` (the workflow and "Rules on trial") and
   `docs/handoffs.md` (the run record and what each outcome means).
3. The reports of 18 to 20 Dec in `C:\ops\mailboxes\leader\archive\` and
   `C:\ops\docs\reports\`, above all the two `driftfix` reports of 20 Dec.

## The task

Results: `C:\Monad-Hackathon-Project\data\runs\batches\paper4.json`; one
folder per run in `data\runs\paper4-*` (record, pose log, `look\`
pictures); logs in `batches\paper4_logs`.

1. **Routes.** Run `python -m sim.pathcheck <run id>` on all 108. Rank by
   re-driven share, going-nowhere share and longest stay. Open the path
   pictures, downscaled, of the worst eight and six typical ones. Say what
   each shows. A lost Scout's believed and true tracks part, so say where
   a flag cannot be read.
2. **Impossible or mislabelled results.** Check each run's record against
   what is physically possible and against the outcome definitions: a true
   position off the simulated ground, driving on an empty battery, an
   outcome that does not fit its definition, a jump in position, a sortie
   that never turned home. Count them and name the runs.
3. **The stuck runs.** Explain the 10 that ended stuck, and the 13 in
   batch `paper3` that ended "no way to the believed dock".
4. **The losses, split by cause.** The last worker named four: no
   recovery once the filter diverges; the assumed 2 m error in mapped
   crater positions; fixes taken late when no landmark is within the
   spacing; weak fixes from landmark passes and off-range stand-off. For
   each lost run find where the error first left the filter's 95% bound
   and what happened there. Give counts per cause, from the runs, not from
   reasoning alone. Add any cause not on that list.
5. **What survives.** Which numbers from `paper4` can go in the paper as
   they are, which need a caveat, which cannot be used.

Class every item: **bug** (the sim does what the workflow or its sources
do not say, or the impossible), **finding** (the sim follows them and the
result is bad), **realistic driving**. Propose fixes and workflow changes;
build none.

## Limits

- Diagnose only. Change no sim code, settings or checks. Do not touch
  `paper4.json` or the `paper4-*` folders except to read them and to let
  `sim.pathcheck` rewrite a run's own `look\` files.
- At most two single sorties at once, ids starting `b4-`, only to confirm
  a cause. No batch.
- Ignore anything from handles `driftcheck` and `sortiecheck`, commit
  fe22ef2, and the folder `data\_discarded-20dec`: that work was thrown
  out.
- Never call the Agent tool. Never touch `main`.
- Evidence pictures in `C:\Monad-Hackathon-Project\data\runs\batch4-evidence\`.

## Deliver

A report by mail to `leader`: three sentences first (sound or not, and
why); one table of losses by cause; the lists from items 2, 3 and 5.
Plain language. Full detail in `C:\ops\docs\reports\batch4-paper4.md`.
