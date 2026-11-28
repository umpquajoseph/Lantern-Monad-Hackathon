# Audit: can the sim's numbers be defended in the paper?

The claim under test: a reviewer who reads the paper's method section and the
sim's list of constants will find every number either sourced correctly or
honestly stated as assumed, and no assumption decides the headline results.

**The claim is false on its second half.** The citations hold up: of about 90
cited numbers re-read in their sources, none is misquoted, and six comments
carry a wrong reason or a wrong reading. But four assumed or borrowed choices
decide the paper's camera findings, and two code defects change what a run
reports. Every cited page below was opened in `docs/sources/`. No code was
changed and no sim was run. The two plots named below were read back from the
existing run files.

## Decisions for the product owner

Most damaging first. "Finding N" is the numbered finding in
`docs/paper-findings.md`.

### 1. How often a Scout stops to fix its position is borrowed from ShadowNav's worst test, not from the Scouts

- **Problem.** A camera Scout fixes its position every 79 m because the
  draft's Table 1 takes ShadowNav 2023's worst traverse (final error 3.84 ±
  2.78 m, 95th percentile 8.4 m) and asks it to stay inside a 10 m drill-site
  limit at 2% drift. That spacing, plus the cost of each half survey, is
  Finding 2: "fixes fill the sortie" and the Scout surveys a seventh of the
  ground.
- **Sources.** ShadowNav 2023 Table 2 gives end-of-traverse errors, not
  errors just after a fix. The draft flags this itself (item 10). ShadowNav
  2024 sec. V-C says error growth between landmarks "should be no more than
  5 m-6 m", which at 2% is 250 to 300 m between landmarks. Its simulated
  traverses used 2 or 3 landmarks over 536 to 1,058 m. Lantern's own
  preplanned fixes leave a median true error of 1.4 m (Finding 2's table),
  better than any ShadowNav row.
- **Options.** (a) Keep 79 m and say it is the draft's conservative rule from
  ShadowNav's worst case. (b) Set the spacing from the Scouts' own error after
  a fix, measured in calibration runs. (c) Use ShadowNav 2024's 5 to 6 m
  growth rule, about 250 to 300 m.
- **Recommendation.** (b) as the main case, with (a) and (c) as labelled
  cases. The spec says the Scouts navigate by their own camera. Their fix
  spacing should come from their own fixes.
- **Cost.** A small code change, one calibration batch, then a rerun of every
  camera batch.

### 2. The Scout's 95% position bound is too small half the time, and the resource map stores that bound

- **Problem.** In `proof-2x2-fix`, the true position lies outside the
  filter's own 95% bound on 44 to 72% of steps. Scout 2's error grew from 5
  to 15 m over seven hours while its bound stayed at 1.2 to 3 m (plot
  `bound_vs_err.png`, notes folder). Once the error passes about 5 m, the
  half survey circles the wrong place, sees no rim, and the error grows
  unchecked: 16 of the 22 checks in that stretch saw no rim. The find was
  logged with a 1.8 m bound and searched with radii built from these
  bounds (Finding 3).
- **Sources.** ShadowNav's own filter is also overconfident: Table 2 reports
  1.84 m of uncertainty against 3.84 m of error on trajectory 1, which is why
  the draft schedules fixes by distance (sec. 4.2). ShadowNav 2024 sec. V-C:
  "The filter is only able to localize reliably within 5 m". The probable
  cause in Lantern, UNVERIFIED: the filter spreads its particles by random
  noise of 2% of each 2 m step, which grows with the square root of distance,
  while the true drift is a steady 2% bias that grows in proportion to
  distance. Particles carry no drift in their scale error, so resampling
  collapses it. The spread then depends on the sim's step length.
- **Options.** (a) Report the bound's failure as a finding: the method cannot
  supply the position confidence the draft's sec. 4.4 resource map needs.
  (b) Make the filter's spread per metre, not per step, and run the labelled
  scale-drift case, then measure how often the bound holds. (c) Store a
  bound from the drift rule (draft sec. 4.2) instead of the filter's.
- **Recommendation.** (a) now. It is a real result and faithful to
  ShadowNav. Then (b), so the result does not hang on the 2 m step.
- **Cost.** (a) is a paragraph. (b) is a small change to the filter and a
  rerun.

### 3. Driving rules the brief contradicts make every drive three times longer than the route

- **Problem.** Scouts in `proof-2x2-fix` spent 2.6 to 3.7 hours driving for
  each hour a straight drive would take. The assumed rules behind this: 2 m
  steps, at most 20 degrees of turn per step, turns in place at 5 degrees a
  second, and the steering thresholds. Time spent driving decides how much
  ground a sortie covers and when it turns back (Finding 2, Figure 1a).
- **Sources.** Brief p.6: four wheels, "each its own drive and steer
  module". VIPER, the precedent, steers each wheel ±50° and drives
  omnidirectionally (Bluethmann 2024, p.4 and p.5). No source gives a
  turning limit for the Scout.
- **Options.** (a) State the rules as assumed and report the overhead.
  (b) Let the Scout crab and turn in place as independently steered wheels
  allow, at a sourced or stated turn rate. (c) Sweep the turn limit.
- **Recommendation.** (b). The `drive` worker already owns these rules for
  the position-check loops, so it belongs in that work.
- **Cost.** Part of the `drive` worker's change, then a rerun.

### 4. A Scout that turns back before reaching the crater floor drives down to the floor first

- **Problem.** The way home is always "route to the floor entry, then up
  the corridor". In `check-2026-11-28` the Scout turned back 13 seconds after
  launch, 2 m from the dock. It then drove 800 m away and back, 3.3 km in
  9.5 h with 19 position checks, on a 4 h sortie (plot `check_return.png`).
  Any turn-back during the descent does this: a camera, lamp or sensor fault,
  or the time and energy rules. It inflates the energy and time of failed
  sorties, which feed the return-with-reserve probability of Figure 1a. The
  estimate of the distance home has the same error.
- **Source.** None needed. It is a defect.
- **Options.** (a) Fix it: home from where the Scout is. (b) Leave it and
  exclude faulted sorties.
- **Recommendation.** (a), by whoever holds the sim slot.
- **Cost.** A small code change.

### 5. Whether a find is confirmed rests on three assumed numbers

- **Problem.** Finding 3, "corroboration fails on the 6 m rule", is set by
  the 6 m limit on the two Scouts' combined bound, the 1 m sensor footprint,
  and the 4 m search grid. All three are assumed. The draft's own wording
  ("well below the deposit radius and the spectrometer footprint", sec. 4.4)
  cannot be met with a 1 m footprint (Finding 7).
- **Sources.** VIPER's spectrometer measures hydrogen at a horizontal
  resolution "no greater than 5 m" (VIPER plan, L2-SPL-5). The brief's "~1 m"
  (p.5) is the depth sensed, not the footprint. Lantern reads ice at a point
  within 1 m of the rover.
- **Options.** (a) State all three as assumed and sweep the limit (6, 10 m,
  none). (b) Ask area 1 for the footprint and the deposit size the draft
  needs (draft items 4 and 14). (c) Average each reading over a 5 m footprint,
  as VIPER's instrument resolves.
- **Recommendation.** (b), with (a) until area 1 answers. (c) once the
  footprint is set.
- **Cost.** (a) is one batch. (c) is a small change to how a reading is made.

### 6. The ice the Scouts look for has no source

- **Problem.** Each site holds 3 to 12 deposits, each 3 to 12 m in radius,
  scattered evenly, each shaped as a bell curve that equals 1 wt% at its
  radius. None of this is sourced, and the shape carries no label at all. A
  deposit with a radius under about 9 m can lie wholly between survey lanes
  20 m apart, so these numbers set how many finds a run makes.
- **Sources.** No source in `docs/sources/` gives a deposit shape. VIPER's
  plan says the "ore body" must be understood "at the scales of 10s to 100s
  of meters" (sec. 1.1) and requires lateral distribution "at the decimeter
  scale" (L1 1.1). The peak range comes from LCROSS via the brief (p.12).
- **Options.** (a) Label the shape assumed and keep it. (b) Add a case with
  deposits tens of metres across, the scale VIPER's plan names. (c) Ask area
  1 for a deposit model.
- **Recommendation.** (a) now, with (b) as a labelled case, and (c).
- **Cost.** The label is one comment. The case is one batch.

### 7. The ground holds only craters 7.5 to 20 m across

- **Problem.** Each run adds only craters 7.5 to 20 m wide to the LOLA map.
  That is the range ShadowNav detects reliably, used as the range of craters
  that exist. Smaller craters, whose rims the camera also sees at close
  range, would add false matches. Craters 20 to 50 m wide are poorly
  resolved by LOLA, whose returns lie about 14 m apart, and are not added.
- **Sources.** ShadowNav 2024 Fig. 6 and sec. V-B: its field craters ran 5 to
  25 m; all but the smallest and largest were detected within 20 m, and a
  7 m crater was lost only beyond 15 m. Minton 2019 sec. 1.2: the
  equilibrium slope of 2 holds at all small sizes. The sim's own terrain
  code once drew craters down to 2.3 m (ShadowNav 2023 Table 1's smallest).
- **Options.** (a) State it. (b) Add two labelled cases: craters down to
  about 2.3 m, and craters up to about 50 m. (c) Make the wider range the
  main case.
- **Recommendation.** (a) and (b). The roughness already stands in for small
  relief when judging slopes, so a main-case change would count it twice.
- **Cost.** Two batches. Small craters raise the render cost.

### 8. The lidar is in the design, but none of its numbers are

- **Problem.** The premise that no source gives the rover a lidar is wrong.
  Brief p.5 lists "Stereo cameras, lidar, wheel data" for both vehicles; p.9
  gives area 3 "stereo, lidar and lighting"; draft sec. 4.6 gives each
  Scout "a forward lidar for hazards and slopes". What no source gives is
  the lidar's range, field of view, beam pattern, noise or hazard rules, and
  the lidar's hazard map decides where Scouts drive and get stuck. The draft
  also asks for rock detection (item 19) and rocks turned on (item 23);
  the sim has neither.
- **Options.** (a) State every lidar number as assumed and cite the brief and
  draft for the sensor. (b) Ask area 3 or 4 for a reference instrument
  (draft item 17). (c) Sweep range and field of view.
- **Recommendation.** (a) now, (b) before the figures.
- **Cost.** (a) is wording. (c) is two batches.

### 9. The site table depends on three assumed screening thresholds

- **Problem.** Finding 10 says Shoemaker, Haworth, Faustini, Shackleton and
  de Gerlache fail and three small unnamed PSRs pass. That rests on a dock
  sunlit at least 30% of the time at ground level, at least 1 km² of floor,
  and a 3 km reach, all assumed. The reach's stated reason, "1.5 km descent
  plus half the 4 km survey", adds to 3.5 km, not 3 km.
- **Sources.** Brief p.3: the dock plugs into a 20 m Power Tower, which
  "sees more sun than the ground", as the code itself notes. Brief p.6 gives
  the 1.5 km descent and 4 km survey.
- **Options.** (a) State the thresholds and fix the reach's reason. (b) Sweep
  sunlit share (20, 30, 40%) and reach (3, 3.5 km). (c) Judge the dock by
  sunlight at the tower's top.
- **Recommendation.** (a) and (b). (c) needs a sun map at height, which no
  source in hand gives.
- **Cost.** Screening reruns only; no camera runs.

## Named problems: what is settled

| Problem | Verdict |
|---|---|
| No source gives the rover a lidar | False. Brief p.5 and p.9 and draft sec. 4.6 name it. Its numbers are unsourced: decision 8. |
| Craters only 7.5 to 20 m | True and unlabelled as a choice of existence range: decision 7. |
| Ice deposit shape has no source or label | True: decision 6. |
| Roughness spectral slope "assumed" in the terrain code but cited to Barker 2021 in the settings | No conflict in the number. The code's field is two-dimensional with power falling as k⁻⁴, which is a Hurst exponent of 1, Barker 2021's fit (sec. 4, Fig. 10). Only the label is wrong: `fix without asking`. |
| Filter starts at 1 m (ShadowNav 2023 sec. 1) though sec. 6B ran at 3 m | The source contradicts itself: sec. 1 says "3-sigma uncertainty of 3 m", sec. 6B says σ₀ = 3 m and Fig. 11 starts near 3 m. Campaign camera runs never use the 1 m: the start spread is rescaled to the dock-registration bound, 6 m at 95% (σ ≈ 2.4 m), which is assumed. The 1 m matters only to the ShadowNav comparison, which uses 3 m. State the dock bound as assumed. |

The area 3 draft on each: it names the lidar (sec. 4.6) and leaves its specs
to items 17 and 19. It says nothing on crater sizes, deposit shape or the
starting uncertainty. It cites ShadowNav 2023 for the drift rule (sec. 4.2)
and leaves the confirm rule open (items 4 and 14).

## Other things a viewer would call wrong

From `proof-2x2-fix` and `check-2026-11-28`, besides decisions 2 and 4.

- **Power use moves with top speed and sortie length.** The per-activity
  draws are rescaled in every run so a nominal sortie averages 205 W, so the
  always-on load (lamp, computer, instruments) changes when top speed or
  sortie length is changed. At 0.10 and 0.20 m/s it is about 56 and 80 W; in
  the 4 h check run the whole Scout drew 53 W and the always-on load was
  18 W. ShadowNav 2024's field lamp alone drew 50 W (sec. IV-B). The top-speed
  sweep is in Figure 1, so this matters: `fix without asking` (scale once at
  the baseline sortie, then hold the draws fixed).
- **Sorties in `proof-2x2-fix` all turned back on time with 3.3 to 3.8 kWh
  left of 7.9**, against a 2.0 kWh reserve. Time, not energy, limits a
  sortie. That follows from decisions 1 and 3, not from a separate defect.

## Citation table

Every page was opened in its PDF or text copy. `confirmed`: the source says
it. `wrong`: the source says something else (given). `reading`: the quote is
right but how the code applies it is Lantern's own choice, which the paper
should state. `not found`: no copy in `docs/sources/`.

| Number in the sim | Cited to | Status |
|---|---|---|
| 2-3 Scouts on one dock | brief p.5 | confirmed |
| 1 pathfinder Scout; 3 by 2030 | brief p.6-7 | confirmed |
| 16 sorties a month | brief p.6 | confirmed. The brief's own 31 h cycle gives about 23 a month. |
| 3 h recharge at 1.5 kW | brief p.6 | confirmed |
| Up to 11 days without contact | brief p.6 | confirmed |
| 22 h sortie, 1.5 km descent, 4 km survey, 2 drill sites | brief p.6 | confirmed |
| 7.9 kWh in 4 cartridges; 25% reserve | brief p.6 | confirmed |
| 1.6 m mast; 1.55 m width | brief p.6 | confirmed |
| 6 h turnaround (31 - 22 - 3) | brief p.6 | confirmed |
| 15° route limit | brief p.7 | confirmed |
| ~1 wt% find threshold | brief p.9 | confirmed; the brief calls it assumed |
| 5.6 wt% richest deposit | brief p.12 (LCROSS) | confirmed |
| Stereo cameras only, no lidar | brief (lidar code, assumptions list) | **wrong**: brief p.5 and p.9 name a lidar |
| Top speed 15 cm/s; sweep 10-20 | draft 4.1, item 2 | confirmed |
| 205 W or 270 W average load | draft 4.6, item 3 | confirmed |
| Star tracker | draft 4.6, item 5 | confirmed |
| 5 or 10 m drill-site limit | draft Table 1, item 4 | confirmed |
| 5 min per fix | draft 4.2, item 11 | confirmed |
| 95th percentile = mean + 1.645 s.d. | draft 4.2 | confirmed |
| 80 m and 358 m fix spacing | draft Table 1 | confirmed (79.3 m unrounded) |
| 2.8-3.0 m error after a good fix | draft Table 1 | confirmed |
| Drift 1-4% across worlds | draft 4.6 | confirmed |
| Map refinement; sightings rule open | draft 4.3, item 12 | confirmed |
| Search radius from both bounds | draft 4.4, item 14 | confirmed |
| Dock registration open | draft 4.2, item 15 | confirmed |
| Camera at mast top | draft item 24 | confirmed |
| 2% odometry drift | C23 sec. 1 | confirmed |
| 2% odometry noise, used as 1σ of each particle's scale error | C23 sec. 6B | reading |
| Start uncertainty 1 m | C23 sec. 1 ("3-sigma ... 3 m") | confirmed; sec. 6B uses σ₀ = 3 m |
| Final errors 3.84±2.78, 1.75±0.78, 1.68±0.70 m; uncertainty 1.84±1.12, 1.32±0.76, 1.39±0.61 m | C23 Table 2 | confirmed; row order follows the caption |
| LROC resolves craters of about 10 m | C23 sec. 4A | confirmed |
| LROC DEMs 0.5-5 m per pixel | C23 sec. 1 | confirmed |
| Depth/diameter 0.033-0.125 | C23 Table 1 | confirmed (computed from its ten craters) |
| 100 particles, resample below 50 | C23 sec. 6B | confirmed |
| 80% of the leading arc at 10 m | C23 sec. 1, contribution 2 | confirmed |
| Edge kept on a positive far-side slope or too little stereo | C23 sec. 3A | confirmed |
| Far edge dense at 5 m, sparse at 10 m | C23 p.8 | confirmed |
| Two scales of fractal texture; Hapke | C23 sec. 4A; A24 sec. IV-A | confirmed |
| Craters 7.5-20 m detected reliably | A24 p.10, Fig. 6 caption | confirmed |
| 0.26 m baseline, 5,120 × 3,840 px, 60° field of view | A24 sec. IV-B | confirmed |
| Lamp 0.2 m below the camera; heights 1.5, 2.5, 3 m tested | A24 sec. IV-A | confirmed |
| Stereo RMS 0.22/1.15/1.48/2.34 m; holes 6.71/27.53/50.30/88.38% | A24 Table 1 (SGBM, 1.5 m, -0.2 m, medium) | confirmed against the rendered table |
| Disparity noise 5.9 px | A24 Table 1, derived | confirmed arithmetic (f = 4,434 px, fB = 1,153 px·m) |
| Additive particle noise, 2% | A24 sec. III-E1, Table 2 | reading: "standard deviation based on p", per what length not stated |
| Heading from the star tracker; 2D filter | A24 sec. III-A | confirmed |
| No update beyond 20 m from a rim | A24 sec. III-E2 | confirmed |
| Front half of the rim only | A24 sec. III-E2 | confirmed |
| Rig moved from 20 m to 5 m | A24 sec. IV-B | confirmed |
| Half-survey points 7-13 m from the rim | A24 sec. V-C1 | confirmed |
| 1 min exposure stops every 10 m; 10 min batch stop | A24 sec. V-D | confirmed. reading: Endurance-A's stops are along the whole traverse; Lantern takes them only during fixes |
| Observation points 10 m apart on the half circle | A24 sec. V-D | reading: the 10 m is the traverse's exposure interval |
| 2-3 landmarks per traverse | A24 Table 2 | confirmed |
| 10 m craters 100 m apart (fresh) to 10 m (old) | A24 sec. I | confirmed (also C23 sec. 1) |
| Processing fits inside the stops | A24 sec. V-D, Table 4 | confirmed |
| 0.5 wt% at 3σ while roving at 10 cm/s | VIPER plan sec. 3.2.1; Andrews 2020 | confirmed |
| 5 m horizontal resolution | VIPER plan L2-SPL-5 | confirmed |
| 0.13 wt% background above 88° | LEND abstract | confirmed. **wrong** reason: "every Lantern site is poleward of 88 S" is false for Nobile (85.4 S), where the abstract gives 0.095 wt% above 80° |
| Slopes up to 15° (requirement) | Bluethmann 2024 p.4 | confirmed |
| Steering ±50°; omnidirectional driving | Bluethmann 2024 p.4-5 | confirmed |
| 15° pitch and ±15° roll | Rezich 2025 | not found: no copy in `docs/sources/` |
| 15° slopes and 20 cm steps (design limit) | Fong 2025, 2026 p.22 | confirmed |
| Fractal upscaling to 4 cm; craters from size-frequency studies | Fong 2026 p.29 | confirmed |
| Strategic plans on 20 m LOLA maps; tactical on 1 m | Ennico-Smith 2023 | confirmed |
| Height error 0.30-0.50 m, slope 1.5-2.5° | Barker 2021 abstract | confirmed |
| Track geolocation 10-20 cm | Barker 2021 abstract | confirmed |
| Hurst exponent about 1 | Barker 2021 sec. 4, Fig. 10 | confirmed |
| Roughness spectrum "assumed" | terrain code | **wrong** label: k⁻⁴ in 2D is Barker's H ≈ 1 |
| Geolocation 1.00/1.00/0.15 m, conservative | Barker 2023 p.10 | confirmed |
| ~20 m/pixel effective resolution | Barker 2023 sec. 2 | confirmed |
| Hemmi DTMs resolve features of about 10 m; NoData in shadow | Hemmi 2025 | confirmed (section numbers not checked) |
| Median 17 m slope 7.6°, Hurst 0.95 at the south pole | Rosenburg 2011 Table 1 | confirmed |
| Geometric saturation 0.385 r⁻² (r radius) | Minton 2019 sec. 1.2 | confirmed |
| Equilibrium 0.69-10% of saturation | Minton 2019 sec. 1.2 | confirmed numbers. reading: 0.69% is Xiao and Werner's low end (0.69-3.9%), 10% is Gault's high end (1-10%); the range joins two studies |
| 336 per km² of 10 m and up (Fit 1, 2.2%) | Minton 2019 sec. 1.2 | confirmed |
| Size-frequency slope 2 (Fit 2: 1.8) | Minton 2019 sec. 1.2 | confirmed |
| Crater counts complete from 18 m; geolocation ~20 m; sizes may be overestimates; PSRs slightly less cratered | Mazarico 2025 | confirmed |
| Image 5.2 km × 144 km; 1.7 m pixels | ShadowCam factsheet | confirmed (the terrain position calls 1.7 m UNVERIFIED; it is now verified) |
| Rover-sized patch, best-fit plane | Goldberg 2002 sec. 4 step 3, p.6 | confirmed |
| Min cell coverage 0.5; max idles 2,000 | Goldberg 2002 Table 1, p.6 | confirmed |
| Old-highland Hapke parameters | Xu 2020 Table 1 | confirmed: bounds only, as `docs/SOURCES.md` says |

Not checked: the PGDA datasets themselves (they are data, not documents),
Colaprete 2010 (cited only through the brief), Hiesinger 2012 and Boazman
2022 (never read, as `docs/terrain/position.md` says).

## Ranked assumptions

How a constant was judged read by a camera run: it is used in the camera
sortie (`sim/campaign_camera.py`), in a module its step loop calls (scene,
vision, lidar, filter, rover planner), or in the sortie rules it inherits
from `sim/campaign.py`, found by searching for each name. Branches were not
traced one by one. "Moves" names the finding it can move.

### High: can move a headline number

| Assumed | Moves | Label |
|---|---|---|
| Fix spacing from ShadowNav's worst row | Finding 2, Figure 1a | decision 1 |
| Filter noise per 2 m step; no scale drift; 2 m step | Finding 3; every stored bound | decision 2 |
| Turn limit 20° per step, turn rate 5°/s, steering thresholds, look-ahead | Finding 2, Figure 1a | decision 3 |
| Return route through the floor entry | Figure 1a | decision 4 (defect) |
| Confirm limit 6 m; footprint 1 m; search grid 4 m; search radius factor 1 | Finding 3, fleet table | decision 5 |
| Deposits: 3-12 per site, 3-12 m radius, shape, even spread; lanes 20 m apart | finds per run, fleet table | decision 6 |
| Crater sizes 7.5-20 m only | Figure 1a, false-match rate | decision 7 |
| Every lidar number; no rocks | Findings 2 and 5 | decision 8 |
| Dock sunlit 30%, floor 1 km², reach 3 km | Finding 10, site table | decision 9 |
| Starting map: 2 m position error, 2 m size error, 0-20% missing | Finding 4, false-match rate | state as assumed in the paper. No source gives a crater-position error for a DEM map |
| Dock registration error 0.5-5 m; believed bound 6 m | Finding 3, start of every sortie | state as assumed in the paper (draft item 15) |
| Landmark within 40 m of route; may start 40 m early; checks at least 20 m apart; at most 10 per leg; route-ratio guard 1.5 plus 10 m | Finding 2 | state as assumed in the paper. The `drive` worker owns these |
| Photo stops 10 m outside the rim | Finding 2 | state as assumed; inside ShadowNav 2024's 7-13 m |
| Power split 150 / 60 / 300 W, rescaled per run | Figure 1a, speed sweep | `fix without asking`: scale once at the baseline (see above) |

### Medium: changes runs, unlikely to flip a finding alone

| Assumed | Label |
|---|---|
| Odometer noise 0.5% of each step; heading noise 0.0005 rad per step (unused with a star tracker) | state as assumed in the paper |
| Render 640 × 480; camera 15° below level; lamp cone 15°/32°; exposure at 5 m; full well 6,000 e⁻, read noise 2 e⁻ | state as assumed in the paper |
| Rim tests: 25 grey levels, 0.15 m depth jump, 25 px fragments, 80 points per frame, 3-20 m range, 0.2-2.5 m far window, 5 points, 5 px joins, test order | state as assumed in the paper |
| Stereo holes on single pixels | state as assumed in the paper |
| Sighting: 12 points, 0.5 m fit, 1 m position and 20% size error; added after 2 sightings within 3 m and 30% | state as assumed in the paper (draft item 12) |
| Crater depth ratio jitter 10%; rim height 20% of depth | state as assumed in the paper |
| Ejecta to 3 radii, thickness falling as (r/R)⁻³ | `fix without asking`: Minton 2019 sec. 1.4.2 gives a continuous blanket within 2-3 radii, thickness as (r/R)⁻³ (McGetchin 1973) |
| LOLA smoothed by one pixel before upsampling | state as assumed; checked against Hemmi's 1 m map (position row 2) |
| Roughness amplitude 0.035 m | state as assumed. `fix without asking`: the match to Hemmi's 1 m map was made with the old 2 m slope test; the planner now uses the footprint plane. Repeat the comparison with the footprint test (a bench script, no sim slot) |
| Roughness only below 10 m | state as assumed (LOLA's grid limit) |
| Dock clear of crater rims by 10 m | state as assumed |
| Filter compares each rim point with 6 nearest craters | state as assumed |
| Faults 1% per part per sortie; 24 h out of service; one contact loss a month | state as assumed in the paper |
| Drill takes 1 h; at most 4 searches per sortie; reading within 25 m joins a find | state as assumed in the paper |
| Waypoint reached at 1 m; skipped after 40 steps; blocked goal reached at 2 m; retrace 50 m; stuck after 1 h within 10 m | state as assumed in the paper |
| Footprint square, length equal to the brief's width; half width 0.83 m from the 3D model | state as assumed in the paper |
| One reading every 5 m, no stop | state as assumed; it sets the noise per reading through the VIPER scaling |
| Background hydrogen 0.13 wt% at Nobile | `fix without asking`: LEND abstract, 0.095 ± 0.01 wt% above 80° |
| Site reach "1.5 km + half of 4 km" = 3 km | `fix without asking`: the sum is 3.5 km; change the number or the reason (decision 9) |
| Roughness spectral slope label | `fix without asking`: Barker 2021 sec. 4, H ≈ 1, two-dimensional k⁻⁴ |
| Lidar "no source specifies a lidar" | `fix without asking`: brief p.5, p.9; draft 4.6 |

### Not read by a camera run

| Assumed | How I know |
|---|---|
| False-match base rate 0.02 and rate per missing crater 0.5 | Used only in the sampled engine's fix and in the error-bound policies; camera runs use the fixed policy |
| Fix range 20 m; at least 2 craters | The camera sortie replaces the method that reads them |
| Error-bound model, 30 m navigation limit, 20-rim window, starting missing share | Read only by the non-fixed policies |
| Drift-direction mode | Read only by the sampled engine's drift; the camera odometer applies drift as a scale error |
| Heading drift 0.0005 rad/m; check interval 1 h | Read only without a star tracker, or by the fixed-time policy |
| Filter start 1 m | Rescaled to the dock bound in every camera sortie (named problems) |
| Stand-in world (Shoemaker window, its crater range) | Shoemaker is not a PSR site; camera batches run on the PSR sites |
| Display, speed and logging constants (chase camera, colours, mesh tiles, record spacing, render threads) | Draw or store only, as `docs/assumptions.md` says |
