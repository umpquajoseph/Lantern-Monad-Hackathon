# Interfaces between parts

Change a format here only by telling the other workers and editing this
file in the same commit.

## Frames and units

- World frame: metres, x east, y north. On a LOLA tile, south polar
  stereographic metres, the frame the LOLA files use.
- Heading: radians, counterclockwise from +x.
- Rover frame: metres, level (z up), x along the heading, y left; x, y from
  the pose, z from the camera. The body tilts with the ground under its
  footprint (`scene.body_frame`); camera and lidar readings are levelled
  with that known tilt.
- `sigma`: the filter's 1-sigma radial spread in metres,
  `sqrt(trace(cov) / 2)` of the particle cloud. `bound95` is `K95_2D * sigma`
  (sim/nav.py `belief`): the bound the Scout believes, not its true error.
  In camera runs it is `bound95` on steps, checks, sightings and losses.
- Stored bound: readings, finds and searches store the draft's
  e(d) = e_fix + `drift_frac` * d (draft 4.2, 4.4; `Sortie.bound_stored`),
  d metres since the last fix, e_fix `dock_reg_bound95_m` at launch and
  after a fix the e_fix of the run's `fixed_row` (`campaign.stored_e_fix`;
  `fix_spacing.e_fix_stored_m`). Their `bound95` is this; camera runs add the
  filter's own as `pf_bound95` (null in fast runs).

## Terrain (`sim/terrain.py`)

- `load_terrain(path) -> (height, craters, x0, y0, cell)`. `height`: float32
  (H, W) metres; cell `[i, j]` is at `x = x0 + j * cell`, `y = y0 + i * cell`,
  so rows run north (flip a GeoTIFF). `craters`: (N, 3) rows `[x, y, d]`.
- Built files live in `DATA/terrain/` (sim/terrain.py `DATA`), git-ignored.
- `campaign_world(site, seed, ranges) -> CampaignWorld`, the fields of
  sim/campaign.py `World`: `site`, `file`, `x0`, `y0`, `cell`, `height`,
  `slope` (LOLA slope product), `floor` (PSR patches of at least
  `SiteBuild.psr_min_km2`), `craters` (N, 3), `map_start` (M, 3, from
  sim/orbital_map.py with orbital error), `map_index` (M,) (the `craters`
  row each map row stands for; match by index, never by position), `dock`,
  `draws`, `ice`, `standin=None`. `clear_dock` drops every crater whose rim
  comes within `WorldRanges.dock_clear_m` of the dock: a lander is set down
  on clear ground.
- Sites (sim/psr_sites.py `SITES`): `haynes`, `s89_014e`, `s89_134e` (87-90 S,
  5 m mosaic) and `nobile` (10 m product). Windows in
  `DATA/terrain/psr_sites/<site>.npz` (`python -m sim.psr_sites build`).
  `shoemaker` is not PSR floor; sim/campaign.py `standin_world` serves it.

## Terrain display (`sim/terrain_display.py`)

Camera runs render with a display layer built per run ground,
`DATA/terrain/run_ground/<run>_display/` (`build_for_ground`): texture only,
no rocks, lips or mottling (docs/terrain/position.md row 12).
`web/build_assets.py --run-ground` draws Mission Control's ground with the
same layer. `display.json` lists files, parameters and sources. Real: the
LOLA backdrops. Everything else is made up and marked so. Shading is Hapke,
Xu et al. 2020 Eqs. (5)-(12). Arrays run rows north; PNG row 0 is the south
edge.

## Scene (`sim/scene.py`)

```python
scene = Scene(height, craters, x0, y0, cell)
scene.set_rover(agency, true_pose)            # (x, y, heading)
img, depth = scene.first_person(agency)       # img (h, w, 3) uint8; depth (h, w) float32,
                                              # range along each ray in metres, NaN for sky
```

`scene.camera_model()` gives intrinsics and pitch, `scene.rover_axes(pose)`
the camera axes for a pose, `scene.depth_to_rover(depth, axes)` rover-frame
points `[x_fwd, y_left, z_up]`. Camera at `Settings.camera_height_m`, lamp
`Settings.lamp_below_camera_m` below it, 60 deg horizontal view.

## Navigation parts

- `sim/orbital_map.py orbital_map(craters, rng) -> (map (M, 3), mask (N,), share)`:
  the one starting-map cut. Each mapped crater carries an orbital pixel's
  error (`orbital_pos_err_px`, `orbital_diam_err_px`). Map row i is truth
  crater `np.flatnonzero(mask)[i]`.
- `ParticleNav(fixes_on, rng, craters=None, noise=None)`: `noise` is a
  `nav.PFNoise` (default `Settings.pf_*`). `covariance() -> (mean, cov)`,
  `sigma_max()` (C23 sec. 6B).
- `Vision(scene, rng, depth_model="stereo")`: `rims(img, depth)`;
  `detect(img, depth)` rim pixels after A24 sec. III-D's contour filter;
  `rims_detail` adds noiseless `true` placements (scoring only).
  `vis.noisy_depth(depth)` draws one stereo range image per frame, which
  every depth reader of that frame takes as `nd=`.
- Calibration: `python -m sim.calibrate`, output in
  `campaigns/calibration/<batch>/` (`table.md`, `calibration.json`).

## Campaign simulator

### Settings

`sim/settings.py`: `Settings` (design choices and constants) and
`WorldRanges` (what a world seed draws). Every field carries its source in
`metadata["source"]`, or `assumed`. `python sim/settings.py` lists them and
must print `unlabelled: none`. A new constant is a new field there, never a
literal elsewhere.

`Settings.site` picks the world. A run is named
`w<seed:05d>-<Settings.key()>`; the key includes the site. Same seed and key
give the same record apart from `made_at`.

### Run record

One folder per run, `data/campaigns/<batch_id>/<run_id>/` (git-ignored).

`record.json`:

```json
{
  "format": "campaign-record/1",
  "run_id": "w00042-6e3f2e33", "seed": 42, "made_at": "2026-11-16T15:00:00-08:00",
  "nav": "camera",
  "fix_spacing": {"fixed_row": "false_match", "e_fix_m": 8.413, "e_fix_stored_m": 8.413,
                  "rule_spacing_m": 79.34, "spacing_m": 79.345,
                  "spacing_floored": false, "no_achievable_spacing": false},
  "settings": {"n_scouts": 3, "...": "every Settings field"},
  "world": {"crater_n_ge10_per_km2": 640.0, "drift_frac": 0.021,
            "dock_reg_err": [1.2, -0.4], "...": "every WorldRanges draw"},
  "terrain": {"site": "haynes", "file": "...", "x0": 0.0, "y0": 0.0, "cell": 5.0,
              "bounds": [xmin, ymin, xmax, ymax]},
  "dock": {"x": 0.0, "y": 0.0},
  "scouts": ["S1", "S2", "S3"],
  "crater_map": {
    "start": [[x, y, d]],
    "added": [{"crater_id": "C7", "x": 0, "y": 0, "d": 8.0, "after_sortie": "S2-03",
               "bound95": 2.1, "sightings": 2, "support": 3, "stands_for": "missing",
               "true_crater": 12, "true_offset_m": 1.4, "misplaced": false}]
  },
  "sorties": [
    {"sortie_id": "S1-01", "scout": "S1", "n": 1, "t_start": 0.0, "t_end": 79200.0,
     "outcome": "ok", "faults": [],
     "time_s": {"drive": 0, "check": 0, "reading": 0, "drill": 0, "wait": 0},
     "energy_end_kwh": 2.1, "distance_m": 7012.0, "checks": 21, "wrong_matches": 0}
  ],
  "events": [{"t": 0.0, "sortie_id": "S1-01", "scout": "S1", "type": "check", "...": "below"}],
  "truth": {"label": "hidden truth",
            "ice": [{"x": 0, "y": 0, "radius": 6.0, "peak": 3.0}],
            "craters_missing": [[x, y, d]]},
  "summary": {"...": "the summary row, for this run"}
}
```

`crater_map.added` (crossing.merge_sightings, score_added): `sightings`
counts the independent members (one per sortie and anchor), which place
the crater; `support` counts further agreeing sightings folded into it,
which do not move it. `stands_for` is what the nearest true crater within
`map_match_tol_m` and `merge_size_tol_frac` of size is: `missing`
(`true_crater` indexes `truth.craters_missing`), `mapped` (a start-map
crater added again; `true_crater` null), or `none` when no true crater
qualifies (`misplaced` true, `true_crater` null). `true_offset_m` is from
that crater, or for `none` from the nearest true crater. Records up to
code `2f672de` have no `support` or `stands_for`: there `true_crater` is
the nearest missing crater and `misplaced` means it is beyond
`map_match_tol_m`.

`fix_spacing` (only when `check_policy` is `fixed`; `sim/campaign.py`
`spacing_status`): the draft 4.2 spacing (`drill_limit_m` - `e_fix_m`) /
`drift_frac` as `rule_spacing_m`, and `spacing_m` the one used.
`spacing_floored`: the rule gave `check_min_spacing_m` or less, so the run
used that floor. `no_achievable_spacing`: `e_fix_m` is at or above
`drill_limit_m`, so no spacing keeps the limit; the run still goes on at the
floor. `e_fix_m` is null for `fixed_row` `a24_growth`. `e_fix_stored_m`:
the e_fix the stored bound restarts at after a fix (the row's e_fix; for
`a24_growth` the `false_match` row's). `fixed_row` is the run's named
spacing policy: `false_match` (default, 79 m), `a24_growth` (250 m), `best`
(358 m), or the labelled case `own`. `sim.live_runs`
prints the same line in `launch.log`.

Also top level: `world_ranges`, `corridor` (descent waypoints, map frame),
`energy`, `standins`, `finds` (each find as the dock holds it at the end,
with `history` and `confirm_est`, the position a confirming search fused
from the find and its matching reading, where every drill of it aims), `pipeline` (each part's `NAME`),
`timing.frames` (`rendered`, `skipped_no_crater`, `skipped_camera_off`), and
`ground`: the fine ground the camera saw,
`{"file": "run_ground/<run_id>.npz", "x0", "y0", "cell", "bounds", "display"}`,
relative to `DATA/terrain/`. A viewer that wants that ground loads this file.
Runs from sim/live_runs.py add `seed_choice` and `paper_statistics: false`:
their seeds were picked for the site and video, so the paper must not use
them.

`poses.npz`: one float32 array per sortie, key `sortie_id`, a row every
`log_spacing_m` driven and at every event:
`[t, true_x, true_y, true_heading, est_x, est_y, bound95, energy_kwh, activity]`.
Activity: 0 descent, 1 survey, 2 return, 3 check, 4 reading, 5 drill,
6 search, 7 docked, 8 waiting at dock. `t` is seconds from the first launch.
Truth is never mixed into a Scout field.

Sortie fields beyond the example: `fixes`, `survey_m`, `map_craters`,
`turn_back`, `survey_end` (`lanes`, `budget`, `turned_back` or `lost`;
`survey_done` is true for the first two), `lanes_done` (lanes driven end
to end) and `lanes_part` (lanes driven with an end given up unreached for
a crater, hazard, blocked way or the ground's edge; never given out again), `steps`, `point_turns`,
`waypoints_skipped`, `checks_unreached` (fixes that reached no observation
point: logged as `check` events with `stops` 0, not counted in `checks`;
records up to code `ff24135` count them in `checks`), `pingpong_blocks`, `reversals`, `retraces`,
`retrace_steps`, `stuck_events` (camera runs: `stuck` events in the sortie), `drive_overhead`, `plan_slope`, `rim_points`, `rim_wrong`,
`rim_unpaired`, `rim_matched`, and the steep-step counts: steps onto ground
truly over the pitch or roll limit for the heading driven
(sim/rover.py `_note_true_steep`), `steep_unflagged` with
`steep_unflagged_by` (sim/lidar.py `HazardMemory.why_missed`: `never_in_band`,
`shadow`, `too_sparse`, `under_read`, `judged`), and `steep_flagged_by`
(`orbital`, `lidar_steep`, `lidar_crater`).

`outcome`: `ok` (home with the reserve), `below_reserve`, `fault_return`,
`lost` (never home; the run goes on with one Scout fewer). A lost
sortie's finds, verdicts, drills, lanes and sightings reach the dock at its
`lost` event, through the relay beacons (`lost_data_relayed`, assumed), and
a crater merge may follow then; with `lost_data_relayed` false they never
do, and its lanes and assigned finds go back to the pool at launch +
`sortie_h`. With `lost_data_relayed` false the same holds for every sortie
out past launch + `sortie_h`, lost or late: the dock cannot tell them
apart. A late Scout that docks after that marks the lanes it drove done;
its undriven lanes stay with whichever sortie the dock gave them to. Records up to code `e829704` applied them at its launch.

Events:

| type | fields |
|---|---|
| `launch`, `dock_arrive` | `energy_kwh` |
| `check` | one position fix: `est`, `bound95`, `wrong_match`, `wrong_match_cause` (`base` / `missing` / `misplaced:<id>`), `craters_detected` (true craters with a rim detected during the check: seen on a frame in camera runs, detectable from the true position in sampled runs; not mapped craters predicted in view), `matched`, `fixed`, `reason` (`schedule`, `preplanned`, or the work it came before: `find`, `search`, `drill`; only under `check_policy` `before_work`; camera runs then take one before a search or a `drill` (not a find), at least `check_min_spacing_m` after the last fix attempt, on the mapped landmark whose half survey adds the least driving there and back, then drive to the work site (the search's find, the drill target). Records up to code `7363815` also hold camera fixes before a `drill` when the stored bound passed `drill_limit_m`, and before a search still on the dock's error, under any policy; preplanned fixes are planned along a search's grid as on any leg, and its points are never `passed_by_fix`; the way from the survey back to the grid point is driven as transit (activity survey, not `survey_m`), its readings ordinary ones, not the search's. Records up to code `e829704`: a fix before a search too when the bound plus `drift_frac` over the grid's driving would pass the limit, no floor, and no fix inside a grid), `mode`, `d_since_fix_m`, `due_m`, `past_due` (true when `d_since_fix_m` plus `detour_m`, the drive since the last fix to where this one is taken, exceeds `due_m`, whatever was planned; camera runs), `points`, `wrong_points`; truth `true_err_before_m`, `true_err_m`. Scheduled and preplanned fixes add `landmark` `[x, y, d]`, `landmark_row`, `stops`, `stops_planned`, `frames_used`, `stop_s`, `detour_m`, `fix_h`. Scheduled and preplanned half surveys add `points_left_out` (observation points left out when the survey was planned, closed on the Scout's planning map; `stops_planned` counts the rest), `points_reached` (observation points reached, each with its exposure and stop) and `points_skipped`, one `{point, reason, at}` per point given up unreached (`point` its index among the `stops_planned`, `reason` the `waypoint_skipped` reason or `given_up_before`, `at` the point, believed frame): no exposure and no stop there, the Scout goes on to the next. Records before these fields took an exposure wherever the Scout stood at a point given up; preplanned adds `late` (the plan's verdict: the survey was planned to leave the route past the due point; a fix planned in time can still be `past_due`, since the drive round the half circle comes after the departure), `detour_planned_m`, `depart_at_m`, `fix_at_m` (planned metres along the leg to where the fix is taken: `depart_at_m` plus the drive round the half circle), `due_at_m`, `retry_floor_m` (after a fix attempt, how far along the route the next survey may leave at the earliest: `check_min_spacing_m` less the drive since that attempt; 0 when it was longer ago; newer records only). `python -m sim.rule_check` judges a fix past `due_m` an exception, not a break, when it is `late`, or when it was planned in time (`depart_at_m` at most `due_at_m`) and the drive to the survey ran longer than planned or it was a retry after a fix that gave none (its note: `due_at_m` equals a `retry_floor_m` over 0, the floor set the due point). A survey that reaches no observation point is a `check` event with `stops` 0, counted in the sortie's `checks_unreached`, not its `checks`. In `opportunistic` a check is one crater pass and adds `steps` |
| `check`, `full_circle` (newer records) | true when the half survey saw no rim and the Scout drove the rest of the circle (`Settings.fix_miss_full_circle`); `stops_planned` then counts both halves |
| `fix_unavailable` | a fix was due and no landmark was in reach: `est`, `bound95` (the stored bound; records up to code `e829704`: the filter's), `pf_bound95` (the filter's), `reason` (`no_landmark`, `no_landmark_on_leg`), `reach_m`, `d_since_fix_m`, truth `true_err_m`; `before` (`search` / `drill`) when the fix was for the work ahead (camera runs): the work goes on without it |
| `reading` | only above `find_threshold_wt`: `reading_wt`, `est`, `bound95` (stored bound), `pf_bound95`, `anchor`, `search_find_id` (the find whose search this reading belongs to: on its grid, at a grid point or between them; null for an ordinary reading, a fix survey's inside a grid and the drive back from it included; records up to code `306f697` lack it). Readings run every `reading_spacing_m` on all driving (descent, lanes, transits, fix surveys, searches, the return; older records: lanes, transits and search grid points only) |
| `find` | `find_id`, `est`, `bound95` (stored bound), `pf_bound95`, `reading_wt`, `anchor`. A reading over the threshold is a find unless a known find within `find_sep_m` holds it (any status but `unconfirmed` in newer records; older: any status). A find stays where it was logged: a later reading within `find_sep_m` is a `reading` event only. Older records could move a sortie's own find to a stronger reading of the same sortie, as a `find_update` event or (up to code `e829704`) silently; their `finds` entry holds the moved find. Readings during a search's grid are the search's, never finds, and all of them go to the verdict (older records: grid points only) |
| `find_absorbed` | a dock event: a find a Scout logged lies within `find_sep_m` of a find the dock already holds (any status but `unconfirmed`), so the dock takes it as a stored reading of that find, not a second find, and changes nothing. `find_id` (the absorbed one, whose `find` event stays in the record), `into` (the held find, whose `absorbed` list in `finds` names it), `dist_m`. Newer records only |
| `find_restored` | a dock event: the find an absorbed find was held by came back `unconfirmed`, so the absorbed find is offered again as a find of its own (or absorbed into another held find): `find_id`, `from` (the unconfirmed find). Newer records only |
| `search_start`, `search_end` | `find_id`, `radius_m` (from the searcher's stored bound at the find, after any pre-work fix and the drive back), `combined_bound95` (find's and searcher's stored bounds at the start); start adds `find_bound95`, `searcher_bound95`. The search starts, its event and its readings, at the grid's first point (older records: where the drive to it began). End adds `confirm_est` (when confirmed: the find and the matching reading fused by their bounds, where a drill aims; null otherwise; newer records only). End adds `result` (`confirmed` / `unconfirmed`), `reason` (`match` / `no_readings` / `no_match`), `match_combined_bound95` (the matched reading's, or null), `bound_over_limit` (that bound, or with no match `combined_bound95`, over `confirm_bound_max_m`: draft 4.4's caveat on the verdict, which never refuses it), truth `find_deposits` (indices into `truth.ice` of the deposits the find's reading was on: a deposit's disc, radius `radius`, overlaps the `footprint_radius_m` footprint at the finder's true position), `match_deposits` (the same at the searcher's true position for the matching reading, or null), `truth_has_deposit` (`find_deposits` not empty), `false_confirmed` (confirmed, and the find's reading was on no deposit or the matching reading on none of the find's), `missed` (unconfirmed, and the find's reading was on a deposit). Records without `find_deposits` scored these three by `deposit_at` at the two points instead. Older records: reason `bound_too_large` (a match refused for its bound), no `bound_over_limit`. A search that cannot finish in the sortie ends in `search_abandoned` instead |
| `search_end` (newer records) | adds `points_done` and `points_planned`. From code after `5d2632f` the grid runs outward from the find in an expanding square (crossing.search_points) and the search ends at the first matching strong reading, so `points_done` can be below `points_planned` on a confirmation |
| `search_abandoned` | every search a sortie was assigned and did not finish: `find_id`, `reason` (`unreached` / `energy` / `time` / `fault` (turned back on a camera or lamp fault) / `lost` / `neutron` (the spectrometer failed) / `budget` (survey_m spent before it began) / `turn_back`), `started` (false: no `search_start`, given up before the grid), `dist_m`, `radius_m`, `points_done` (grid points reached and read; a grid point the camera Scout gives up unreached is not read there and not counted, from code after `306f697`), `points_planned`, `readings` (all the search's readings, those on the move included; started only), `partial`, `combined_bound95` (`unreached`: the find's and the searcher's bound combined where it stopped, from code after `306f697`); null or 0 where not started. The find stays `find`. Records up to code `e829704`: no `started` or `readings`, a spectrometer failure is `fault`, `points_done` counts every reading, and a search never begun leaves no event. Old records call the unreached case `search_unreached` |
| `drill` | `find_id`, `est`, `target` (where it aimed: `confirm_est`, or the find's `est`), `bound95` (the stored bound when it drilled, held to `drill_limit_m`), `pf_bound95`, `true_err_m` (the drill-site error); truth `deposit` (index into `truth.ice` of the deposit the find's reading was on, the nearest if several, null if none), `miss_m` (from where it drilled to that deposit's true centre; null with no deposit), `hit`. Records up to code `e829704`: no `target`, `bound95`, `pf_bound95` or `deposit`, and `miss_m` is to the finder's true reading point |
| `drill_abandoned` | an assigned drill not made: `find_id`, `started` (true: the Scout had reached the site and gave up during or after a fix before the drill, or at the turn-back test), `reason` (`energy` / `time` / `fault` / `lost` / `turn_back`: the Scout must head home or is lost, before or after its pre-drill fix; `unreached`: its estimate is farther than `cam_arrive_m` from the target, a site given up on the way or a fix survey's drive back that did not get there; `no_drill_left`; `budget` (survey_m spent before it) only in records up to code `262022c`: a spent survey_m now drops only searches), `target`, `dist_m`, `bound95`. The find stays `confirmed`, open for a later drill. Records up to code `e829704` have no such event |
| `sighting` | an unmatched rim arc fitted with a circle along its points' sightlines (campaign_camera.sighting_fits; a stated limit, not modelled: arcs seen from under 8 m read about 0.95 of true size, because the detected lit edge lies just inside the crest, more so along oblique rays, measured on the paper runs' rims by `data/figures/hunt/fix2_near_bias*.py`): `est`, `d_est`, `bound95`, `anchor`, `points` (0.25 m cells), `fit_rms_m` (the cells' distance off the circle, recorded only), `d_sigma_m` (the fit's own linear diameter sigma from its Jacobian, not calibrated: it reads 5 to 7 times too small on recorded rims, so nothing may use it as an uncertainty; the sighting is kept when it is at most `cam_sighting_size_sigma_frac` of `d_est`). `bound95` combines the stored bound (draft 4.2's e(d), as readings and finds store) with an assumed measurement part that scales with the diameter only and ignores range (`crossing.make_sighting`); older camera records used the filter's own bound. Older records gated on `fit_rms_m` at most 0.5 m instead and carry no `d_sigma_m` |
| `crater_added` | `crater_id` (at the dock) |
| `waypoint_skipped` | `reason` (`blocked`, `off_ground`, `hazard`, `passed_by_fix`: a check carried the Scout past the waypoint along its own stretch of the leg; never a waypoint of another leg, the dock end of the return, a find, a search point or a drill site, which are always driven to. Records up to code `71f9298` could skip those too, `crater`: the goal lies inside a crater of the Scout's map or on a crater floor its lidar found), `goal` |
| `stuck` | camera runs: the Scout drove `STUCK_MIN_H` (drive time) without leaving `STUCK_RADIUS_M` of where that stay began; once per stay, changes nothing it does. `since_t` (the stay's start), `held_h`, `radius_m`; `x`, `y` are where it is |
| `turn_back` | `reason`: `energy` / `fault` / `time`; what the turn-back rule weighed at that moment (sim/campaign.py `_turn_back_forecast`): `return_m` (driving distance home), `overhead` (drive time per straight-line drive time the forecast scales by; 1 outside camera runs), `return_h` (forecast hours home, stops included), `elapsed_h`, `forecast_h` (the two summed, held to `limit_h`, the sortie limit), `return_kwh` (forecast energy home), `energy_kwh` (battery now), `reserve_kwh`. A turn-back taken before a drill (the rule tested with the drill's hours and energy added, as if made) adds `stop` (`drill`), `stop_h`, `stop_kwh`, and `forecast_h` includes `stop_h`. Records before these fields carry `reason` only |
| `fault`, `swap` | `module` (`camera` / `lamp` / `neutron`); swap adds `downtime_h` |
| `contact_lost`, `contact_regained` | none |
| `lost` | `reason`: `battery`, `stranded` (return driven, dock farther than `bound95` + `DOCK_SIGHT_M`) or `stuck` (battery flat within `STUCK_RADIUS_M` of one spot for `STUCK_MIN_H`, adds `stuck_h`); `energy_kwh`, `dist_m` |

`cam_fix_mode` (sim/campaign_camera.py): `preplanned` (default) picks each
fix's landmark when its leg is planned and drives a half survey of it;
`straight` fixes on landmark-sized craters as they come into view within
`fix_view_m`; `scheduled` and `opportunistic` (the filter corrects on every
frame with rims) are test cases. Only `opportunistic` updates the filter
outside a fix.

**False-match rate** (one definition for the summary, the page and the
paper; draft 4.2): of the rim points the filter paired with a mapped
crater, the share whose paired crater is not the rim's true crater.
Pairing is the filter's own (sim/nav.py Alg. 1 line 4, nearest edge at the
mean pose before the update). The true crater is the one whose edge lies
within `cam_match_tol_m` of the point placed at the true pose. Unpaired
points are left out and reported as `unpaired_share`. `wrong_match_rate` is
the per-check rate, not this.

### `steps.npz` (camera runs)

Every Scout-step, per sortie. Keys `<sortie_id>.<name>`; ragged lists use an
offset array `o` of length K+1 (step k owns rows `o[k]:o[k+1]`).

| key | dtype, shape | meaning |
|---|---|---|
| `<sid>.step` | float32 (K, 12) | `t, true_x, true_y, true_heading, est_x, est_y, est_heading, bound95, energy_kwh, activity, goal_x, goal_y` (goal in map frame; `bound95` the filter's) |
| `<sid>.bound_stored` | float32 (K) | the stored bound e(d) at each step. Absent in older runs |
| `<sid>.particles` | float16 (K, 100, 3) | `dx, dy` from `est`, and weight |
| `<sid>.rim_o`, `<sid>.rims` | int32 (K+1), float16 (R, 2) | rim points `[x_forward, y_left]`, rover frame |
| `<sid>.rim_map`, `<sid>.rim_map_m` | int32 (R), float16 (R) | paired map crater (row of `map_craters`) and distance to its edge |
| `<sid>.rim_true` | int32 (R) | true crater (row of `true_craters`), -1 none |
| `<sid>.rim_wrong` | uint8 (R) | 1: a false match |
| `<sid>.lidar` | uint16 (K, 20, 121) | range image, every other beam of sim/lidar.py's 40 x 241 scan, cm, 0 = no return |
| `<sid>.haz_o`, `<sid>.haz`, `<sid>.haz_kind` | int32, float16 (H, 2), uint8 | lidar hazard cells, kind 0 crater, 1 slope, 2 rock |
| `<sid>.plan_o`, `<sid>.plan` | int32, float32 (P, 2) | the route about to be driven, true frame, about 20 m |
| `<sid>.map_o`, `<sid>.map_ij`, `<sid>.map_v` | int32, int32 (C, 2), uint8 | lidar map cells whose verdict changed at each step (0 none, 1 crater, 2 rock, 3 slope no heading may cross, 4 slope some heading may cross: within pitch and roll at some heading on the cell's footprint gradient, the rover's own rule, sim/rover.py add_hazards; the rover closes 3 and judges 4 per step by heading); replay from empty. Records before 4 existed call every slope cell 3 |
| `<sid>.steep`, `<sid>.steep_why` | float32 (S, 5), uint8 | `[step, x, y, true deg, orbital deg]` (orbital: the map's slope where the Scout believed the point was); why 0-4 unflagged (as above), 5 orbital, 6 lidar_steep, 7 lidar_crater |
| `<sid>.retrace` | uint8 (K) | 1 where the move logged at that row was a retrace step (sim/rover.py `_retrace_step`: backed along the track, ignoring the map). Absent in older runs |
| `<sid>.pingpong` | int32 (B, 3) | `[row, i, j]`: each 2 m planning cell (true frame, row `i` along y, column `j` along x from the ground's `x0`, `y0`) the back-and-forth guard closed (sim/rover.py `_note_move`), at the row of the move that fired it; closed for the rest of the sortie. Absent in older runs |
| `map_craters`, `true_craters` | float32 (M, 3), (N, 3) | every crater a rim paired with or lay on |
| `lidar_el_deg`, `lidar_az_deg`, `map_cell_m` | float32 | beam angles; map cell side (0.5 m) |

### Summary row

`data/campaigns/<batch_id>/summary.csv`, one row per run: `run_id`, `seed`,
the Settings fields in `sim/campaign.py` `SWEPT` (with `fixed_row`),
`fix_spacing_m` (the 'fixed' policy's spacing in metres, record
`fix_spacing`; empty under other policies), every other Settings field the
run held off its default (all that `--set` and `--sweep` can change; a
column one row carries and another lacks holds the default there; older
rows: `SWEPT` only, without `fixed_row` or `fix_spacing_m`), every world
draw (a draw replaces the setting of the same name), then `sorties`, `sorties_ok`
(home, no fault, at or above the reserve), `sorties_completed` (ok, survey
done, planned drills drilled, the remaining drill slots fit in time and
energy), `sorties_home_reserve` (home for any reason with at least
`reserve_frac` of the battery: draft 4.6's "returning with the 25% battery
reserve", Figure 1a), `sorties_below_reserve`, `sorties_fault_return`, `scouts_lost`,
`drill_err_p95_m`, `checks_per_sortie` (checks that reached an observation point; newer rows leave out the sorties' `checks_unreached`), `wrong_match_rate`, `finds`,
`confirmed`, `false_confirmed`, `deposits_missed`, `area_km2` (5 m cells within half a lane spacing of the true path driven with the spectrometer reading: all driving up to a spectrometer fault; older rows: lanes, transits and searches only), `h_drive` (all driving, a check's included),
`h_check` (time stopped for checks only: camera runs by `fix_stop_model`, other runs `check_stop_s` per check), `h_reading`, `h_drill`, `h_wait`, `dock_reg_err_m`, `fixes`,
`drills`, `drill_hit_rate`, `survey_err_p95_m`, `deposits_in_area` (deposits whose centre cell is in `area_km2`'s cells),
`deposits_unfound` (in the area, and no find's reading was on it by the same footprint overlap; older rows: no find's true position inside its radius), `added_misplaced` (stand for no true crater), `added_duplicate` (stand for a start-map crater; newer rows only), `craters_added`, `campaign_days`,
`nav`, `steps`, `s_per_step`, `rim_points`, `false_match_rate`,
`unpaired_share`, `waypoints_skipped`, `h_check_with_drive` (camera runs, newer rows: the whole of every check, the sum of check events' `fix_h`: the drive to the survey, round it, and its stops; it overlaps `h_drive` and `h_check`), `searches_abandoned`, `searches`
(search_end events), `confirm_rate` (confirmed / searches),
`search_bound_over_limit` (searches flagged `bound_over_limit`; older rows
`search_bound_too_large`), `search_no_match`, `search_no_readings`,
`search_combined_bound_med_m`, `sortie_h_mean`. `searches_abandoned`
counts searches begun and not finished (`search_abandoned` with `started`
not false); `searches_dropped` (newer rows) those given up before the grid
(`started` false). With `lost_data_relayed` false the fields that read
events, finds or coverage take the dock's view and leave out lost sorties
whose data never arrived (`Campaign.unrelayed_sorties`): `drills`,
`drill_hit_rate`, `drill_err_p95_m`, `searches`, `searches_abandoned`,
`searches_dropped`, `confirmed`, `confirm_rate`, `false_confirmed`,
`deposits_missed`, the `search_*` fields, `area_km2`, `deposits_in_area`
and `deposits_unfound`; drills.csv leaves out their drills too. Fields
from the sortie records (`sorties`, `fixes`, the `h_*` hours, rim and
check counts, `scouts_lost`) and `survey_err_p95_m` count every sortie.
`by_sortie.csv`: `run_id`, `sortie_n`, `checks`, `wrong_matches`,
`map_craters`, `fixes`, `sorties`; camera runs add `rim_points` and
`false_match_rate` (the definition above, Figure 1b). `python -m sim.batch`
also writes `drills.csv` (one row per drill: `run_id`, `sortie_id`,
`true_err_m`, `miss_m`, `hit`; Figure 1a's drill-site error), `report.md`,
`batch.json`, `fig1a.png`, `fig1b.png`. The figures draw one series per
check policy and `fixed_row`. `python -m sim.rebuild --out <new folder>
[--by-world] <batch folder> ...` rebuilds these from saved records
(record.json and row.json) with no sortie driven, pooling several folders
(Figure 1a's sites); `--by-world` draws each run at its world's density.

### Cross-checks (`sim/crossing.py`, pure functions)

`anchor`: `"dock"` until the Scout's first fix of the sortie, then
`"<sortie_id>#<check n>"`. Positions with one anchor share one error, so
they are never treated as independent (draft 4.4).

Scout side, no truth: `search_area`, `pick_searcher`, `search_points`,
`judge_search` / `judge_search_detail`, `merge_sightings`.
World side, truth, for scoring only: `crater_view`, `wrong_match_cause`,
`make_sighting`, `deposit_at` (the drill's `hit`), `deposits_under` (search and summary truth), `score_search`, `score_added`.

A find is `{"find_id", "scout", "sortie_id", "est": [x, y], "bound95",
"pf_bound95", "reading_wt", "anchor", "status"}` (`bound95` the stored bound), `status` one of `find`, `confirmed`,
`unconfirmed`, `drilled`.

### Mission Control (`web/`)

Reads records, `summary.csv` and `steps.npz` only, through
`web/collect_campaigns.py` and `web/serve.py` (which turns `poses.npz` into
`poses.bin` plus `poses.json`). The 3D replay converts one sortie to the run
shape `web/js/data.js` `Run` reads (`steps`, `rovers` keyed by Scout id).
