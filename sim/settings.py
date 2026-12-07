"""Every constant of the campaign simulator, each with its source.

A run is (world seed, Settings). `Settings` holds the design choices that are
swept on purpose plus the fixed constants; `WorldRanges` holds the ranges the
random world is drawn from, one draw per seed (docs/campaign-spec.md, "Two
decisions": the paper's numbers come from many seeded runs).

Source tags, one per field, in `metadata["source"]`:

- `brief p.N`: PROSPECT Team Brief, RASC-AL 2027 Theme 3
  (docs/sources/PROSPECT-Team-Brief-RASC-AL-2027-Theme-3-1.pdf), page N.
- `draft N.N` / `draft item N`: the team's area 3 draft, section or numbered
  future-work item. Unpublished and kept outside this repo; never copy it in.
- `C23 ...`: Cauligi et al. 2023, ShadowNav, arXiv:2301.04630
  (docs/sources/ShadowNav-Cauligi-2023.pdf).
- `A24 ...`: Atha et al. 2024, arXiv:2405.01673 (docs/sources/ShadowNav-Atha-2024.pdf).
- `code file:line`: a value already used by Lantern, itself sourced there.
- `assumed`: no source. A named setting with a default, to be swept or replaced.

`python sim/settings.py` prints every field with its value and source.
"""

from __future__ import annotations

import hashlib
import math
import json
from dataclasses import dataclass, field, fields, asdict, replace

ASSUMED = "assumed"


def S(default, source: str):
    """A setting with its source. Tuples only for sequences (frozen)."""
    return field(default=default, metadata={"source": source})


# ShadowNav final position error over a whole simulated traverse, mean and
# s.d. in metres, 25 Monte Carlo seeds each. C23 Table 2. The PDF text layer
# scrambles the row labels; C23 sec. 6B text identifies trajectory 1 as the
# poor case ("spurious measurements from unlabeled crater"), and draft
# Table 1 reads the rows the same way.
C23_TRAJ1_FALSE_MATCH = (3.84, 2.78)
C23_TRAJ2 = (1.75, 0.78)
C23_TRAJ3 = (1.68, 0.70)


@dataclass(frozen=True)
class Settings:
    # ----------------------------------------------------------------- site
    site: str = S("s89_134e", "sim/psr_sites.py SITES: 'haynes', 's89_014e', 's89_134e' (real LOLA 5 m PSR "
                              "windows), 'nobile' (LOLA 10 m, 84.5-87 S; docs/handoffs.md Part 3), or 'shoemaker' (engine stand-in, not PSR "
                              "floor). Swept for the site table. Default: the site whose median sortie had 100% of its "
                              "survey poses on PSR floor (measured on the sampled Campaign, 3 Scouts x "
                              "16 sorties on each site)")

    # ---------------------------------------------------------------- fleet
    n_scouts: int = S(3, "brief p.5 baseline 'two to three Scouts sharing one charging dock'. "
                         "Sweep 1-5: 1 = brief p.6 2029 pathfinder; 4-5 is an extrapolation "
                         "beyond the brief's 2030 fleet of 3 (p.6-7), labelled as such")
    sorties_per_scout: int = S(16, "brief p.6 'roughly 16 sorties a month'")
    dock_charge_h: float = S(3.0, "brief p.6 '~3 h at the 1.5 kW dock'")
    dock_power_kw: float = S(1.5, "brief p.6 '1.5 kW dock'")
    contact_gap_max_days: float = S(11.0, "brief p.6 'lose contact with Earth for up to 11 days'")
    contact_gaps_per_month: float = S(1.0, ASSUMED)
    # Whether a lost Scout's data reaches the dock: its finds, search
    # verdicts, drills, lanes driven and crater sightings. True: sent through
    # the relay beacons the Scouts drop on the descent (brief p.6 'dropping
    # relay beacons every ~0.8 km'), reaching the dock at the time it is
    # lost. False: none of it does; the dock learns only that it is overdue,
    # at launch + sortie_h, and gives its lanes and finds out again. The
    # link from Scout through beacons to the dock is draft item 18, open.
    lost_data_relayed: bool = S(True, ASSUMED + "; brief p.6 relay beacons on the descent, link budget open "
                                                "(draft 4.6 item 18)")

    # --------------------------------------------------------------- sortie
    sortie_h: float = S(22.0, "brief p.6 '22 h sortie'")
    descent_m: float = S(1500.0, "brief p.6 '1.5 km descent'")
    survey_m: float = S(4000.0, "brief p.6 '4 km survey'")
    drill_sites_max: int = S(2, "brief p.6 '2 drill sites'")
    drill_h: float = S(1.0, ASSUMED)
    top_speed_mps: float = S(0.15, "draft 4.1 baseline 15 cm/s; draft item 2 open. Sweep 0.10-0.20 (draft 4.1)")

    # --------------------------------------------------------------- energy
    battery_kwh: float = S(7.9, "brief p.6 '4 swappable Li-ion cartridges, ~7.9 kWh'")
    reserve_frac: float = S(0.25, "brief p.6 'return with at least 25 % battery in reserve'")
    # Draft 4.6 / item 3: the battery allows 7.9 kWh x 0.75 / 22 h = 269 W;
    # the dock's 1.5 kW x 3 h / 22 h = 205 W. Both are runs, not one number.
    avg_load_w: float = S(205.0, "draft 4.6 and item 3: 205 W (dock: 1.5 kW x 3 h / 22 h) "
                                 "or 270 W (battery: 7.9 kWh x 0.75 / 22 h)")
    # Per-activity draws. Unknown until area 5 reports (draft item 17).
    # Defaults are placeholders; calibrate so a baseline sortie averages
    # avg_load_w, and say so in the run record.
    drive_w: float = S(150.0, ASSUMED)
    hotel_w: float = S(60.0, ASSUMED + " (lamp + computer + instruments, always on during a sortie)")
    drill_w: float = S(300.0, ASSUMED)

    # ----------------------------------------------------------- navigation
    drift_frac: float = S(0.02, "C23 sec. 1 'around 2% drift'; draft 4.2")
    star_tracker: bool = S(True, "draft 4.6 (heading from star tracker + IMU); draft item 5 open")
    heading_drift_rad_per_m: float = S(0.0005, ASSUMED + "; used only when star_tracker is False")
    check_policy: str = S("fixed", "draft 4.2 / 4.5. One of 'fixed' (spacing from Table 1), "
                                   "'p95' (fix when the predicted 95th-pct error reaches the limit), "
                                   "'before_work' (only before readings that matter and drilling), "
                                   "'fixed_time' (every check_interval_h)")
    check_interval_h: float = S(1.0, ASSUMED + "; used by 'fixed_time' only")
    drill_limit_m: float = S(10.0, "draft Table 1, 5 or 10 m; draft item 4 open")
    check_stop_s: float = S(300.0, "draft 4.2 'if each fix takes five minutes'; draft item 11 open. "
                                   "Assumed; sweep 0-600")
    # Error after a fix is sampled, not computed: draft 4.2 model
    # e(d) = e_fix + drift_frac * d, e_fix drawn from the C23 Table 2 rows.
    # C23 rows are end-of-traverse errors, not per-fix errors (draft item 10):
    # using them per fix is the draft's modelling choice, stated in the paper.
    fix_err_good: tuple = S((C23_TRAJ2, C23_TRAJ3), "C23 Table 2, trajectories 2 and 3 (mean, s.d.) m")
    fix_err_wrong_match: tuple = S(C23_TRAJ1_FALSE_MATCH, "C23 Table 2, trajectory 1 (mean, s.d.) m")
    # p_wrong = clip(p_wrong_base + p_wrong_per_missing * share of nearby
    # craters absent from the Scout's current map). Assumed model; the two
    # C23 cases are its only anchors.
    p_wrong_base: float = S(0.02, ASSUMED)
    p_wrong_per_missing: float = S(0.5, ASSUMED)
    fix_range_m: float = S(20.0, ASSUMED + "; A24 sec. V-B: craters 7.5-20 m across detected reliably; "
                                           "A24 sec. V-C1: observation points 7-13 m from the rim")
    fix_min_craters: int = S(2, ASSUMED + "; A24 Table 2 traverses used 2-3 landmarks")
    # A camera Scout's scheduled fix (sim/campaign_camera.py CameraSortie.check).
    cam_fix_mode: str = S("preplanned", "How a camera Scout takes its position fixes. Except in "
                                        "'opportunistic', the filter updates only on a fix's exposures, against "
                                        "that fix's landmark, and odometry carries it between fixes (draft 4.2; "
                                        "A24 sec. I, contribution 2). A fix falls due by distance driven (draft "
                                        "4.2). 'preplanned' (default): the landmark is chosen along the leg's "
                                        "route when the leg is planned, and the route drives a half survey of it "
                                        "(A24 sec. III-E2; A24 Table 2). 'straight' (the comparison case): fix on "
                                        "the first landmark-sized mapped crater that comes into view, stopping "
                                        "every fix_survey_spacing_m to face it (A24 sec. V-C1, sec. IV-B). Test "
                                        "cases: 'scheduled' (the nearest landmark ahead when a fix falls due), "
                                        "'opportunistic' (every frame with rims corrects against the whole map)")
    fix_plan_early_m: float = S(40.0, ASSUMED + "; 'preplanned': a landmark's survey may begin up to this far "
                                                "before the fix falls due (the draft's spacing is a maximum, draft "
                                                "4.2); with none in that stretch of the leg, the first one after it")
    fix_view_m: float = S(20.0, "A24 sec. IV-B perception tests, 'moving the data collection rig from approximately "
                                "20 m away to 5 m from the leading crater edge'; 'straight': a landmark is in view "
                                "when its near rim is this close and it lies inside the camera's field of view")
    fix_crater_d_m: tuple = S((7.5, 20.0), "A24 sec. V-B: 'craters of diameters between 7.5 m and 20 m can be "
                                           "detected reliably'; a landmark must be in the Scout's own map too")
    fix_reach_m: float = S(40.0, ASSUMED + "; a landmark's near rim must lie within this of the estimate when a fix "
                                           "is due; sweep 0-80")
    fix_survey_offset_m: float = S(10.0, ASSUMED + "; observation points this far outside the landmark's rim, the "
                                                   "middle of A24 sec. V-C1's half survey, 'each observation point "
                                                   "approximately 7 m-13 m from the crater rim'")
    fix_survey_spacing_m: float = S(10.0, "A24 sec. V-D, Endurance-A ConOps: 'Long exposure captures are proposed "
                                          "to be captured every 10 m'; observation points this far apart along the "
                                          "half circle (A24 sec. V-C1, A24 Table 2: 'Localization accuracy is "
                                          "optimal when a half survey around the landmark crater occurs')")
    fix_survey_min_open_frac: float = S(0.5, ASSUMED + "; a landmark's half survey is planned when at least this "
                                                       "share of its observation points is open ground on the "
                                                       "Scout's planning map. A closed point is left out of the "
                                                       "survey, as a point the Scout cannot reach gets no exposure "
                                                       "(A24 sec. V-C1 places the points and sets no rule for a "
                                                       "blocked one)")
    fix_miss_full_circle: bool = S(True, "docs/campaign-spec.md workflow rule 4: a half survey that sees no rim "
                                         "drives the rest of the circle once")
    fix_stop_model: str = S("exposure", "How long a fix keeps the Scout stopped. Answers draft item 11 from A24 "
                                        "sec. V-D. 'exposure': fix_exposure_stop_s at each observation point, "
                                        "nothing more; stereo and detection fit 'during the long-exposure "
                                        "capture stop or while driving between exposure captures' (A24 Table 4 "
                                        "text), so processing adds no time. Labelled test cases: 'batch' adds "
                                        "fix_batch_stop_s once per fix (A24 sec. V-D, 'stop for approximately 10 "
                                        "minutes between drives in order to perform absolute localization'); "
                                        "'draft' spends check_stop_s per fix, split over its observation points "
                                        "(draft 4.2 'if each fix takes five minutes')")
    fix_exposure_stop_s: float = S(0.0, ASSUMED + "; exposures are taken while driving. Ground 20 m ahead needs "
                                        "~0.04 s for signal-to-noise 10: the A24 sec. IV-B 5000 lm lamp at 0.2 m "
                                        "below a 1.6 m camera, Hapke old highland (X20 Table 1), f/2.8, 3.45 um "
                                        "pixels, QE 0.6 and 2 e- read noise (assumed); at top_speed_mps that blurs "
                                        "under 1 px of the A24 5120 px, 60 deg camera. The Endurance-A plan instead "
                                        "stops 60 s per exposure (A24 sec. V-D, 'proposed 1 min stops every 10 m "
                                        "to capture long exposure images'); sweep 0-60")
    fix_batch_stop_s: float = S(600.0, "A24 sec. V-D: 'stop for approximately 10 minutes between drives in order "
                                       "to perform absolute localization'; fix_stop_model 'batch' only")

    # ---------------------------------------------------------- survey, ice
    reading_spacing_m: float = S(5.0, ASSUMED)
    # A reading is the mean of the deposits' field over a disc of this radius
    # (sim/crossing.py footprint_points), equal weight across the disc.
    footprint_radius_m: float = S(2.5, "Colaprete et al., VIPER PIP (NTRS 20210015009) Table 2-2 L2-SPL-5: WEH "
                                       "at 'a horizontal spatial resolution of no greater than 5 m'; read as a "
                                       "5 m footprint diameter (assumed). Equal weight over the disc is assumed")
    footprint_points: int = S(19, ASSUMED + " (sampling of the footprint disc, not physics): equal-area points")
    # Reading noise of the neutron spectrometer, from VIPER's NSS (the draft names
    # no instrument): 0.5 wt% WEH at 3-sigma while roving at 10 cm/s, over the 5 m
    # its WEH map resolves. Counting noise falls as 1/sqrt(integration time), and a
    # Scout reads every reading_spacing_m while driving at top_speed_mps
    # (reading_stop_s 0), so sensor_noise_wt (a property below) is
    # nss_3sigma_wt / 3 * sqrt(T_ref / T): 0.204 wt% at 5 m and 0.15 m/s.
    nss_3sigma_wt: float = S(0.5, "Colaprete et al., VIPER Project Implementation Plan (NTRS 20210015009) "
                                  "sec. 3.2.1: 'detection sensitivity of 0.5% (wt) at 3-sigma while roving at "
                                  "10 cm/s'; Andrews 2020 VIPER overview (NTRS 20205000864) NSS slide: 'down to "
                                  "0.5% (wt) WEH to 3-sigma while roving'")
    nss_ref_speed_mps: float = S(0.10, "Colaprete PIP sec. 3.2.1 (same sentence): 'while roving at 10 cm/s'")
    nss_ref_length_m: float = S(5.0, "Colaprete PIP Table 2-2 L2-SPL-5: WEH 'with a horizontal spatial "
                                     "resolution of no greater than 5 m'; " + ASSUMED + ": the 3-sigma figure "
                                     "is for one 5 m stretch of track (50 s at 10 cm/s)")
    # Hydrogen in dry polar regolith: every reading is this plus the deposits'
    # concentration (sim/campaign.py read_here). It is not ice to be found: a find is
    # scored on the deposits alone (sim/crossing.py deposits_under, deposit_at). Test case 0.0: dry
    # ground reads zero.
    background_weh_wt: float = S(0.13, "Livengood et al., LEND polar hydrogen (NTRS 20180004020), abstract "
                                       "p.2: 'Above 88 deg north or south, the concentration increases to "
                                       "~140 ppmw, or 0.13+/-0.02 wt% water-equivalent hydrogen'. The 89 S sites and Haynes "
                                       "(88.9 S) are poleward of 88 S; Nobile (85.4 S) is not, and the same "
                                       "abstract gives 0.095+/-0.01 wt% above 80 deg there. An orbital average "
                                       "over km-scale footprints; a PSR floor's own background is not measured")
    find_threshold_wt: float = S(1.0, "brief p.9 '~1 wt% ice threshold we assumed'")
    rich_peak_wt: float = S(5.6, "brief p.12 LCROSS ~5.6% at Cabeus")
    survey_line_spacing_m: float = S(20.0, ASSUMED)
    # The Scout's slope limits by heading (sim/footprint.py severity): pitch is
    # the slope along its heading, roll the slope across it. Both are planning
    # limits: Scouts strand only where the true ground stops them.
    pitch_limit_deg: float = S(15.0, "VIPER's mobility requirement: Bluethmann, LSIC 2024 VIPER mobility "
                                     "(NTRS 20240013903) p.4 'Slopes up to 15 deg (reqt)'; Rezich et al. 2025, "
                                     "PSJ 6:169 (doi 10.3847/PSJ/add13f) sec. 3.5: 'the mobility design "
                                     "requirements of the VIPER mission defined a maximum of 40% slip up a "
                                     "maximum slope of 15 deg'")
    roll_limit_deg: float = S(15.0, "VIPER's suspension roll range: Rezich et al. 2025, PSJ 6:169 sec. 3.4: "
                                    "'adjustable chassis ground clearance (7-42 cm), pitch (+/-20 deg), and roll "
                                    "(+/-15 deg)'. Read as the cross slope the chassis can be held level on; "
                                    "no source gives VIPER a roll limit for routes")
    # When the Scout's own map closes
    # every way out of where it stands, it retraces its own track, ignoring
    # the map, until its map leaves a way out (sim/rover.py _start_retrace).
    # Its steps over the limits are still counted.
    retrace_track_m: float = S(50.0, ASSUMED + "; how much of its own recent track a Scout keeps to retrace. "
                                              "Over three times the width of a 14 m trap crater")

    # --------------------------------------------------------- cross-checks
    search_radius_k: float = S(1.0, ASSUMED + "; search radius = k * hypot(both 95th-pct bounds) "
                                              "+ footprint (draft 4.4, item 14)")
    map_refinement: bool = S(True, "draft 4.3; swept on/off for Figure 1b")
    sightings_to_add: int = S(2, ASSUMED + "; draft item 12")
    merge_tol_m: float = S(3.0, ASSUMED + "; draft item 12")
    merge_size_tol_frac: float = S(0.3, ASSUMED + "; two sightings agree on size when their diameters "
                                                  "differ by at most this share of the larger (draft item 12)")
    # Rim sightings (sim/crossing.py make_sighting). ShadowNav sees the
    # leading edge, a front arc, not the whole rim: A24 p.10 Fig. 6b plots
    # "percent front arc of ground truth crater detected"; C23 p.8 finds the
    # far edge in stereo at 5 m and only sparsely at 10 m.
    rim_detect_d_min_m: float = S(7.5, "A24 p.10: 'craters of diameters between 7.5 m and 20 m "
                                       "can be detected reliably'")
    rim_detect_d_max_m: float = S(20.0, "A24 p.10 (same sentence)")
    rim_pos_noise_m: float = S(1.0, ASSUMED + "; 1-sigma per axis of the located arc. Anchor: A24 p.10 "
                                             "'average pixel detection is within 2 m of the crater rim', "
                                             "and an arc averages many pixels")
    rim_size_err_frac: float = S(0.2, ASSUMED + "; 1-sigma diameter error from a partial rim, as a share of "
                                                "the diameter. Draft 4.3: size from a partial rim is not "
                                                "demonstrated by ShadowNav; draft item 12")
    map_match_tol_m: float = S(3.0, ASSUMED + "; a map crater further than this from the true crater "
                                              "does not help a fix and counts as a bad map entry. Set at "
                                              "the fix's own 95th-pct error, 2.8-3.0 m (draft Table 1): "
                                              "a smaller offset is within fix noise")
    # Ice cross-check (draft 4.4).
    search_line_spacing_m: float = S(4.0, ASSUMED + "; grid of search readings. A deposit of radius "
                                                    ">= spacing/sqrt(2) always holds a point; "
                                                    "deposit radii are WorldRanges.deposit_radius_m")
    confirm_bound_max_m: float = S(6.0, ASSUMED + "; draft 4.4: a check is meaningful only when the combined "
                                                  "bound is 'well below the deposit radius and the spectrometer "
                                                  "footprint'; draft item 14 open. A search verdict whose "
                                                  "combined bound is over it is flagged bound_over_limit, "
                                                  "never refused (crossing.judge_search_detail). Labelled "
                                                  "cases: 6 m (default), 10 m, none (math.inf)")
    dock_reg_bound95_m: float = S(6.0, ASSUMED + "; the 95th-pct registration bound the Scouts believe "
                                                 "(draft 4.2, item 15). The world's actual error is "
                                                 "WorldRanges.dock_reg_sigma_m and stays hidden")

    # --------------------------------------------------------------- faults
    # Per sortie, per Scout. Camera or lamp out: no fixes, Scout turns back.
    # Neutron sensor out: no readings. Module swapped at the dock, Scout out
    # of service for swap_downtime_h.
    p_fail_camera: float = S(0.01, ASSUMED)
    p_fail_lamp: float = S(0.01, ASSUMED)
    p_fail_neutron: float = S(0.01, ASSUMED)
    swap_downtime_h: float = S(24.0, ASSUMED)

    # ------------------------------------------------- camera navigation
    nav: str = S("camera", "docs/campaign-spec.md, 'Two decisions': 'Rovers navigate by their live camera.' "
                           "'camera': render, rims, particle filter, lidar, planner at every step "
                           "(sim/campaign.py CameraSortie); 'sampled': error drawn from C23 Table 2, "
                           "the paper's comparison column only")
    cam_arrive_m: float = S(1.0, ASSUMED + "; a camera Scout has reached a waypoint when its estimate is this close")
    cam_stuck_steps: int = S(40, ASSUMED + "; a waypoint is skipped after this many steps without getting 0.5 m closer")
    cam_rocking_max: int = S(3, ASSUMED + "; a waypoint is skipped after the back-and-forth guard (Rover._note_move) "
                                          "fires this many times without getting 0.5 m closer")
    cam_match_tol_m: float = S(1.0, ASSUMED + "; a rim point pairs with a crater whose edge is this close "
                                              "(record labels and sightings only; the filter scores every point)")
    cam_pass_gap_steps: int = S(3, ASSUMED + "; a crater pass (one 'check' event) ends after this many steps "
                                             "without a matched rim")
    cam_pass_max_steps: int = S(25, ASSUMED + "; a crater pass also ends after this many steps (50 m), so one "
                                              "'check' is one stretch of matching, not a whole crater field")
    cam_sighting_min_points: int = S(12, ASSUMED + "; unmatched rim points needed to fit a sighting circle, counted after thinning to 0.25 m cells")
    cam_sighting_size_sigma_frac: float = S(0.1, ASSUMED + "; largest diameter sigma from the sightline fit's own "
                                                          "linear covariance a sighting may have, as a share of its "
                                                          "diameter. A threshold, not a 1-sigma test: that sigma reads "
                                                          "5 to 7 times too small, since the fit has no term for the "
                                                          "rims' inward placement. On the paper runs' recorded rims "
                                                          "(one true crater per group, true pose) it keeps 64% of fits "
                                                          "within 30% of true size and 29% of the rest")
    cam_turn_rate_deg_s: float = S(5.0, ASSUMED + "; turn-in-place rate, for time and energy")
    # How a Scout steers (sim/rover.py Rover.set_steering). Its wheels are
    # VIPER's drive-and-steer modules: team brief p.6 "each its own drive and
    # steer module", p.7 "(VIPER, Apollo rover)". min_turn_radius_m() and
    # can_turn_in_place() follow from the next three.
    steer_max_deg: float = S(50.0, "VIPER mobility, Bluethmann LSIC 2024 p.4: 'Steering: explicit with "
                                   "+/-50 deg range'")
    wheelbase_m: float = S(1.3, ASSUMED + "; front to rear wheel centres, as the rover model in sim/scene.py "
                                          "draws it. No source gives the Scout's")
    track_m: float = S(1.44, ASSUMED + "; left to right wheel centres, as the rover model in sim/scene.py draws "
                                       "it. Team brief p.6 gives only the Scout's overall width, '~1.55 m wide'")
    steer_aim_m: float = S(6.0, ASSUMED + "; the Scout steers for the point this far along its local plan, "
                                          "so the planner's 45 deg grid corners are cut, not driven")
    steer_search_deg: float = S(2.5, ASSUMED + "; headings tried inside one step's arc limit, this far apart "
                                               "(search resolution only)")
    point_turn_scan_deg: float = S(5.0, ASSUMED + "; headings tried for a turn in place, this far apart "
                                                  "(search resolution only)")
    point_turn_blind_deg: float = S(30.0, ASSUMED + "; the turn in place when no heading is clear, so the "
                                                    "camera and lidar look at new ground")
    cam_ground_margin_m: float = S(250.0, ASSUMED + "; fine ground built this far beyond the dock, corridor "
                                                    "and the world's survey region")
    # The run ground (sim/site_ground.py), docs/terrain/position.md. Rocks are
    # not modelled (row 11): the ground has none and the lidar detects none
    # (sim/lidar.py DETECT_ROCKS), so driving and stranding omit rock avoidance.
    ground_roughness: bool = S(True, "docs/terrain/position.md row 3: fractal relief under 10 m is in every "
                                     "lunar rover simulator read there. False is a labelled sensitivity case: "
                                     "LOLA upsampled plus the world's craters only")
    ground_rough_rms_m: float = S(0.035, "docs/terrain/position.md row 3: rms of that relief (Hurst 1, Barker 2021 "
                                         "sec. 4). 0.035 m puts as much ground over 15 deg at CR1 as Hemmi 2025's "
                                         "1 m DTM of it; 0.021 and 0.048 m, the ends of that comparison, are "
                                         "labelled test cases")
    slope_test: str = S("footprint", "docs/terrain/position.md row 9, sim/rover.py SLOPE_TESTS: 'footprint' = the "
                                     "tilt of the Scout's 1.55 m footprint plane (brief p.6 width; sim/footprint.py, "
                                     "GESTALT's rover-sized plane fit, Goldberg 2002 sec. 4 step 3, p.6), for the planner "
                                     "and the lidar hazards. Labelled test cases: 'widened' (slope across 2 m, "
                                     "widened by the 0.83 m half width) and "
                                     "'point' (2 m slope, no widening)")
    plan_slope: str = S("orbital", "sim/rover.py SlopeMap.use_orbital: the slope camera Scouts plan and steer on. "
                                   "'orbital' = the site's LOLA 5 m slope product as the site file holds it "
                                   "(sim/psr_sites.py 'ldsm'), the orbital map VIPER's strategic plans use "
                                   "(Shirley and Balaban 2022; Ennico-Smith 2023), plus the lidar's map. "
                                   "Labelled test case 'truth': the ground's own 0.25 m footprint tilt, which "
                                   "no Scout has")
    crater_n_ge10_per_km2: float = S(336.0, "Minton 2019 sec. 1.2, Fit 1 (Apollo 15): docs/terrain/position.md "
                                            "row 4. A single run's density (camera runs); drawn batches draw "
                                            "WorldRanges.crater_n_ge10_per_km2. 106 and 1,540 are labelled test cases")
    orbital_map_cut_m: float = S(10.0, "C23 sec. 4A 'LROC has enough resolution to resolve craters of around "
                                       "10 m'; docs/terrain/position.md row 7. A single run's starting-map cut "
                                       "(WorldRanges.orbital_resolve_px pinned to it); 18 m, where ShadowCam "
                                       "counts in polar shadow are complete (Mazarico 2025), is a labelled test case")
    cam_display: str = S("detail", "sim/scene.py DISPLAY_MODES. 'detail': ShadowNav's render recipe, Hapke "
                                   "with old-highland parameters (C23 sec. 4A, Xu 2020 Table 1) plus fractal "
                                   "surface texture below the grid (C23 sec. 4A, A24 sec. IV-A), its amplitude "
                                   "the ground's own k^-4 spectrum continued (sim/terrain_display.py "
                                   "run_ground_params); no rocks, lips or albedo mottling. 'off': Lambert, "
                                   "no texture, the GPU path, a labelled test case")
    # Batch runs with nav='sampled' never read the fields below.
    camera_height_m: float = S(1.6, "brief p.6 '1.6 m mast'; draft item 24. Camera assumed at the mast top. "
                                    "A24 sec. IV tested 1.5, 2.5 and 3 m")
    lamp_below_camera_m: float = S(0.2, "A24 sec. IV 'Light offsets of 0.2 m below the camera'")
    # Stereo depth noise for rim points (sim/vision.py). The brief names
    # stereo cameras (p.5) but no model, so the camera is ShadowNav's rig.
    stereo_baseline_m: float = S(0.26, "A24 sec. IV-B: 'a stereo camera with a 0.26 m baseline'")
    stereo_width_px: int = S(5120, "A24 sec. IV-B: '5,120-by-3,840 pixel resolution'")
    stereo_hfov_deg: float = S(60.0, "A24 sec. IV-B: '60 horizontal field-of-view' (code sim/scene.py HFOV_DEG)")
    # Depth error grows as z^2 sigma_d / (f B), f = 4434 px, f B = 1153 px m.
    # A24 Table 1 (SGBM, camera 1.5 m, light 0.2 m below, medium power)
    # measured RMS range error 0.22 m over 0-10 m and 1.15 m over 10-20 m.
    # sigma_d = 1.15 x 1153 / 15^2 = 5.9 rig px (0.74 px at the 640 px
    # render). The z^2 law then gives 0.19 m RMS over the ground pixels of
    # 3-10 m against the measured 0.22 m. Gaussian: Table 1's outliers
    # (25% beyond 1 m at 10-20 m) are folded into one spread.
    # The contour filter's width threshold is this share x the map cut
    # (sim/vision.py contour_ok). Measured on held-out frames under a rule fixed
    # before measuring, by sim/arc_share.py (removed; in git at f8de9b4).
    # "route": headings over the whole field of view, the share the runs use.
    rim_arc_share_route: float = S(0.476, "measured, rule route (commits b356a4d, 12a0ac0), batch "
                                          "campaigns/calibration/arcshare-route: median of 96 held-out frames "
                                          "on s89_014e_s2027 (quartiles 0.337-0.540); width threshold 4.76 m")
    rim_arc_share_headon: float = S(0.553, "measured, rule head-on (commit 89a6d8a), batch "
                                             "campaigns/calibration/arcshare-1: median of 120 held-out frames (quartiles "
                                             "0.484-0.620); width threshold 5.53 m")
    stereo_disparity_sigma_px: float = S(5.9, "A24 Table 1 row (SGBM, 1.5 m, -0.2 m, med), 10-20 m RMS 1.15 m "
                                              "at the bin's middle (15 m); the z^2 shape is assumed")
    # The same Table 1 row, all four 10 m bands of true range (0-10/10-20/20-30/30-40 m).
    # The z^2 law above reproduces the first two bands (RMS 0.16 / 1.06 m against 0.22 /
    # 1.15; share off by more than 0.5 / 1 m 2.2 / 26.9% against 1.58 / 24.94%) but not
    # the last two (RMS 3.13 / 6.67 m against 1.48 / 2.34): SGBM leaves the pixels it
    # cannot match as holes, and the rest stay good. So from stereo_law_max_m out, the
    # range error is Gaussian with the band's RMS (sim/vision.py noisy_range). Checked on
    # the ground pixels of 29 calibration frames.
    stereo_law_max_m: float = S(20.0, "A24 Table 1 band edge: the z^2 law reproduces the 0-10 and 10-20 m "
                                      "bands of the row above and not the 20-30 and 30-40 m bands")
    stereo_band_rms_m: tuple = S((0.22, 1.15, 1.48, 2.34), "A24 Table 1 row (SGBM, 1.5 m, -0.2 m, med), RMS (m) "
                                                           "by 10 m band 0-10/10-20/20-30/30-40; used from "
                                                           "stereo_law_max_m out, beyond 40 m the last band's (assumed)")
    stereo_hole_pct: tuple = S((6.71, 27.53, 50.30, 88.38), "A24 Table 1 row (SGBM, 1.5 m, -0.2 m, med), %hole by "
                                                            "10 m band 0-10/10-20/20-30/30-40 m; beyond 40 m the "
                                                            "last band's (assumed). Lantern's camera is 1.6 m up")
    stereo_hole_model: str = S("pixel", ASSUMED + ": 'pixel', each render pixel a hole independently with its "
                                        "band's share (one of the 640 px render's pixels spans 8 of the rig's "
                                        "5120, wider than an SGBM window); test case 'block'")
    stereo_hole_block_px: int = S(4, ASSUMED + ": the 'block' test case's square of render pixels that are "
                                           "holes together")
    # The truth: how the odometer errs (sim/rover.py). The
    # bias is drift_frac above.
    odom_noise_frac: float = S(0.005, ASSUMED + "; white distance noise per step, share of the step")
    odom_heading_noise_rad: float = S(0.0005, ASSUMED + "; heading noise per step (~0.7 deg after 1 km)")
    # The filter's own model (sim/nav.py), set from ShadowNav's motion model
    # and never from the truth above, as a real filter is tuned without
    # knowing it. sim/calibrate.py draws the truth's drift per seed from
    # WorldRanges.drift_frac (1-4%), so the filter is right only on average.
    pf_drift_sigma: float = S(0.02, "C23 sec. 6B 'utilizing 2% odometry noise'; 1-sigma of each "
                                    "particle's odometer scale error")
    pf_step_noise_frac: float = S(0.02, "A24 sec. III-E1 eqs. (3)-(6): additive noise w_k, zero mean, "
                                        "'standard deviation based on p', p = 2% (A24 Table 2 '2% added error'). "
                                        "Per axis, in x and y, of a pf_step_ref_m step")
    pf_step_ref_m: float = S(10.0, "A24 sec. V-C1 'stops every 10 m' and sec. V-D Endurance-A 'every 10 m': "
                                   "the translation between captures that w_k is applied once per. A sim step "
                                   "of d m gets sd pf_step_noise_frac * sqrt(10 d), A24's variance per metre")
    pf_heading_walk_rad: float = S(0.0, "A24 sec. III-A: heading from the star tracker, the filter "
                                        "estimates '2D position' only; so no heading spread")
    pf_scale_walk: float = S(0.0, "A24 sec. III-E1 eqs. (3)-(6): particles move by the odometry plus zero-mean "
                                  "additive noise, with no walk in scale. 0.001 per step (assumed) is a labelled test case")
    pf_sigma0_m: float = S(1.0, "C23 sec. 1 'initial 3-sigma uncertainty of 3 m'. C23 sec. 6B ran "
                                "Table 2 with sigma_0 = 3 m; sim/calibrate.py uses that")
    pf_match: str = S("front_half", "A24 sec. III-E2: 'only the front half of a crater is used as ground truth', "
                                    "'determined dynamically based on the heading of camera', because 'using the "
                                    "entire crater rim for matching could lead to false positives'. Each rim point's "
                                    "Q-Score distance is to the near half of a mapped rim, as seen along the "
                                    "particle's heading. 'full_circle' (the whole rim) is a labelled test case")
    pf_gate_m: float = S(20.0, "A24 sec. III-E2: 'When the estimated particle filter position was not within 20 m "
                               "of the ground truth rim, the particle filter was not run' and odometry alone moved "
                               "it. Here: no update when the filter's mean is over this far from every mapped rim. "
                               "0 (no gate) is a labelled test case")

    # -------------------------------------------------------------- logging
    log_spacing_m: float = S(10.0, ASSUMED + " (record size, not physics)")
    plan_cell_m: float = S(5.0, "LOLA 5 m spacing (code sim/terrain.py:57)")

    # ------------------------------------------- engine (part 1, sim/campaign.py)
    turnaround_h: float = S(6.0, "brief p.6 'one full cycle takes about 31 h', minus the 22 h sortie "
                                 "and the ~3 h recharge (derived)")
    # The filter's own reported uncertainty after a fix, sqrt of the largest
    # covariance eigenvalue (C23 sec. 6B), 1-sigma. Used only by the 'filter'
    # policy, the one the draft rejects (draft 4.2: reported 1.84 m against a
    # true 3.84 m on the false-match traverse).
    fix_sigma_good: tuple = S(((1.32, 0.76), (1.39, 0.61)),
                              "C23 Table 2 Uncertainty column, trajectories 2 and 3 (mean, s.d.) m")
    fix_sigma_wrong_match: tuple = S((1.84, 1.12), "C23 Table 2 Uncertainty column, trajectory 1 (mean, s.d.) m")
    fix_z95: float = S(1.645, "draft 4.2 '95th percentile ... mean plus 1.645 standard deviations'")
    # 'fixed' policy spacing, by draft 4.2's rule e(d) = e_fix + drift_frac * d
    # against drill_limit_m: (drill_limit_m - e_fix) / drift_frac.
    fixed_row: str = S("false_match", "The 'fixed' spacing policy a run names; its e_fix is also the stored "
                              "bound's after a fix. 'false_match' (default): draft Table 1 worst traverse, C23 "
                              "Table 2 trajectory 1 through fix_z95, 79 m at 10 m. 'best': draft Table 1 best "
                              "traverse, C23 trajectories 2 and 3, 358 m. 'a24_growth': A24 sec. V-C, spacing "
                              "a24_growth_m / drift_frac, 250 m; it names no e_fix, so its stored bound uses the "
                              "false_match row's (assumed). Labelled case 'own': fix_e95_own_m, the site's "
                              "measured e_fix; that e_fix changes with the spacing it sets (fix-e95-cal against "
                              "fix-e95-cal2), so it is no policy of its own")
    # The labelled case fixed_row 'own' only: each site's e_fix measured on
    # its calibration runs. A site with no value has none: an 'own' run there
    # refuses to start.
    fix_e95_own_m: tuple = S((("haynes", 6.61), ("s89_134e", 17.47), ("s89_014e", 3.24)),
                             "draft 4.2 e_fix and 4.5 per site. Calibration batch fix-e95-cal (python -m "
                             "sim.fix_e95 data/campaigns/fix-e95-cal): per site, 95th pct of true_err_m over "
                             "its preplanned check events with fixed true, false matches included, 2 Scouts x "
                             "2 sorties run at 56 m spacing (haynes seed 3: 131 fixes; s89_134e seed 6: 95; "
                             "s89_014e seed 9: 153)")
    a24_growth_m: float = S(5.0, "A24 sec. V-C: error growth between landmarks 'no more than 5 m-6 m'; the low "
                                 "end. Used by fixed_row 'a24_growth' only")
    check_min_spacing_m: float = S(20.0, ASSUMED + "; floor on fix spacing when the limit is not "
                                                   "achievable (Table 1 'not achievable' cells)")
    bound_model: str = S("mixture", ASSUMED + "; what a Scout believes its 95th-pct error is just after a fix: "
                                         "'mixture' (C23 rows mixed at its estimated wrong-match rate) or "
                                         "'good_rows' (C23 trajectories 2 and 3 only, as if every fix were good)")
    nav_limit_m: float = S(30.0, ASSUMED + "; 'before_work' also fixes when its bound reaches this")
    p_est_window_rims: int = S(20, ASSUMED + "; the Scout estimates its false-match rate from the share "
                                            "of the last N rims seen that its map could not match")
    missing_share_prior: float = S(1.0, ASSUMED + "; that share before any rim is seen (conservative)")
    drift_mode: str = S("fixed_direction", ASSUMED + "; 'fixed_direction': drift_frac * d along one random "
                                                     "direction per fix interval (the draft's linear bound, "
                                                     "conservative); 'along_track': scale error along travel")
    reading_stop_s: float = S(0.0, ASSUMED + "; neutron readings taken while driving")
    searches_per_sortie_max: int = S(4, ASSUMED)
    survey_reach_m: float = S(1500.0, ASSUMED + "; stand-in world only: its survey region (deposits and lanes) "
                                              "is floor within this of the descent end")
    lane_segment_m: float = S(200.0, ASSUMED + "; lanes are planned in pieces this long")
    find_sep_m: float = S(25.0, ASSUMED + "; a reading this close to a known find adds to it, not a new find")
    # Stand-in world (site 'shoemaker'), the engine's test ground; not PSR floor.
    standin_window_px: tuple = S((2400, 2800, 1200), "code: scan of Shoemaker_final_adj_5mpp_slp.tif, the 6 km "
                                                     "window (row0, col0, size px) with most ground under 15 deg "
                                                     "(98.8%); not PSR floor")
    standin_crater_d_min_m: float = S(7.5, "A24 p.10 Fig. 6 text: 'craters of diameters between 7.5 m and "
                                           "20 m can be detected reliably'; smaller ones are not modelled")
    standin_crater_d_max_m: float = S(20.0, "A24 p.10 Fig. 6 text (upper end); code sim/terrain.py:104")
    standin_crater_sfd_b: float = S(2.0, "Minton 2019 sec. 1.2: the small-crater equilibrium slope is about 2 "
                                          "(code sim/terrain.py:106)")

    # ------------------------------------------------------------- helpers
    @property
    def sensor_noise_wt(self) -> float:
        """1-sigma noise (wt% WEH) of one ice reading: the NSS's 3-sigma over 3, scaled by
        counting statistics from its reference integration (nss_ref_length_m at
        nss_ref_speed_mps) to the Scout's (reading_spacing_m at top_speed_mps)."""
        t_ref = self.nss_ref_length_m / self.nss_ref_speed_mps
        t = self.reading_spacing_m / self.top_speed_mps
        return self.nss_3sigma_wt / 3.0 * math.sqrt(t_ref / t)

    def key(self) -> str:
        """Short stable hash of every setting: (seed, key) names a run."""
        blob = json.dumps(asdict(self), sort_keys=True, default=list)
        return hashlib.sha1(blob.encode()).hexdigest()[:8]

    def with_(self, **kw) -> "Settings":
        return replace(self, **kw)

    def min_turn_radius_m(self) -> float:
        """Smallest arc radius at the body centre, all four wheels steered
        (front and rear opposite, so the turn centre lies abreast of the body
        centre) with the inner wheels at steer_max_deg."""
        return 0.5 * self.wheelbase_m / math.tan(math.radians(self.steer_max_deg)) + 0.5 * self.track_m

    def can_turn_in_place(self) -> bool:
        """A turn about the body centre sets each wheel at atan(wheelbase / track)
        from straight ahead; the steering range must reach it."""
        return math.degrees(math.atan2(self.wheelbase_m, self.track_m)) <= self.steer_max_deg

    @property
    def rim_arc_share_measured(self) -> float:
        """The arc share the contour filter uses: the route measurement once it is set,
        else the head-on one."""
        import math as _m
        return self.rim_arc_share_route if _m.isfinite(self.rim_arc_share_route) else self.rim_arc_share_headon


@dataclass(frozen=True)
class WorldRanges:
    """What the world seed draws, uniform over each range unless noted."""
    crater_n_ge10_per_km2: tuple = S((106.0, 1540.0),
                                     "Minton 2019 sec. 1.2: small-crater equilibrium is 0.69-10% of geometric "
                                     "saturation (0.385 r^-2), the low end from Xiao and Werner (0.69-3.9%) "
                                     "and the high end from Gault (1-10%) as Minton reports them, so 106 to "
                                     "1,540 per km^2 of 10 m and up; drawn "
                                     "log-uniform. Sweep axis of Figure 1a. Replaces A24 sec. I's 100-10,000, "
                                     "whose top is 65% of saturation (docs/terrain/position.md row 4)")
    # The Scouts' starting map is what the orbital product resolves
    # (sim/orbital_map.py, used by the campaign and every camera run): a
    # crater is in it when it spans orbital_resolve_px pixels of the orbital
    # DEM, and then only if it is not among the random share left out.
    orbital_dem_px_m: float = S(2.0, ASSUMED + "; inside C23 sec. 1 'LROC provides DEMs with a resolution "
                                               "between 0.5 m-5 m per pixel ... there are some DEMs within PSRs' "
                                               "(draft 4.3 cites the same)")
    orbital_resolve_px: float = S(5.0, "pixels across for a crater to be mapped. With 2 m pixels the cut is "
                                       "10 m, as C23 sec. 4A 'LROC has enough resolution to resolve craters of "
                                       "around 10 m' (docs/terrain/position.md row 7; Hemmi 2025 sec. 4.2 agrees). "
                                       "A single run pins it to Settings.orbital_map_cut_m")
    missing_share_large: tuple = S((0.0, 0.2), ASSUMED + "; share of resolved craters also absent")
    orbital_pos_err_px: float = S(1.0, ASSUMED + "; 1-sigma error per axis of a mapped crater's centre, in "
                                                 "orbital DEM pixels (2 m). C23 sec. 1 and 4A give the pixel, "
                                                 "not the error. No source gives a crater-position error for a "
                                                 "DEM-derived map; the frame itself is far better: co-adjusted "
                                                 "LOLA tracks are geolocated to 10-20 cm horizontally over each "
                                                 "16 km site (Barker 2021 abstract); over 80-90 S, 1.00/1.00/0.15 m "
                                                 "along/cross/radial, conservative (Barker 2023 sec. 3, p.10), and "
                                                 "1 m NAC SfS DTMs are aligned to LOLA (Hemmi 2025 sec. 2.2, 4.3)")
    orbital_diam_err_px: float = S(1.0, ASSUMED + "; 1-sigma error of a mapped crater's diameter, in orbital "
                                                  "DEM pixels (2 m). ShadowCam diameters from detection boxes "
                                                  "'may currently be slight overestimates' (Mazarico 2025), "
                                                  "unquantified, so not modelled")
    # A map cut at ShadowCam's completeness is a map made from ShadowCam
    # images of the shadowed floor (docs/terrain/position.md row 7): 1 m SfS
    # DTMs need sunlight (Hemmi 2025 keeps NoData in deep shadow, sec. 4.5),
    # so a sub-5 m map of a PSR floor would come from ShadowCam. Its images
    # are geolocated to about 20 m, so each image's craters share one offset.
    shadowcam_map_from_cut_m: float = S(18.0, "Mazarico 2025: ShadowCam crater counts in polar shadow complete "
                                              "from ~18 m. A starting map cut this large or larger is taken "
                                              "to come from ShadowCam images and gets shadowcam_geoloc_m")
    shadowcam_geoloc_m: float = S(20.0, "Mazarico 2025: 'the geolocation accuracy of the images is on a par "
                                        "with the size of the smallest detected craters (~20 m)'. Read as a "
                                        "1-sigma offset per axis, shared by every crater of one image "
                                        "(assumed reading)")
    shadowcam_image_m: float = S(5200.0, "ShadowCam factsheet (docs/sources/ShadowCam-factsheet.pdf): 'Image "
                                         "Footprint (100 km alt.) 5.2 km x 144 km'; the cross-track width as the "
                                         "side of a square patch that shares one offset (square " + ASSUMED + ")")
    # Deposits (sim/campaign.py concentration): each a bell curve in r that
    # equals find_threshold_wt at its radius, placed uniformly. The shape is
    # ASSUMED: no source in docs/sources/ gives one.
    n_deposits: tuple = S((3, 12), ASSUMED)
    deposit_radius_m: tuple = S((3.0, 12.0), ASSUMED + ". Labelled case (10.0, 50.0), deposits tens of metres "
                                                       "across: VIPER PIP sec. 1.1, the 'ore body' at 'scales of "
                                                       "10s to 100s of meters' (bounds assumed)")
    deposit_peak_wt: tuple = S((1.0, 5.6), "upper end brief p.12 (LCROSS); lower end the find threshold")
    drift_frac: tuple = S((0.01, 0.04), "draft 4.6 'odometry drift from 1 to 4%'")
    dock_reg_sigma_m: tuple = S((0.5, 5.0), ASSUMED + "; draft item 15. No source gives the dock "
                                                       "registration error")
    # ---- part 3 (sim/terrain.py campaign_world). The true crater list holds
    # the sizes ShadowNav can use, so the share missing from the starting map
    # is a share of craters a Scout could have matched.
    crater_d_m: tuple = S((7.5, 20.0), ASSUMED + " that the ground holds only these: A24 sec. V-B gives the "
                                       "sizes ShadowNav detects, 'craters of diameters between 7.5 m and 20 m "
                                       "can be detected reliably', not the sizes on the ground. Labelled cases "
                                       "(2.3, 20.0), down to C23 Table 1's smallest crater, and (7.5, 50.0), up "
                                       "to the sizes LOLA resolves poorly")
    crater_sfd_b: float = S(2.0, "Minton 2019 sec. 1.2: cumulative N(>D) ~ D^-b, equilibrium slope about 2 "
                                  "(Fit 2 gives 1.8); docs/terrain/position.md row 5")
    ice_reach_m: float = S(3000.0, ASSUMED + "; the survey region: hidden deposits lie, and survey lanes are "
                                            "planned, on PSR floor within this driving "
                                            "distance of the dock. Not derived from the brief: its 1.5 km "
                                            "descent plus half its 4 km survey (p.6) is 3.5 km")
    dock_clear_m: float = S(10.0, ASSUMED + "; the lander sets the dock down on ground clear of craters: no "
                                           "seeded crater's rim comes this close to the dock (uniform draws "
                                           "put one within 5 m on about 1 seed in 5, and a Scout docked in a "
                                           "crater bowl cannot drive out). Applied after every draw, so the "
                                           "other craters, the map cut and the ice are unchanged")

    @property
    def orbital_map_min_d_m(self) -> float:
        """Smallest crater the orbital map resolves: pixel size x pixels across (10 m by default)."""
        return self.orbital_dem_px_m * self.orbital_resolve_px


@dataclass(frozen=True)
class SiteBuild:
    """How the candidate PSR terrain windows were chosen (sim/psr_sites.py).

    Build-time only: a run reads the built window, never these. Kept here so
    the choice of site is sourced like every other number.
    """
    window_m: float = S(8000.0, ASSUMED + "; square window centred on the dock, 4 km each way, "
                                          "so all ground within ice_reach_m of the dock is inside it")
    cell_m: float = S(5.0, "PGDA product 81 (ldem_87s_5mpp): native 5 m/pixel LOLA mosaic")
    slope_limit_deg: float = S(15.0, "brief p.7 '15 deg slope limit for routes (VIPER's own design limit)'; "
                                     "VIPER: Bluethmann, LSIC 2024 (NTRS 20240013903) p.4 'Slopes up to "
                                     "15 deg (reqt)'. Site choice only, heading-free")
    reach_m: float = S(3000.0, ASSUMED + "; site screening threshold: driving distance from the dock to PSR "
                                        "floor counted as surveyable. Not derived from the brief: its 1.5 km "
                                        "descent plus half its 4 km survey (p.6) is 3.5 km")
    dock_max_from_psr_m: float = S(1500.0, "brief p.6 '1.5 km descent'")
    dock_min_sun: float = S(0.30, ASSUMED + "; average sunlit fraction at the ground (Mazarico, "
                                          "AVGVISIB_85S_060M) the dock site must reach. The 20 m Power "
                                          "Tower (brief p.3) sees more sun than the ground")
    psr_min_km2: float = S(1.0, ASSUMED + "; smallest PSR screened")
    screen_px_m: float = S(40.0, ASSUMED + "; screening resolution (level-3 overview of the 5 m mosaic)")
    dock_samples: int = S(60, ASSUMED + "; dock positions tried per site at 5 m")


@dataclass(frozen=True)
class GroundBuild:
    """The ground a campaign run is drawn on (sim/site_ground.py): the site's
    LOLA window upsampled over everywhere the run drove, with that world's
    craters stamped in. A camera run builds it before it drives and its
    cameras and lidar see it (sim/campaign_camera.py CameraRig._ground); a
    non-camera run draws it afterwards for display."""
    cell_m: float = S(1.0, ASSUMED + "; the smallest campaign crater (WorldRanges.crater_d_m, 7.5 m) "
                                     "spans 7.5 cells")
    margin_m: float = S(100.0, ASSUMED + "; ground kept beyond the run's furthest pose and the dock")
    tile_m: float = S(256.0, ASSUMED + "; square tiles the viewer can load one at a time")


# ---------------------------------------------------------------------------
# Model constants the code files read. Fixed, not swept: they are not fields
# of Settings, so a run's id does not depend on them. Each code file reads its
# group once and keeps its old constant names as aliases. Source tags as above,
# plus `GESTALT` (Goldberg et al. 2002, docs/sources/GESTALT-Goldberg-2002.pdf),
# `Minton 2019`, `Barker 2021` and `X20` (Xu et al. 2020, Hapke parameters),
# each in docs/sources. `numerics` marks a computing choice (a step, a grid, a
# search budget) that can still change a run's numbers slightly.
# ---------------------------------------------------------------------------

NUMERICS = ASSUMED + "; numerics"


@dataclass(frozen=True)
class DriveModel:
    """The Scout's planner, steering and sortie guards (sim/rover.py,
    sim/campaign_camera.py, sim/footprint.py)."""
    footprint_m: float = S(1.55, "brief p.6 'Size, stowed ~1.55 m wide'; length assumed equal (square)")
    footprint_sub_m: float = S(0.05, NUMERICS + "; sample spacing inside the footprint for the plane fit")
    wheel_width_m: float = S(0.22, ASSUMED + "; the wheel of the rover model in sim/scene.py. Half the "
                                            "Scout's width is track_m / 2 plus half this")
    step_m: float = S(2.0, ASSUMED + "; distance per sim step (one see-locate-plan-drive cycle)")
    slope_baseline_m: float = S(2.0, ASSUMED + "; planning slope measured across 2 m (docs/handoffs.md step 2)")
    map_margin_m: float = S(15.0, ASSUMED + "; the Scout stays this far inside the map edge")
    lookahead_waypoints: int = S(4, ASSUMED + "; the Scout steers for the global waypoint this many ahead "
                                              "(about 16 m)")
    local_plan_max_cells: int = S(3000, NUMERICS + "; local A* search budget, 2 m cells")
    turn_sample_deg: float = S(1.0, NUMERICS + "; the step check samples a turning step at least this often "
                                              "in body heading: it bounds the heading change between "
                                              "samples, since pitch and roll on one slope change with heading")
    steep_cell_frac: float = S(0.01, ASSUMED + "; a 2 m planning cell is closed when this share of it is "
                                               "steep: any steep point, as the fine check would refuse it")
    crater_cost: float = S(4.0, ASSUMED + "; a crater cell costs 1 + this x its crater share to cross. Lidar "
                                          "crater cells are also no-go (sim/rover.py add_hazards), so this "
                                          "only ranks a step off one")
    crater_keepout_sigma: float = S(2.0, ASSUMED + "; routes keep out of a mapped crater to its mapped radius "
                                                   "plus this many 1-sigma map position errors "
                                                   "(WorldRanges.orbital_pos_err_px x orbital_dem_px_m) plus "
                                                   "half the Scout's width (crater_keepout_m)")
    enclose_half_m: float = S(30.0, ASSUMED + "; the enclosure check floods a box this far each side "
                                              "(about twice a 14 m trap crater)")
    enclose_every: int = S(5, ASSUMED + "; steps between enclosure checks")
    loop_erase_m: float = S(1.0, ASSUMED + "; track points this close are one place (the retrace skips loops)")
    progress_m: float = S(0.5, ASSUMED + "; 'getting closer' to a waypoint means by at least this much "
                                         "(cam_stuck_steps)")
    progress_min_m: float = S(50.0, ASSUMED + "; progress measured before CameraSortie.overhead() replaces 1 "
                                              "(the corridor alone is ~900 m)")
    dock_sight_m: float = S(25.0, ASSUMED + "; the dock is found within this of the Scout's believed area "
                                            "(the render gate's view range)")
    stuck_radius_m: float = S(10.0, ASSUMED + "; a Scout whose battery runs flat within this of every true "
                                              "position it held for the last stuck_min_h was stuck, not short "
                                              "of energy. In an hour a moving Scout covers about 1 km")
    stuck_min_h: float = S(1.0, ASSUMED + "; see stuck_radius_m")
    blocked_arrive_m: float = S(2.0, ASSUMED + "; arrived, when the goal is on no-go ground")
    sight_link_m: float = S(2.0, ASSUMED + "; unmatched rim points this close are one arc")
    sight_cell_m: float = S(0.25, NUMERICS + "; unmatched points are thinned to one per cell of this size "
                                             "before clustering; the fit sees the cell means")
    sight_neighbours: int = S(4, ASSUMED + "; nearest craters checked per rim point (labels only)")
    leg_fixes_max: int = S(10, ASSUMED + "; 'preplanned': at most this many fixes are planned on one leg "
                                         "(a guard; a 200 m lane at the 79.3 m spacing holds two or three)")
    leg_sample_m: float = S(5.0, NUMERICS + "; a leg's route is searched for landmarks at points this far apart")


@dataclass(frozen=True)
class LidarModel:
    """The forward lidar and its hazard map (sim/lidar.py). A forward-looking
    solid-state scanner, like the wedge scanners on planetary rover testbeds;
    every scan number is assumed."""
    right_of_camera_m: float = S(0.25, ASSUMED + "; beside the camera on the mast head")
    h_fov_deg: float = S(120.0, ASSUMED + "; horizontal field of view")
    h_step_deg: float = S(0.5, ASSUMED + "; horizontal resolution")
    v_lo_deg: float = S(-35.0, ASSUMED + "; lowest beam elevation")
    v_hi_deg: float = S(-2.0, ASSUMED + "; highest beam elevation")
    v_beams: int = S(40, ASSUMED + "; beams between v_lo_deg and v_hi_deg, evenly spaced")
    max_range_m: float = S(30.0, ASSUMED + "; longest return")
    min_range_m: float = S(1.0, ASSUMED + "; shortest return")
    range_noise_m: float = S(0.02, ASSUMED + "; 1-sigma range noise")
    march_step_m: float = S(0.25, NUMERICS + "; ray march step, then refined by bisection")
    haz_cell_m: float = S(0.5, ASSUMED + "; hazard grid cell")
    haz_near_m: float = S(2.0, ASSUMED + "; the scan is judged from this range")
    haz_far_m: float = S(25.0, ASSUMED + "; to this range, where it is still dense enough")
    haz_half_width_m: float = S(15.0, ASSUMED + "; lateral extent of the hazard grid")
    ring_cells: int = S(6, ASSUMED + "; ring radius used to judge a dip, cells (3 m; craters 2.3-20 m wide)")
    depression_m: float = S(0.35, ASSUMED + "; this far below its 3 m ring a cell is inside a crater (94% of "
                                            "such cells lie in a mapped crater on shoemaker.npz; 0.15 m gave 36%)")
    ring_min_pairs: int = S(2, ASSUMED + "; complete mirrored ring pairs needed to judge a cell: two lines "
                                         "through it")
    detect_rocks: bool = S(False, ASSUMED + "; off: at this scan density no setting found real rocks, and the "
                                            "tallest display rock (0.28 m) is under the 0.3 m wheel radius")
    rock_step_m: float = S(0.15, ASSUMED + "; this far above its 1.5 m ring a cell is a rock (when detect_rocks)")
    footprint_cells: int = S(3, ASSUMED + "; slope patch, cells a side: 1.5 m, the nearest whole-cell patch to "
                                          "the Scout's 1.55 m footprint (brief p.6)")
    min_patch_coverage: float = S(0.5, "GESTALT Table 1 p.6 min-cell-coverage 0.5, 'Min fraction of cell that "
                                       "must contain range data to enable surface normal'. Applied along the "
                                       "points' narrowest direction rather than X and Y (assumed reading)")
    min_returns: int = S(3, ASSUMED + "; a cell with fewer returns is unknown (shadow), not judged")
    max_idles: int = S(2000, "GESTALT Table 1 max-idles, 'Max number of cycles before zeroing a cell': 2000. "
                             "A cycle read as one scan, one Lantern step (assumed reading)")
    memory_frame: str = S("true", ASSUMED + "; simplification: the hazard memory is kept at the Scout's true "
                                            "positions, i.e. the Scout's odometry frame does not drift over the "
                                            "memory's span. A real Scout keeps it in its odometry frame, which "
                                            "drifts slowly. Map data (orbital slope, mapped craters' keep-out) is "
                                            "read where the Scout believes it is (sim/rover.py Rover._map_off)")


@dataclass(frozen=True)
class CameraModel:
    """The Scout's camera, lamp and sensor, and the renderer's numerics
    (sim/scene.py, sim/scene_gpu.py). The field of view and the lamp and
    camera heights are Settings fields (stereo_hfov_deg, camera_height_m,
    lamp_below_camera_m)."""
    fp_w_px: int = S(640, ASSUMED + "; first-person image width. The A24 rig is 5120x3840, too big to render live")
    fp_h_px: int = S(480, ASSUMED + "; first-person image height")
    camera_pitch_deg: float = S(15.0, ASSUMED + "; camera axis this far below level: ground in view from ~3 m "
                                                "out to the horizon")
    lamp_pitch_deg: float = S(15.0, ASSUMED + "; lamp aimed along the camera axis")
    lamp_inner_deg: float = S(30.0, "A24 sec. IV-B 'a 50 W, 5000 lm LED flood light' and VIPER Colaprete PIP "
                                    "p.10, flood luminaires giving 360 deg from six (~60 deg each): full brightness "
                                    "across the camera's 60 deg view. The exact angle is assumed; no beam angle "
                                    "for that lamp is in docs/sources")
    lamp_outer_deg: float = S(45.0, ASSUMED + "; no lamp light beyond this angle: the flood's edge falls off "
                                              "past the 60 deg view (see lamp_inner_deg)")
    lamp_fade_start_m: float = S(60.0, ASSUMED + "; the lit region ends smoothly between this range")
    lamp_fade_end_m: float = S(80.0, ASSUMED + "; and this one; by 60 m 1/r^2 has made the ground near-black")
    exposure_ref_range_m: float = S(5.0, ASSUMED + "; flat ground this far ahead renders at exposure_ref_level")
    exposure_ref_level: float = S(0.55, ASSUMED + "; 0..1 display level of that reference ground")
    display_gamma: float = S(2.2, ASSUMED + "; sensor-to-display curve")
    tone_knee: float = S(0.6, ASSUMED + "; display-linear level above which the tone curve rolls off to white")
    sensor_full_well_e: float = S(6000.0, ASSUMED + "; shot noise: electrons at display white (not given in "
                                                    "A24 or C23)")
    sensor_read_e: float = S(2.0, ASSUMED + "; read noise, electrons")
    albedo_variation: float = S(0.06, ASSUMED + "; +/- regolith brightness texture on the plain grid")
    normal_min_view_cos: float = S(0.1, ASSUMED + "; detail normals bent to face the camera at least this much")
    shadow_soft_tan: float = S(0.0015, NUMERICS + "; shadow edge antialiasing width, tan(elevation) (~0.09 deg)")
    shadow_self_margin_m: float = S(0.15, NUMERICS + "; terrain this close in front of a point is not tested "
                                                     "as its blocker")
    shadow_soft_tan_cam: float = S(0.0002, NUMERICS + "; edge width when the camera horizon also votes: well "
                                                      "under the lamp-camera sight-line gap (~0.02 at 10 m)")
    shadow_self_margin_cam_m: float = S(0.03, NUMERICS + "; self-margin when the camera horizon also votes")
    horizon_azimuths: int = S(1536, NUMERICS + "; rays in the lamp's horizon map over 180 deg (8 cm apart at 40 m)")
    horizon_dr_m: float = S(0.125, NUMERICS + "; sample spacing along each horizon ray (half a grid cell)")
    horizon_near_m: float = S(34.0, NUMERICS + "; horizon rays sample at horizon_dr_near_m out to here")
    horizon_dr_near_m: float = S(0.05, NUMERICS + "; near sample spacing along each horizon ray")
    camera_horizon_half_deg: float = S(32.0, NUMERICS + "; camera horizon span each side of the heading (ground "
                                                        "in view lies within +-28 deg)")
    lamp_horizon_half_deg: float = S(48.0, NUMERICS + "; lamp horizon span each side of the heading (the cone "
                                                      "reaches 47.1 deg: asin(sin 45 / cos 15))")
    near_res_m: float = S(0.05, NUMERICS + "; near height field for shadows: resolves lip widths of craters "
                                           "down to ~2 m across")
    near_half_m: float = S(42.0, NUMERICS + "; near square half-width; past ~40 m a rim arc is a pixel or two")
    near_snap_m: float = S(8.0, NUMERICS + "; near square centres sit on this lattice")
    fine_half_cells: int = S(320, NUMERICS + "; fine mesh square is 2 x this many cells (160 m) across")
    fine_snap_m: float = S(20.0, NUMERICS + "; fine square centres sit on this lattice")
    coarse_step: int = S(8, NUMERICS + "; coarse mesh vertex every this many cells (2 m)")
    near_clip_m: float = S(0.2, NUMERICS + "; GPU near plane")
    far_clip_m: float = S(3000.0, NUMERICS + "; GPU far plane")
    block_taper_cells: int = S(8, NUMERICS + "; display relief fades out over the fine square's outer 2 m")
    tile_mip_levels: int = S(9, NUMERICS + "; detail tile prefiltered 2048 -> 8 texels, so far ground does "
                                           "not sparkle")
    micro_shadow_steps_m: tuple = S((0.01, 0.02, 0.035, 0.055, 0.08, 0.12, 0.17, 0.24, 0.33),
                                    NUMERICS + "; march for tile-relief shadows")
    micro_shadow_range_m: float = S(0.0, ASSUMED + "; tile-relief shadows off (0): with the lamp 0.2 m under "
                                                   "the camera a pebble hides almost all of its own shadow")
    micro_shadow_max_level: int = S(2, NUMERICS + "; tile-relief shadows only where the mip level keeps pebbles")
    micro_shadow_soft_m: float = S(0.0004, NUMERICS + "; tile-relief shadow edge width, metres of relief")
    max_tilt_margin_deg: float = S(30.0, NUMERICS + "; GPU shadow-map span kept for a body tilted up to this; "
                                                    "steeper frames clip at it")


@dataclass(frozen=True)
class VisionModel:
    """Rim detection on the camera frame (sim/vision.py). A24 sec. IV sees
    rims from about 5 to 25 m; C23 sec. 1 finds them beyond 10 m."""
    rim_near_m: float = S(3.0, ASSUMED + "; rims kept from this range (A24 sec. IV, C23 sec. 1 above)")
    rim_far_m: float = S(20.0, ASSUMED + "; to this range, where stereo depth is still good here")
    canny_lo: int = S(30, ASSUMED + "; Canny low threshold on the 8-bit image")
    canny_hi: int = S(90, ASSUMED + "; Canny high threshold")
    shadow_contrast: int = S(25, ASSUMED + "; grey levels darker just beyond the edge than before it")
    shadow_probe_px: int = S(3, ASSUMED + "; pixels above and below the edge sampled for the contrast test")
    depth_jump_m: float = S(0.15, ASSUMED + "; the shadowed side must be at least this much further away")
    far_side_px: int = S(80, ASSUMED + "; rows above the rim searched for the ground beyond it")
    far_side_near_m: float = S(0.2, ASSUMED + "; 'the region directly beyond the detected edge' (C23 sec. 3A) "
                                              "starts this far past the rim")
    far_side_far_m: float = S(2.5, ASSUMED + "; and ends this far past it")
    far_side_min_points: int = S(5, ASSUMED + "; fewer stereo points than this there is 'not enough stereo' "
                                              "(C23 sec. 3A)")
    hole_search_px: int = S(10, ASSUMED + "; how far a column search steps over stereo holes (A24 sec. III-D: "
                                          "columns 'are searched from bottom to top with holes removed')")
    far_side_min_slope: float = S(0.0, "C23 sec. 3A: a far side is kept only on a positive slope")
    min_edge_px: int = S(25, ASSUMED + "; edge fragments shorter than this are dropped (rock shadows, noise); "
                                       "also the contour pixel minimum (A24 sec. III-D gives no threshold)")
    max_rim_points: int = S(2000, ASSUMED + "; a guard only, far above what frames produce (at most 730 per "
                                            "frame in 294 landmark frames at 640x480). A24 and C23 set no limit; "
                                            "C23 Alg. 1 line 7 weights a frame by its mean rim distance, so the "
                                            "number of points adds no evidence")
    contour_close_px: int = S(5, ASSUMED + "; closing kernel that joins broken pieces of one rim (A24 sec. III-D)")
    contour_arc_share: float = S(0.8, "C23 sec. 1: 'captures 80% of the leading crater arc at 10 m'")
    stereo_band_m: float = S(10.0, "A24 Table 1: stereo error and holes tabulated by 10 m band of true range")


@dataclass(frozen=True)
class FilterModel:
    """The particle filter's fixed sizes (sim/nav.py). Its noise model is in
    Settings (pf_*)."""
    n_particles: int = S(100, "C23 sec. 6B: 'Each simulation was run with Ns = 100 particles'")
    neff_thresh: int = S(50, "C23 sec. 6B: 'Neff,thresh = 50 as the resampling threshold'")
    crater_neighbours: int = S(6, ASSUMED + "; nearest mapped craters checked per rim point (enough within 15 m)")


@dataclass
class TerrainParams:
    """The run's ground (sim/terrain.py, sim/site_ground.py): the LOLA window,
    sub-LOLA roughness and the crater population. sim/terrain.py names it
    Params. Not frozen: seed and site are set per world."""
    cell: float = S(0.25, "C23 sec. 4A: renders used DEMs scaled to 0.25 m resolution")
    size_m: float = S(1000.0, ASSUMED + "; the world is about 1 km across")
    lola_row0: int = S(2400, ASSUMED + "; Shoemaker window, LOLA pixel row: the 1 km window (25 px stride scan) "
                                       "with 99.9% of pixels under 15 deg and the most real LOLA returns")
    lola_col0: int = S(1450, ASSUMED + "; that window's first LOLA pixel column")
    lola_smooth_px: float = S(1.0, ASSUMED + "; Gaussian smoothing of the 5 m grid before upsampling, LOLA "
                                             "pixels: ~92% of pixels are interpolated (ldec == 0)")
    rough_cutoff_m: float = S(10.0, ASSUMED + "; roughness covers wavelengths shorter than this (2 LOLA pixels, "
                                              "the Nyquist wavelength of a 5 m grid)")
    rough_frac_of_toterr: float = S(0.3, ASSUMED + "; roughness RMS as a share of the local LOLA height error "
                                                   "(_toterr.tif), an upper scale for unresolved relief")
    rough_beta: float = S(4.0, "Barker 2021 sec. 4, Fig. 10: power spectra match a fractal surface with Hurst "
                               "exponent H = 1; 2D PSD ~ k^-beta, beta = 2H + 2")
    synthetic_toterr_m: float = S(0.234, ASSUMED + "; toterr for the synthetic base: median of the Shoemaker "
                                                   "window (measured)")
    d_min_m: float = S(2.3, "C23 Table 1: smallest diameter 2.3 m")
    d_max_m: float = S(20.0, "A24 sec. IV-A1, Fig. 6: craters 5-20 m in the sim set")
    sfd_b: float = S(2.0, "Minton 2019 sec. 1.2: equilibrium cumulative slope ~2")
    n_ge10_per_km2: float = S(336.0, "Minton 2019 sec. 1.2, Fig. 2 Fit 1: n(>r) = 0.0084 r^-2 per m^2 (radius), "
                                     "so N(>D) = 0.0336 D^-2 per m^2 = 336 per km^2 at D = 10 m")
    min_sep_frac: float = S(1.0, ASSUMED + "; two craters may not be closer than this x (R1 + R2), centre to "
                                           "centre, so every listed rim is a whole circle")
    dd_jitter: float = S(0.1, ASSUMED + "; relative jitter on depth/diameter drawn from C23 Table 1's ten ratios")
    rim_frac: float = S(0.2, ASSUMED + "; rim crest height above the surrounding ground, share of rim-to-floor depth")
    ejecta_extent_r: float = S(3.0, "Minton 2019 sec. 1.4.2: a continuous blanket within 2-3 crater radii, "
                                    "thickness as (r/R)^-3 (McGetchin 1973); tapered to zero by this many radii")
    edge_margin_m: float = S(0.0, ASSUMED + "; craters keep this margin from the map edge")
    seed: int = S(7, ASSUMED + "; the world seed; set per world")
    site: str | None = S(None, "None: the Shoemaker window above (hackathon terrain). A sim/psr_sites.py site "
                               "name: a 1 km window of that PSR site, not chosen for slope (draft item 22)")

    @property
    def n(self) -> int:
        return int(round(self.size_m / self.cell))


@dataclass
class DisplayParams:
    """The cm-scale ground the camera sees on top of the run's grid
    (sim/terrain_display.py): detail tile, rocks, rim lips, albedo, backdrop
    and the Hapke reflectance. No source measures a PSR at cm scale, so all
    are assumed except where tagged."""
    strength: float = S(1.0, ASSUMED + "; the one knob scaling every display layer")
    tile_period_m: float = S(8.0, ASSUMED + "; detail tile repeats every 8 m")
    tile_px: int = S(2048, NUMERICS + "; detail tile size (3.9 mm texels)")
    tile_cut_m: float = S(0.5, ASSUMED + "; tile holds only wavelengths under 0.5 m (2 grid cells)")
    tile_beta: float = S(4.0, "Barker 2021 sec. 4, Fig. 10 (H = 1), as TerrainParams.rough_beta")
    tile_rms_m: float = S(0.006, ASSUMED + "; RMS of the tile's fractal part")
    craterlet_dmin_m: float = S(0.05, ASSUMED + "; smallest craterlet")
    craterlet_dmax_m: float = S(0.6, ASSUMED + "; largest craterlet")
    craterlet_n_ge10cm_per_m2: float = S(0.6, ASSUMED + "; craterlets 10 cm and wider per m^2")
    craterlet_dd: float = S(0.12, ASSUMED + "; craterlet depth/diameter, inside C23 Table 1's 0.033-0.125")
    pebble_dmin_m: float = S(0.01, ASSUMED + "; smallest pebble")
    pebble_dmax_m: float = S(0.09, ASSUMED + "; largest pebble")
    pebble_n_ge2cm_per_m2: float = S(12.0, ASSUMED + "; pebbles 2 cm and wider per m^2")
    pebble_h_frac: float = S(0.45, ASSUMED + "; pebble height / diameter")
    tile_albedo_rms: float = S(0.10, ASSUMED + "; fine albedo speckle")
    pebble_albedo: float = S(1.25, ASSUMED + "; pebbles brighter than the soil")
    rock_dmin_m: float = S(0.10, ASSUMED + "; smallest rock")
    rock_dmax_m: float = S(0.60, ASSUMED + "; largest rock")
    rock_sfd_b: float = S(2.5, ASSUMED + "; rock cumulative N(>D) ~ D^-b")
    rock_n_ge10cm_per_m2: float = S(0.02, ASSUMED + "; rocks 10 cm and wider per m^2")
    rim_rock_crater_dmin_m: float = S(5.0, ASSUMED + "; craters this wide and wider may have a blocky rim")
    rim_rock_frac: float = S(0.3, ASSUMED + "; share of those craters with a blocky rim")
    rim_rocks_per_m_diam: float = S(2.0, ASSUMED + "; rim rocks per metre of crater diameter")
    rock_h_frac: float = S(0.55, ASSUMED + "; rock height / long axis")
    rock_sink_frac: float = S(0.25, ASSUMED + "; share of rock height buried")
    rock_albedo: float = S(1.3, ASSUMED + "; rocks brighter than the soil")
    lip_width_frac: float = S(0.06, ASSUMED + "; rim lip Gaussian half-width, share of radius")
    lip_height_frac: float = S(0.08, ASSUMED + "; rim lip height, share of crater depth")
    albedo_cell_m: float = S(0.25, ASSUMED + "; one albedo texel per sim cell")
    mottle_rms: float = S(0.06, ASSUMED + "; albedo mottle RMS")
    mottle_min_wavelength_m: float = S(4.0, ASSUMED + "; shortest mottle wavelength")
    fresh_frac: float = S(0.15, ASSUMED + "; share of craters with an immature (bright) halo")
    fresh_gain: float = S(0.30, ASSUMED + "; peak halo brightening at the rim")
    fresh_extent_r: float = S(2.5, ASSUMED + "; halo fades out by this many radii")
    backdrop_step_px: int = S(4, NUMERICS + "; far backdrop: LOLA 5 m pixels averaged to 20 m")
    backdrop_near_half_px: int = S(500, NUMERICS + "; near backdrop: native 5 m LOLA within 2.5 km")
    far_tile_px: int = S(1024, NUMERICS + "; backdrop texture tile size")
    far_tile_cell_m: float = S(0.5, NUMERICS + "; backdrop texture cell (512 m period)")
    hapke_w: float = S(0.48, "X20 Table 1 p.3 'old highland' w > 0.48; the bound value (assumed point in range)")
    hapke_b: float = S(0.232, "X20 Table 1 p.3 'old highland' b < 0.232; the bound value")
    hapke_bs0: float = S(1.5867, "X20 Table 1 p.3 'old highland' Bs0 < 1.5867; the bound value")
    hapke_hs: float = S(0.0626, "X20 Table 1 p.3 'old highland' hs > 0.0626; the bound value")
    seed: int = S(11, ASSUMED + "; the display layer's own seed")


# Settings a camera run does not read, found by tracing the call path from
# sim/live_runs.py (Campaign(seed, settings, ranges).run() with nav='camera'
# and every mode at its default), not by searching for names. The paper's
# method section lists the numbers that matter: every field of the objects
# above except these. Each maps to why the run skips it.
CAMERA_RUN_UNREAD = {
    "Settings.a24_growth_m": "the non-camera navigator (Sortie.spacing_status)",
    "Settings.bound_model": "the position bound of the non-camera navigator",
    "Settings.check_interval_h": "the non-camera navigator (Sortie._check_due, _nominal_spacing)",
    "Settings.check_stop_s": "the non-camera return energy (Sortie._return_energy); the camera run times its fixes by fix_stop_model",
    "Settings.drift_mode": "the non-camera navigator's drift model",
    "Settings.fix_batch_stop_s": "fix_stop_model 'batch' only",
    "Settings.fix_err_good": "the non-camera position fix",
    "Settings.fix_err_wrong_match": "the non-camera position fix",
    "Settings.fix_min_craters": "the non-camera position fix",
    "Settings.fix_range_m": "the non-camera position fix",
    "Settings.fix_sigma_good": "the non-camera position fix",
    "Settings.fix_sigma_wrong_match": "the non-camera position fix",
    "Settings.fix_view_m": "cam_fix_mode 'straight' only (CameraSortie._landmark_in_view)",
    "Settings.fix_z95": "the non-camera position fix",
    "Settings.heading_drift_rad_per_m": "the non-camera navigator's drift model",
    "Settings.missing_share_prior": "the non-camera wrong-match model",
    "Settings.nav_limit_m": "the non-camera navigator",
    "Settings.p_wrong_base": "the non-camera wrong-match model",
    "Settings.p_wrong_per_missing": "the non-camera wrong-match model",
    "Settings.plan_cell_m": "no code reads it",
    "Settings.rich_peak_wt": "no code reads it",
    "SiteBuild.*": "build time only: a run reads the built window",
    "TerrainParams.min_sep_frac": "no function on the run's path reads it",
    "TerrainParams.edge_margin_m": "no function on the run's path reads it",
    "DisplayParams.albedo_cell_m": "no function on the run's path reads it",
}


def sources(obj) -> list[tuple[str, object, str]]:
    return [(f.name, getattr(obj, f.name), f.metadata.get("source", "")) for f in fields(obj)]


def unlabelled(obj) -> list[str]:
    """Fields with no source tag. Must be empty (CLAUDE.md, 'Assert only what is grounded')."""
    return [n for n, _, s in sources(obj) if not s]


if __name__ == "__main__":
    for obj in (Settings(), WorldRanges(), SiteBuild(), GroundBuild(), DriveModel(), LidarModel(),
                CameraModel(), VisionModel(), FilterModel(), TerrainParams(), DisplayParams()):
        print(f"== {type(obj).__name__}")
        for name, val, src in sources(obj):
            print(f"{name:26} {val!s:28} {src}")
        missing = unlabelled(obj)
        print("unlabelled:", missing or "none")
    print("== not read by a camera run")
    for name, why in CAMERA_RUN_UNREAD.items():
        print(f"{name:34} {why}")
