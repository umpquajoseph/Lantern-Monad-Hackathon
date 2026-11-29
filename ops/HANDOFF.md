# Lantern handoff

28 Nov 2026, evening. One leader's notes for the next: check each claim
against the code, the runs and the sources before relying on it.
`docs/campaign-spec.md` wins over this file.

## Where it stands

Everything is merged on `lantern-workflow` (`C:\Monad-Hackathon-Project`).
`main` takes nothing without Joseph's word. All sims were stopped for a
shutdown; no worker is active. Worker branches `lantern-drive` and
`lantern-audit` (folders in `.claude\worktrees\`) hold nothing unmerged
except each worker's last push; merge them before starting.

**The sim is not yet cleared for the paper batch.** One confirmation run is
owed (next step 1). No paper number is final.

## What the sim is for

Lantern tests whether ShadowNav closes a full PROSPECT sortie, and a
campaign of them, at real candidate sites. ShadowNav 2024 tested about 1 km
with two or three landmarks, on simulated images and on real night images
at Cinder Lakes. Lantern's images are simulated too; its contribution is
scale and operations. Outputs: the draft's Figure 1a and 1b, the time a fix
costs, whether a second Scout confirms a find, the fleet and site tables,
and the result against dock registration error. Figure 1 and the tables
are due 15 Jan 2027, the site and video 10 Feb, the proposal 24 Feb.

## Fixed today (each in a full run or a replay; see the mail archive)

- Turning from VIPER's plus or minus 50 degree steering; no loops between
  photo stops. Routes and local plans straightened off the planning grid.
- The way home from the descent no longer goes via the crater floor.
- Power draws no longer move with top speed.
- The filter's step noise is per 10 m as in ShadowNav 2024, not per 2 m.
- Readings and finds store the draft's bound e(d); the filter's bound is
  kept beside it.
- An ice reading averages over a 5 m footprint (VIPER L2-SPL-5).
- A search is never refused for a large bound; the bound is a flag.
- Routes avoid mapped craters; a lidar crater cell is a hazard; the
  back-out rule treats unjudged ground as closed; a stuck event is recorded.
- Everything the Scout plans from a map is read where it believes it is.
  Only the lidar and camera see the true ground. Replays only so far.
- The lamp is a flood light. The 80-point cap on rim points is gone.
- 172 constants moved into `sim/settings.py`, each sourced or `assumed`;
  `CAMERA_RUN_UNREAD` lists the settings a camera run never reads.
- Fix spacing is a named policy per run (79 m default, 250 m, 358 m), not
  derived from a calibration batch.

## Findings so far (provisional; `docs/paper-findings.md`)

- A Scout more than about 5 m off loses its landmarks: it aims its photo
  stops from its belief. ShadowNav 2024 did not test this, since it
  replayed images taken from true positions.
- Dock registration error decides whether a site stays under that 5 m.
- The draft's Table 1 spacing rule ignores that limit and is circular.
- On ShadowNav's own metric Lantern detects about half as much front rim
  to 15 m and about a quarter beyond. State it as a limit.
- On ShadowNav's three traverses Lantern ends 3.3 to 5.9 m off against 1.7
  to 3.8 m. Unexplained.

## Next steps

1. **Confirmation run, about 90 min:** three sites, 2 Scouts x 2 sorties,
   79 m spacing, batch id `drive-believed`, on merged `lantern-workflow`.
   Report losses by cause, stuck events, steps over the slope limit,
   retraces and error after a fix by site. Watch one sortie in Mission
   Control.
2. **Batch smoke test, finish it.** `smoke-cam` ran 2 sorties: both home,
   one find, no search, no drill. A find, a search with the new verdict and
   a drill have still never been seen together in a camera run.
3. **Joseph picks the batch size** (`docs/batch-plan.md`): about 52 h of
   machine time with Figure 1a's return probability at plus or minus 0.23
   per density bin, or about 101 h at plus or minus 0.15.
4. The paper batch, then Figure 1 and the tables.

## Open, not Joseph's

- The 6 m confirm limit waits on area 1's deposit size and footprint
  (draft items 4 and 14).
- Assumed with labelled cases set up, none run: deposit size and shape,
  crater size range, every lidar number, map error, dock registration
  range, site screening thresholds. `docs/audit.md` ranks them.
- Rocks are off; the draft's item 23 asks for them on.

## Running things

- **One sim at a time on this machine**: live_runs, calibrate, batch,
  build_assets, render scripts. Check first:
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ? CommandLine -match 'live_runs|calibrate|sim.batch'`.
  Stop a run with `taskkill /PID <pid> /T /F`.
- Test sortie: `python -m sim.live_runs --sites haynes --scouts 1 --sorties 1
  --batch-id <name> --serial --progress 500`. Several overrides go in one
  `--set a=1 b=2`.
- Mission Control: `python app.py --no-open --port 8070`, then
  http://127.0.0.1:8070/ (IPv4 only). A new camera run's ground:
  `python web/build_assets.py --run-ground <batch>/<run>`, then
  `python -c "import app; app.sync_runs(None)"`.
- Workers: `ops/PROTOCOL.md`. Briefs in `docs/briefs/`. Worker figures in
  `data/figures/drive/`.
