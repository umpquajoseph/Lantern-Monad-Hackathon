# Lantern handoff

29 Nov 2026, early morning. One leader's notes for the next: check each
claim against the code, the runs and the sources before relying on it.
`docs/campaign-spec.md` wins over this file.

## Where it stands

Everything is merged on `lantern-workflow` (`C:\Monad-Hackathon-Project`).
`main` takes nothing without Joseph's word. Two workers, `drive` and
`audit`, have folders in `.claude\worktrees\` and branches `lantern-drive`
and `lantern-audit`; merge both before starting.

**The paper batch is held until Joseph has inspected a sortie and said
go.** No paper number is final.

## What the sim is for

Lantern tests whether ShadowNav closes a full PROSPECT sortie, and a
campaign of them, at real candidate sites. ShadowNav 2024 tested about 1 km
with two or three landmarks, on simulated images and on real night images
at Cinder Lakes. Lantern's images are simulated too; its contribution is
scale and operations. Outputs: the draft's Figure 1a and 1b, the time a fix
costs, whether a second Scout confirms a find, the fleet and site tables,
and the result against dock registration error. Figure 1 and the tables
are due 15 Jan 2027, the site and video 10 Feb, the proposal 24 Feb.

## For Joseph's inspection

- Mission Control: http://127.0.0.1:8070/ . Batch `drive-believed3`: three
  sites, 2 Scouts x 2 sorties, 79 m fix spacing, 2.0 percent drift. All 12
  sorties home with reserve; no driving event left unexplained.
- Open first: s89_014e, sortie S1-02 (the steepest site).
- Guide, event list and one track plot per sortie:
  `data\figures\drive\inspect\` (`README.md`, `events.md`).
- Batch `smoke-cam3` (haynes, 2 Scouts x 3 sorties, drift drawn at 2.75
  percent) shows a find, a search, a confirmation and a drill, and three
  sorties that lose position.
- `drive-believed4` reruns the three sites on the last small fixes. It
  replaces `drive-believed3` as the inspection set only if clean.

## Fixed on 28 and 29 Nov (each in a full run or a replay; see the mail archive)

- Turning from VIPER's plus or minus 50 degree steering; routes and local
  plans straightened off the planning grid.
- The way home from the descent no longer goes via the crater floor.
- Power draws no longer move with top speed.
- The filter's step noise is per 10 m as in ShadowNav 2024.
- Readings and finds store the draft's bound e(d); the filter's bound is
  kept beside it.
- An ice reading averages over a 5 m footprint (VIPER L2-SPL-5). A find or
  confirmation is scored true when that footprint overlaps a deposit.
- A search is never refused for a large bound; the bound is a flag.
- Routes avoid mapped craters; check observation points stay out of
  keep-outs; a lidar crater cell is a hazard; steps onto flagged ground
  are judged at the body's heading; a rocking guard; a stuck event.
- Everything the Scout plans from a map is read where it believes it is.
- A position check closes only passed waypoints of its own leg, never the
  start of the next survey line. A survey line with an end given up is
  recorded part-driven.
- The lamp is a flood light. The 80-point cap on rim points is gone.
- 172 constants moved into `sim/settings.py`, each sourced or `assumed`.
- Fix spacing is a named policy per run (79 m default, 250 m, 358 m).

## Findings so far (provisional; `docs/paper-findings.md`, 11 to 19)

- A Scout more than about 5 m off loses its landmarks: it aims its photo
  stops from its belief.
- Dock registration error decides whether a site stays under that 5 m.
- The draft's Table 1 spacing rule ignores that limit and is circular.
- At 79 m spacing about half of all driving, and 54 to 59 percent of
  sortie hours, is position checks.
- At a drawn drift of 2.75 percent, haynes loses position on 3 of 6
  sorties after one 240 m stretch with no landmark; at 2.0 percent the
  same sorties recover. The draft plans on 2 percent and tests 1 to 4, so
  the stored bound understates above 2 percent by design.
- At a planned check the filter is given the planned landmark alone, and
  no minimum of rim points applies. Both follow ShadowNav 2024 and stay.
- On ShadowNav's own metric Lantern detects about half as much front rim
  to 15 m and about a quarter beyond. State it as a limit.
- On ShadowNav's three traverses Lantern ends 3.3 to 5.9 m off against 1.7
  to 3.8 m. Unexplained.

## Next steps

1. Joseph inspects a sortie and says go, or names what looks wrong.
2. **Joseph picks the batch size** (`docs/batch-plan.md`): about 52 h of
   machine time with Figure 1a's return probability at plus or minus 0.23
   per density bin, or about 101 h at plus or minus 0.15.
3. The paper batch, then Figure 1 and the tables. The stored bound's
   coverage is reported by drift bin.

## Open, not Joseph's

- The 6 m confirm limit waits on area 1's deposit size and footprint
  (draft items 4 and 14).
- Assumed with labelled cases set up, none run: deposit size and shape,
  crater size range, every lidar number, map error, dock registration
  range, site screening thresholds. `docs/audit.md` ranks them.
- Rocks are off; the draft's item 23 asks for them on.
- The turn-back rule has no time margin: one sortie in 12 ran 22.3 h
  against 22 h.
- `live_runs` pins drift at 2.0 percent; `sim.batch` draws 1 to 4.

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
  `data/figures/drive/` and `data/figures/audit/`.
