# The paper batch

The paper claims that Lantern tests whether ShadowNav closes a full PROSPECT
sortie, and a campaign of them, at real candidate sites. ShadowNav 2024
tested about 1 km with 2 or 3 landmarks. This plan says which runs produce
each number the paper needs, what they cost in machine time, and what was
cut to fit 60 hours. No run has been made for it.

## Machine time

Measured from the 28 Nov 2026 launch logs and summary rows. The unit is one
Scout-sortie: one Scout's full 22 h sortie, about 3,800 Scout-steps. The
measured range is 3,300 to 4,180 per sortie across the 2 Scout x 2 sortie
runs.

| how runs share the machine | measured | Scout-sorties per hour |
|---|---|---|
| three runs side by side (fix-e95-cal) | 43,307 steps in 1.26 h | 9.0 |
| one run alone (nav-after-haynes) | 12,706 steps in 1.40 h | 2.4 |

The plan uses three runs side by side, with a 20% margin: **7.5
Scout-sorties per hour, 0.133 h each.** One sim at a time on the machine
still holds. The three runs are one batch process, which is how fix-e95-cal
ran.

Running four or five side by side may be faster. The machine has 16 threads
and 15.7 GB, and a run takes about 1 GB. That is not measured.

Disk: each run builds its own ground, about 90 MB, and keeps about 11 MB per
Scout-sortie. The cut plan needs about 11 GB; 35.5 GB is free.

## Before any batch run

1. **Merge drive's rim-detector calibration.** drive found the detector
   weaker than ShadowNav 2024 Fig. 6b and is recalibrating it, so every e_fix
   measured so far is out of date.
2. **Smoke test, 0.3 h.** `sim.batch` has never run camera Scouts.
   Everything else in this plan runs through it: it draws crater density,
   drift and dock error per world, and `sim.live_runs` pins them. The camera
   sortie builds its own ground (`sim/campaign_camera.py` build_ground), so
   it should work. Check with:
   `python -m sim.batch --batch-id smoke-cam --worlds 1 --jobs 1 --set nav=camera n_scouts=1 sorties_per_scout=1 sortie_h=4`.
   Then look at the run in Mission Control.
3. **Two fixes to `sim/figures.py`, no sim needed:**
   - Figure 1a's top panel reads `sorties_completed`: survey done, two drill
     sites, 22 h and the reserve. The draft asks for the probability of
     returning with the reserve. That is `sorties_ok` over `sorties`
     (outcome `ok`).
   - Figure 1b plots wrong matches per fix and checks per sortie. The draft
     asks for the false-match rate and fixes per sortie. For camera runs,
     `by_sortie.csv` has `false_match_rate` (rim points paired with the
     wrong crater, the rate the paper quotes) and `fixes`.

## Outputs, sources and runs

### Fields each output reads

Checked against `docs/handoffs.md`. "Not in the doc" means the code writes
the field (`sim/campaign.py` summary, by_sortie; `sim/batch.py` drills) but
the record format does not list it.

| output | fields | in docs/handoffs.md |
|---|---|---|
| Fig. 1a, return with reserve | summary `sorties_ok`, `sorties`; world draw `crater_n_ge10_per_km2` | yes |
| Fig. 1a, drill-site error | `drills.csv` `true_err_m`, `run_id` | **no**: drills.csv fields are not in the doc |
| Fig. 1a, stand-in for it | summary `survey_err_p95_m` | yes |
| Fig. 1a, as `sim/figures.py` draws it now | summary `sorties_completed` | **no** |
| Fig. 1b | by_sortie `sortie_n`, `fixes`, `sorties` | yes |
| Fig. 1b, false-match rate | by_sortie `false_match_rate`, `rim_points` | **no** (camera additions) |
| Time one fix costs | `check` events `fix_h`, `stop_s`, `detour_m`, `fixed`; summary `h_check` | yes |
| Fleet table | summary `area_km2`, `finds`, `confirmed`, `h_wait`, `sorties_ok`, `campaign_days`, `searches` | all but `searches` |
| Site table | record `fix_spacing`; `check` events `fixed`; summary `sorties_ok`, `survey_err_p95_m`, `false_match_rate` | yes |
| Dock registration | summary `dock_reg_err_m`; world draw `dock_reg_sigma_m` | yes |

Also missing from the doc's summary row: `searches`, `confirm_rate`,
`search_bound_too_large`, `search_no_match`, `search_no_readings`,
`search_combined_bound_med_m`, `sortie_h_mean`. The code marks them "not in
the handoffs list yet".

### Drill-site error has no drills to come from

No camera run so far has confirmed a find. Every search has ended
`bound_too_large`: the two Scouts' combined bound against the 6 m confirm
limit. Drills follow only confirmed finds. So the 95th-percentile drill-site
error cannot be measured from drills in any affordable batch.

The plan uses `survey_err_p95_m` instead, with its label. It is the 95th
percentile of the true error over poses logged while surveying or
searching, the error that finds and drills inherit (`sim/campaign.py`
`_survey_err_p95`). `sim/figures.py` already draws it as a separate panel.

The labelled case with no confirm limit would make drills happen. Figure 1
depends on it only through the drill-site panel, so it is cut (below).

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
km² log-evenly: 106-208, 208-405, 405-790 and 790-1,540. Density is drawn
log-uniform, so each bin gets about a quarter of the worlds.

For Figure 1b, each sortie has 24 to 38 fixes and 7,000 to 16,000 rim
points (fix-e95-cal). False-match rates of 0.20 to 0.26 per rim point were
measured at density 336. With 3 worlds x 2 Scouts per sortie number, a fix
rate of 0.1 has a standard error of 0.022. That is enough to see a halving
over the campaign, not a 20% change.

### The runs

All runs use camera navigation, 22 h sorties, preplanned fixes, map
refinement on (except where Figure 1b turns it off) and the paper's
settings.

**"own" spacing** means the draft 4.2 rule: the site's measured e_fix plus
2% of the distance since the last fix, kept under 10 m. A site whose e_fix
is at or above 10 m runs at the 20 m minimum spacing and is flagged.
**"draft" spacing** means `fixed_row=false_match`, the draft's own 79 m.

| | what | sites | worlds | Scouts x sorties | cases | Scout-sorties | hours |
|---|---|---|---|---|---|---|---|
| A | calibration: e_fix per site | haynes, s89_134e, s89_014e, nobile | 1 each, the live_runs seeds (nobile seed 1) | 2 x 2 | density 336 | 16 | 2.1 |
| B | Figure 1a; also the dock result | haynes, s89_134e, s89_014e | 8 per site, drawn (seeds 1-8) | 2 x 2 | spacing own, draft | 192 | 25.6 |
| C | dock registration contrast | haynes, s89_134e, s89_014e | the live_runs seed per site | 2 x 2 | `dock_reg_sigma_m` 0.5 and 5 | 24 | 3.2 |
| D | Figure 1b | haynes, s89_134e, s89_014e | 1 per site, density 336 | 2 x 6 | refinement on, off | 72 | 9.6 |
| E | fleet table | haynes, s89_014e | 1 per site, density 336 | 1 to 5 x 2 | own spacing | 60 | 8.0 |
| | smoke test | haynes | 1 | 1 x 1 (4 h) | | | 0.3 |
| | **total** | | | | | **364** | **48.8** |

That leaves 11.2 h of the 60 h for reruns: drive changes, a failed run, or
the smoke test sending the batch back to code.

**What each output comes from:**

- **Figure 1a: B.**
  - 24 worlds per spacing, about 6 per density bin, so about 24 sorties per
    bin per spacing: a half-width of about 0.2.
  - The "own" spacing uses each site's e_fix from A, measured at density
    336. It is not re-measured per density bin.
- **Figure 1b: D.** Sortie number 1 to 6 per Scout, refinement on against
  off, 3 worlds.
- **Time one fix costs: every run.** From the `check` events: median and
  95th percentile of `fix_h`, `stop_s` and `detour_m` over fixed checks, per
  site. No runs of its own.
- **Fleet table: E.** 1, 2, 3, 4 and 5 Scouts, 2 sorties each, at 2 sites.
  It reports area surveyed, finds, searches, confirmations, dock wait hours
  and returns with reserve.
- **Site table: A plus B.** Per site:
  - e_fix, spacing and flags (from A)
  - the share of checks that saw no rim
  - return with reserve and survey error at its own worlds (from B)

  nobile has calibration runs only.
- **Dock registration: B and C.**
  - B draws `dock_reg_sigma_m` from 0.5 to 5 m per world, so its 48 runs
    give return and survey error against `dock_reg_err_m`, stratified by
    density bin.
  - C is the direct test of the explanation for s89_134e. Each site's own
    world runs twice: once with dock error drawn from sigma 0.5 m, once from
    5 m. Everything else stays the same.

**The commands.** Each is one `sim.batch` call with `--jobs 3`. Settings
common to all: `--set nav=camera sorties_per_scout=<k> n_scouts=<n>
map_refinement=True`. Sweeps:

- A: `--sweep site=haynes,s89_134e,s89_014e,nobile` with density pinned by
  `--world-set crater_n_ge10_per_km2=336`.
- B: `--worlds 8 --sweep site=... --sweep fixed_row=own,false_match`.
- C: `--world-set dock_reg_sigma_m=0.5` and then `=5`.
- D: `--sweep map_refinement=True,False`.
- E: `--sweep n_scouts=1,2,3,4,5`.

Seeds for A, C, D and E are the live_runs seeds (haynes 3, s89_134e 6,
s89_014e 9), so they repeat the worlds already studied.

## What was cut, and what it would cost

The uncut plan gives a 0.15 half-width in Figure 1a, three fix policies and
the full fleet table:

| | uncut | Scout-sorties | hours |
|---|---|---|---|
| Figure 1a | 3 spacings (own, draft, straight-through fixes) x 44 worlds x 4 | 528 | 70.4 |
| Figure 1b | 4 worlds x 2 (refinement on, off) x 2 Scouts x 16 sorties (a month) | 256 | 34.1 |
| Fleet | 3 sites x (1+2+3+4+5) x 2 | 90 | 12.0 |
| Dock contrast | 3 sites x 2 levels x 2 seeds x 4 | 48 | 6.4 |
| Calibration, smoke | | 16 | 2.4 |
| **total** | | **938** | **125.3** |

Cut to 48.8 h (the five savings below add to 76.5 h):

1. **Figure 1a: 44 worlds to 24 per spacing, half-width 0.15 to about 0.2.**
   Saves 32.0 h over the three spacings.
2. **Figure 1a: straight-through fixes dropped,** the HANDOFF's comparison
   case. Saves 12.8 h at 24 worlds. It remains a single run at haynes
   (proof-2x2 has one).
3. **Figure 1b: 16 sorties per Scout to 6, 4 worlds to 3.** A month of
   sorties shows the whole refinement curve; 6 shows its start. Saves 24.5 h.
4. **Fleet: 3 sites to 2.** s89_134e is out; its fixes fail on their own,
   which would swamp the fleet effect. Saves 4 h.
5. **Dock contrast: 2 seeds per site to 1.** Saves 3.2 h.
6. **e_fix per density bin: not measured.** "Own" spacing at low density
   uses the e_fix measured at 336. It would cost 6.4 h, for 4 bins x 3
   sites.
7. **Labelled cases, none run.**
   - Confirm limit 10 m or none: it would make drills and the real
     drill-site error, but only on top of B (25.6 h more).
   - Crater sizes 2.3 m and 50 m: these change false matches, so they touch
     Figure 1b, but no planned output asks for them.
   - Deposits tens of metres across, map cut, roughness: no Figure 1
     quantity depends on them.

## Risks

- **drive's detector change can move every e_fix.** A, then everything that
  uses "own" spacing, waits for it.
- **s89_134e's e_fix may stay above 10 m.** Then all its "own" runs fix
  every 20 m. That is a result, not a fault to tune.
- **Stuck Scouts end sorties.** One in four sorties at haynes was lost stuck
  today. drive has it. Until fixed, losses from being stuck should be
  counted separately from losses from navigation (the `lost` event's
  `reason`).
- **The 7.5 per hour rate is from one parallel batch.** If B runs slower,
  cut B's worlds before anything else.
