# Brief: how accurate is a mapped crater, and how much does it cost us (handle `maperr`)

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

His question: "does the uncertainty match shadownav? is it a bug, or
something we need to innovate on?" Part of the answer is one input with
no source. Every mapped crater's centre is moved by 1 pixel (2 m) per
axis and its diameter by 1 pixel, 1-sigma, assumed (`sim/settings.py`,
`orbital_pos_err_px`, `orbital_diam_err_px`, `orbital_dem_px_m`). A24
maps its landmarks exactly.

1. **Find a source.** Search the literature and the web for how well a
   7.5 to 20 m crater's centre and diameter can be located from orbital
   images of a permanently shadowed region: ShadowCam (about 1.7 m per
   pixel), LROC NAC, and crater-detection papers that report centre and
   diameter error in pixels. Separate the error shared by the whole map
   (absolute geolocation, which a fix against any crater would absorb)
   from the error of one crater relative to its neighbours, which is what
   the sim models. Save a copy or citation of each source under
   `docs/sources/` and add it to `docs/SOURCES.md`. Quote the source
   itself. If nothing gives the number, say so and say what the best
   defensible range is.
2. **Measure what it costs.** Find how a sortie can run with the map
   error set to 0 and to 0.5 px (the settings may be read when the ground
   or the map is built, not through `--set`; find the right way and say
   what it is). Run 2% true drift, 108 m spacing, seeds 1 and 2,
   densities 336 and 1,540 at map error 0, 0.5 px and the present 1 px:
   outcome, end error, distance driven when the error first passed 20 m.
   In `paper5` those four were all lost at 1 px, first passing 20 m at
   4.1, 1.7, 2.3 and 0.9 km.
3. **Answer him** in three sentences: with an exact map, as A24 has, does
   the published method get a Scout through 7 km at 2% drift; and so is
   "none home at 2%" the method's limit, our assumption, or both.

Change no navigation code. If a setting must become reachable from
`--set`, that small change is yours.
