# Brief: look over the first 63 sorties of batch `paper3` (handle `prelim`)

Lantern simulates Scouts driving sorties into a shadowed crater and fixing
their position with a camera on mapped craters (ShadowNav). Batch `paper3`
is 108 one-Scout sorties over fix spacing (80, 108, 348 m), crater density
(106, 336, 1,540 per km2), true wheel drift (1, 2, 3, 4%) and three
terrains. Its numbers go into the navigation section of a RASC-AL paper.
63 sorties are finished and the other 45 are running now. The requester
wants to know, before it ends, whether these results are sound and what
they say. Working means a short verdict backed by path pictures you
opened yourself.

Two earlier batches were spoiled by route faults found only afterwards
(a Scout shuttling between the same few craters, a Scout looping on one
line). Those were fixed on 18 Dec and a nine-sortie gate passed. Read the
top of `ops/HANDOFF.md` first, then `docs/spec.md` (the workflow and
"Rules on trial"), and the 18 Dec reports from `routeaudit` and `highside`
in `C:\ops\mailboxes\leader\archive\`.

## What to deliver

1. **Are the routes sound?** Run `python -m sim.pathcheck <run id>` on
   every finished `paper3-*` run (results list:
   `C:\Monad-Hackathon-Project\data\runs\batches\paper3.json`). Rank by
   re-driven share, going-nowhere share and longest stay. Open the path
   pictures (`look/S1-01_path.png`, downscaled) of the worst eight and of
   six typical ones. Say what each shows.
2. **Class every kind of flag**, by the line the project works to:
   - Bug: the sim does what the workflow does not say, or the impossible.
   - Finding: the sim follows the workflow and the result is bad.
   - Realistic driving.
   Say how many runs each touches and how much it moves the headline
   numbers.
3. **What the numbers say so far**: home with reserve, lost, position
   error, fix share of driving, against drift, spacing and density. Note
   which cells are still empty. 25 of 63 lost is high: say where the
   losses sit and whether the known causes explain them (the Scout's
   filter assumes 2% drift; one image corrects little; mapped crater
   positions are 1 to 4 m off; all rim marks are scored against the one
   landmark, which crowded ground breaks). Anything those do not explain,
   trace to its cause on one or two runs.
4. **Verdict** in three sentences at the top: sound, sound with named
   caveats, or not sound, and whether the batch should run to the end.

## Limits

- Diagnose only. Change no sim code, no settings, no checks. Propose
  fixes and workflow changes in the report; build none.
- The batch is running two sorties at once. Do not stop it, do not touch
  `paper3.json` or the `paper3-*` folders except to read them, and run no
  new sorties. `sim.pathcheck` on finished runs is fine.
- Never call the Agent tool. Never touch `main`.
- Save evidence pictures in
  `C:\Monad-Hackathon-Project\data\runs\prelim-evidence\`.
- Report by mail to `leader`. Plain language, verdict first, one table at
  most for the numbers.
