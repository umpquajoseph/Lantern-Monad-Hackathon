# Brief: baseline figures and route check for batch `paper5` (handle `figures`)

## The request, verbatim

Joseph, 21 Dec, after batch `paper5` (108 sorties on the paper's 7 km
sortie: 12 home, all at 1% true drift; 0 of 27 home at 2, 3 and 4%):

> what now? also all workers are retired so if you need more use opus 5.6 workers on high.

The leader proposed, and he answered "alright. yes.":

> 1. Figures and route check on last night's run. No decision needed. This gives the paper its baseline plots: rovers home against drift, density and fix spacing.
> 2. Test one improvement. A lost rover keeps trusting camera images that no longer show its crater. The fix is to have it notice those empty images, stop trusting them, and search to recover its position. The 2024 ShadowNav paper names this as future work, and the code for it is half-built and switched off. Then a nine-trip check and one more overnight run.

Joseph:

> alright. yes. none going home at 2% is distressing. does the uncertainty match shadownav? is it a bug, or something we need to innovate on?

> you can have like 4 simoultaneous workers just iterate fast and get me a good deliverable by eod. its okay if it reaches mroe innovation that what current top level spec has

Standing, from 18 and 20 Dec:

> see theres a line between bug fixing and innovating and forcing runs. i feel like workers are doing the worst, which is not bug fixing or innovating but forcing runs

> It's a proposal, it doesn't have to be foolproof, but we also don't want lazy numbers.

> you knwo the paper is not infallible, we are just trying to present innovative data to further shadownav for the navigation section of our rascal submission.

## Shared ground (the leader's words)

Lantern simulates Scouts driving 7 km sorties into a shadowed lunar crater,
fixing their position with a camera on mapped craters (the ShadowNav
method: Cauligi 2023 "C23", Atha 2024 "A24", both in `docs/sources`). The
deliverable due tonight is the navigation section's numbers and figures:
the published method as a baseline, and what our changes add.

Read first: `CLAUDE.md`; the first screen of `ops/HANDOFF.md`;
`docs/spec.md`; the three reports in `C:\ops\docs\reports\`
(`sources-assumptions.md`, `batch4-paper4.md`, `claims-paper4.md`).

What is known. The filter matches A24's Tables 2 and 3 on A24's own tests
(`bench/camera/a24_replay.py`). The drift is A24 Eqs. 4 to 6. Past about
15 m of error the camera aims past its landmark; the filter still updates
on those images and its 95% bound stays near 10 m while the true error
grows to hundreds of metres. No Scout recovers. Mapped crater centres
carry an assumed 2 m error per axis that A24's tests do not have.

Four workers run at once: `figures` (plots and route check, no sorties),
`recover` (owns `sim/camera/pf.py` and how a sortie reacts to a lost
filter), `allview` (owns how an image is scored against the map:
`sim/camera/nav.py` scoring and `pf.log_q` inputs), `maperr` (map-error
source and test; changes no navigation code). Stay in your files. If you
must touch another worker's file, keep it to a few lines and say so.

Rules for every worker:
- A change to how the Scout navigates is an innovation. He has approved
  going beyond the spec. Each one sits behind a named setting whose
  default is the published behaviour, cites its source or is marked
  `assumed`, and is written into `docs/spec.md` under "Rules on trial".
- Never change a setting, limit or check so that a Scout gets home.
  Never use the true position inside the Scout's own decisions. Report a
  change that does not help as plainly as one that does.
- One graphics card is shared. At most two sorties at once per worker.
  A sortie takes about 6 minutes. Single sortie:
  `python -u -m sim.campaign --id <handle>-<name> --nav camera --ground dev-s89_134e-w0000<seed>-c<density> --seed <seed> --scouts 1 --sorties 1 --rng 0 --set fix_spacing_m=<m> --set true_drift_frac=<fraction> [--set name=value]`
- Speed matters: the leader needs your branch within about two hours to
  start the evening batch. Send a short `report` mail as soon as you have
  a result worth merging; do not wait to polish.
- Commit and push your branch early. Never touch `main`. Never call the
  Agent tool. Look at real output: open path pictures, downscaled.
- Report by mail to `leader`: three plain sentences first, then numbers.

## Your task

Batch `paper5`: `C:\Monad-Hackathon-Project\data\runs\batches\paper5.json`,
run folders `data\runs\paper5-*`.

1. Run `python -m sim.pathcheck` over all 108. Open the worst six and four
   typical path pictures. Explain the 4 `stuck` and 2 `edge` runs. Say
   whether any route fault makes a number unusable.
2. Make `sim/figures.py` plot the batch with true drift as an axis. The
   paper wants: probability of getting home with the reserve against
   drift, by crater density and by fix spacing; position error against
   distance driven, by drift, with the filter's own 95% bound beside it;
   fixes per sortie and the share of driving spent on fixes. Follow the
   `dataviz` skill if you have it. Figures into
   `docs/paper/figures/` as PNG, plus one table of the numbers as CSV.
3. Make the script take two batches, a baseline and an improved one, and
   draw them side by side, so tonight's improved batch drops straight in.
4. Draft, in your report, the two or three sentences each figure supports,
   with the numbers. State limits plainly (three terrains, one sortie per
   cell, assumed map error).

You run no sorties.
