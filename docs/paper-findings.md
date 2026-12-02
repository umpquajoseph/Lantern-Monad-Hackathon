# Findings for the paper (area 3)

Working notes for the team, not proposal text. Each finding names the runs
it comes from. Runs launched by `sim/live_runs.py` carry
`paper_statistics: false`: quote them as examples, not statistics.

Each finding carries a status against the code as it stands:

- **stands**: no later change touches it.
- **superseded**: a later change makes it wrong as written; the reason
  says what replaces it.
- **to re-measure**: the claim may hold, but its numbers came from code
  that has since changed.

The changes named in the reasons:

- the turning fix: Scout steering from VIPER's wheel steering, and the
  straightened route.
- the filter step fix: the 2% particle noise applied per 10 m step, as
  in A24 sec. III-E, not per 2 m step; the spread was about 2.2x too small.
- the stored bound: the position bound a Scout logs is the draft's
  e(d) = e_fix + 0.02 d (draft 4.2), not the filter's own bound.
- the per-site e_fix: fix spacing from each site's own measured e_fix.
  Now only a labelled case (finding 15): a run names its spacing, 79, 250
  or 358 m, and e_fix is an output.
- the detector calibration, in progress: how often a photo sees a rim.
- the search verdict: a second Scout's search is never refused for a
  large combined bound (draft 4.4); a bound over 6 m is flagged.
- the open-points fix: a landmark's half survey is planned with the
  observation points open on the Scout's planning map, when at least half
  are (`fix_survey_min_open_frac`, assumed). Before it, one closed point
  rejected the landmark. In `smoke-paper`, about half the late checks of
  Scouts within 5 m of their true position came from that rule.

## Camera runs

1. **ShadowNav comparison.** On the approved terrain, Lantern ends its three
   ShadowNav-style traverses 3.9-6.3 m off, against C23 Table 2's
   1.7-3.8 m (`python -m sim.calibrate`). ShadowNav's map is not public, so
   this is reported, not tuned away.
   **Status: to re-measure.** The filter step fix widened the particle
   spread, and the detector calibration will change how often a rim is
   seen; both move the end error.
2. **Fixes cost time.** At the draft's spacing (every 79 m at the 10 m
   limit, draft sec. 4.2) a preplanned fix costs a median 0.34 h: 6 min
   stopped plus a 99 m survey drive. Fixes fill the sortie, and the Scout
   surveys a seventh of the ground a Scout without fixes does, inside the
   10 m limit. The draft's "88 x 5 min" leaves out the drive. Haynes seed 3,
   one sortie per mode:

   | run | fix mode | hours | survey m | true error p50 / max m |
   |---|---|---|---|---|
   | drive-full-s3 | opportunistic | 14.1 | 3,861 | 5.0 / 32.8 |
   | nav-pre-s3a | preplanned | 19.5 | 569 | 1.4 / 5.1 |
   | nav-str-s3a | straight, 20 m | 17.1 | 3,786 | 44.2 / 102.7 |
   | nav-str12-s3a | straight, 12 m | 15.9 | 3,800 | 41.1 / 84.1 |

   Straight through, on a route not built to pass landmarks, saw rims in 4%
   of exposures and did not hold position.
   **Status: to re-measure.** The point about the draft's "88 x 5 min"
   stands. The table predates the turning fix, which changes the survey
   drive. The paper batch re-measures it at 79, 250 and 358 m.
3. **Corroboration fails on the 6 m rule.** In `proof-2x2-fix` (2 Scouts x 2
   sorties, preplanned fixes) S1 logged a find with a 1.8 m bound (true
   error 2.4 m; 26.3 m without scheduled fixes). S2 searched it: unconfirmed,
   combined bound 7.83 m against the 6 m rule, over a real deposit. S2
   arrived about 10 m off: 24 of its 42 fixes saw no rim.
   **Status: superseded.** The search verdict no longer refuses a large
   combined bound: the same search would now judge the reading and carry a
   flag. The 1.8 m bound was the filter's; the stored bound now replaces
   it. S2's 24 missed rims belong to the detector calibration.
4. **A fix inherits the map's error.** With repeated fixes on one crater the
   filter settled 4.8 m off with a 1.6 m bound: the map's own 3.5 m error on
   that landmark. C23 Alg. 1 treats the map as truth, so this is faithful.
   **Status: stands.** The mechanism is C23's. The 4.8 m and 1.6 m came
   before the filter step fix, so quote them as an example only.
5. **Orbital planning misses some steep ground.** A Scout stepped onto
   19.4 deg ground that LOLA read as 4.0 deg, hidden from its lidar by
   shadow. The ground is built from LOLA, so the real Moon likely has more.
   **Status: stands.** Terrain and lidar, untouched by the changes above.
6. **The haynes return ramp is LOLA's own steepness**, not an artefact.
   **Status: stands.** Terrain only.

## Draft corrections

7. Draft 4.4 asks for a combined bound "well below the deposit radius and
   the spectrometer footprint". The footprint is about 1 m and the best
   95th-percentile error after a fix is 2.8 m (draft Table 1), so this
   cannot hold as worded (draft item 14). The code uses 6 m, assumed.
   **Status: superseded in part.** The sim's footprint is now 5 m
   across (VIPER PIP Table 2-2, L2-SPL-5), not about 1 m. The point still
   holds: the measured e_fix is 3.2-17.5 m by site (finding 13), so a
   two-Scout combined bound is not well below 5 m. The 6 m (assumed) now
   flags a search, never refuses it.
8. Table 1, false-match row at a 10 m limit: 79.3 m from the unrounded
   8.41 m; the draft's 80 m comes from the rounded 8.4 m. The battery-limited
   load is 269.3 W (7.9 kWh x 0.75 / 22 h); the draft writes 270 W.
   **Status: stands.** Arithmetic on the draft's own numbers.

## Sites

9. **The descent is shorter than the brief's 1.5 km.** On haynes, s89_014e
   and s89_134e the shortest route under 15 deg from a sunlit dock to PSR
   floor is 0.86-1.10 km.
   **Status: stands.** Site screening, no navigation.
10. **A 22 h sortie reaches small PSRs, not the famous crater floors.**
    Screening every PSR from 87 to 90 S at 40 m (LOLA 5 m heights, Barker
    2021; PSR map, Barker 2023; sun visibility, Mazarico 2011) for a dock
    lit at least 30% of the time (assumed) with at least 1 km2 of floor
    within 3 km of driving under 15 deg: Shoemaker, Haworth, Faustini,
    Shackleton and de Gerlache fail. Three small unnamed PSRs pass:

    | site | where | PSR | reachable floor |
    |---|---|---|---|
    | haynes | 88.9 S 151 E, outside Haynes' rim | 15.3 km2 | 7.2 km2 |
    | s89_014e | 89.3 S 20 E | 7.7 km2 | 4.1 km2 |
    | s89_134e | 89.0 S 130 E | 5.9 km2 | 4.3 km2 |

    From 85 to 87 S, Cabeus fails (no ground lit 30% of the time within
    1.5 km of its large floor PSRs). Nobile passes: a sunlit rise on its
    floor (85.428 S 53.64 E) reaches 6.0 km2 of a 138 km2 floor PSR within
    3 km. The 85-87 S sun map is 120 m, so a small lit rise could be missed.
    Nothing here says these PSRs hold ice.
    **Status: stands.** Site screening, no navigation.

## New findings, provisional

Provisional means measured before the detector calibration. All runs
named here are `sim/live_runs.py` runs (`paper_statistics: false`), and all
include the filter step fix and the stored bound.

11. **A Scout recovers only from errors under about 5 m when its stops are
    planned from belief.** The Scout plans each photo stop and points its
    camera from where it believes it is. Once its error before a fix passes
    about 5 m, the photos miss the landmark, no fix lands, and the error
    grows until the next check misses too. Share of checks that saw no
    rim, by the true error before the check (`fix-e95-cal`):

    | error before the check | haynes | s89_134e |
    |---|---|---|
    | under 5 m | 15% | 12% |
    | 5-10 m | 31% | 47% |
    | 10 m or more | 75% | 75% |

    A24 did not test this. Its simulated images are rendered along the true
    path, with drift added only to the estimate (sec. III-E, eq. 3-4), so
    the camera faces the landmark however wrong the estimate is. Its
    simulated trajectories were 536-1,211 m with two or three landmarks
    (sec. IV-A), and in the field the rig was pointed at large craters by
    hand at each stop (sec. IV-B).
12. **The dock's registration error sets a site's navigation.** The dock's
    true offset from its mapped position, never seen by the Scouts, was
    1.9 m on haynes, 5.1 m on s89_134e and 2.3 m on s89_014e
    (`fix-e95-cal`). On s89_134e the Scouts start near the 5 m limit of
    finding 11: their first fixes were 3.4-4.1 m off, and three of four
    sorties ran up to 20-28 m. Under 5 m before a check, every site misses
    about 12-17% of checks.
13. **e_fix differs by site and by outcome.** 95th percentile of the true
    error just after a fix, preplanned checks, 2 Scouts x 2 sorties at 56 m
    spacing (`fix-e95-cal`):

    | site | seed | e_fix | fixes | checks with no rim |
    |---|---|---|---|---|
    | haynes | 3 | 6.61 m | 131 | 18% |
    | s89_134e | 6 | 17.47 m | 95 | 48% |
    | s89_014e | 9 | 3.24 m | 153 | 19% |

    By outcome, all three sites pooled: a good match 6.20 m (346 fixes), a
    false match 20.38 m (33), any fix 10.47 m (379); checks with no fix end
    23.03 m off (154). The pooled 10.47 m hides the spread. On haynes at a
    spacing of 169.5 m, `nav-after-haynes` measured 4.54 m over 63 fixes.
    These values hold for 56 m spacing only (finding 15).
14. **The stored bound holds where the filter's bound did not.** Share of
    a sortie's steps whose true error lies inside the logged bound:

    | runs | stored bound e(d) | filter's bound |
    |---|---|---|
    | `proof-2x2-fix` (before; it logged the filter's bound) | - | 28-56% |
    | `nav-after-haynes`, 3 sorties | 84-100% | 68-92% |
    | `fix-e95-cal`, 12 sorties | 57-100% | 12-93% |

    The filter step fix alone raised the filter's own coverage from 49% to
    93% in a check of the filter by itself (94% with real 10 m steps; no
    campaign run). The stored bound's low sorties are on s89_134e, where
    finding 11's runaway error outgrows e(d).
15. **e_fix depends on the spacing it is meant to set, so the draft's rule
    has no stable answer.** Draft 4.2 sets the spacing from e_fix:
    (10 m - e_fix) / 0.02. Each site's e_fix from `fix-e95-cal` (56 m
    spacing) gave a new spacing, and `fix-e95-cal2` measured e_fix again at
    that spacing (95th percentile after a fix, preplanned checks, 2 Scouts
    x 2 sorties):

    | site | `fix-e95-cal`, 56 m | spacing it set | `fix-e95-cal2` at that spacing |
    |---|---|---|---|
    | haynes | 6.61 m | 169.5 m | 4.69 m (125 fixes) |
    | s89_134e | 17.47 m | 20 m (floor; the rule gives none) | 8.76 m (108) |
    | s89_014e | 3.24 m | 338 m | 20.07 m (37) |

    On s89_014e, 338 m of drift at 2% is 6.8 m, past the 5 m within which
    a check finds its landmark (finding 11). Its median error before a
    check was 18.9 m, and 17 of the 96 checks begun 10 m or more off fixed.
    All 13 begun under 5 m fixed. The rule e_fix + 0.02 d kept under the
    drill limit ignores this capture limit, so a small e_fix gives a long
    spacing that breaks the fixes it came from. This is a finding against
    the draft's Table 1: its 358 m row assumes fixes keep working at that
    spacing. `fix-e95-cal2` also carries drive's crater fixes, so the two
    batches differ in more than spacing; the s89_014e change follows its
    sixfold spacing. The paper batch therefore runs named spacings (79, 250
    and 358 m) and reports e_fix as an output.

16. **Lantern's rim detector finds about half A24's front rim at 5-15 m
    and a quarter at 15-20 m.** Metric: A24 Eq. 7 as written (sec. IV-B),
    the share of ground-truth front-rim points that are the nearest point
    to some detection, false detections counted, no distance gate. The
    front rim is the half facing the camera (A24 sec. III-E2; C23 sec. 5
    "the half arc ... nearest the simulated camera"). Ground truth every
    0.25 m, A24's simulation DEM resolution (sec. IV-A). Lantern: 294
    single frames facing 12 craters 10-20 m across on haynes and
    s89_134e, 640x480, the committed exposure (5 m) and contour width rule
    (4.76 m), no rim point cap (scratchpad cal_eq7.py, eq7_score.py; figure
    `data/figures/drive/rim_detection_vs_A24.png`).

    | front rim detected, % | 5-10 m | 10-15 m | 15-20 m |
    |---|---|---|---|
    | A24 Fig. 6b, field (read by eye) | 65 | 55 | 35 |
    | A24 Fig. 7b, simulation (read by eye) | 55 | 50 | 38 |
    | Lantern, front half | 41 | 33 | 11 |
    | Lantern, front half, with the old 80-point cap | 26 | 24 | 9 |
    | Lantern, front +-30 deg only (80-point cap) | 55 | 58 | 23 |

    The gap beyond 15 m holds on every arc tried (+-90, 60, 45, 30 deg)
    and every setting but one: exposure reference 15 m with no width rule
    reaches 38% at 15-20 m, and gives 5.8 times the false rim points on
    rough ground with no crater in view (20.8 against 3.6 a frame; 35
    against 7 of 80 frames have any), so it is not used. On the
    front +-30 deg Lantern matches A24 near the rim: it finds the middle
    of the front rim, not its flanks, where the lamp casts no shadow.
    Uncertain: A24's numbers are means read by eye (+-10 points) from
    scatter plots that pool craters 6-25 m across, and its 7 m and 25 m
    craters do worse; the score depends on choices A24 leaves open (as
    committed, 5-10 m: ground-truth spacing 0.25 / 0.5 / 1 m gives 26 /
    33 / 40%, a 2 m or 1 m match gate 22 / 20%, all with the 80-point
    cap); A24 counts pixels, Lantern placed rim points; Lantern's craters
    are stamped into interpolated LOLA, A24's are real (Cinder Lakes) or
    on 0.25 m DEMs; camera height, field of view and lamp differ.
    **Status: stands.**

17. **At 79 m fix spacing, about half of all driving is landmark checks.**
    Each check is A24 sec. V-C1's half survey: observation points on a
    half circle 10 m outside a mapped crater's rim, about 10 m apart
    (sim/settings.py fix_survey_offset_m, fix_survey_spacing_m), one check
    falling due every 79.3 m driven (the draft 4.2 spacing rule with each
    site's e_fix, false-match row). Runs w00003-8af5641f haynes,
    w00006-8d3a37ce s89_134e and w00009-f8cb98b8 s89_014e, 2 Scouts x 2
    sorties each, drift 2.0%; distance and time logged as check (driving to
    the observation points and the stops there). drive-believed ran on
    4920eaf; drive-believed3 on 927da51, after the driving fixes (3deacb7,
    93a0d3a, 43a7d70) and the rule that a check closes only waypoints of
    its own leg (176ec2b, 927da51):

    | site | batch | share of distance driven in checks | km driven | checks | detour a check adds, mean (median) | check hours per sortie, of sortie hours |
    |---|---|---|---|---|---|---|
    | haynes | drive-believed | 50% | 27.9 | 179 | 78 m (78) | 12.5 of 20.2 h (62%) |
    | haynes | drive-believed3 | 44% | 29.3 | 167 | 78 m (80) | 11.5 of 20.5 h (56%) |
    | s89_134e | drive-believed | 42% | 29.1 | 167 | 74 m (70) | 10.8 of 20.1 h (54%) |
    | s89_134e | drive-believed3 | 42% | 29.4 | 164 | 76 m (71) | 10.8 of 20.1 h (54%) |
    | s89_014e | drive-believed | 51% | 28.9 | 182 | 82 m (79) | 12.8 of 20.6 h (62%) |
    | s89_014e | drive-believed3 | 48% | 30.5 | 177 | 83 m (80) | 12.5 of 21.1 h (59%) |

    Survey (the mapping the sortie is for) is 20-23% of the distance in
    drive-believed3; a check's detour (76-83 m) is about as long as the
    spacing (79 m). Uncertain: the time share includes the stops, 1 min at
    each observation point (A24 sec. V-D, sim/settings.py fix_stop_model
    'exposure'); two batches of 12 sorties on the same three worlds.
    A Scout turns back for time on an estimate of the way home with no
    margin (route length over top speed times its own measured drive
    overhead, plus check stops), so one drive-believed3 sortie (haynes
    S1-02) ran 22.3 h against the 22 h limit; the other 11 came home
    0.7-3.0 h early.
    **Status: provisional,** two batches on the same three worlds. To
    re-measure: the open-points fix changes where checks fall.

18. **A drift draw above 2% loses position after one long stretch with no
    landmark.** On haynes, world 3, every sortie's route meets a check on a
    17.6 m crater that the planner marks late: due 79 m after the last
    fix, it comes 208-354 m after it. No landmark is in reach sooner.
    Arriving under about 6.3 m off, the Scout is pulled back to about 2 m.
    Arriving about 7.4 m off, only 2 of 7 exposures saw the rim, the fix
    did not correct, and the next check saw none (finding 11).

    | batch, run | drift drawn | sorties | lost position (median error over 10 m) |
    |---|---|---|---|
    | `smoke-cam3`, w00003-a9f0b17f | 2.75% | 6 | 3 (S2-01, S1-02, S1-03) |
    | `drive-believed`, w00003-8af5641f | 2.0% | 4 | 0 |
    | `smoke-cam`, w00003-77586e77 (older code) | 2.75% | 2 | 0 |

    The two newer runs differ only in drift (world draw) and sorties per
    Scout; dock error 1.876 m in both. S1-02 crossed 5 m earlier, by drift
    before its second check; that check then accepted one rim point with
    no true crater behind it, a false match. Plots, one per sortie:
    data/figures/audit/trace_*.png (data/figures/audit/trace.py). Eight
    arrivals at one landmark; the 6.3 and 7.4 m are from those alone.
    Mechanism: at a planned check the filter is given the planned landmark
    alone (A24 sec. III-E2) and needs no minimum number of rim points
    (neither C23 nor A24 sets one), so a neighbour's rim is scored against
    the landmark and one stray point can make a fix. Both are ShadowNav's
    behaviour carried to a Scout that aims its checks from its belief, and
    they stay as they are.
    **Status: superseded in part.** "No landmark is in reach sooner" is
    wrong: in `smoke-paper` (haynes, world 3), a 12.7 m mapped crater 9.5 m
    from the route, 46 m past the due point, was rejected because 1 or 2 of
    its 6 observation points lay in a neighbour's keep-out. The open-points
    fix plans it. The rest is to re-measure.
19. **A find at a deposit's edge scored as a false confirmation though
    the search and the drill landed on the deposit; the scorer now judges a
    reading by its footprint.** s89_134e, world 6, run w00006-8d3a37ce, in
    both drive-believed and drive-believed3: S2-01 finds, S1-02 searches,
    confirms and drills. The deposit is at (23223.0, -20554.7), radius
    6.6 m, peak 3.1 wt%. A reading counts when it reaches the 1 wt%
    threshold (sim/settings.py find_threshold_wt, brief p.9).

    | | drive-believed | drive-believed3 |
    |---|---|---|
    | finder's true spot, from the deposit's centre | 7.2 m | 7.7 m |
    | deposits alone there / the reading taken | 0.87 / 1.16 wt% | 0.72 / 1.01 wt% |
    | matching search reading, true spot from the centre | 5.9 m (1.28 wt% deposits alone) | 5.8 m (1.32) |
    | drill, true spot from the centre | 5.8 m, hit | 5.7 m, hit |
    | combined bound of the match / limit | 18.6 m / 6 m | 18.6 m / 6 m |

    The matching reading is the one sim/crossing.py judge_search_detail
    picks from the record's reading events; its combined bound, 18.574 m,
    agrees with the record's search_end. The finder stood 0.6-1.1 m outside
    the deposit's edge, and the background and reading noise lifted its
    reading over the threshold. The old scorer took the deposits' field at
    the finder's centre point alone (crossing.py deposit_at), found 0.87 or
    0.72 wt%, and marked the confirmation false before it looked at the
    matching reading.

    The sensor reads a 2.5 m footprint (footprint_radius_m), so the find's
    reading was on the deposit. The scorer now counts a reading as on a
    deposit when the deposit's disc overlaps the footprint at the reading's
    true spot (crossing.py deposits_under), and calls a confirmation false
    when the find's reading was on no deposit or the matching reading was
    on none of the find's. Scored again from the existing records, no sim:

    | | old scorer | footprint scorer |
    |---|---|---|
    | drive-believed, s89_134e | deposit at the find: no; false confirmation | find on deposit 4, match on deposit 4; true confirmation |
    | drive-believed3, s89_134e | deposit at the find: no; false confirmation | find on deposit 4, match on deposit 4; true confirmation |

    drive-believed2 has a second case of the same kind (s89_134e,
    w00006-8d3a37ce, S1-01 finds, S2-02 searches): the finder 5.3 m from
    the centre of a 4.6 m deposit, false before, true now. With the
    footprint scorer, drive-believed, drive-believed2 and drive-believed3
    have no false confirmation among their five searches (drive-believed4
    finished none). The
    match's combined bound (18.6 m) is over confirm_bound_max_m (6 m, the
    draft 4.4 caveat), so the record still flags these confirmations as
    not meaningful. The drill's hit is unchanged: a drill samples one
    point, judged by deposit_at.
    **Status: provisional,** measured before the detector calibration.

20. **The turn-back forecast overestimates the drive home; the reserve
    holds every time.** A Scout turns back when the time elapsed plus its
    forecast of the drive home reaches the 22 h sortie length (brief p. 6).
    That length is a plan, not a hard limit. The hard limit is the 25%
    energy reserve. The forecast is the return route's length at the
    Scout's speed, times the drive overhead, plus the landmark checks due
    on the way (campaign_camera `_return_time_s`). No margin is added.
    Forecast against the drive home actually taken, from every
    `turn_back` event in drive-believed5 (3 runs, 12 sorties, commit
    5316a9e; every sortie turned back on time):

    | | value |
    |---|---|
    | drive home forecast | 6.4 to 12.6 h |
    | actual minus forecast, median | -1.1 h (-12.7%) |
    | actual minus forecast, range | -3.0 to +0.24 h (-24.3% to +2.0%) |
    | sorties home later than forecast | 1 of 12 (haynes S2-01, +0.24 h) |
    | sortie length | 19.0 to 22.2 h |
    | energy at the dock | 3.2 to 4.0 kWh, against a 1.975 kWh reserve |

    So 11 of 12 sorties came home early, by up to 3 h, and one ran 0.24 h
    past 22 h. The forecast scales the route by the drive overhead the
    Scout measured on itself so far that sortie (turns, detours and
    blocked waypoints per metre of progress); why the drive home needs
    less of it is not yet measured. Haynes S2-01, the one late sortie,
    still docked with 3.3 kWh. A tighter forecast would lengthen
    the time on the floor, not shorten it.
    **Status: provisional,** one batch of three runs.
