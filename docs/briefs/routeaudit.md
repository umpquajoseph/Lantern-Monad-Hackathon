# Brief: are the batch `paper2` results fit for the paper? (handle `routeaudit`)

Lantern simulates Scouts driving sorties into a shadowed crater, fixing
their position with a camera on mapped craters. Batch `paper2` is 108
one-Scout sorties over fix spacing (80, 108, 348 m), crater density (106,
336, 1,540 per km2), true wheel drift (1, 2, 3, 4%) and three terrains. Its
numbers are meant for the navigation paper (`docs/paper/`). The reader of
your report decides whether to use them or fix the sim and rerun. Working
means: a clear verdict, backed by path pictures you opened yourself.

## The question, in the requester's words

> look into the results and determine if they are paper ready vs if the
> routes still have garbage back and forths in them or bugs etc. remember
> earlier i was complaining that the scout would loop between the same 3
> craters like 5 times for no reason. just want to make sure this isn't
> happening again

## Where things are

- Results: `C:\Monad-Hackathon-Project\data\runs\batches\paper2.json`, one
  folder per run in `C:\Monad-Hackathon-Project\data\runs\paper2-*`
  (`record.json`, pose log, `look/S1-01_path.png`). Per-run logs in
  `batches\paper2_logs`.
- `paper1-*` is the same batch before two fixes (merge f0707f2): a due fix
  now takes the landmark ahead on the route, and a refused step turns to a
  clear heading. `ops/HANDOFF.md` top section and
  `C:\ops\mailboxes\leader\archive\20261217-140317_routefix_report.md` say
  what was wrong and what was changed.
- `python -m sim.pathcheck <run id>` prints redriven share, churn, pass and
  half-circle counts and the rule checks. `docs/spec.md` is the intended
  workflow.

## What to deliver

1. **Screen all 108 runs** from their records for wasted driving: the same
   landmark used many times, A-B-A shuttles between landmarks, redriven
   share, churn, fixes taken behind the route, rule failures. Rank them.
2. **Open path pictures** (downscaled) of the worst ten or so and of a
   handful of typical ones across spacing and density. Say plainly what
   each shows. Numbers alone are not a look.
3. **Explain the odd results**, to the cause, not a guess:
   - 4% drift at 108 m spacing: 0 of 9 home with reserve, while 80 m gave
     4 of 9 and 348 m gave 5 of 9.
   - the one run still `stuck`.
   - crater density shows almost no effect (23, 28, 22 of 36 home with
     reserve). Real, or masked by a fault?
   - runs that got home with very large position error.
4. **Verdict**: fit for the paper as is, fit with named caveats, or not fit.
   For each fault found: what it is, how many runs it touches, how much it
   moves the headline numbers, and whether it is a sim fault or realistic
   behaviour (the project rule is realism, not outcomes).

## Limits

- Diagnose; do not change sim code. Propose fixes in the report.
- Do not rerun the batch. Single sorties to confirm a cause are fine, at
  most two at once, with run ids starting `routeaudit-`.
- Save evidence pictures in `C:\Monad-Hackathon-Project\data\runs\routeaudit-evidence\`.
- Hunch, mine, unchecked: landmark reuse during the survey grid may be
  legitimate (parallel lines pass the same crater), so separate that from
  shuttling with no route progress.
- Report by mail to `leader`, in plain language a non-specialist can follow.
