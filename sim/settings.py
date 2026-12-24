"""Every constant Lantern uses, each with its source or marked assumed.

Source tags:

- `brief p.N`: PROSPECT Team Brief, RASC-AL 2027 Theme 3, page N
  (docs/sources/PROSPECT-Team-Brief-RASC-AL-2027-Theme-3-1.pdf).
- `draft N.N` / `draft item N`: the area 3 draft (docs/paper/), section or
  numbered open item.
- `C23`: Cauligi et al. 2023, ShadowNav (docs/sources/ShadowNav-Cauligi-2023.pdf).
- `A24`: Atha et al. 2024, ShadowNav (docs/sources/ShadowNav-Atha-2024.pdf).
- `VIPER PIP`: Colaprete et al., VIPER Project Implementation Plan, NTRS
  20210015009 (docs/sources/VIPER-Colaprete-PIP-NTRS-20210015009.txt).
- `assumed`: no source.

`python sim/settings.py` prints every field with its value and source.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields

ASSUMED = "assumed"
NUMERICS = ASSUMED + "; numerics"


def S(default, source: str):
    """A setting with its source."""
    return field(default=default, metadata={"source": source})


@dataclass(frozen=True)
class Settings:
    """The mission and workflow numbers in docs/spec.md."""
    site: str = S("s89_134e", "one of sim/psr_sites.py SITES")

    n_scouts: int = S(3, "brief p.5 'two to three Scouts sharing one charging dock'; swept 1-5")
    sorties_per_scout: int = S(16, "brief p.6 'roughly 16 sorties a month'")
    dock_charge_h: float = S(3.0, "brief p.6 '~3 h at the 1.5 kW dock'")
    dock_power_kw: float = S(1.5, "brief p.6 '1.5 kW dock'")
    top_speed_mps: float = S(0.15, "draft 4.1, 15 cm/s; draft item 2 open")

    battery_kwh: float = S(7.9, "brief p.6 '~7.9 kWh'")
    reserve_frac: float = S(0.25, "brief p.6 'return with at least 25 % battery in reserve'")
    # the sortie the paper proposes: the Scout turns home once it has driven descent_m + survey_m
    # since leaving the dock (odometry), or when the battery rule says so, whichever comes first
    descent_m: float = S(1500.0, "brief p.6 '22 h sortie: 1.5 km descent, 4 km survey, 2 drill sites, return'; "
                                 "draft 4.1 'a 1.5 km descent, a 4 km survey ... and the return, covers about 7 km'")
    survey_m: float = S(4000.0, "brief p.6 '4 km survey'; draft 4.1 'a 4 km survey'")
    drive_w: float = S(150.0, ASSUMED + "; draft item 17 open")
    hotel_w: float = S(60.0, ASSUMED + "; lamp, computer and instruments, always on")
    drill_w: float = S(300.0, ASSUMED)
    drill_h: float = S(1.0, ASSUMED)

    drift_frac: float = S(0.02, "C23 sec. 1 'around 2% drift'; draft 4.1")
    true_drift_frac: float = S(0.0, ASSUMED + "; the world's true wheel drift when set above 0, in place of the "
                                        "world seed's draw (WorldRanges.drift_frac): the rate p of A24's odometry "
                                        "bias (Motion Model, Eqs. 4-6), mean p per metre along one direction drawn "
                                        "per sortie, so the error grows with distance driven and does not cancel "
                                        "on the way home. The Scout still plans with drift_frac. Swept by "
                                        "sim/batch.py --drift")
    map_err_px: float = S(0.65, "Robbins et al. 2014 (arXiv:1404.1334) p. 23 and Fig. 8: experts place a crater 6 to 12 "
                                    "pixels across to about 7-10% of its diameter per axis, 1.1 to 1.5 m for 10 to 20 m "
                                    "craters at ShadowCam's 1.7 m per pixel; 0.65 px of 2 m is 1.3 m. Sunlit images, so "
                                    "a shadowed one may be worse. The run's 1-sigma error of a mapped crater's centre, per axis, and of its "
                                    "diameter, in orbital pixels (WorldRanges.orbital_dem_px_m), in place of "
                                    "WorldRanges.orbital_pos_err_px and orbital_diam_err_px when set to 0 or more; 0 is "
                                    "A24's exact map (sec. III-E2). Below 0: WorldRanges' own. The random draws do not "
                                    "change, so runs at different values share one map with its errors scaled")
    dock_reg_sigma_m: float = S(2.0, ASSUMED + "; draft item 15 open")
    drill_limit_m: float = S(10.0, "draft Table 1, 5 or 10 m; draft item 4 open")
    fix_spacing_m: float = S(79.3, "draft Table 1, false-match traverse at the 10 m limit; swept over the "
                                   "table's spacings")
    fix_due_at: str = S("start", "docs/spec.md step 4 and 'Rules on trial', fixes in time. 'image': the "
                                 "Scout leaves its route in time for the first image at the landmark to come by the "
                                 "spacing (plan.leave_point). 'start': it leaves once the spacing is driven, and the "
                                 "drive out to the landmark comes on top")
    fix_crater_d_m: tuple = S((7.5, 20.0), "A24 sec. V-B: craters 7.5-20 m across are detected reliably")
    fix_scoring: str = S("landmark", "'landmark': A24 sec. III-E2 as published, a fix image is scored against its one "
                                     "planned landmark and drive frames correct nothing. 'all_craters': every frame is "
                                     "scored against every mapped crater near it (sim/camera/joint.py; docs/spec.md "
                                     "'Rules on trial'). Copied into CameraModel.fix_scoring")
    fix_survey_offset_m: float = S(10.0, "draft 4.1: a half circle 10 m outside the landmark")
    fix_survey_spacing_m: float = S(10.0, "draft 4.1 and A24 sec. V-D: an image every 10 m")
    fix_landmark_off_m: float = S(10.0, ASSUMED + "; a landmark's centre lies at most its circle radius plus "
                                        "this from the route; mirrors fix_survey_offset_m")
    fix_offset_adds_r95: bool = S(False, ASSUMED + "; the paper's offset is fix_survey_offset_m (draft 4.1). "
                                   "True widens it by the Scout's 95% position bound, for half circles from the "
                                   "fix's start and for passes from the pass's start, so the true path stays "
                                   "outside A24 sec. V-B1's 7-13 m band's inner edge while the belief is within "
                                   "its bound")
    fix_on_bound: bool = S(False, "a fix also falls due when the 95% bound reaches the room the widened stand-off "
                                 "has inside the gate (Sortie.bound_limit): draft Table 1's rule, spacing = (limit "
                                 "- e_fix) / drift, applied to the live bound. When a fix leaves the bound at or "
                                 "above that limit (Table 1's 'not achievable'), the next one falls due at "
                                 "fix_spacing_m")
    fix_gate_margin_m: float = S(2.0, ASSUMED + "; with fix_offset_adds_r95, the widened offset stays this far "
                                  "inside CameraModel.gate_m (A24 sec. III-E2: the filter runs only with a mapped "
                                  "rim within 20 m of the belief)")
    fix_drive_factor: float = S(2.0, ASSUMED + "; a fix ends once it has driven this multiple of its full "
                                         "circle (2 pi r), the way out to the circle included")
    fix_wide_deg: float = S(0.0, "docs/spec.md 'Rules on trial', wide look. 0: one frame toward the landmark at each "
                                 "image spot of a fix (A24). Above 0, assumed: also one frame turned this far to "
                                 "each side, scored with fix_scoring 'all_craters'. 50 with the 60 deg field of view "
                                 "shows 160 deg, neighbouring frames sharing 10")
    fix_pass_band_m: float = S(3.0, "A24 sec. V-B1: half-survey images from 7 m to 13 m outside the rim; a "
                                    "pass is a stretch of route within this of the stand-off (fix_survey_offset_m, "
                                    "widened as fix_offset_adds_r95 says) outside a landmark's rim")
    fix_pass_min_arc_deg: float = S(60.0, ASSUMED + "; a pass counts as a fix once its images span this arc round "
                                          "the landmark. A24 sec. V-B1's straight trajectory, 10 m from the rim, "
                                          "sees 59 to 70 deg of a 7.5 to 20 m crater from 7 to 13 m out. A24 "
                                          "Table 2: such a pass leaves over 5 m of error in 50 to 77% of runs, "
                                          "a half survey in 7 to 30%; the camera filter carries that difference")
    fix_pass_plan_arc_deg: float = S(75.0, ASSUMED + "; a route planned to pass a landmark bends onto this arc of "
                                           "its circle, 15 deg more than fix_pass_min_arc_deg so a pass pushed "
                                           "off the arc by lidar detours still counts")
    fix_reuse_slack_m: float = S(10.0, ASSUMED + "; among landmarks whose planned waste is within this of the "
                                         "least, one not yet used this sortie is taken; one image spacing")
    fix_due_grace: float = S(0.2, ASSUMED + "; a fix planned at a landmark is kept when lidar detours bring "
                                     "it due early, if the landmark is reached within this share of the "
                                     "spacing past due; otherwise the Scout fixes at the landmark ahead (Sortie.due_landmark)")
    sighting_spacing_m: float = S(10.0, ASSUMED + "; the paper gives no rate for drive frames; the fix "
                                        "image spacing of draft 4.1 is used")
    sighting_source: str = S("frame", "docs/spec.md step 5. 'frame': each camera frame's rims are fitted on their own "
                                      "(sim/camera/sightings.py). 'filter' (docs/spec.md 'Rules on trial', needs "
                                      "fix_scoring 'all_craters'): the craters the joint filter placed over the whole "
                                      "drive, reported at the dock")
    sightings_to_add: int = S(2, "draft 4.2: two independent sightings agree")
    sighting_tol_m: float = S(3.0, ASSUMED + "; two sightings agree within this distance; draft item 12 open")
    corroborate: bool = S(False, "docs/spec.md 'Rules on trial', a second Scout checks a reported crater (needs "
                                 "sighting_source 'filter'): the dock hands each reported crater the map lacks to a "
                                 "different Scout, which drives a half circle round it, and it joins the map when the "
                                 "two Scouts' sightings agree")
    corroborate_report_m: float = S(6.0, ASSUMED + "; with corroborate, a crater is reported when its centre is known "
                                         "to within this at 95%: a camera aimed that far off still has the crater in "
                                         "its 60 deg view in most images from 10 m outside the rim")
    corroborate_looks: int = S(2, ASSUMED + "; and matched in at least this many rim pieces")
    corroborate_open_frac: float = S(0.7, ASSUMED + "; the share of the half circle that must be off ground the map "
                                          "holds no-go, and that must be driven for the check to count")
    corroborate_each_m: float = S(120.0, ASSUMED + "; the most extra driving one check may take: a half circle round a "
                                         "20 m crater (63 m) and 57 m to reach it and rejoin the route")
    corroborate_sortie_m: float = S(350.0, ASSUMED + "; the most extra driving a sortie gives to checks, 5% of its "
                                           "7 km; it comes out of the survey, since the Scout still turns home at the "
                                           "sortie's length")
    sighting_size_tol_frac: float = S(0.3, ASSUMED + "; and within this share of diameter; draft item 12 open")

    reading_spacing_m: float = S(5.0, "draft 4.3: a reading every 5 m")
    footprint_radius_m: float = S(2.5, "VIPER PIP (NTRS 20210015009) Table 2-2 L2-SPL-5: 5 m resolution, read "
                                       "as the footprint diameter")
    find_threshold_wt: float = S(1.0, "brief p.9 '~1 wt% ice threshold'; draft item 14 open")
    survey_line_spacing_m: float = S(5.0, "one footprint diameter (2 x footprint_radius_m), so the spectrometer's "
                                          "swaths on adjacent lines (draft 4.4 'adjacent survey lines') touch: "
                                          "VIPER PIP L2-SPL-24, water mapped at <= 5 m horizontal resolution")
    survey_pattern: str = S("viper", ASSUMED + "; how a survey block is driven. 'lanes': parallel lanes "
                                     "survey_line_spacing_m apart, the whole block read. 'viper': tracks in both x "
                                     "and y survey_viper_spacing_m apart over the whole block (VIPER PIP sec. 5.1, "
                                     "Knowledge.tracks). 'viper' is VIPER's sampling density: about 0.6 deposits read per km of "
                                     "planned track against 0.33 for 'lanes' over seeds 2-3, ground c336, but it "
                                     "misses more small deposits (3-6 m radius: 44 of 103 read, against 84)")
    survey_viper_spacing_m: float = S(22.7, "with survey_pattern 'viper', distance between neighbouring parallel "
                                            "tracks, east-west and north-south alike. VIPER drives 224 m (floor) to "
                                            "335 m (goal) in each 3800 m2 science station (VIPER PIP sec. 5.1 item 1b; "
                                            "Shirley and Balaban 2022 slide 14) in tracks along x and y (PIP sec. 5.1). "
                                            "Tracks in x and y L apart give 2/L m of track per m2, so the goal is "
                                            "L = 2 x 3800 / 335 = 22.7 m; the floor, 2 x 3800 / 224 = 33.9 m. The track "
                                            "spacing itself is unsourced: VIPER planned each station by hand")

    reading_sigma_wt: float = S(0.2, ASSUMED + "; 1-sigma noise of one spectrometer reading")
    find_merge_m: float = S(20.0, ASSUMED + "; a strong reading this close to a known find is the same find")
    survey_block_m: float = S(400.0, ASSUMED + "; side of the square survey blocks the dock assigns")
    odometry_slip_from_world: bool = S(True, ASSUMED + "; odometry carries A24's bias (Motion Model, Eqs. 4-6) at "
                                             "the world's drift_frac per metre, in a direction drawn per sortie "
                                             "(WorldRanges.drift_frac, draft 4.6); False: odometry exact")

    home_check_m: float = S(100.0, NUMERICS + "; the way home and its fixes are re-planned this often")
    step_m: float = S(1.0, NUMERICS + "; one drive step, the run ground's cell")
    aside_step_deg: float = S(15.0, ASSUMED + "; after a refused step, headings tried either side of it in "
                                       "this increment (GESTALT, Goldberg 2002, arc selection steps 4-7: the arc "
                                       "rated best for hazard and heading to the goal is driven)")
    aside_max_deg: float = S(90.0, ASSUMED + "; the furthest a step aside turns from the refused heading: "
                                      "no step backward")
    carrot_m: float = S(30.0, NUMERICS + "; how far along the route the local planner aims")
    carrot_turn_deg: float = S(30.0, NUMERICS + "; the carrot stops where the route ahead has turned this far "
                                     "from the Scout's stretch, so curves (a pass planned round a landmark) are "
                                     "driven, not cut: the chord of 30 deg of a 16 m circle lies 0.5 m inside it, "
                                     "within fix_pass_band_m")
    edge_margin_m: float = S(30.0, NUMERICS + "; ground kept clear of the run ground's edge")
    true_edge_m: float = S(20.0, NUMERICS + "; a sortie ends (outcome edge) when the true Scout would come this "
                                 "close to the run ground's edge: its lidar (lidar_range_m) would scan ground the "
                                 "sim does not hold")
    max_steps: int = S(200000, NUMERICS + "; a sortie stops here if nothing else ends it")

    lidar_range_m: float = S(20.0, ASSUMED + "; brief p.5 and draft 4.1 give a lidar but no range")
    lidar_hfov_deg: float = S(120.0, ASSUMED + "; horizontal field of view of the forward lidar")
    joint_fit_settled: bool = S(False, "docs/spec.md 'Rules on trial', a fit that settles. Copied into "
                                "CameraModel.joint_fit_settled")
    lidar_nav: bool = S(False, "docs/spec.md 'Rules on trial', the lidar finds position: rims in the forward lidar's "
                               "scan are scored with the camera's (needs fix_scoring all_craters)")
    lidar_nav_hfov_deg: float = S(120.0, "lidar_hfov_deg: the same forward lidar")
    lidar_nav_res_deg: float = S(0.333, "Matthies 2022 (arXiv 2203.10073) Table II: 0.333 deg between rings and between "
                                        "bearings, 'similar to commercially available sensors'")
    lidar_nav_vfov_deg: float = S(75.0, "Matthies 2022 Table II: vertical field of view")
    lidar_nav_down_deg: float = S(23.0, "Matthies 2022 Table II: sensor tilt")
    lidar_nav_height_m: float = S(1.5, "Matthies 2022 Table II: sensor height; the brief's mast is 1.6 m")
    lidar_nav_noise_m: float = S(0.03, ASSUMED + "; 1-sigma range noise, that of common spinning lidars")
    lidar_nav_range_m: float = S(40.0, ASSUMED + "; the furthest return used, so a far wall behind a rim within "
                                       "CameraModel.lidar_piece_max_m can be seen")
    lidar_nav_rocks: float = S(0.0, "test only: rocks in the lidar's view, as a multiple of the DisplayParams rock counts. "
                               "0: none, as on the rest of the ground (docs/terrain/position.md row 11)")
    lidar_nav_jump_m: float = S(1.0, ASSUMED + "; a leading edge: the next return this much further than level ground gives")
    hazard_pad_cells: int = S(1, ASSUMED + "; lidar hazards widened by this many cells for the drift between "
                                          "seeing a hazard and passing it")
    stall_m: float = 150.0              # assumed: driving with no progress along a route before it is replanned
    stall_fixes: int = 3                # assumed: fixes in a row with no progress along a route before it is replanned
    pocket_escape_m: float = 6.0        # assumed: furthest the planner may step out of a sealed pocket of no-go cells
    home_lidar_m: float = S(100.0, ASSUMED + "; a route planned from the map mid-sortie (home, to a block, a "
                                   "re-plan) lays the lidar's recent view over it this far round the Scout")
    dock_find_m: float = S(20.0, ASSUMED + "; a Scout this close to the dock finds it (dock lights); further is lost")

    pitch_limit_deg: float = S(15.0, "Bluethmann 2024 (NTRS 20240013903) p.4: VIPER 'Slopes up to 15 deg'")
    roll_limit_deg: float = S(15.0, "Rezich et al. 2025, PSJ 6:169 sec. 3.4: VIPER chassis roll +/-15 deg")
    ground_rough_rms_m: float = S(0.035, "docs/terrain/position.md row 3")

    camera_height_m: float = S(1.6, "brief p.6 '1.6 m mast'")
    lamp_below_camera_m: float = S(0.2, "A24 sec. IV: light 0.2 m below the camera")
    stereo_baseline_m: float = S(0.26, "A24 sec. IV-B: 0.26 m baseline")
    image_width_px: int = S(5120, "A24 sec. IV-B: 5,120 x 3,840 pixels")
    image_height_px: int = S(3840, "A24 sec. IV-B: 5,120 x 3,840 pixels")
    hfov_deg: float = S(60.0, "A24 sec. IV-B: 60 deg horizontal field of view")


@dataclass(frozen=True)
class WorldRanges:
    """What each world seed draws, uniform over each range unless noted."""
    crater_n_ge10_per_km2: tuple = S((106.0, 1540.0), "Minton 2019 sec. 1.2: equilibrium is 0.69-10% of "
                                                      "geometric saturation; drawn log-uniform. "
                                                      "docs/terrain/position.md row 4")
    crater_d_m: tuple = S((7.5, 20.0), "A24 sec. V-B, the sizes ShadowNav detects; position.md row 5")
    crater_sfd_b: float = S(2.0, "Minton 2019 sec. 1.2: cumulative slope about 2; position.md row 5")
    orbital_dem_px_m: float = S(2.0, ASSUMED + "; inside C23 sec. 1's 0.5-5 m per pixel")
    orbital_resolve_px: float = S(5.0, "a mapped crater spans 5 pixels, so the cut is 10 m: C23 sec. 4A; "
                                       "position.md row 7")
    missing_share_large: tuple = S((0.0, 0.2), ASSUMED + "; share of resolvable craters also absent")
    orbital_pos_err_px: float = S(1.0, ASSUMED + "; 1-sigma per axis of a mapped crater's centre, in pixels. "
                                              "Robbins 2014 Fig. 8 (experts, craters 6 to 12 pixels across) supports "
                                              "about 11% to 7% of the diameter: 1.1 to 1.5 m for 10 to 20 m craters at "
                                              "ShadowCam's 1.7 m per pixel, against the 2 m used here")
    orbital_diam_err_px: float = S(1.0, ASSUMED + "; 1-sigma of a mapped crater's diameter, in pixels. "
                                               "Robbins 2014 Fig. 8: about the same scatter as the centre at these sizes")
    shadowcam_map_from_cut_m: float = S(18.0, "Mazarico 2025: ShadowCam counts complete from ~18 m. A cut this "
                                              "large is a ShadowCam map")
    shadowcam_geoloc_m: float = S(20.0, "Mazarico 2025: image geolocation ~20 m, shared by one image's craters")
    shadowcam_image_m: float = S(5200.0, "ShadowCam factsheet: 5.2 km image width")
    deposits_per_km2: tuple = S((30, 50), ASSUMED + "; per km2 of the survey region. A sortie surveys about "
                                       "0.6% of a 4.3 km2 region, so a 2-Scout, 2-sortie campaign expects about "
                                       "3 finds")
    deposit_radius_m: tuple = S((3.0, 12.0), ASSUMED)
    deposit_peak_wt: tuple = S((1.0, 5.6), "upper end brief p.12 (LCROSS); lower end the find threshold")
    drift_frac: tuple = S((0.01, 0.04), "draft 4.6 'odometry drift from 1 to 4%'; the rate p of A24 Eq. 5")
    dock_reg_sigma_m: tuple = S((0.5, 5.0), ASSUMED + "; draft item 15 open")
    ice_reach_m: float = S(3000.0, ASSUMED + "; deposits lie on PSR floor within this driving distance of the dock")
    dock_clear_m: float = S(10.0, ASSUMED + "; no crater rim this close to the dock")

    @property
    def orbital_map_min_d_m(self) -> float:
        """Smallest crater the orbital map resolves."""
        return self.orbital_dem_px_m * self.orbital_resolve_px


@dataclass(frozen=True)
class SiteBuild:
    """How the candidate PSR sites were chosen (sim/psr_sites.py). Build time only."""
    window_m: float = S(8000.0, ASSUMED + "; square window centred on the dock")
    cell_m: float = S(5.0, "PGDA product 81: native 5 m LOLA mosaic")
    slope_limit_deg: float = S(15.0, "brief p.7 '15 deg slope limit for routes'")
    reach_m: float = S(3000.0, ASSUMED + "; driving distance from the dock to floor counted as surveyable")
    dock_max_from_psr_m: float = S(1500.0, "brief p.6 '1.5 km descent'")
    dock_min_sun: float = S(0.30, ASSUMED + "; average sunlit fraction the dock site must reach")
    psr_min_km2: float = S(1.0, ASSUMED + "; smallest PSR screened")
    screen_px_m: float = S(40.0, NUMERICS + "; screening resolution")
    dock_samples: int = S(60, NUMERICS + "; dock positions tried per site")


@dataclass(frozen=True)
class GroundBuild:
    """The 1 m ground a run drives on (sim/site_ground.py)."""
    cell_m: float = S(1.0, ASSUMED + "; the smallest crater, 7.5 m, spans 7.5 cells")
    margin_m: float = S(100.0, ASSUMED + "; ground kept beyond the run's furthest pose")
    tile_m: float = S(256.0, NUMERICS + "; square tiles the viewer loads one at a time")


@dataclass(frozen=True)
class Footprint:
    """The plane under the Scout, for the slope test (sim/footprint.py)."""
    side_m: float = S(1.55, "brief p.6 '~1.55 m wide'; length assumed equal")
    sub_m: float = S(0.05, NUMERICS + "; sample spacing inside the footprint")


@dataclass
class TerrainParams:
    """Ground building (sim/terrain.py, sim/site_ground.py). Seed and site are set per world."""
    cell: float = S(0.25, "C23 sec. 4A: DEMs scaled to 0.25 m")
    size_m: float = S(1000.0, ASSUMED + "; the Shoemaker display window is 1 km across")
    lola_row0: int = S(2400, ASSUMED + "; Shoemaker display window, first LOLA row")
    lola_col0: int = S(1450, ASSUMED + "; Shoemaker display window, first LOLA column")
    lola_smooth_px: float = S(1.0, "position.md row 2: one-pixel Gaussian before bicubic upsampling")
    rough_cutoff_m: float = S(10.0, "position.md row 3: wavelengths under two LOLA pixels")
    rough_frac_of_toterr: float = S(0.3, ASSUMED + "; Shoemaker display window only")
    rough_beta: float = S(4.0, "Barker 2021 sec. 4: Hurst 1, so 2D PSD ~ k^-4")
    synthetic_toterr_m: float = S(0.234, ASSUMED + "; median LOLA height error of the Shoemaker window")
    d_min_m: float = S(2.3, "C23 Table 1: smallest diameter 2.3 m")
    d_max_m: float = S(20.0, "A24 sec. IV-A1: craters 5-20 m")
    sfd_b: float = S(2.0, "Minton 2019 sec. 1.2")
    n_ge10_per_km2: float = S(336.0, "Minton 2019 sec. 1.2, Fit 1: 336 per km^2 at D >= 10 m")
    min_sep_frac: float = S(1.0, ASSUMED + "; craters may not overlap")
    dd_jitter: float = S(0.1, ASSUMED + "; relative jitter on C23 Table 1 depth/diameter")
    rim_frac: float = S(0.2, ASSUMED + "; rim height as a share of depth")
    ejecta_extent_r: float = S(3.0, "Minton 2019 sec. 1.4.2: ejecta within 2-3 radii, as (r/R)^-3")
    edge_margin_m: float = S(0.0, ASSUMED)
    seed: int = S(7, ASSUMED + "; set per world")
    site: str | None = S(None, "None: the Shoemaker display window; else a sim/psr_sites.py site")

    @property
    def n(self) -> int:
        return int(round(self.size_m / self.cell))


@dataclass
class DisplayParams:
    """The cm-scale ground the camera and Mission Control show (sim/terrain_display.py).
    No source measures a PSR at this scale, so all are assumed except where tagged."""
    strength: float = S(1.0, ASSUMED + "; scales every display layer")
    tile_period_m: float = S(8.0, ASSUMED)
    tile_px: int = S(2048, NUMERICS)
    tile_cut_m: float = S(0.5, ASSUMED + "; wavelengths under 0.5 m")
    tile_beta: float = S(4.0, "Barker 2021 sec. 4 (Hurst 1)")
    tile_rms_m: float = S(0.006, ASSUMED)
    craterlet_dmin_m: float = S(0.05, ASSUMED)
    craterlet_dmax_m: float = S(0.6, ASSUMED)
    craterlet_n_ge10cm_per_m2: float = S(0.6, ASSUMED)
    craterlet_dd: float = S(0.12, ASSUMED + "; inside C23 Table 1's 0.033-0.125")
    pebble_dmin_m: float = S(0.01, ASSUMED)
    pebble_dmax_m: float = S(0.09, ASSUMED)
    pebble_n_ge2cm_per_m2: float = S(12.0, ASSUMED)
    pebble_h_frac: float = S(0.45, ASSUMED)
    tile_albedo_rms: float = S(0.10, ASSUMED)
    pebble_albedo: float = S(1.25, ASSUMED)
    rock_dmin_m: float = S(0.10, ASSUMED)
    rock_dmax_m: float = S(0.60, ASSUMED)
    rock_sfd_b: float = S(2.5, ASSUMED)
    rock_n_ge10cm_per_m2: float = S(0.02, ASSUMED)
    rim_rock_crater_dmin_m: float = S(5.0, ASSUMED)
    rim_rock_frac: float = S(0.3, ASSUMED)
    rim_rocks_per_m_diam: float = S(2.0, ASSUMED)
    rock_h_frac: float = S(0.55, ASSUMED)
    rock_sink_frac: float = S(0.25, ASSUMED)
    rock_albedo: float = S(1.3, ASSUMED)
    lip_width_frac: float = S(0.06, ASSUMED)
    lip_height_frac: float = S(0.08, ASSUMED)
    albedo_cell_m: float = S(0.25, ASSUMED)
    mottle_rms: float = S(0.06, ASSUMED)
    mottle_min_wavelength_m: float = S(4.0, ASSUMED)
    fresh_frac: float = S(0.15, ASSUMED)
    fresh_gain: float = S(0.30, ASSUMED)
    fresh_extent_r: float = S(2.5, ASSUMED)
    backdrop_step_px: int = S(4, NUMERICS + "; far backdrop at 20 m")
    backdrop_near_half_px: int = S(500, NUMERICS + "; near backdrop, native 5 m within 2.5 km")
    far_tile_px: int = S(1024, NUMERICS)
    far_tile_cell_m: float = S(0.5, NUMERICS)
    hapke_w: float = S(0.48, "Xu 2020 Table 1, old highland")
    hapke_b: float = S(0.232, "Xu 2020 Table 1, old highland")
    hapke_bs0: float = S(1.5867, "Xu 2020 Table 1, old highland")
    hapke_hs: float = S(0.0626, "Xu 2020 Table 1, old highland")
    seed: int = S(11, ASSUMED)


def sources(obj) -> list[tuple[str, object, str]]:
    return [(f.name, getattr(obj, f.name), f.metadata.get("source", "")) for f in fields(obj)]


if __name__ == "__main__":
    for obj in (Settings(), WorldRanges(), SiteBuild(), GroundBuild(), Footprint(), TerrainParams(),
                DisplayParams()):
        print(f"== {type(obj).__name__}")
        for name, val, src in sources(obj):
            print(f"{name:26} {val!s:28} {src}")


@dataclass(frozen=True)
class CameraModel:
    """The camera fix (sim/camera/): render, stereo, rims, particle filter, sightings.
    Mast height, lamp offset, baseline, image size and field of view are in Settings."""
    pitch_deg: float = S(20.0, ASSUMED + "; mast camera tilted down; A24 gives no tilt. With the 46.8 deg vertical "
                                         "field the top row sits 3.4 deg above level, the bottom row sees ground "
                                         "1.7 m ahead")
    render_width_px: int = S(1280, NUMERICS + "; processing width, the native 5,120 x 3,840 binned by 4. "
                                              "bench/camera/resolution.py. A24 Table 4 processed 1,295 and 2,039 px")
    supersample: int = S(2, NUMERICS + "; rays per pixel side, averaged as a sensor bins")
    exposure_full_m: float = S(2.0, ASSUMED + "; level ground this far ahead reads 255 DN. A24 sec. V-A: at high "
                                              "light power the near range is fully exposed; at 2 m the frame "
                                              "matches A24 Fig. 8's simulated frames, and it gives the fewest "
                                              "0-10 m stereo holes of 1.5, 2, 2.5 and 3 m")
    noise_dn: float = S(1.2, "A24 sec. V-A: zero-mean 1.2 DN Gaussian noise added to the simulated images")
    srgb: bool = S(False, "False: 8-bit DN proportional to light, as a sensor reads it; noise added after (A24 sec. "
                          "V-A). A24 does not name its encoding; its Table 1 p. 10 (1.5 m camera, medium light) "
                          "settles it: 50.3% and 88.4% stereo holes at 20-30 and 30-40 m. Linear gives 42.4% and "
                          "87.7%; sRGB, which lifts dark far ground 13-fold, gives 15.8% and 17.5% "
                          "(bench/camera/stereo_check.py). Both match its 0-10 m band (1.3% and 1.6% gross errors "
                          "against 1.58%)")
    max_range_m: float = S(120.0, NUMERICS + "; lamp light falls under 0.5 DN beyond this")
    local_cell_m: float = S(0.25, "C23 sec. 4A: DEM scaled to 0.25 m for rendering; used for ray marching")
    clahe_clip: float = S(2.0, ASSUMED + "; A24 sec. III-B uses CLAHE, parameters not given")
    clahe_tiles: int = S(8, ASSUMED + "; tiles per image side; A24 sec. III-B, not given")
    sgbm_block: int = S(5, ASSUMED + "; A24 sec. III-C uses SGBM (Hirschmuller 2008), parameters not given")
    sgbm_p1: int = S(8, ASSUMED + "; times 3 x block^2, OpenCV's recommended smoothness penalty")
    sgbm_p2: int = S(32, ASSUMED + "; times 3 x block^2, OpenCV's recommended smoothness penalty")
    sgbm_uniqueness: int = S(10, ASSUMED + "; set to 0 it doubles 0-10 m gross range errors")
    sgbm_speckle_window: int = S(100, ASSUMED)
    sgbm_speckle_range: int = S(2, ASSUMED)
    refine_start_m: float = S(20.0, "A24 sec. III-C: the far-range search starts at ranges beyond 20 m")
    refine_rows_frac: float = S(0.01, ASSUMED + "; A24 sec. III-C 'a parameterized number of rows', as a share "
                                                "of image height")
    refine_min_valid: float = S(0.05, ASSUMED + "; rows with fewer ranged pixels are skipped by the far-range search")
    disc_disparity_px: float = S(1.5, ASSUMED + "; A24 sec. III-D disparity jump threshold, not given;"
                                    " set by bench/camera/rim_study.py --calibrate, best rim-point F1 on set A (0.433, at the grid's "
                                    "close_px and contour_min_m edge)")
    disc_range_m: float = S(1.0, ASSUMED + "; A24 sec. III-D range jump threshold, not given;"
                                    " set by bench/camera/rim_study.py --calibrate, best rim-point F1 on set A (0.433, at the grid's "
                                    "close_px and contour_min_m edge)")
    disc_first_only: bool = S(True, "A24 sec. III-D p. 5 'Crater Leading Edge Detection': each column is "
                                    "'searched from bottom to top' and 'the pixel at the start of the "
                                    "discontinuity is marked'; sec. III-E2 p. 6: 'our detection algorithm only "
                                    "attempts to detect the front half'; Fig. 8 p. 11: every detection mask is one "
                                    "line, the leading edge, with no marks on the back wall or in the far stereo "
                                    "above it. So a column's search ends at its first mark")
    close_px: int = S(13, ASSUMED + "; A24 sec. III-D dilate then erode, kernel not given;"
                                    " set by bench/camera/rim_study.py --calibrate, best rim-point F1 on set A (0.433, at the grid's "
                                    "close_px and contour_min_m edge)")
    contour_min_px: int = S(10, ASSUMED + "; A24 sec. III-D contour filter by pixel count, not given")
    contour_min_m: float = S(0.5, ASSUMED + "; A24 sec. III-D contour filter by length (its Eq. 1), not given;"
                                    " set by bench/camera/rim_study.py --calibrate, best rim-point F1 on set A (0.433, at the grid's "
                                    "close_px and contour_min_m edge)")
    fp_reject: bool = S(False, "C23 sec. 3A 'Positive Obstacle False Positive Rejection': an edge point is kept "
                               "only if the ground directly beyond it slopes up, or stereo there is too sparse "
                               "to compute the slope. Off: A24, the revised method followed here, lists contour "
                               "filtering as its false-positive removal (sec. I, contribution 1) and does not "
                               "describe this test")
    fp_window_m: float = S(3.0, ASSUMED + "; C23 sec. 3A 'the region directly beyond the detected edge', its "
                                "depth in horizontal distance not given")
    fp_band_px: int = S(2, ASSUMED + "; columns either side of the edge's own pooled into that region")
    fp_min_pts: int = S(8, ASSUMED + "; fewer stereo points beyond the edge counts as 'not enough stereo "
                           "to accurately compute the slope' (C23 sec. 3A)")
    fp_min_slope: float = S(0.0, "C23 sec. 3A: kept on a positive slope, removed on a 'negative or flat' one "
                                 "(rise over run beyond the edge)")
    texture_gain: float = S(2.5, "docs/terrain/position.md row 12: the camera texture's relief in the render, "
                                 "times its spectrum-extension amplitude. A fit to A24 Table 1 p. 10 (1.5 m camera, "
                                 "lamp 0.2 m below, medium light: 6.71% holes, 1.58% gross errors at 0-10 m), not a "
                                 "lunar measurement; A24 sec. IV-A gives its texture no amplitude. 2.5 gives 11.4% "
                                 "and 1.6%, the best of 1-5 on both (bench/camera/stereo_check.py --texture-gain)")
    n_particles: int = S(100, "C23 sec. 6B: Ns = 100")
    neff_thresh: float = S(50.0, "C23 sec. 6B: Neff,thresh = 50")
    filter_recovery: str = S("none", "'none': A24 Alg. 2 as published. 'augmented_mcl': Thrun, Burgard and Fox "
                                     "(2005), Probabilistic Robotics, Table 8.3, fresh particles when images stop "
                                     "matching (sim/camera/pf.py)")
    amcl_alpha_slow: float = S(0.02, ASSUMED + "; Table 8.3 long-term average rate, 0 <= alpha_slow << alpha_fast; "
                                     "about 50 images, eight fix surveys")
    amcl_alpha_fast: float = S(0.5, ASSUMED + "; Table 8.3 short-term average rate; about two images")
    q_eps: float = S(1e-6, "A24 Alg. 1: 'negligibly small, positive value'")
    gate_m: float = S(20.0, "A24 sec. III-E2: the filter runs only with a mapped rim within 20 m of the belief")
    range_rms_m: tuple = S(((5.0, 0.56), (15.0, 2.24), (25.0, 1.73), (35.0, 2.20)),
                           "bench/camera/stereo_check.py: this camera's stereo range RMS against the true range, "
                           "0-10/10-20/20-30/30-40 m bands at their centres; beyond, it grows with range squared "
                           "(range error = R^2 x disparity error / fB)")
    range_shared_rms_m: tuple = S(((5.0, 0.96), (15.0, 0.75), (25.0, 1.28), (35.0, 1.59), (60.0, 9.58)),
                                  "bench/camera/shared_range_error.py: RMS of the range error a whole rim piece "
                                  "shares, 0-10/10-20/20-30/30-40/40-80 m bands at their centres (0-10 m from 4 "
                                  "pieces only); beyond, it grows with range squared")
    fix_scoring: str = S("landmark", "'landmark': A24 sec. III-E2, one planned landmark scores a fix image. "
                                     "'all_craters': every rim piece of every frame against every mapped crater near "
                                     "it, the map's error carried per crater (sim/camera/joint.py; docs/spec.md "
                                     "'Rules on trial')")
    joint_hypotheses: int = S(120, NUMERICS + "; matches of rims to craters kept open at once")
    joint_landmarks: int = S(40, NUMERICS + "; craters one hypothesis holds; the furthest is dropped for a new one")
    joint_prune: float = S(1e-4, NUMERICS + "; a hypothesis lighter than this share of the heaviest is dropped")
    joint_merge_any: int = S(1, NUMERICS)
    joint_merge_m: float = S(0.3, NUMERICS + "; hypotheses whose positions agree this closely, with spreads alike, are one")
    joint_fit_settled: bool = S(False, "how a rim piece is fitted to a crater in sim/camera/joint.py. False: four Gauss-Newton "
                                "steps, and the misfit as the last step's straight-line approximation gives it. True: steps "
                                "that must lower the misfit, until they are under 1 mm, and the misfit at that point")
    joint_piece_max_m: float = S(15.0, "bench/camera/rim_pieces.py: rim pieces further than this are mostly not crater rims")
    joint_odds: tuple = S((20.86, -0.79, -4.69, 12.39, 6.18), "bench/camera/rim_pieces.py: logistic weights (1, range m, "
                          "ln marks, marks per image column, ln width m) for a rim piece being a real crater rim, fitted "
                          "on world seed 1; on seed 2, pieces given 0.8 to 0.95 are real 89% of the time, above 0.95 all")
    joint_min_odds: float = S(0.8, ASSUMED + "; rim pieces less likely than this to be real are not scored")
    joint_mapped_share: float = S(0.5, "a real crater (7.5-20 m, cumulative slope 2, WorldRanges) is over the map's 10 m "
                                       "cut with share (7.5/10)^2 = 0.56, less the 0-20% also missing")
    joint_point_rms_m: tuple = S(((7.0, 0.11), (9.0, 0.19), (11.0, 0.30), (13.5, 0.42)),
                                 "bench/camera/rim_pieces.py: scatter of a real piece's marks about its rim")
    joint_piece_rms_m: tuple = S(((7.0, 0.26), (9.0, 0.26), (11.0, 0.31), (13.5, 0.33)),
                                 "bench/camera/rim_pieces.py: offset a whole real piece shares, bias included")
    lidar_piece_max_m: float = S(20.0, "Matthies 2022 Fig. 14: lidar crater detection met its goal to the furthest near "
                                       "rim tested, 20 m")
    lidar_link_beams: int = S(3, ASSUMED + "; marks up to this many bearings apart join one rim piece")
    lidar_link_m: float = S(0.8, ASSUMED + "; and this close in range")
    lidar_odds: tuple = S((-13.48, 0.14, 6.89, -8.07, -7.09, 2.89), "bench/camera/lidar_pieces.py: logistic weights (1, "
                          "range m, ln marks, marks per bearing, ln width m, ln jump m) for a lidar rim piece being a real "
                          "crater rim, fitted on world seed 1; on seeds 2 and 3, pieces given 0.8 to 0.95 are real 90 and "
                          "94% of the time, above 0.95 96 and 98%")
    lidar_min_odds: float = S(0.8, "as joint_min_odds")
    lidar_bias_m: tuple = S(((4.5, -0.31), (7.5, -0.17), (10.5, 0.02), (14.0, 0.11), (18.0, 0.28)),
                            "bench/camera/lidar_pieces.py, world seed 1: how far short of the rim a piece lies, by range")
    lidar_point_rms_m: tuple = S(((4.5, 0.15), (7.5, 0.18), (10.5, 0.20), (14.0, 0.22), (18.0, 0.25)),
                                 "bench/camera/lidar_pieces.py, world seed 1: scatter of a real piece's marks about its rim")
    lidar_piece_rms_m: tuple = S(((4.5, 0.28), (7.5, 0.30), (10.5, 0.26), (14.0, 0.29), (18.0, 0.30)),
                                 "bench/camera/lidar_pieces.py, world seed 1: offset a whole real piece shares, bias removed")
    lidar_min_marks: int = S(8, ASSUMED + "; a rim piece holds at least this many marks")
    joint_slip_memory_m: float = S(200.0, ASSUMED + "; distance over which the filter forgets the drift rate it has "
                                          "inferred. A24 Eq. 5 holds the rate and direction fixed for a whole run, so "
                                          "a long memory leans on that: remembered for the whole run it helps at a fixed "
                                          "direction and loses the Scout when the direction wanders "
                                          "(bench/camera/out/track_replay_slip_memory.log)")
    sight_match_m: float = S(2.0, ASSUMED + "; a rim within this (or the belief's r95, if larger) of a mapped "
                                            "rim is that crater, not a sighting")
    sight_min_px: int = S(20, ASSUMED + "; rim points a sighting needs")
