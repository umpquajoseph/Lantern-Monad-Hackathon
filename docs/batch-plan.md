# The paper batch

The paper claims that Lantern tests whether ShadowNav closes a full PROSPECT
sortie, and a campaign of them, at real candidate sites. ShadowNav 2024
tested about 1 km with 2 or 3 landmarks. This plan says which runs produce
each number the paper needs, what they cost in machine time, and what was
cut to fit 60 hours. Fix spacing is the batch's independent variable. No run has been made for it.

The batch to run is "The chosen batch" below. Versions 1 and 2 further
down are kept for reference and are not run.

## The chosen batch (approved in chat, 1 Dec 2026)

Version 1 is about 300 Scout-sorties, about 100 h one run at a time: more
than this machine can be left on. This batch is about 70 Scout-sorties,
one night with two runs side by side.

**Machine time.** A 2 Scout x 2 sortie run at 79 m took 1.26 to 1.39 h in
`drive-believed5`, alone or three side by side: about 20 min per
Scout-sortie. Longer spacings took up to 27 min per Scout-sortie
(`fix-e95-cal2`, older code). With `--jobs 2` the batch takes about 13 h.
Read free memory before each launch and say the figures first
(`docs/HANDOFF.md`).

**Worlds.** A world's crater density, drift and dock error come from its
seed alone, the same at every site (`sim/campaign.py`
`draw_world_values`, `sim/terrain.py` `campaign_world`). So each site gets
its own two seeds, which gives six crater densities. Seeds 1 to 6 are
taken as they come; their draws were read without running a sim:

| site | seed | craters 10 m and up per km² | drift drawn | dock registration sigma |
|---|---|---|---|---|
| haynes | 1 | 417 | 3.8% | 1.9 m |
| haynes | 2 | 213 | 1.3% | 3.2 m |
| s89_134e | 3 | 133 | 2.7% | 0.9 m |
| s89_134e | 4 | 1,322 | 1.2% | 3.2 m |
| s89_014e | 5 | 914 | 1.9% | 0.7 m |
| s89_014e | 6 | 447 | 2.1% | 4.9 m |

Both spacings run on the same six worlds: the same craters in the same
places, so the two are compared world by world. The spacing setting does
not touch the world.

**Runs, in order.**

1. **Smoke test**, as in "Before any batch run" item 2, with its
   one-Scout hand-check run. About 1 h. Then the rule check.
2. **79 m (`false_match`) on the six worlds.** 6 runs, 24 Scout-sorties,
   about 4.2 h. One call per site:

   ```
   python -m sim.batch --batch-id paper-haynes --worlds 2 --seed0 1 --jobs 2 --no-hand-run --set site=haynes nav=camera map_refinement=True n_scouts=2 sorties_per_scout=2 fixed_row=false_match
   python -m sim.batch --batch-id paper-s89_134e --worlds 2 --seed0 3 --jobs 2 --no-hand-run --set site=s89_134e nav=camera map_refinement=True n_scouts=2 sorties_per_scout=2 fixed_row=false_match
   python -m sim.batch --batch-id paper-s89_014e --worlds 2 --seed0 5 --jobs 2 --no-hand-run --set site=s89_014e nav=camera map_refinement=True n_scouts=2 sorties_per_scout=2 fixed_row=false_match
   ```

   These six runs are also the first complete runs of the current code.
   The batch runs straight through, steps 1 to 4 (approved in chat,
   1 Dec 2026). The rule check, the event lists and a sortie watched in
   Mission Control follow the whole batch, before any number is used.
3. **358 m (`best`) on the same worlds.** The same three calls with
   `--sweep fixed_row=false_match,best` in place of `fixed_row=false_match`.
   A run's folder is its seed and settings hash (`sim/batch.py`
   `_row_path`), so the 79 m runs are skipped as finished and each site's
   `summary.csv` then holds both spacings. 6 runs, 24 Scout-sorties, about
   5.4 h.
4. **Figure 1b.** haynes, seed 3, density 336 (version 1's D), map
   refinement on and off, 2 Scouts x 4 sorties. 2 runs side by side, 16
   Scout-sorties, about 2.7 h.

   ```
   python -m sim.batch --batch-id paper-d --worlds 1 --seed0 3 --jobs 2 --no-hand-run --world-set crater_n_ge10_per_km2=336 --set site=haynes nav=camera n_scouts=2 sorties_per_scout=4 --sweep map_refinement=True,False
   ```

**Figure 1a.** `sim/figures.py` reads one folder, so the three site
folders' `summary.csv`, `by_sortie.csv` and `drills.csv` are combined into
one first. Its four density bins get one or two worlds each; drawing the
six worlds as points is a change to `sim/figures.py` not yet made. The
outputs listed under "Outputs per site and spacing" below still apply.

**What it can show.** Per spacing, 24 Scout-sorties on six worlds,
compared world by world, and about 1,000 checks at 79 m (about 42 per
Scout-sortie in `drive-believed3`). If all 24 come home with the reserve,
the share home is at least 88% at 95% confidence (rule of three, 3/24).
Enough for a proposal, not tight error bars.

**What it cannot show.** It is evidence, not proof. Lantern detects less
crater rim than A24 (paper-findings 16) and ends C23's traverses further
off than C23 did (paper-findings 1), so it leans pessimistic about
ShadowNav.

**Crater density at the real sites is not known.** No crater count
exists for haynes, s89_134e or s89_014e; draft item 16 asks for one. The
runs draw from Minton 2019's lunar range (`sim/settings.py`
`WorldRanges`), on average one crater of 10 m or more every 25 to 100 m.
A check needs a mapped crater near the route when it falls due, so sparse
ground makes checks late (paper-findings 18). The six densities show
where that breaks the plan.

**Dropped from version 1.**
- The 250 m spacing (`a24_growth`): not a row of the draft's Table 1.
- The dock contrast (C): each world draws its own dock error (sigma 0.7
  to 4.9 m above), read from summary `dock_reg_err_m`.
- The fleet table (E).
- The hand-check runs after the smoke test.

## Machine time

Measured on `fix-e95-cal2`, the first batch on drive's crater and
flood-lamp code: three 2 Scout x 2 sortie runs side by side, 48,931
Scout-steps in 1.83 h.

| run | site, spacing | Scout-steps | hours | Scout-steps per hour |
|---|---|---|---|---|
| w00003-4968c9a3 | haynes, 169.5 m | 18,454 | 1.76 | 10,485 |
| w00006-fd2533ca | s89_134e, 20 m | 12,505 | 1.05 | 11,910 |
| w00009-4a7953c4 | s89_014e, 338 m | 17,972 | 1.83 | 9,821 |

A Scout-sortie took 2,888 to 5,622 Scout-steps, 4,078 on average. Long
spacings take more: a check stop costs time on the Moon but few steps.
drive's flood-lamp calibration runs (`calibration/drive-crater-flood`)
replay ShadowNav traverses, not Scout-sorties, so they give no rate for
this plan.

**The plan's unit is the slowest run: 1.83 h for a 2 x 2 run, 0.46 h per
Scout-sortie inside one run, three runs side by side.** A run is one
process, so a call's wall time is set by its longest chain of runs, not by
its total Scout-sorties.

Each `sim.batch` call also makes one hand-check run after its batch
(`sim/batch.py` hand_checks): one Scout, the call's sorties per Scout. The
first call of each block keeps it; later calls pass `--no-hand-run`. The
hours below include it.

Disk: each run builds its own ground, about 90 MB, and keeps about 15 MB
per Scout-sortie (`fix-e95-cal2`: 59 MB of steps for a haynes 2 x 2).

## Before any batch run

1. **Fix spacing is a named policy** (`Settings.fixed_row`). Default
   `false_match`, 79 m; the others are `a24_growth`, 250 m, and `best`,
   358 m. e_fix measured per site set a spacing at which e_fix changed
   (paper-findings 15), so the per-site `own` spacing is a labelled case
   only. The stored bound restarts after a fix at the e_fix of the run's
   own row (`fix_spacing.e_fix_stored_m`); nothing comes from a
   calibration batch.
2. **Smoke test, about 1.4 h.** `sim.batch` has never run camera Scouts.
   The smallest run that can make a find, a second Scout's search with a
   verdict, and a drill is 2 Scouts x 1 full sortie (a 4 h sortie ends
   before a search). haynes, world 3, density 336:
   `python -m sim.batch --batch-id smoke-cam --worlds 1 --seed0 3 --jobs 1 --world-set crater_n_ge10_per_km2=336 --set site=haynes nav=camera n_scouts=2 sorties_per_scout=1`.
   A drill needs a confirmation, which no camera run has made yet; if
   none comes, that is reported, not forced.
3. **Done (no sim): `sim/figures.py` draws what the draft names.**

## Rule check before any number is used

Every batch's records go through `python -m sim.rule_check <batch>`
before any of its numbers is used. It tests every recorded step and event
against the rules the Scout claims to follow. Each rule is judged as the
Scout judges it: the map where the Scout believed it was when it chose the
step, the lidar map as it stood, the arc actually driven. A sample within
the record's float32 rounding of a cell edge gets the benefit of the doubt.
A turning step's slope is sampled every degree of heading, finer than the
step check's own samples. It prints one table, rules down the side, most
broken first, with each rule's worst case. Records only, no sim; about a
minute a batch.

**Reported, not judged.** The 22 h sortie length is the brief's plan value
(p. 6); the hard limit is the reserve. Under the table: each sortie's hours
past 22 h, and at each turn-back the return the Scout forecast against the
return it drove.

**What to do with a broken rule.** The batch's numbers wait until the
broken rule is fixed in the code and the batch rerun, or until the rule is
written down as a stated exception.

**What it cannot test.** The record lacks what these rules need:
- lidar slope cells some heading may cross (no gradient is recorded; the
  table counts the steps that cross one)
- the turn-back forecasts' inputs
- which steps are retrace steps
- the spacing of neutron readings

## Outputs, sources and runs

### Fields each output reads

Checked against `docs/handoffs.md`. "Not in the doc" means the code writes
the field (`sim/campaign.py` summary, by_sortie; `sim/batch.py` drills) but
the record format does not list it.

All of them are in `docs/handoffs.md`: the fields the code wrote without
listing them have been added.

| output | fields |
|---|---|
| Fig. 1a, return with reserve | summary `sorties_home_reserve`, `sorties`; world draw `crater_n_ge10_per_km2` |
| Fig. 1a, drill-site error | `drills.csv` `true_err_m`, `run_id` |
| Fig. 1a, beside it | summary `survey_err_p95_m` |
| Fig. 1b | by_sortie `sortie_n`, `fixes`, `sorties`, `false_match_rate`, `rim_points` |
| Time one fix costs | `check` events `fix_h`, `stop_s`, `detour_m`, `fixed`; summary `h_check` |
| Fleet table | summary `area_km2`, `finds`, `searches`, `confirmed`, `false_confirmed`, `h_wait`, `sorties_home_reserve`, `campaign_days` |
| Site table | record `fix_spacing`; `check` events `fixed`; summary `sorties_home_reserve`, `survey_err_p95_m`, `false_match_rate` |
| Dock registration | summary `dock_reg_err_m`; world draw `dock_reg_sigma_m` |
| Searches | `search_end` `result`, `combined_bound95`, `match_combined_bound95`, `bound_over_limit`; summary `search_bound_over_limit` |

### Drill-site error comes from real drills

The second Scout's search now always ends in a verdict. It runs out to the
radius both Scouts' bounds set. The deposit is confirmed if a matching
reading is recorded there (draft 4.4), and rejected otherwise.

The 6 m confirm limit, still assumed, no longer refuses a match. It sets
the `bound_over_limit` flag on the verdict. Before this, every camera search
ended `bound_too_large` and nothing was ever drilled.

So confirmed finds are drilled, and Figure 1a's drill-site error is the 95th
percentile of `true_err_m` over real drills (`drills.csv`), per density bin
and policy. Beside it is `survey_err_p95_m`: the 95th percentile of the
error over poses logged while surveying or searching, the error finds and
drills inherit.

How many drills each bin gets is not known until runs make them. The old
rule confirmed none. Bins with fewer than 20 drills are drawn hollow
(`sim/figures.py` MIN_DRILLS). Two other quantities are reported beside the
drill error:
- the share of confirmations flagged `bound_over_limit`
- the share of confirmations that were false (`false_confirmed`)

A confirmation under a large bound can land on the wrong deposit or on
none. That is the draft's caveat, now measured instead of assumed away.

### How many worlds give a usable spread

Return with reserve is a share of sorties, p. Its 95% interval half-width is
1.96 x sqrt(p(1 - p) / n). At p = 0.5:

| half-width | sorties per bin | worlds per bin at 4 sorties each |
|---|---|---|
| 0.10 | 96 | 24 |
| 0.15 | 43 | 11 |
| 0.20 | 24 | 6 |

Sorties in one world share its density, drift and dock error, so the real
interval is wider. The number of worlds is the floor.

Figure 1a has 4 density bins, splitting the draw range of 106 to 1,540 per
km² log-evenly: 106-207, 207-404, 404-789 and 789-1,540. Density is drawn
log-uniform, so each bin gets about a quarter of the worlds.

For Figure 1b, each sortie has 24 to 38 fixes and 7,000 to 16,000 rim
points (fix-e95-cal). False-match rates of 0.20 to 0.26 per rim point were
measured at density 336. With 3 worlds x 2 Scouts per sortie number, a fix
rate of 0.1 has a standard error of 0.022. That is enough to see a halving
over the campaign, not a 20% change.

### The runs

All runs use camera navigation, 22 h sorties, preplanned fixes, map
refinement on (except where Figure 1b turns it off) and the paper's
settings. Every call runs `--jobs 3`.

**Spacings** (`fixed_row`), each with its source:

| spacing | `fixed_row` | source |
|---|---|---|
| 79 m | `false_match` (default) | draft Table 1, worst traverse, 10 m limit (C23 Table 2 trajectory 1) |
| 250 m | `a24_growth` | A24 sec. V-C, 5 m growth between landmarks at 2% drift |
| 358 m | `best` | draft Table 1, best traverse (C23 trajectories 2 and 3) |

One spacing tighter than 79 m is added only if the first results need it.
It needs a new `fixed_row` row with its own source.

**Outputs per site and spacing**, all from the records:
- e_fix: 95th percentile of the true error just after a fix
  (`python -m sim.fix_e95`, which now splits by site and `fixed_row`)
- the true error before a fix (`check` `true_err_before_m`)
- the share of checks that find their landmark (`check` `fixed`)
- the two spacing flags (`fix_spacing.spacing_floored`,
  `no_achievable_spacing`)
- stuck events per run: the sum of by_sortie `stuck_events`, and `lost`
  events with reason `stuck`, counted apart from navigation losses
- the stored bound's coverage (share of steps whose true error lies inside
  `bound_stored`) by drift bin: the Scout plans with 2% (draft 4.2) while
  the world drifts at its draw of 1 to 4% (draft 4.6), so above 2% the
  bound understates by design (paper-findings 18)

#### Version 1: fits 60 h

| | what | sites | worlds | Scouts x sorties | cases | runs | hours |
|---|---|---|---|---|---|---|---|
| | smoke test | haynes | 1 (seed 3) | 2 x 1 | | 1 | 1.4 |
| B | Figure 1a, site table, dock result | haynes, s89_134e, s89_014e | 6 per site, drawn (seeds 1-6) | 2 x 2 | 79, 250, 358 m | 54 | 33.9 |
| C | dock registration contrast | the three | 1 (seed 1) | 2 x 2 | `dock_reg_sigma_m` 0.5 and 5 | 6 | 4.6 |
| D | Figure 1b | haynes | 1 (seed 3), density 336 | 2 x 4 | refinement on, off | 2 | 5.5 |
| E | fleet table | haynes | 1 (seed 3), density 336 | 1 to 5 x 2 | 79 m | 5 | 5.5 |
| | **total** | | | | | **68** | **50.9** |

That leaves 9.1 h of the 60 h for reruns.

How the hours come out (0.46 h per Scout-sortie in a run, three runs at a
time, plus the hand-check run):

- B: 54 runs of 1.83 h in 18 rounds of three, 32.9 h, plus 0.9 h.
- C: two calls (one per dock level), each three runs at once, 1.83 h;
  the first adds 0.9 h.
- D: two runs of 8 Scout-sorties side by side, 3.7 h, plus 1.8 h.
- E: runs of 2 to 10 Scout-sorties packed on three processes, 4.6 h, plus
  0.9 h.

**Spread.** B runs every spacing on the same 18 worlds. Per spacing that
is 72 sorties, about 18 per density bin: a half-width of about 0.23 on the
return share at p = 0.5. Per site and spacing it is 24 sorties, about
0.20. The comparison between spacings is paired, world by world, so their
difference is tighter than either.

#### Version 2: a half-width of 0.15

0.15 needs 43 sorties per density bin per spacing, so 172 per spacing: 45
worlds, 15 per site. B becomes 135 runs, 45 rounds of 1.83 h, **83.3 h**.
With the smoke test, C, D and E as in version 1, the total is **100.3 h**,
40.3 h over the budget.

**The commands.** Common to all: `--jobs 3 --set nav=camera
map_refinement=True n_scouts=<n> sorties_per_scout=<k>`.

- B: `--batch-id paper-b --worlds 6 --seed0 1 --sweep site=haynes,s89_134e,s89_014e --sweep fixed_row=false_match,a24_growth,best`.
- C: `--batch-id paper-c05 --worlds 1 --seed0 1 --world-set dock_reg_sigma_m=0.5 --sweep site=haynes,s89_134e,s89_014e`,
  then `paper-c5` with `dock_reg_sigma_m=5 --no-hand-run`.
- D: `--batch-id paper-d --worlds 1 --seed0 3 --world-set crater_n_ge10_per_km2=336 --set site=haynes sorties_per_scout=4 --sweep map_refinement=True,False`.
- E: `--batch-id paper-e --worlds 1 --seed0 3 --world-set crater_n_ge10_per_km2=336 --set site=haynes sorties_per_scout=2 --sweep n_scouts=1,2,3,4,5`.

## What was cut, and what it would cost

Version 1 against what each output would want, at the same unit:

1. **Figure 1a: 15 worlds per site and spacing to 6.** Half-width about
   0.23 instead of 0.15. Version 2 restores it for 49.4 h more.
2. **Figure 1b: one site, 4 sorties per Scout,** instead of three sites
   at 6. Four sorties show the start of the refinement curve only. Three
   sites at 6 would cost 13.8 h, 8.3 h more.
3. **Fleet: haynes only,** instead of haynes and s89_014e. Both would cost
   about 10.1 h, 4.6 h more.
4. **Straight-through fixes dropped,** the HANDOFF's comparison case. It
   remains a single run at haynes (proof-2x2 has one).
5. **No calibration block.** e_fix per site is now an output of B, at
   every spacing and across B's densities, so it costs nothing extra.
6. **Labelled cases, none run.**
   - Spacing `own`: its e_fix moves with the spacing it sets
     (paper-findings 15).
   - Confirm limit 10 m or none: the limit only flags verdicts, and the
     flag's threshold can be changed after the runs from
     `match_combined_bound95`.
   - Crater sizes 2.3 m and 50 m: these change false matches, so they
     touch Figure 1b, but no planned output asks for them.
   - Deposits tens of metres across, map cut, roughness: no Figure 1
     quantity depends on them.

## Risks

- **drive's detector calibration is still in progress.** Runs made before
  it are provisional. If it lands mid-batch, B restarts.
- **Stuck Scouts end sorties.** In `fix-e95-cal2` one of 12 sorties was
  lost stuck inside a mapped crater (s89_014e, S2-02), with its estimate
  18 to 30 m off. drive has the step-off rule. Stuck losses are counted
  apart from navigation losses (the `lost` event's `reason`, by_sortie
  `stuck_events`).
- **Long spacings make long runs.** The unit is the slowest measured run,
  s89_014e at 338 m. A 358 m run may take a little longer. If B runs slow,
  cut B's worlds before anything else.
- **Searches now always reach a verdict, and confirmed finds are drilled.**
  Each drill is a 1 h stop. Machine time follows Scout-steps, and a stop
  takes few, so the hours above should hold. The smoke test checks it.
