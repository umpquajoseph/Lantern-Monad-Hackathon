"""Camera navigation inside a campaign run (Settings.nav == "camera", the default).

docs/campaign-spec.md sec. 1: every run navigates by camera vision. Each
Scout, at every step (sim/rover.py STEP_M: 2 m driven, or one turn in place):

1. renders its lamp-lit view at its true pose (sim/scene.py first_person),
   at every fix exposure, and on the drive when a true crater could be in
   view (GATE_* below),
2. finds crater rims in it (sim/vision.py Vision.rims),
3. scans with the lidar and marks hazards (sim/lidar.py),
4. moves its particle filter by its odometry (sim/nav.py). It corrects the
   filter on rims only during a scheduled fix, a half survey of one
   landmark crater from the dock's map as it stood at launch
   (CameraSortie.check; Settings.cam_fix_mode "scheduled"). Under
   "opportunistic", the test case, every frame with rims corrects it
   against the whole map,
5. plans its next move from its estimate around the hazards (sim/rover.py).

Frames are rendered, used and dropped; nothing is written but what the
pipeline produced (docs/handoffs.md, "Camera navigation": steps.npz and the
camera events). The sortie's plan, readings, finds, searches, drills,
energy and turn-back rules are sim/campaign.py's Sortie, unchanged: only how
the Scout moves and knows where it is changes.

The ground is the run ground (sim/site_ground.py, 1 m, the run's own
craters stamped in), built before the run over everything the run could
drive. Sorties are simulated one at a time, so a Scout's camera never sees
another Scout.
"""
from __future__ import annotations

import json
import math
import os
import time

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from sim.campaign import ACT, K95_2D, Sortie, rnd, rng_for, stored_e_fix
from sim.vision import STEREO_BAND_RMS_M, STEREO_LAW_MAX_M, stereo_band, stereo_sigma_z


class _AheadRng:
    """Vision's generator, with the one standard-normal block a camera step
    draws (the frame's depth noise, or the stream-keeping draw of a skipped
    frame) drawn on a worker thread from the step's start, so it overlaps the
    render or the rest of the step. Calls reach the generator in the same
    order as before: a pending block is collected (or, for a skipped frame,
    left drawn and dropped) before any other call, so every value is the same."""

    _pool = None

    def __init__(self, g):
        self.g, self.fut, self.shape = g, None, None

    def draw_ahead(self, shape):
        self._settle()
        if _AheadRng._pool is None:
            from concurrent.futures import ThreadPoolExecutor
            _AheadRng._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vis-noise")
        self.shape, self.fut = tuple(shape), _AheadRng._pool.submit(self.g.standard_normal, tuple(shape))

    def _settle(self):
        if self.fut is not None:
            self.fut.result()
            self.fut = None

    def standard_normal(self, size=None, *a, **k):
        if self.fut is not None:
            if a or k or tuple(np.atleast_1d(size)) != self.shape:
                raise RuntimeError("Vision drew a block other than the one drawn ahead")
            out, self.fut = self.fut.result(), None
            return out
        return self.g.standard_normal(size, *a, **k)

    def __getattr__(self, name):
        self._settle()
        return getattr(self.g, name)
from sim.crossing import R95_2D
from sim.footprint import open_any_heading as _open_any
from sim.settings import CameraModel as _CameraModel, DriveModel as _DriveModel, Settings as _Settings
_D = _DriveModel()
CAMERA_HEIGHT_M = _Settings().camera_height_m   # sim/settings.py camera_height_m, as sim/scene.py mounts the camera
# 1-sigma bearing of a rim point: one pixel of the rendered camera
# (sim/settings.py stereo_hfov_deg across CameraModel.fp_w_px). Rim pixels are
# placed at their pixel centres along rays from the Scout's known tilt and
# its star-tracker heading (draft 4.6, taken as known), so a point's ray
# misses its rim by about a pixel at most.
BEARING_SIGMA_RAD = math.radians(_Settings().stereo_hfov_deg) / _CameraModel().fp_w_px

CAM = "cam"                  # the scene's one agency: only the sortie being simulated is in it
LIDAR_KEEP = 2               # steps.npz keeps every 2nd lidar beam row and column (record size, not physics)
# steps.npz steep_why codes: why the lidar's map missed a step onto true tilt over the
# limit (sim/lidar.py HazardMemory.why_missed), then what flagged the ones it knew of
# (sim/rover.py _note_true_steep). docs/handoffs.md, "steps.npz".
STEEP_WHY = ("never_in_band", "shadow", "too_sparse", "under_read", "judged", "orbital", "lidar_steep", "lidar_crater")
PROGRESS_M = _D.progress_m   # sim/settings.py DriveModel.progress_m
DOCK_SIGHT_M = _D.dock_sight_m   # sim/settings.py DriveModel.dock_sight_m
PROGRESS_MIN_M = _D.progress_min_m   # sim/settings.py DriveModel.progress_min_m
# A Scout whose battery runs flat within STUCK_RADIUS_M of every true
# position it held for the last STUCK_MIN_H was stuck, not short of energy.
# Both assumed: in an hour a moving Scout covers about 1 km (top speed), and
# the s89_134e Scouts of workflow-first3d sat within 2 m for 17-24 h.
STUCK_RADIUS_M = _D.stuck_radius_m   # sim/settings.py DriveModel.stuck_radius_m
STUCK_MIN_H = _D.stuck_min_h   # sim/settings.py DriveModel.stuck_min_h
BLOCKED_ARRIVE_M = _D.blocked_arrive_m   # sim/settings.py DriveModel.blocked_arrive_m
SIGHT_LINK_M = _D.sight_link_m   # sim/settings.py DriveModel.sight_link_m
SIGHT_CELL_M = _D.sight_cell_m   # sim/settings.py DriveModel.sight_cell_m
NEIGHBOURS = _D.sight_neighbours   # sim/settings.py DriveModel.sight_neighbours
PROGRESS_EVERY = int(os.environ.get("LANTERN_CAM_PROGRESS", "0"))   # print a line every N Scout-steps (0: never)
# Render gate, drive frames only: a drive step renders and runs vision only
# when some true crater's rim could be in the camera's view. A fix exposure
# (_observe) always renders, as a real camera does. The gate is a cost
# measure, not physics: the detector does find false rims on bare ground
# (docs/paper-findings.md, rim detection against A24: 3.6 false rim points a
# frame, on 7 of 80 frames, committed settings), which a skipped frame never
# shows. Those rims would feed crater sightings and the opportunistic filter.
# Rendering every drive frame would add about 82% to a run's wall time (the
# 10 paper runs: 84,154 of 168,088 frames gated, 0.40-0.53 s a frame).
# Earlier measure, older detector: run live-nav-check2/w00003-c44d133e, 990
# frames outside a narrower gate (craters >= 10 m within 15 m) rendered, 0
# with rims; kept rims reached 19.7 m. Every crater counts here, out to 25 m.
GATE_RANGE_M = 25.0          # assumed: kept rims reach 19.7 m (above); 5 m spare
GATE_MARGIN_DEG = 5.0        # assumed: beyond the 30 deg half view (sim/scene.py HFOV_DEG)
GATE_ON = os.environ.get("LANTERN_CAM_GATE", "1") != "0"   # 0: render every step (to check the gate)
# A skipped frame still draws the frame's depth noise (Vision.noisy_depth: one
# standard normal per pixel), so the frames that are rendered see the noise an
# ungated run's would; the runs differ only where a skipped frame would have
# held false rims. Costs ~2.6 ms a step; False saves it.
GATE_KEEP_STREAM = True
# Settings.cam_fix_mode and Settings.fix_stop_model (sourced there).
FIX_MODES = ("preplanned", "straight", "scheduled", "opportunistic")
# 'preplanned': at most this many fixes are planned on one leg (a guard; a
# 200 m lane at the 79.3 m spacing holds two or three).
LEG_FIXES_MAX = _D.leg_fixes_max   # sim/settings.py DriveModel.leg_fixes_max
LEG_SAMPLE_M = _D.leg_sample_m   # sim/settings.py DriveModel.leg_sample_m
FIX_STOP_MODELS = ("exposure", "batch", "draft")
# A landmark's survey must end where the planned route on to the goal runs
# about straight: no longer than FIX_ROUTE_RATIO times the straight line plus
# FIX_ROUTE_SLACK_M (2 m planning cells, short legs). Both assumed: a guard
# against surveys that leave the Scout behind the crater on its own route.
FIX_ROUTE_RATIO = 1.5
FIX_ROUTE_SLACK_M = 10.0


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _edge_match(tree, craters, pts, tol):
    """Index of the crater whose edge is nearest each point, within tol, else -1."""
    if len(pts) == 0 or tree is None:
        return np.full(len(pts), -1, int)
    k = min(NEIGHBOURS, len(craters))
    _, idx = tree.query(pts, k=k)
    idx = np.asarray(idx).reshape(len(pts), k)
    c = craters[idx]
    de = np.abs(np.hypot(c[..., 0] - pts[:, 0:1], c[..., 1] - pts[:, 1:2]) - c[..., 2] / 2)
    j = de.argmin(axis=1)
    out = idx[np.arange(len(pts)), j]
    out[de[np.arange(len(pts)), j] > tol] = -1
    return out


def _edge_pair(tree, craters, pts):
    """(index of the crater whose edge is nearest each point, that edge
    distance): the pairing the filter's Q-score makes, no tolerance."""
    if len(pts) == 0 or tree is None:
        return np.full(len(pts), -1, int), np.full(len(pts), np.inf)
    k = min(NEIGHBOURS, len(craters))
    _, idx = tree.query(pts, k=k)
    idx = np.asarray(idx).reshape(len(pts), k)
    c = craters[idx]
    de = np.abs(np.hypot(c[..., 0] - pts[:, 0:1], c[..., 1] - pts[:, 1:2]) - c[..., 2] / 2)
    j = de.argmin(axis=1)
    return idx[np.arange(len(pts)), j], de[np.arange(len(pts)), j]


def _to_world(pts, x, y, h):
    c, s = math.cos(h), math.sin(h)
    return np.column_stack([x + c * pts[:, 0] - s * pts[:, 1], y + s * pts[:, 0] + c * pts[:, 1]])


def fit_circle(p):
    """Geometric least-squares circle: (cx, cy, r, rms of radial residuals).

    Minimises the points' radial residuals |p - c| - r (Levenberg-Marquardt),
    started from the algebraic (Kasa) circle. It treats each point's error
    as across the rim, so on a partial arc whose error runs along the
    sightlines it still reads small; sightings start fit_circle_sightlines
    from it."""
    from scipy.optimize import least_squares
    A = np.column_stack([p[:, 0], p[:, 1], np.ones(len(p))])
    b = p[:, 0] ** 2 + p[:, 1] ** 2
    (a, bb, c), *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = a / 2, bb / 2
    r2 = c + cx * cx + cy * cy
    if not r2 > 0:
        cx, cy = p.mean(0)
        r2 = float(np.mean((p[:, 0] - cx) ** 2 + (p[:, 1] - cy) ** 2))
    v = least_squares(lambda v: np.hypot(p[:, 0] - v[0], p[:, 1] - v[1]) - v[2],
                      [cx, cy, math.sqrt(r2)], method="lm").x
    r = abs(float(v[2]))
    res = np.hypot(p[:, 0] - v[0], p[:, 1] - v[1]) - r
    return float(v[0]), float(v[1]), r, float(np.sqrt(np.mean(res ** 2)))


def sightline_sigma(s):
    """1-sigma error (m) of rim points' horizontal range s from their camera.

    Stereo noise lies along the camera ray (sim/vision.py Vision.noisy_range,
    A24 Table 1): to STEREO_LAW_MAX_M of range the z^2 law (stereo_sigma_z),
    beyond it the 10 m band's RMS. The ray's range r is the horizontal range
    and the mast height (Settings.camera_height_m) together, its depth taken
    as r (rays near the optical axis), and s carries the error's horizontal
    share s / r."""
    s = np.asarray(s, float)
    r = np.hypot(s, CAMERA_HEIGHT_M)
    sig = np.where(r < STEREO_LAW_MAX_M, stereo_sigma_z(r), STEREO_BAND_RMS_M[stereo_band(r)])
    return sig * s / r


# Central-difference step (m) for the sightline fit's Jacobian. Assumed.
# Differences are central because at the solution some rays sit on the
# residual's kinks: where a ray just meets the circle the miss term starts
# and the range slope r / sqrt(r^2 - perp^2) grows without bound. A
# one-sided difference there (least_squares' own Jacobian) reads one side
# only and overstates how well the size is known.
FIT_JAC_STEP_M = 1e-4


def fit_circle_sightlines(p, o, x0):
    """Circle fitted along the sightlines: (cx, cy, r, r_sigma), or None if
    it fails.

    p: (N, 2) rim points; o: (N, 2) the camera each was seen from, in the
    same frame; x0: (cx, cy, r) to start from. Stereo noise moves a rim
    point along its camera ray, not across the rim (sightline_sigma), so
    each point is a measured range s on a known bearing u. The fit
    minimises (s - s_hat) / sigma(s) (Levenberg-Marquardt), s_hat where
    the ray first meets the circle: the near rim, where the camera sees the
    ground drop into shadow (sim/vision.py shadow test). A ray that misses
    the circle cannot be explained by range noise: it adds the distance it
    passes outside the circle over its bearing error at that range
    (BEARING_SIGMA_RAD * s). Not modelled: the detected lit edge lies just
    inside the crest, more so where rays cross the rim obliquely, so arcs
    seen from under 8 m fit to about 0.95 of true size (paper runs' rims,
    data/figures/hunt/fix2_near_bias*.py). r_sigma: the radius's 1-sigma from the fit
    itself. Each residual is already in units of its own noise, so the
    covariance of (cx, cy, r) is inv(J^T J), J the residuals' Jacobian at
    the solution by central differences of FIT_JAC_STEP_M; inf when J^T J
    is singular. No truth enters it."""
    from scipy.optimize import least_squares
    dv = np.asarray(p, float) - np.asarray(o, float)
    s = np.hypot(dv[:, 0], dv[:, 1])
    keep = s > 0
    if keep.sum() < 3:
        return None
    o, s = np.asarray(o, float)[keep], s[keep]
    u = dv[keep] / s[:, None]
    sg = sightline_sigma(s)
    sb = BEARING_SIGMA_RAD * s

    def res(v):
        wx, wy = v[0] - o[:, 0], v[1] - o[:, 1]
        uw = u[:, 0] * wx + u[:, 1] * wy                     # along the ray to the centre's foot
        perp2 = np.maximum(wx * wx + wy * wy - uw * uw, 0.0)  # centre's distance off the ray, squared
        sh = uw - np.sqrt(np.maximum(v[2] * v[2] - perp2, 0.0))
        miss = np.maximum(np.sqrt(perp2) - abs(v[2]), 0.0)
        return np.concatenate([(s - sh) / sg, miss / sb])
    try:
        fit = least_squares(res, np.asarray(x0, float), method="lm")
    except (ValueError, np.linalg.LinAlgError):
        return None
    v = fit.x
    if not np.all(np.isfinite(v)):
        return None
    J = np.column_stack([(res(v + e) - res(v - e)) / (2 * FIT_JAC_STEP_M) for e in np.eye(3) * FIT_JAC_STEP_M])
    try:
        r_sigma = math.sqrt(float(np.linalg.inv(J.T @ J)[2, 2]))
    except (np.linalg.LinAlgError, ValueError):
        r_sigma = math.inf
    if not math.isfinite(r_sigma):
        r_sigma = math.inf
    return float(v[0]), float(v[1]), abs(float(v[2])), r_sigma


def sighting_fits(pts, s):
    """One pass's unmatched rim points -> [(cx, cy, d, fit rms, cells, d_sigma)].

    pts: (N, 4) [x, y, camera x, camera y], the estimated frame. Points are
    averaged per SIGHT_CELL_M cell, cells within SIGHT_LINK_M are one arc,
    and an arc of at least cam_sighting_min_points cells is fitted: along
    the sightlines of its own points (fit_circle_sightlines), started from
    the geometric circle through its cells. d_sigma: the diameter's
    1-sigma from the fit itself (2 * r_sigma); a fit is kept when d_sigma
    is at most cam_sighting_size_sigma_frac of d, and d lies in 0.5 x
    rim_detect_d_min_m to 1.5 x rim_detect_d_max_m. fit rms: the cells'
    distances off that circle, recorded only."""
    out = []
    if len(pts) < s.cam_sighting_min_points:
        return out
    key = np.floor(pts[:, :2] / SIGHT_CELL_M).astype(np.int64)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    cells = np.column_stack([np.bincount(inv, pts[:, 0]), np.bincount(inv, pts[:, 1])]) / cnt[:, None]
    pairs = cKDTree(cells).query_pairs(SIGHT_LINK_M, output_type="ndarray")
    n = len(cells)
    g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n)) if len(pairs) else \
        coo_matrix((n, n))
    ncomp, lab = connected_components(g, directed=False)
    lab_pt = lab[inv]
    for k in range(ncomp):
        q = cells[lab == k]
        if len(q) < s.cam_sighting_min_points:
            continue
        own = pts[lab_pt == k]
        got = fit_circle_sightlines(own[:, :2], own[:, 2:4], fit_circle(q)[:3])
        if got is None:
            continue
        cx, cy, rr, r_sigma = got
        d, d_sigma = 2 * rr, 2 * r_sigma
        if not (d_sigma <= s.cam_sighting_size_sigma_frac * d
                and 0.5 * s.rim_detect_d_min_m <= d <= 1.5 * s.rim_detect_d_max_m):
            continue
        rms = float(np.sqrt(np.mean((np.hypot(q[:, 0] - cx, q[:, 1] - cy) - rr) ** 2)))
        out.append((cx, cy, d, rms, int(len(q)), d_sigma))
    return out


class CameraRig:
    """Per run: the fine ground, one Scene and slope map on it, the crater
    tables steps.npz indexes, and the pipeline's timings."""

    def __init__(self, camp):
        from sim.lidar import Lidar
        from sim.nav import ParticleNav
        from sim.rover import PLANNER_STANDIN, SlopeMap
        from sim.scene import Scene
        from sim.vision import Vision
        s, w = camp.s, camp.world
        self.camp = camp
        t0 = time.perf_counter()
        self.ground_path, self.box = self._ground(camp)
        from sim.terrain import load_terrain
        h, cr, x0, y0, cell = load_terrain(self.ground_path)
        self.display_dir = None
        if s.cam_display != "off":
            # The camera texture for this ground (sim/terrain_display.py run_ground_params:
            # ShadowNav's render recipe, amplitude from the ground's own roughness).
            import os
            import sys
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)  # terrain_display does `import terrain`
            import terrain_display as TD
            self.display_dir = TD.build_for_ground(self.ground_path)
        self.scene = Scene(h, cr, x0, y0, cell, display=s.cam_display, display_dir=self.display_dir)
        if self.scene.display != s.cam_display:
            # Scene drops a display layer it cannot use; the camera would then
            # render another image model than the run's settings name.
            raise RuntimeError(f"run ground {self.ground_path}: display {s.cam_display!r} asked, "
                               f"{self.scene.display!r} loaded")
        # docs/terrain/position.md row 9: the Scout's footprint tilt, or a test case.
        self.slope = SlopeMap(h, x0, y0, cell, mode=s.slope_test,
                              pitch_deg=s.pitch_limit_deg, roll_deg=s.roll_limit_deg)
        if s.plan_slope == "orbital":
            # What the Scout knows of the ground before it sees it: the site's
            # LOLA 5 m slope (Settings.plan_slope; SlopeMap.use_orbital).
            from sim.psr_sites import load_site
            site = load_site(w.site)
            # The slope's direction (limits by heading) from the LOLA heights it was made from.
            self.slope.use_orbital(site["slope"], site["x0"], site["y0"], site["cell"], height=site["height"])
            del site
        elif s.plan_slope != "truth":
            raise ValueError(f"plan_slope {s.plan_slope!r}: 'orbital' or 'truth'")
        # The Scouts plan round the starting map's craters, as Campaign.route does,
        # where each believes they are (Rover._map_off).
        self.slope.block_craters(w.map_start, camp.keepout_m)
        n = h.shape[0]
        self.ground = {"file": f"run_ground/{self.ground_path.name}", "x0": float(x0), "y0": float(y0),
                       "cell": float(cell), "bounds": [rnd(x0 - cell / 2, 2), rnd(y0 - cell / 2, 2),
                                                       rnd(x0 + (h.shape[1] - 0.5) * cell, 2),
                                                       rnd(y0 + (n - 0.5) * cell, 2)],
                       "display": self.scene.display,
                       "note": "the ground the cameras and lidar saw: sim/site_ground.py build_ground over the "
                               "box below, LOLA upsampled (interpolated) with made-up roughness and the world's "
                               "own craters stamped in",
                       "box": [rnd(v, 1) for v in self.box]}
        self.pipeline = {"nav": ParticleNav.NAME, "vision": Vision.NAME, "lidar": Lidar.NAME,
                         "planner": PLANNER_STANDIN + "; waypoints from sim/campaign.py's sortie plan",
                         "scene": f"sim/scene.py first_person, display {self.scene.display!r}, on the run ground"}
        self.true_tree = cKDTree(w.craters[:, :2]) if len(w.craters) else None
        self.true_r_max = float(w.craters[:, 2].max()) / 2 if len(w.craters) else 0.0
        self.frames = {"rendered": 0, "skipped_no_crater": 0, "skipped_camera_off": 0}
        self.map_rows, self.true_rows = {}, {}      # map row / world crater index -> table row
        self.map_tab, self.true_tab = [], []
        self.t = {"render": 0.0, "vision": 0.0, "lidar": 0.0, "filter": 0.0, "planner": 0.0, "labels": 0.0}
        self.steps = 0
        self.t_setup = time.perf_counter() - t0
        lid = Lidar(self.scene, np.random.default_rng(0))
        self.lidar_el = np.degrees(lid.el[::LIDAR_KEEP]).astype(np.float32)
        self.lidar_az = np.degrees(lid.az[::LIDAR_KEEP]).astype(np.float32)

    # -------------------------------------------------------------- ground
    @staticmethod
    def _ground(camp):
        """Build (or reuse) the run ground over the dock, the corridor and the
        world's survey region (World.region, where every lane lies), plus
        cam_ground_margin_m. The box depends on the world alone, so one site
        and seed give the same ground whatever the run's size or lane plan:
        sim/site_ground.py build_ground draws the roughness over the box,
        and a different box draws different roughness everywhere."""
        from sim.site_ground import OUT, build_ground
        s, w = camp.s, camp.world
        pts = [w.dock, camp.dock_reg, *camp.corridor]
        if w.region is not None and w.region.any():
            ri, rj = np.nonzero(w.region)
            xs, ys = w.x0 + rj * w.cell, w.y0 + ri * w.cell
            pts += [(xs.min(), ys.min()), (xs.max(), ys.max())]
        else:
            pts += [p for ln in camp.lanes for p in (ln["a"], ln["b"])]
        xy = np.array(pts, float)
        m = s.cam_ground_margin_m
        box = [float(xy[:, 0].min() - m), float(xy[:, 0].max() + m), float(xy[:, 1].min() - m),
               float(xy[:, 1].max() + m)]
        name = camp.run_id
        path = OUT / f"{name}.npz"
        if path.exists():
            try:
                with np.load(path) as f:
                    meta = json.loads(str(f["meta"]))
                    carved = np.asarray(f["craters"])
                same_world = (json.dumps(meta.get("world_draws"), sort_keys=True)
                              == json.dumps(json.loads(json.dumps(w.draws)), sort_keys=True))
                # Every crater carved into the ground must still be in the world
                # (WorldRanges is not in the run id; e.g. dock_clear_m drops craters).
                if len(carved):
                    from scipy.spatial import cKDTree
                    dist, _ = cKDTree(w.craters).query(carved[:, :3])
                    same_world = same_world and bool(np.all(dist < 1e-6))
                want = float(s.ground_rough_rms_m) if s.ground_roughness else 0.0
                rough_ok = abs(float(meta.get("roughness_rms_m", -1.0)) - want) < 1e-9
                if meta.get("box") == box and meta.get("seed") == camp.seed and meta.get("site") == w.site \
                        and same_world and rough_ok:
                    return path, box
            except Exception:
                pass
        # build_ground adds its own GroundBuild.margin_m; the box already holds ours.
        out = build_ground(w.site, camp.seed, box[0], box[1], box[2], box[3], camp.ranges, name=name,
                           roughness=s.ground_roughness, rough_rms_m=s.ground_rough_rms_m)
        return out, box

    def inside(self, x, y):
        return self.slope.inside(x, y)

    # -------------------------------------------------------------- tables
    def map_index(self, rows):
        out = np.empty(len(rows), np.int32)
        for i, r in enumerate(rows):
            if r < 0:
                out[i] = -1
                continue
            k = self.map_rows.get(int(r))
            if k is None:
                k = self.map_rows[int(r)] = len(self.map_tab)
                self.map_tab.append(list(self.camp.map_rows[int(r)]))
            out[i] = k
        return out

    def true_index(self, rows):
        out = np.empty(len(rows), np.int32)
        for i, r in enumerate(rows):
            if r < 0:
                out[i] = -1
                continue
            k = self.true_rows.get(int(r))
            if k is None:
                k = self.true_rows[int(r)] = len(self.true_tab)
                self.true_tab.append(self.camp.world.craters[int(r)].tolist())
            out[i] = k
        return out

    def s_per_step(self):
        return {k: rnd(v / max(self.steps, 1), 4) for k, v in self.t.items()}

    def crater_in_view(self, pose):
        """True when some true crater's rim lies within GATE_RANGE_M of the
        camera and inside its view widened by GATE_MARGIN_DEG plus the
        crater's angular radius, or the camera stands inside a crater."""
        if not GATE_ON:
            return True
        if self.true_tree is None:
            return False
        from sim.scene import HFOV_DEG
        x, y, hd = pose
        idx = self.true_tree.query_ball_point((x, y), GATE_RANGE_M + self.true_r_max)
        if not idx:
            return False
        c = self.camp.world.craters[idx]
        R = c[:, 2] / 2
        dc = np.hypot(c[:, 0] - x, c[:, 1] - y)
        near = dc - R <= GATE_RANGE_M
        if np.any(near & (dc <= R)):
            return True
        ang = np.abs((np.arctan2(c[:, 1] - y, c[:, 0] - x) - hd + math.pi) % (2 * math.pi) - math.pi)
        half = np.arcsin(np.minimum(1.0, R / np.maximum(dc, 1e-6)))
        return bool(np.any(near & (ang <= math.radians(HFOV_DEG / 2 + GATE_MARGIN_DEG) + half)))


class CameraSortie(Sortie):
    """A sortie whose Scout drives and localises on its own camera, lidar
    and particle filter. State shared with Sortie: ex, ey (the estimate,
    map frame), errx, erry (estimate minus truth, so tx, ty are the truth),
    heading (true), bound (95th-pct radial, from the filter)."""

    def __init__(self, camp, scout, n, t0):
        super().__init__(camp, scout, n, t0)
        from sim.lidar import Lidar
        from sim.nav import ParticleNav, PFNoise
        from sim.rover import Rover
        from sim.vision import Vision
        s, w, rig = self.s, self.w, camp.rig
        self.rig = rig
        si = camp.scouts.index(scout)
        self.rng_odo = rng_for(camp.seed, 8, si, n)
        # The filter's motion model from this run's Settings (pf_*), not
        # sim/nav.py's import-time defaults, so a --set of them takes effect.
        noise = PFNoise(drift_sigma=s.pf_drift_sigma, step_noise_frac=s.pf_step_noise_frac,
                        heading_walk_rad=s.pf_heading_walk_rad, scale_walk=s.pf_scale_walk, sigma0_m=s.pf_sigma0_m)
        nav = ParticleNav(True, rng_for(camp.seed, 5, si, n), camp.map_arr, noise=noise)
        reg = w.draws["dock_reg_err"]
        nav.err = np.array([float(reg[0]), float(reg[1])])      # the hidden registration error: est0 = dock + err
        wx, wy = camp.corridor[1] if len(camp.corridor) > 1 else camp.entry
        h0 = math.atan2(wy - camp.dock_reg[1], wx - camp.dock_reg[0])
        self.rover = r = Rover(scout, (w.dock[0], w.dock[1], h0), nav, rig.slope, rng_for(camp.seed, 9, si, n))
        r.sensing = True
        r.retrace_m = s.retrace_track_m
        r.set_steering(s)
        # The filter's start belief: the dock's registered position, spread to
        # the registration bound the Scouts believe (Settings.dock_reg_bound95_m),
        # not sim/nav.py's 1 m landing sigma. Particles are scaled about their mean.
        k = (s.dock_reg_bound95_m / K95_2D) / nav.noise.sigma0_m
        mu = nav.p.mean(axis=0)
        nav.p = mu + (nav.p - mu) * k
        _, r.sigma = nav.belief()
        self.vis = Vision(rig.scene, rng_for(camp.seed, 6, si, n))
        self.vis.rng = _AheadRng(self.vis.rng)
        self.lid = Lidar(rig.scene, rng_for(camp.seed, 7, si, n))
        self.lid.slope_mode = "footprint" if camp.s.slope_test == "footprint" else "2m"
        # The map's slope cells split as the rover plans by them (Rover.add_hazards):
        # verdict 4 where some heading may cross, for the record (steps.npz map_v).
        self.lid.memory.open_some = lambda gx, gy: _open_any(gx, gy, r.slope.tp, r.slope.tr)
        r.known_fn = self.lid.memory.known_grid     # the retrace's enclosure check (Rover._flood)
        # The stuck watch (_stuck_watch): where the Scout's current stay began
        # (true x, y, t), the drive time since, and whether it was recorded.
        self._stuck_at, self._stuck_held_s, self._stuck_logged, self.stuck_events = None, 0.0, False, 0
        self.map_true = self._map_truth()
        self.drift_true = w.draws["drift_frac"]
        self.k = 0
        self.prog_m = self.prog_t = 0.0      # overhead(): progress toward goals (m) and the drive time it took (s)
        self.point_turns = 0
        self.skipped = 0
        # Sortie record fields from this sortie alone (sim/campaign.py sortie_extra; docs/handoffs.md).
        self.extra = {"plan_slope": camp.s.plan_slope, "steep_unflagged": 0, "steep_unflagged_by": {},
                      "steep_unflagged_true_deg_max": None, "steep_unflagged_lola_deg_mean": None,
                      "steep_flagged_by": {}}
        self._orb_sum = 0.0
        self.goal_xy = (float(wx), float(wy))
        self.st = {k: [] for k in ("step", "bound_stored", "particles", "rims", "rim_map", "rim_map_m", "rim_true", "rim_wrong", "lidar",
                                   "haz", "haz_kind", "plan", "map_ij", "map_v", "steep", "steep_why",
                                   "retrace", "pingpong")}
        self._row_retrace = False     # the move _sense_and_log logs next was a retrace step (_step)
        self.st_o = {k: [0] for k in ("rim", "haz", "plan", "map")}
        self.pass_ = None
        self.gap = 0
        self.n_rim_pts = self.n_rim_wrong = self.n_rim_matched = self.n_rim_unpaired = 0
        if s.cam_fix_mode not in FIX_MODES:
            raise ValueError(f"cam_fix_mode {s.cam_fix_mode!r}: one of {FIX_MODES}")
        if s.fix_stop_model not in FIX_STOP_MODELS:
            raise ValueError(f"fix_stop_model {s.fix_stop_model!r}: one of {FIX_STOP_MODELS}")
        self.fix_mode = s.cam_fix_mode
        self.opportunistic = self.fix_mode == "opportunistic"
        self._fix = None              # the scheduled fix under way (check()), else None
        self._fix_frame = False       # True while _observe() takes a fix frame
        self._fix_shift = None        # change in distance to the outer drive_to's goal across a fix
        self.missed = []              # (x, y) of waypoints given up unreached (_skip)
        self._skip_why = None         # why the last one was given up (_skip's reason)
        self._gave_up = None          # the waypoint the last drive gave up, until another is driven to
        self._passed = None           # 'preplanned': the leg a survey ended on (_passed_by_survey)
        self._no_fix_leg = None       # 'preplanned': the leg on which the landmarks in _no_fix_rows
        self._no_fix_rows = set()     # gave no fix (drive_to); not planned again on that leg
        self._last_fixed = False      # whether the last fix updated the filter (_close_fix)
        self.checks_unreached = 0     # fixes that reached no observation point (_close_fix)
        self._phase = None            # 'preplanned': the transit's or lane's waypoints (_leg_ahead)
        self._work_try = None         # (why, odometer m) of the last work_check that sought a landmark
        self._return_leg = None       # 'preplanned': the return's waypoints, from the first return drive
        self._sync()
        self._sense_and_log(moved=False)    # the first frame, at the dock

    # ------------------------------------------------------------ truth
    def _map_truth(self):
        """Per map row, the world crater it stands for. Start rows: the crater
        the orbital cut took (World.map_index; its orbital error does not
        make a pairing wrong). Added rows: the nearest true crater whose
        centre is within map_match_tol_m and size within merge_size_tol_frac,
        else -1 (a misplaced or phantom entry)."""
        c, s = self.c, self.s
        if c.map_tree is None or self.rig.true_tree is None:
            return np.zeros(0, int)
        d, j = self.rig.true_tree.query(c.map_arr[:, :2])
        ok = d <= s.map_match_tol_m
        dd = np.abs(self.w.craters[j, 2] - c.map_arr[:, 2]) <= s.merge_size_tol_frac * np.maximum(
            self.w.craters[j, 2], c.map_arr[:, 2])
        out = np.where(ok & dd, j, -1)
        mi = self.w.map_index
        if mi is not None:
            out[:len(mi)] = mi
        return out

    # ------------------------------------------------------------ state
    @property
    def bound(self):
        """The filter's own 95th-pct spread. Drives the Scout's own decisions
        (homing); readings, finds and searches store bound_stored (draft 4.4)."""
        return K95_2D * float(self.rover.sigma)

    @property
    def bound_filter(self):
        return self.bound

    def _sync(self):
        r = self.rover
        self.ex, self.ey = float(r.estimate[0]), float(r.estimate[1])
        self.errx, self.erry = self.ex - float(r.true[0]), self.ey - float(r.true[1])
        self.heading = float(r.true[2])

    def overhead(self):
        """Drive hours this sortie took per hour that straight driving at top
        speed would have taken, for the same progress toward its waypoints
        (its own estimate of distance to each goal, per step, gains only).
        Turns in place, detours, back-and-forth and blocked waypoints all
        count. The Scout measures it on itself; no truth. 1 until it has
        PROGRESS_MIN_M of progress."""
        if self.prog_m < PROGRESS_MIN_M:
            return 1.0
        return max(1.0, self.prog_t / (self.prog_m / self.v))

    def _return_energy(self):
        # A camera Scout does not drive its route straight, so scale route
        # length over top speed by the Scout's own measured overhead.
        # Scheduled fixes continue on the way home (draft 4.2: the limit applies
        # "along the whole sortie"): their stops at stop power. Their detours
        # are drive time, already in overhead().
        d = self._return_dist()
        return (d / self.v * self.overhead() * self.em["p_drive_w"]
                + d * self._fix_stop_per_m() * self.em["p_stop_w"]) / 3.6e6

    def _return_time_s(self, d):
        # Route length over top speed scaled by the measured overhead, plus
        # the fix stops expected on the way (as _return_energy).
        return d / self.v * self.overhead() + d * self._fix_stop_per_m()

    # ------------------------------------------------------------ fixes
    # 'opportunistic': the filter corrects at every frame with rims and a
    # crater pass is the Scout's "check" (_end_pass); nothing is scheduled.
    # 'preplanned' (the default, Settings.cam_fix_mode): each leg's fixes are
    # planned with its route and taken on the way (drive_to, _plan_leg_fix).
    # 'scheduled': a fix is due by distance driven (Sortie._check_due,
    # check_policy "fixed", draft Table 1 spacing) and check() below drives
    # a half survey of one landmark crater.
    def _map_predicts(self):
        return not self.opportunistic       # check() looks for its own landmark

    def work_check(self, why, site=None):
        """Under check_policy 'before_work' only (Sortie.work_check): before a
        search or a drill, a half survey of the landmark that adds the least
        driving round it and back to `site` (_pick_landmark back_to), then
        the drive to `site`, where the work is. Not before a find, whose
        reading is taken mid-step. One try per work site."""
        s = self.s
        if s.check_policy != "before_work" or why not in ("search", "drill") or self.opportunistic \
                or self._fix is not None or not self.nav_ok:
            return
        if self.d_chk < s.check_min_spacing_m:
            return
        key = (why, round(self.rover.distance, 3))
        if self._work_try == key:
            return
        self._work_try = key
        site = (float(site[0]), float(site[1])) if site is not None else (self.ex, self.ey)
        lm = self._pick_landmark(back_to=site)
        if lm is None:
            self.event("fix_unavailable", est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                       bound95=rnd(self.bound_stored, 2), pf_bound95=rnd(self.bound, 2),
                       reason="no_landmark", reach_m=s.fix_reach_m, d_since_fix_m=rnd(self.d_fix, 1),
                       true_err_m=rnd(math.hypot(self.errx, self.erry), 3), before=why)
            return
        self._survey(*lm, why=why, in_step=False)
        if not self.lost and self.nav_ok:
            self.transit_to([site])

    def _fix_stops_s(self, n):
        """Seconds stopped at each of a fix's n planned observation points, and
        once at its end (Settings.fix_stop_model)."""
        s = self.s
        if s.fix_stop_model == "draft":
            return s.check_stop_s / max(n, 1), 0.0
        return s.fix_exposure_stop_s, (s.fix_batch_stop_s if s.fix_stop_model == "batch" else 0.0)

    def _fix_stop_per_m(self):
        """Expected fix stop time per metre still to drive: one fix per
        spacing_nominal, on a landmark of the middle of fix_crater_d_m."""
        s = self.s
        if self.opportunistic or not self.nav_ok:
            return 0.0
        # 'straight' takes at most a half survey's number of exposures too (_straight_tick).
        d = 0.5 * (s.fix_crater_d_m[0] + s.fix_crater_d_m[1])
        n = self._n_survey_points(d)
        each, once = self._fix_stops_s(n)
        return (n * each + once) / self.spacing_nominal

    def _n_survey_points(self, d):
        s = self.s
        return max(2, int(round(math.pi * (d / 2 + s.fix_survey_offset_m) / s.fix_survey_spacing_m)) + 1)

    def _survey_points(self, cx, cy, d):
        """A24 sec. V-C1's half survey: observation points on a half circle
        fix_survey_offset_m outside the rim, about fix_survey_spacing_m apart,
        from the side facing the Scout round the side nearer its current
        goal. Map frame, as the Scout believes it."""
        s = self.s
        R = d / 2 + s.fix_survey_offset_m
        a0 = math.atan2(self.ey - cy, self.ex - cx)
        ag = math.atan2(self.goal_xy[1] - cy, self.goal_xy[0] - cx)
        sgn = 1.0 if abs(_wrap(a0 + math.pi / 2 - ag)) <= abs(_wrap(a0 - math.pi / 2 - ag)) else -1.0
        n = self._n_survey_points(d)
        return [(cx + R * math.cos(a0 + sgn * math.pi * k / (n - 1)), cy + R * math.sin(a0 + sgn * math.pi * k / (n - 1)))
                for k in range(n)]

    def _open_points(self, pts):
        """The observation points open on the Scout's own planning map (inside
        it, its orbital slope open to some heading, outside every mapped
        crater's keep-out: SlopeMap.kept_out), in survey order; None when
        fewer than fix_survey_min_open_frac of them are open. A closed point
        is left out of the survey, as _survey gives up a point it cannot
        reach."""
        sl = self.rover.slope
        keep = [(x, y) for x, y in pts if sl.inside(x, y) and sl.open_any(x, y) and not sl.kept_out(x, y)]
        if len(keep) < max(1, math.ceil(self.s.fix_survey_min_open_frac * len(pts))):
            return None
        return keep

    def _pick_landmark(self, back_to=None):
        """The mapped crater, fix_crater_d_m across and ahead of the Scout toward
        its current goal, whose near rim lies within fix_reach_m of the
        estimate, whose half survey ends where the planned route on to the goal
        runs about straight, and which adds the least driving on the way to
        that goal.
        back_to: a fix taken where the Scout stands, to come back after (a
        work site, work_check): any such crater, the one whose survey adds
        the least driving from here round it and back on the Scout's own
        route (Rover.route).
        (row, cx, cy, d, points) or None."""
        s, c = self.s, self.c
        if c.map_tree is None or not len(c.map_arr):
            return None
        lo, hi = s.fix_crater_d_m
        ex, ey = self.ex, self.ey
        gx, gy = self.goal_xy if back_to is None else back_to
        direct = None                    # planned route from here to the goal, m (computed once needed)
        best, best_cost = None, None
        for i in c.map_tree.query_ball_point((ex, ey), s.fix_reach_m + hi / 2):
            cx, cy, d = (float(v) for v in c.map_arr[i, :3])
            if not lo <= d <= hi or math.hypot(cx - ex, cy - ey) - d / 2 > s.fix_reach_m:
                continue
            if back_to is not None:
                pts = self._open_points(self._survey_points(cx, cy, d))
                if pts is None:
                    continue
                back = self._route_m(pts[-1], back_to)
                if not math.isfinite(back):
                    continue
                arc = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
                # First the surveys whose drive back keeps the stored bound at
                # the work site under drill_limit_m (draft 4.2 e(d) = e_fix +
                # drift_frac * d from the fix), then the least driving.
                over = stored_e_fix(s) + s.drift_frac * back > s.drill_limit_m
                cost = (over, math.dist((ex, ey), pts[0]) + arc + back)
                if best_cost is None or cost < best_cost:
                    best, best_cost = (int(i), cx, cy, d, pts), cost
                continue
            # Only a crater ahead, toward the goal: A24 sec. III-E2's landmarks
            # are craters the "planned trajectory" drives toward, and a half
            # survey ends opposite where it starts. One already passed would
            # carry the Scout back past it (nav-fix-check2: one crater
            # surveyed 11 times, 6 h near it against 0.28 h without fixes).
            if (cx - ex) * (gx - ex) + (cy - ey) * (gy - ey) <= 0:
                continue
            # The observation points open on the Scout's own planning map, as
            # in the preplanned survey (_plan_leg_fix).
            pts = self._open_points(self._survey_points(cx, cy, d))
            if pts is None:
                continue
            # From the survey's end, the Scout's own planned route to the goal
            # (sim/rover.py SlopeMap.plan, its believed frame) must run about
            # straight. Ahead in a straight line is not enough: in
            # nav-fix-check5 the route from a crater's far side led back round
            # it, and one crater was surveyed 58 times in 31 h. Requiring the
            # end to be nearer the goal was too strict (nav-fix-check6: 195
            # fixes found no landmark): corridor waypoints are 25 m apart, so
            # a survey overshoots the goal it was due on.
            after = self._route_m(pts[-1], (gx, gy))
            if not after <= FIX_ROUTE_RATIO * math.dist(pts[-1], (gx, gy)) + FIX_ROUTE_SLACK_M:
                continue
            if direct is None:
                direct = self._route_m((ex, ey), (gx, gy))
                if not math.isfinite(direct):
                    direct = math.hypot(gx - ex, gy - ey)
            arc = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
            cost = math.dist((ex, ey), pts[0]) + arc + after - direct
            if best_cost is None or cost < best_cost:
                best, best_cost = (int(i), cx, cy, d, pts), cost
        return best

    def _route_m(self, a, b):
        """Length (m) of the route the Scout would plan from a to b (Rover.route,
        set_goal's), inf when it finds none."""
        if math.dist(a, b) < 1e-6:
            return 0.0
        p = self.rover.route(a, b)
        if not p or len(p) == 1 and math.dist(a, b) > 3.0:
            return math.inf
        q = [tuple(a)] + [tuple(v) for v in p]
        return sum(math.dist(q[k], q[k + 1]) for k in range(len(q) - 1))

    def _blocked(self, act):
        """drive_to stops: lost, or homeward with this drive not the return.
        A fix that began on the way home drives on (act 'check')."""
        if self.lost:
            return True
        if not self.returning or act == ACT["return"]:
            return False
        return not (act == ACT["check"] and self._fix is not None and self._fix["homeward"])

    def check(self, why):
        """'scheduled' (a test case): when a fix falls due, a half survey of the
        landmark _pick_landmark finds from where the Scout stands."""
        if self.fix_mode != "scheduled" or self._fix is not None:
            return
        s = self.s
        lm = self._pick_landmark()
        if lm is None:
            # Retried once check_min_spacing_m more is driven; d_fix keeps growing.
            self.d_chk = 0.0
            self.event("fix_unavailable", est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                       bound95=rnd(self.bound_stored, 2), pf_bound95=rnd(self.bound, 2),
                       reason="no_landmark", reach_m=s.fix_reach_m, d_since_fix_m=rnd(self.d_fix, 1),
                       true_err_m=rnd(math.hypot(self.errx, self.erry), 3))
            return
        self._survey(*lm, why=why, in_step=True)

    def _survey(self, row, cx, cy, d, pts, why, in_step, **extra):
        """A half survey of one landmark crater: drive to each observation
        point, face the crater, take a long exposure, on which the filter
        updates against that crater alone. A point the Scout gives up
        (_skip: off the ground, a crater, a hazard, blocked) gets no exposure
        and no stop; the Scout goes on to the next point (ShadowNav's half
        survey takes its frames at the planned points, A24 sec. V-C1). The
        check event lists the points reached and those given up, with why.
        in_step: called from inside a drive step ('scheduled'), whose goal
        and progress this restores."""
        r = self.rover
        goal0, act0 = self.goal_xy, self.act
        g0 = math.hypot(goal0[0] - self.ex, goal0[1] - self.ey)
        pm, pt, td = self.prog_m, self.prog_t, self.time["drive"]
        each_s, once_s = self._fix_stops_s(len(pts))
        f = self._open_fix(row, cx, cy, d)
        stops, skipped = 0, []
        # A survey taken inside a search's grid leaves the grid: its readings
        # are not the search's (Sortie.reading), which reads the area itself.
        search_log, self._search_log = self._search_log, None
        rest = []
        try:
            def drive_points(points, k0):
                nonlocal stops
                for k, (px, py) in enumerate(points, k0):
                    n_missed = len(self.missed)
                    if not self.nav_ok or not self.drive_to(px, py, ACT["check"]):
                        return False
                    if len(self.missed) > n_missed:
                        # Given up unreached (_skip, or given up by the drive before).
                        skipped.append({"point": k, "reason": self._skip_why, "at": [rnd(px, 2), rnd(py, 2)]})
                        continue
                    self._observe(cx, cy)
                    stops += 1
                    self.stop(each_s, "check", self.em["p_stop_w"], ACT["check"])
                    if self.lost:
                        return False
                return True

            # A half survey that saw no rim drives the rest of the circle once
            # (docs/campaign-spec.md workflow rule 4); if that sees none
            # either, the next fix falls due at once, on the next landmark.
            if drive_points(pts, 0) and f["used"] == 0 and self.s.fix_miss_full_circle:
                rest = self._rest_of_circle(cx, cy, d, pts)
                if rest:
                    drive_points(rest, len(pts))
            if stops and once_s and not self.lost:
                self.stop(once_s, "check", self.em["p_stop_w"], ACT["check"])
        finally:
            self._fix = None
            self._search_log = search_log
        # Progress toward survey points is not progress toward the sortie's
        # goals, but the survey's drive time is drive time (overhead()). Inside
        # a step it reaches overhead() through that step's time["drive"]
        # difference; between drives ('preplanned') it is added here.
        self.prog_m = pm
        self.prog_t = pt if in_step else pt + (self.time["drive"] - td)
        self.act = act0
        self.goal_xy = goal0
        if in_step:
            if not self.lost:
                r.set_goal(goal0)
            self._fix_shift = math.hypot(goal0[0] - self.ex, goal0[1] - self.ey) - g0
        self._close_fix(f, why, stops, len(pts) + len(rest), each_s, once_s, points_reached=stops,
                        points_skipped=skipped, points_left_out=self._n_survey_points(d) - len(pts),
                        full_circle=bool(rest), **extra)

    def _rest_of_circle(self, cx, cy, d, pts):
        """The observation points of the half circle a half survey did not
        drive: on from its last point, the same way round, back toward its
        first, fix_survey_spacing_m apart and open on the Scout's planning
        map (as _open_points, without its share rule). Empty when the half
        survey had under two points."""
        if len(pts) < 2:
            return []
        a_first = math.atan2(pts[0][1] - cy, pts[0][0] - cx)
        a_next = math.atan2(pts[1][1] - cy, pts[1][0] - cx)
        a_last = math.atan2(pts[-1][1] - cy, pts[-1][0] - cx)
        sgn = 1.0 if _wrap(a_next - a_first) > 0 else -1.0
        span = (sgn * _wrap(a_first - a_last)) % (2 * math.pi)   # the arc left, from last back to first
        R = d / 2 + self.s.fix_survey_offset_m
        n = max(1, int(round(R * span / self.s.fix_survey_spacing_m)))
        cand = [(cx + R * math.cos(a_last + sgn * span * k / n), cy + R * math.sin(a_last + sgn * span * k / n))
                for k in range(1, n)]
        sl = self.rover.slope
        return [(x, y) for x, y in cand if sl.inside(x, y) and sl.open_any(x, y) and not sl.kept_out(x, y)]

    def _open_fix(self, row, cx, cy, d):
        """Start a fix on one landmark (the state _observe and _sense_and_log read)."""
        self._fix = f = dict(row=row, arr=np.array([[cx, cy, d]]), homeward=self.returning, frames=0, used=0,
                             pts=0, wrong=[], trows=set(), matched=0, cx=cx, cy=cy, d=d,
                             dist0=self.rover.distance, t0=self.t, err_before=math.hypot(self.errx, self.erry),
                             d_since=self.d_fix)
        return f

    def _close_fix(self, f, why, stops, planned, each_s, once_s, **extra):
        """Book a finished fix and log its check event."""
        r = self.rover
        fixed = f["used"] > 0
        wrong = fixed and len(f["wrong"]) > 0.5 * f["pts"]
        cause = self._wrong_cause(f["wrong"]) if wrong else None
        # A fix that reached no observation point took no exposure. Its check
        # event is logged (stops 0); it is counted apart, not as a check.
        if stops:
            self.n_checks += 1
        else:
            self.checks_unreached += 1
        self._last_fixed = fixed
        # A fix that updated nothing (no rim seen on any exposure: a shallow
        # landmark, or one out of view) is
        # known to the Scout as no fix: the distance since its last fix keeps
        # counting, so the next one is due at once (after check_min_spacing_m).
        # Whether an update was a false match it cannot know.
        self.d_chk = 0.0
        if fixed:
            self.b_fix = stored_e_fix(self.s)   # draft 4.2 e_fix of the run's fixed_row
            self.d_fix = 0.0
            self.t_fix = self.t
            self.n_fixes += 1
            self.n_wrong += int(wrong)
            self.anchor = f"{self.sid}#{self.n_fixes}"
        self.event("check", est=[rnd(self.ex, 2), rnd(self.ey, 2)], bound95=rnd(self.bound, 2),
                   wrong_match=bool(wrong), wrong_match_cause=cause, craters_detected=len(f["trows"]),
                   matched=int(f["matched"] > 0), fixed=bool(fixed), reason=why, mode=self.fix_mode,
                   landmark=[rnd(f["cx"], 2), rnd(f["cy"], 2), rnd(f["d"], 2)], landmark_row=f["row"], stops=stops,
                   stops_planned=planned, frames_used=f["used"], points=f["pts"], wrong_points=len(f["wrong"]),
                   stop_s=rnd(stops * each_s + (once_s if stops else 0.0), 1),
                   detour_m=rnd(r.distance - f["dist0"], 1), fix_h=rnd((self.t - f["t0"]) / 3600, 3),
                   d_since_fix_m=rnd(f["d_since"], 1), due_m=rnd(self.spacing_nominal, 1),
                   # The fix landed past the spacing, counting the drive since
                   # the last fix to where this one is taken, whatever the plan
                   # said (a preplanned `late` is the plan's own verdict).
                   past_due=bool(f["d_since"] + (r.distance - f["dist0"]) > self.spacing_nominal),
                   true_err_before_m=rnd(f["err_before"], 3), true_err_m=rnd(math.hypot(self.errx, self.erry), 3),
                   **extra)

    # ------------------------------------------------- 'preplanned' legs
    def _plan_leg_fix(self, goal, ahead=(), skip=()):
        """'preplanned': the landmark for the next fix, chosen along the leg
        being driven. A leg is one phase of the sortie's plan (the descent
        corridor, a transit, a lane, the return), which Sortie.run drives as
        waypoints about 25 m apart (corridor, return) up to 200 m (lanes):
        its route is Rover.set_goal's route from the estimate to the next
        waypoint `goal`, then straight on through the phase's later waypoints
        `ahead` (believed frame).

        The fix falls due `due` metres along it (spacing_nominal less d_fix).
        Candidates: craters of the Scout's map (the dock's map as it stood at
        launch: orbital plus what earlier sorties mapped) fix_crater_d_m
        across, beside the route (projecting inside it, not past an end) with
        the near rim within fix_reach_m of it. Each one's half survey runs on
        a half circle fix_survey_offset_m outside its rim, from the point
        beside it on the way in to the point beside it on the way out (along
        the route's direction there), round the side that adds less driving
        and faces the route. An observation point that is not open ground on
        the Scout's own planning map (its orbital slope open to some heading,
        outside every mapped crater's keep-out: SlopeMap.kept_out) is left out
        of the survey; a side with fewer than fix_survey_min_open_frac of its
        points open is not used (_open_points). The survey leaves the route R
        (the survey radius) before the crater.

        Chosen: among surveys that leave the route within fix_plan_early_m
        before the due point, the one adding the least driving; else the first
        one after it (a late fix: the honest result where the map holds no
        landmark near the due point). The plan's `now` is True when the survey
        leaves the route before `goal` (drive_to does it on this waypoint);
        otherwise a later waypoint of the leg plans it again. None when the
        early stretch lies past the leg or the leg holds no landmark.

        After a fix attempt (d_chk reset, _close_fix) a survey leaves the route
        no sooner than check_min_spacing_m - d_chk along it, the rule the
        other fix modes keep (check, _straight_tick): a fix that updated
        nothing is due again at once, but not from where it failed. Rows in
        `skip` (landmarks that gave no fix on this leg, drive_to) are not
        candidates."""
        s, c, r = self.s, self.c, self.rover
        if c.map_tree is None or not len(c.map_arr):
            return None
        route = [(self.ex, self.ey)] + [tuple(map(float, p)) for p in (r.path or [goal])]
        n_hop = len(route)
        route += [tuple(map(float, p)) for p in ahead]
        P = np.asarray(route, float)
        seg = np.hypot(*(P[1:] - P[:-1]).T)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        L = float(cum[-1])
        L_hop = float(cum[n_hop - 1])
        floor = max(0.0, s.check_min_spacing_m - self.d_chk)
        due = max(floor, self.spacing_nominal - self.d_fix)
        lo_s = max(floor, due - s.fix_plan_early_m)
        if lo_s > L or L < 1e-6:
            return None
        lo, hi = s.fix_crater_d_m
        n = max(2, int(math.ceil((L - lo_s) / LEG_SAMPLE_M)) + 1)
        samples = np.array([self._along(P, cum, v) for v in np.linspace(lo_s, L, n)])
        cand = set()
        for q in c.map_tree.query_ball_point(samples, s.fix_reach_m + hi / 2 + LEG_SAMPLE_M):
            cand.update(q)
        best_in, best_late = None, None
        for i in sorted(cand):
            if i in skip:
                continue
            cx, cy, d = (float(v) for v in c.map_arr[i, :3])
            if not lo <= d <= hi:
                continue
            sc, lat = self._project(P, cum, (cx, cy))
            # Beside the leg only: a crater beyond either end projects onto that
            # end, and surveying it would drive the Scout past the goal and back.
            if lat - d / 2 > s.fix_reach_m or not 0.0 < sc < L:
                continue
            R = d / 2 + s.fix_survey_offset_m
            sd = sc - R
            if sd < lo_s or sd > L:
                continue
            sr = min(L, sc + R)
            pd, pr = self._along(P, cum, max(sd, 0.0)), self._along(P, cum, sr)
            fwd, back = self._along(P, cum, min(L, sc + 1.0)), self._along(P, cum, max(0.0, sc - 1.0))
            a_in = math.atan2(back[1] - fwd[1], back[0] - fwd[0])     # pointing back along the route
            got = None
            for sgn in (1.0, -1.0):
                pts = self._open_points(self._half_circle(cx, cy, d, a_in, sgn))
                if pts is None:
                    continue
                arc = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
                cost = math.dist(pd, pts[0]) + arc + math.dist(pts[-1], pr) - (sr - max(sd, 0.0))
                # The side with more open points first: each is one more
                # exposure of the landmark. With all open, the two sides cost
                # the same in straight lines; the one facing the route (its
                # middle point nearer the route) is the shorter drive.
                key = (-len(pts), round(cost, 1), self._project(P, cum, pts[len(pts) // 2])[1])
                if got is None or key < got[0]:
                    got = (key, pts, math.dist(pd, pts[0]) + arc)
            if got is None:
                continue
            # Recorded only (fix_at_m): where along the leg the fix is taken,
            # at the half circle's last point. The choice below is by where
            # the survey leaves the route.
            s_fix = sd + got[2]
            plan = dict(row=int(i), cx=cx, cy=cy, d=d, pts=got[1], depart=pd, s_depart=sd, s_fix=s_fix, due=due, floor=floor,
                        along=(-math.cos(a_in), -math.sin(a_in)), R=R,
                        cost=got[0][0], late=sd > due, now=sd <= L_hop)
            if sd <= due:
                if best_in is None or plan["cost"] < best_in["cost"]:
                    best_in = plan
            elif due <= L and (best_late is None or (sd, plan["cost"]) < (best_late["s_depart"], best_late["cost"])):
                best_late = plan
        return best_in or best_late

    @staticmethod
    def _along(P, cum, v):
        """The point v metres along polyline P (cumulative lengths cum)."""
        k = int(np.clip(np.searchsorted(cum, v, side="right") - 1, 0, len(P) - 2))
        L = cum[k + 1] - cum[k]
        f = 0.0 if L < 1e-9 else (v - cum[k]) / L
        return (float(P[k, 0] + f * (P[k + 1, 0] - P[k, 0])), float(P[k, 1] + f * (P[k + 1, 1] - P[k, 1])))

    @staticmethod
    def _project(P, cum, q):
        """(distance along polyline P of the point nearest q, its distance from q)."""
        a, b = P[:-1], P[1:]
        ab = b - a
        L2 = np.maximum((ab ** 2).sum(axis=1), 1e-12)
        f = np.clip(((np.asarray(q) - a) * ab).sum(axis=1) / L2, 0.0, 1.0)
        foot = a + f[:, None] * ab
        dist = np.hypot(*(foot - np.asarray(q)).T)
        k = int(dist.argmin())
        return float(cum[k] + f[k] * math.sqrt(L2[k])), float(dist[k])

    def _half_circle(self, cx, cy, d, a0, sgn):
        """A24 sec. V-C1's half survey: _n_survey_points(d) observation points on
        a half circle fix_survey_offset_m outside the rim, from angle a0 round
        through sgn (+1 counter-clockwise)."""
        R = d / 2 + self.s.fix_survey_offset_m
        n = self._n_survey_points(d)
        return [(cx + R * math.cos(a0 + sgn * math.pi * k / (n - 1)), cy + R * math.sin(a0 + sgn * math.pi * k / (n - 1)))
                for k in range(n)]

    # ------------------------------------------------- 'straight'
    def _landmark_in_view(self):
        """'straight': the nearest mapped crater fix_crater_d_m across whose near
        rim lies within fix_view_m of the estimate, inside the camera's field
        of view (sim/scene.py HFOV_DEG, widened by the crater's own angular
        radius) and ahead toward the current goal. (row, cx, cy, d) or None."""
        from sim.scene import HFOV_DEG
        s, c, r = self.s, self.c, self.rover
        if c.map_tree is None or not len(c.map_arr):
            return None
        lo, hi = s.fix_crater_d_m
        ex, ey = self.ex, self.ey
        gx, gy = self.goal_xy
        h = float(r.nav.heading)
        best = None
        for i in c.map_tree.query_ball_point((ex, ey), s.fix_view_m + hi / 2):
            cx, cy, d = (float(v) for v in c.map_arr[i, :3])
            dc = math.hypot(cx - ex, cy - ey)
            if not lo <= d <= hi or dc - d / 2 > s.fix_view_m or dc <= d / 2:
                continue
            if (cx - ex) * (gx - ex) + (cy - ey) * (gy - ey) <= 0:
                continue
            half = math.asin(min(1.0, (d / 2) / dc))
            if abs(_wrap(math.atan2(cy - ey, cx - ex) - h)) > math.radians(HFOV_DEG / 2) + half:
                continue
            if best is None or dc < best[0]:
                best = (dc, int(i), cx, cy, d)
        return best[1:] if best else None

    def _straight_tick(self):
        """'straight', after each drive step. Once a fix is due, the first
        landmark to come into view starts one. While it lasts the Scout keeps
        to its route and, every fix_survey_spacing_m driven, stops, faces the
        landmark and takes an exposure, while the landmark stays within
        fix_view_m and not behind it, for at most the exposures a half survey
        of it would take (the same exposure count, so the two modes differ in
        geometry only). The fix ends when the landmark falls behind or out of
        range, or the exposures are spent."""
        s, r = self.s, self.rover
        f = self._fix
        if f is None:
            if not self.nav_ok or self.d_chk < s.check_min_spacing_m or self.d_fix < self.spacing_nominal:
                return
            lm = self._landmark_in_view()
            if lm is None:
                return
            row, cx, cy, d = lm
            f = self._open_fix(row, cx, cy, d)
            f.update(stops=0, planned=self._n_survey_points(d), next_at=r.distance)
        cx, cy, d = f["cx"], f["cy"], f["d"]
        dc = math.hypot(cx - self.ex, cy - self.ey)
        gx, gy = self.goal_xy
        ahead = (cx - self.ex) * (gx - self.ex) + (cy - self.ey) * (gy - self.ey) > 0
        in_range = d / 2 < dc and dc - d / 2 <= s.fix_view_m
        each_s, once_s = self._fix_stops_s(f["planned"])
        # Behind: past the crater, and no longer beside it.
        done = not self.nav_ok or self.lost or f["stops"] >= f["planned"] or not in_range \
            or (not ahead and dc - d / 2 > s.fix_survey_offset_m)
        if not done and r.distance >= f["next_at"]:
            act0 = self.act
            self._observe(cx, cy)
            f["stops"] += 1
            f["next_at"] = r.distance + s.fix_survey_spacing_m
            self.stop(each_s, "check", self.em["p_stop_w"], ACT["check"])
            self.act = act0
            done = self.lost or f["stops"] >= f["planned"]
        if done:
            if f["stops"] and once_s and not self.lost:
                self.stop(once_s, "check", self.em["p_stop_w"], ACT["check"])
            self._fix = None
            self._close_fix(f, "straight", f["stops"], f["planned"], each_s, once_s)

    def _observe(self, cx, cy):
        """At an observation point: turn in place to face the landmark where the
        Scout believes it is (A24 sec. IV-B: at each stop 'the rig was directed
        toward large craters'), then take the fix frame."""
        s, r, f = self.s, self.rover, self._fix
        dh = _wrap(math.atan2(cy - self.ey, cx - self.ex) - float(r.nav.heading))
        r.true = np.array([r.true[0], r.true[1], r.true[2] + dh])
        if abs(dh) > 1e-9:
            self.point_turns += 1
        self.k += 1
        self.err_prev = math.hypot(self.errx, self.erry)
        self._fix_frame = True
        try:
            lab = self._sense_and_log(moved=True, odo=self._odometry(0.0, dh))
        finally:
            self._fix_frame = False
        self._after_move(0.0, abs(dh) / math.radians(s.cam_turn_rate_deg_s), checks=False)
        f["frames"] += 1
        f["trows"].update(int(v) for v in lab["trow"] if v >= 0)
        if lab["used"]:
            f["used"] += 1
            f["pts"] += len(lab["mrow"])
            f["matched"] += int(lab["matched"].sum())
            f["wrong"] += [(int(lab["mrow"][i]), int(lab["trow"][i])) for i in np.flatnonzero(lab["wrong"])]

    def _wrong_cause(self, pairs):
        """The most common cause among false matches (mrow, trow): 'missing'
        (source crater not in the map), 'misplaced:<crater_id>' (paired with an
        added crater not its source), 'base' (another mapped crater, or no source)."""
        n0 = len(self.w.map_start)
        mapped_true = set(int(v) for v in self.map_true if v >= 0)
        causes = []
        for mrow, trow in pairs:
            if trow >= 0 and trow not in mapped_true:
                causes.append("missing")
            elif mrow >= n0 and self.map_true[mrow] != trow:
                causes.append("misplaced:" + self.c.added[mrow - n0]["crater_id"])
            else:
                causes.append("base")
        return max(set(causes), key=causes.count) if causes else None

    # ------------------------------------------------------------ motion
    def drive_to(self, gx, gy, act) -> bool:
        """Drive the estimate to (gx, gy): one waypoint of the sortie's plan.
        'preplanned': the leg's route is planned first, the landmark for any
        fix due on it chosen along it (_plan_leg_fix), and the Scout drives to
        where the survey leaves the route, surveys, and plans the rest of the
        way to the waypoint from there (which may hold the next fix)."""
        if self._gave_up is not None and math.dist(self._gave_up, (gx, gy)) < 1e-6:
            # The drive just before gave this waypoint up (the transit to a
            # lane ends on the lane's start, which the lane then drives to
            # again). Given up already: not driven to again.
            self.missed.append((float(gx), float(gy)))
            self._skip_why = "given_up_before"
            return True
        self._gave_up = None
        if self.fix_mode != "preplanned" or act == ACT["check"] or self._fix is not None:
            return self._drive(gx, gy, act)
        s, r = self.s, self.rover
        leg = self._leg_list(act)
        start = (self.ex, self.ey)
        surveyed = False

        def drive(x, y):
            # Inside a search grid, once a fix survey has left the grid, the
            # way back to the grid point is a transit: not survey_m, and its
            # readings are ordinary ones (draft 4.4), not the search's. The
            # search's log reopens at the grid point (Sortie._search_grid).
            if not (surveyed and act == ACT["search"]):
                return self._drive(x, y, act)
            log, self._search_log = self._search_log, None
            self.transit = True
            try:
                return self._drive(x, y, ACT["survey"])
            finally:
                self.transit = False
                self._search_log = log

        if self._passed is not None:
            if self._passed is leg and self._passed_by_survey(gx, gy, leg, start):
                return True
            self._passed = None
        for _ in range(LEG_FIXES_MAX):
            self.act = act
            if self._blocked(act) or not self.nav_ok:
                break
            if math.hypot(gx - self.ex, gy - self.ey) < s.cam_arrive_m:
                return True
            self.goal_xy = (float(gx), float(gy))
            r.set_goal((gx, gy))
            plan = self._plan_leg_fix((gx, gy), self._leg_ahead(gx, gy, act),
                                      skip=self._no_fix_rows if self._no_fix_leg is leg else ())
            if plan is not None and not plan["now"]:
                break                     # the survey leaves the route on a later waypoint of this leg
            if plan is None:
                if self.d_fix >= self.spacing_nominal and self.d_chk >= s.check_min_spacing_m:
                    # Due (or overdue) and this leg holds no landmark: the next leg tries.
                    self.d_chk = 0.0
                    self.event("fix_unavailable", est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                       bound95=rnd(self.bound_stored, 2), pf_bound95=rnd(self.bound, 2),
                               reason="no_landmark_on_leg", reach_m=s.fix_reach_m, d_since_fix_m=rnd(self.d_fix, 1),
                               goal=[rnd(gx, 2), rnd(gy, 2)], true_err_m=rnd(math.hypot(self.errx, self.erry), 3))
                break
            if not drive(*plan["depart"]):
                return False
            if self.lost or not self.nav_ok:
                break
            self._survey(plan["row"], plan["cx"], plan["cy"], plan["d"], plan["pts"], why="preplanned",
                         in_step=False, late=bool(plan["late"]), detour_planned_m=rnd(plan["cost"], 1),
                         depart_at_m=rnd(plan["s_depart"], 1), fix_at_m=rnd(plan["s_fix"], 1),
                         due_at_m=rnd(plan["due"], 1), retry_floor_m=rnd(plan["floor"], 1))
            surveyed = True
            if self.lost:
                return False
            if not self._last_fixed:
                # The same survey from the same leg would fail the same way:
                # that landmark is not planned again on this leg.
                if self._no_fix_leg is not leg:
                    self._no_fix_leg, self._no_fix_rows = leg, set()
                self._no_fix_rows.add(plan["row"])
            self._passed = leg
            if self._passed_by_survey(gx, gy, leg, start):
                return True
            self._passed = None
        return drive(gx, gy)

    def _leg_list(self, act):
        """The waypoint list of the leg being driven, as Sortie.run drives it:
        the descent corridor, the return (route to the floor entry, then the
        corridor up, as Sortie.run builds it on turning home), or the transit
        or lane set by transit_to and lane, or a search's grid
        (Sortie.grid_leg)."""
        c = self.c
        if act == ACT["descent"]:
            return c.corridor
        if act == ACT["search"]:
            return self.grid_leg
        if act == ACT["return"]:
            if self._return_leg is None:
                # Sortie.run's own list, from the same estimate (its first drive_to is this call).
                self._return_leg = [tuple(map(float, p)) for p in self._return_to_corridor()] +                     [tuple(map(float, p)) for p in self._corridor_home()]
            return self._return_leg
        return self._phase

    @staticmethod
    def _index_in(leg, gx, gy):
        for k, (x, y) in enumerate(leg if leg is not None else []):
            if abs(x - gx) < 1e-6 and abs(y - gy) < 1e-6:
                return k
        return None

    def _leg_ahead(self, gx, gy, act):
        """The waypoints of the current leg after (gx, gy) (_leg_list). [] when
        (gx, gy) is not on the leg (a search or drill drive)."""
        leg = self._leg_list(act)
        k = self._index_in(leg, gx, gy)
        return [] if k is None else [tuple(map(float, p)) for p in leg[k + 1:]]

    def transit_to(self, pts) -> bool:
        self._phase = [tuple(map(float, p)) for p in pts]
        try:
            return super().transit_to(pts)
        finally:
            self._phase = None

    def lane(self, ln) -> bool:
        (ax, ay), (bx, by) = ln["a"], ln["b"]
        if math.hypot(bx - self.ex, by - self.ey) < math.hypot(ax - self.ex, ay - self.ey):
            (ax, ay), (bx, by) = (bx, by), (ax, ay)        # Sortie.lane's own order
        self._phase = [(float(ax), float(ay)), (float(bx), float(by))]
        try:
            return super().lane(ln)
        finally:
            self._phase = None

    def _passed_by_survey(self, gx, gy, leg, start):
        """A half survey ends on the far side of its landmark, which can be
        past the waypoint it was driven toward (corridor and return waypoints
        are about 25 m apart; a lane ends 200 m on). A waypoint counts as
        reached, not driven back to, when the Scout has passed it on its own
        stretch of the leg: past it along the stretch from the waypoint before
        it (the leg's previous waypoint, else `start`, where this drive began).
        How far to the side does not count: the survey's half circle ends a
        crater's offset from the route, and driving sideways back to the
        waypoint covers none of the stretch the survey left. This holds for
        the waypoint driven toward and the later waypoints of the same leg; a
        waypoint of another leg (the next lane's start) is never passed.
        Only a waypoint that something after it brings the Scout back from
        can be passed: the next waypoint of its leg, or the next leg's route,
        planned from the Scout's estimate (the floor entry, a transit's or a
        lane's end). Never passed: the dock end of the return (Sortie.run
        homes on the dock from the route's end, _can_home), a search grid's
        points (each is read where it stands), and a goal on no leg (a find
        or a drill site: the work is done where the drive ends).
        Logged as waypoint_skipped, reason passed_by_fix."""
        k = self._index_in(leg, gx, gy)
        if k is None or (leg is self._return_leg and k == len(leg) - 1) or leg is self.grid_leg:
            return False
        px, py = leg[k - 1] if k else start
        ux, uy = gx - px, gy - py
        n = math.hypot(ux, uy)
        if n < 1e-6:
            return False
        ux, uy = ux / n, uy / n
        dx, dy = self.ex - gx, self.ey - gy
        if dx * ux + dy * uy > 0.0:
            self.event("waypoint_skipped", reason="passed_by_fix", goal=[rnd(gx, 2), rnd(gy, 2)])
            self.skipped += 1
            return True
        return False

    def _skip(self, why, gx, gy):
        """A waypoint given up unreached (off_ground, crater, hazard, blocked)."""
        self.event("waypoint_skipped", reason=why, goal=[rnd(gx, 2), rnd(gy, 2)])
        self.skipped += 1
        self.missed.append((float(gx), float(gy)))
        self._skip_why = why
        self._gave_up = (float(gx), float(gy))

    def _drive(self, gx, gy, act) -> bool:
        s, r = self.s, self.rover
        self.act = act
        if self._blocked(act):
            return False
        if math.hypot(gx - self.ex, gy - self.ey) < s.cam_arrive_m:
            return True
        self.goal_xy = (float(gx), float(gy))
        # Where the goal really is, as far as the Scout's own frame goes: off the fine ground?
        if not self.rig.inside(gx - self.errx, gy - self.erry):
            self._skip("off_ground", gx, gy)
            return True
        if self._in_mapped_crater(gx, gy):
            self._skip("crater", gx, gy)
            return True
        r.set_goal((gx, gy))
        best, since, rocked = math.hypot(gx - self.ex, gy - self.ey), 0, 0
        pp = r.pingpong_blocks
        while True:
            if self._blocked(act):
                return False
            dist = math.hypot(gx - self.ex, gy - self.ey)
            if dist < s.cam_arrive_m or (dist < BLOCKED_ARRIVE_M and r.goal_blocked()):
                return True
            if r.goal_on_crater():
                # The lidar has found a crater floor at the goal: a negative
                # obstacle (Rover's note on hazards), not driven to.
                self._skip("crater", gx, gy)
                return True
            td = self.time["drive"]
            self._step()
            nd = math.hypot(gx - self.ex, gy - self.ey)
            self.prog_m += max(0.0, dist - nd)
            self.prog_t += self.time["drive"] - td
            if self._fix_shift is not None:
                # A fix's survey moved the Scout during that step. Its steps
                # without progress keep counting (a fix falls due about every
                # cam_stuck_steps steps, so a reset would never let a blocked
                # waypoint be skipped); the best distance moves by what the
                # survey added to the distance to this goal.
                best += self._fix_shift
                self._fix_shift = None
            if nd < best - PROGRESS_M:
                best, since, rocked = nd, 0, 0
            else:
                since += 1
                rocked += r.pingpong_blocks - pp
            if r.pingpong_blocks > pp and r.goal_blocked():
                # The Scout drove back to where it was two moves ago (the
                # back-and-forth guard, Rover._note_move) and its own map puts
                # the goal on ground it may not enter: it is as close as it
                # can get. A route planned on the orbital map can put a
                # waypoint inside a crater too small for LOLA; the Scout's
                # lidar sees it on arrival.
                self._skip("hazard", gx, gy)
                return True
            pp = r.pingpong_blocks
            # No way to the goal: rocking between the same spots, a full turn
            # in place with no route, or cam_stuck_steps without progress.
            if since >= s.cam_stuck_steps or rocked >= s.cam_rocking_max or r.blind_turned_deg >= 360.0:
                r.blind_turned_deg = 0.0
                self._skip("blocked", gx, gy)
                return True

    def _in_mapped_crater(self, gx, gy):
        """The goal (believed frame) lies inside a crater of the Scout's map
        (Campaign.map_arr, mapped radius)."""
        c = self.c
        if c.map_tree is None or not len(c.map_arr):
            return False
        for k in c.map_tree.query_ball_point((gx, gy), r=float(c.map_arr[:, 2].max()) / 2):
            if math.hypot(gx - c.map_arr[k, 0], gy - c.map_arr[k, 1]) < c.map_arr[k, 2] / 2:
                return True
        return False

    def _stuck_watch(self, dt):
        """Record a "stuck" event, once per stay, when the Scout has driven
        STUCK_MIN_H (drive time) without leaving STUCK_RADIUS_M of where the
        stay began: the state _flat_reason labels at a flat battery, recorded
        when it happens. Changes nothing the Scout does."""
        a = self._stuck_at
        if a is None or math.hypot(self.tx - a[0], self.ty - a[1]) > STUCK_RADIUS_M:
            self._stuck_at, self._stuck_held_s, self._stuck_logged = (self.tx, self.ty, self.t), 0.0, False
            return
        self._stuck_held_s += dt
        if not self._stuck_logged and self._stuck_held_s >= STUCK_MIN_H * 3600.0:
            self._stuck_logged = True
            self.stuck_events += 1
            self.event("stuck", since_t=rnd(a[2], 1), held_h=rnd(self._stuck_held_s / 3600.0, 2),
                       radius_m=STUCK_RADIUS_M)

    def _odometry(self, d, dh):
        """sim/rover.py's odometer model with the world's drift_frac (a scale
        error) and Settings' per-step noise; the filter never sees these."""
        s, rg = self.s, self.rng_odo
        d_o = d * (1.0 + self.drift_true) + (rg.normal(0.0, s.odom_noise_frac * d) if d > 0 else 0.0)
        if self.rover.last_reverse:
            d_o = -d_o            # driven backwards: the wheels turned the other way (nav.predict)
        # With a star tracker (Settings.star_tracker, draft 4.6) the Scout's
        # heading is measured, not dead-reckoned (A24 sec. III-A, the filter's
        # pf_heading_walk_rad = 0), as the sampled engine already does
        # (Sortie._advance adds heading drift only without one). The camera
        # odometer added heading noise regardless, and the filter, which
        # takes heading as known, drifted 0.7 deg (median) to 3.2 deg from
        # the truth unseen (workflow-first3b/3c survey steps). The noise is
        # still drawn, so the odometer's random stream is unchanged.
        nh = rg.normal(0.0, s.odom_heading_noise_rad) if d > 0 else 0.0
        dh_o = dh + (0.0 if s.star_tracker else nh)
        self.rover.distance += d
        return d_o, dh_o

    def _step(self):
        s, r, rig = self.s, self.rover, self.rig
        tp = time.perf_counter()
        n_steep = len(r.steep_steps)
        n_rt, n_pp = r.retrace_steps, len(r.pingpong_cells)
        d, dh = r.follow()
        rig.t["planner"] += time.perf_counter() - tp
        # For the record (steps.npz retrace, pingpong): whether this move was a
        # retrace step (Rover._retrace_step, which ignores the map), and the
        # cells the back-and-forth guard closed on it (Rover._note_move), at the
        # row this move is logged as.
        self._row_retrace = r.retrace_steps > n_rt
        k_row = len(self.st["step"])
        self.st["pingpong"] += [[k_row, int(i), int(j)] for i, j in r.pingpong_cells[n_pp:]]
        if len(r.steep_steps) > n_steep:
            self._tally_steep(r.steep_steps[n_steep:])
        if d == 0.0 and dh != 0.0:
            self.point_turns += 1
        self.k += 1
        if PROGRESS_EVERY and rig.steps % PROGRESS_EVERY == 0:
            import psutil
            mem = psutil.Process().memory_info().rss / 1e9
            print(f"{self.sid} step {self.k} (run {rig.steps}): t {self.t / 3600:.2f} h, act {self.act}, "
                  f"err {math.hypot(self.errx, self.erry):.2f} m, bound {self.bound:.2f} m, "
                  f"{rig.s_per_step()}, rss {mem:.2f} GB", flush=True)
        self.err_prev = math.hypot(self.errx, self.erry)
        rims = self._sense_and_log(moved=True, odo=self._odometry(d, dh))
        dt = d / self.v if d > 0 else abs(dh) / math.radians(s.cam_turn_rate_deg_s)
        # 'scheduled' fixes (check()) fall due here, never inside one. 'preplanned'
        # fixes are planned with each leg (drive_to); 'straight' ones start here.
        self._after_move(d, dt, checks=self.fix_mode == "scheduled" and self._fix is None)
        self._stuck_watch(dt)
        if self.fix_mode == "straight" and not self.lost:
            self._straight_tick()
        self._pass_update(rims)

    def _tally_steep(self, steps):
        """Count steps onto ground truly over the limit (Rover._note_true_steep)
        by what the Scout knew there; for the unflagged ones, why the lidar's
        map missed it (HazardMemory.why_missed, the map as it stood when the
        Scout chose the step). Every unflagged step is also LOLA averaging:
        the orbital slope there was at or under the limit."""
        x = self.extra
        k = len(self.st["step"])   # the step this move is logged as (_sense_and_log follows)
        for px, py, tdeg, orb, flag in steps:
            why = flag
            if flag == "none":
                why = self.lid.memory.why_missed(px, py, getattr(self.lid, "slope_mode", "footprint"))
            self.st["steep"].append([k, px, py, tdeg, orb])
            self.st["steep_why"].append(STEEP_WHY.index(why))
            if flag == "none":
                x["steep_unflagged"] += 1
                x["steep_unflagged_by"][why] = x["steep_unflagged_by"].get(why, 0) + 1
                x["steep_unflagged_true_deg_max"] = rnd(max(x["steep_unflagged_true_deg_max"] or 0.0, tdeg), 2)
                self._orb_sum += orb
                x["steep_unflagged_lola_deg_mean"] = rnd(self._orb_sum / x["steep_unflagged"], 2)
            else:
                x["steep_flagged_by"][flag] = x["steep_flagged_by"].get(flag, 0) + 1

    def _sense_and_log(self, moved, odo=None):
        """Render at the true pose, find rims, scan, update the filter, label
        and log the step. Returns the step's rim labels for the pass logic."""
        s, r, rig = self.s, self.rover, self.rig
        from sim.vision import rover_to_world
        pose = tuple(float(v) for v in r.true)
        t0 = time.perf_counter()
        cam_ok = self.nav_ok      # a camera or lamp fault leaves the camera blind
        # GATE_*: drive frames with no true crater in view are not rendered; a
        # fix exposure always is.
        look = cam_ok and (self._fix_frame or rig.crater_in_view(pose))
        if cam_ok and (look or GATE_KEEP_STREAM):
            from sim.scene import FP_SIZE
            self.vis.rng.draw_ahead((FP_SIZE[1], FP_SIZE[0]))   # rims' depth noise, or the kept-stream draw
        if look:
            rig.scene.set_rover(CAM, pose)
            self.vis.set_pose(pose)   # the camera tilts with the body; vision levels with the known tilt
            img, depth = rig.scene.first_person(CAM)
            rig.frames["rendered"] += 1
        else:
            rig.frames["skipped_camera_off" if not cam_ok else "skipped_no_crater"] += 1
            # cam_ok: the block drawn ahead above keeps Vision's stream where it was.
        t1 = time.perf_counter()
        rims = self.vis.rims(img, depth) if look else np.zeros((0, 2))
        t2 = time.perf_counter()
        pts, rng_img = self.lid.scan(pose)
        hz, kinds = self.lid.hazards(pts)     # this scan's own verdicts, for the step record
        # The rover drives on the sortie's lidar map, every cell judged afresh as
        # data merges in (sim/lidar.py HazardMemory; GESTALT sec. 4 steps 2-3).
        mhz, mkinds, clear, mgrads = self.lid.judge(pts, pose, widen_m=r.slope.widen_m)
        r.add_hazards(mhz, mkinds, clear=clear, grads=mgrads)
        map_ij, map_v = self.lid.memory.take_changes()   # for the replay (steps.npz map_*)
        t3 = time.perf_counter()
        if look:
            del img, depth
        # The filter step (sim/nav.py ParticleNav.step, spelled out): predict,
        # pair each rim with a map crater at the filter's mean before the
        # update (sim/calibrate.py's false-match rule, Alg. 1 line 4), correct.
        # 'scheduled' (Settings.cam_fix_mode): only a fix frame (_observe)
        # updates, scored against that fix's landmark alone (A24 sec. III-E2:
        # only landmark craters are labelled); every rim point pairs with it.
        nav = r.nav
        if odo is not None:
            nav.predict(*odo, arc=True)     # a step is one arc (sim/rover.py Rover._arc_end)
        mu, _ = nav.belief()
        hd = float(nav.heading + nav._normalised() @ nav.th)
        fix = self._fix if self._fix_frame else None
        used = odo is not None and nav.fixes_on and len(rims) > 0 and (self.opportunistic or fix is not None)
        if len(rims):
            if fix is not None:
                lw = _to_world(rims, mu[0], mu[1], hd)
                cx, cy, d = fix["arr"][0]
                mrow = np.full(len(rims), fix["row"])
                mdist = np.abs(np.hypot(lw[:, 0] - cx, lw[:, 1] - cy) - d / 2)
            else:
                mrow, mdist = _edge_pair(self.c.map_tree, self.c.map_arr, _to_world(rims, mu[0], mu[1], hd))
        if used:
            if fix is not None:
                full = nav.craters
                nav.set_map(fix["arr"])
                try:
                    used = nav.correct(rims)
                finally:
                    nav.set_map(full)
            else:
                used = nav.correct(rims)      # False: A24's 20 m gate skipped the update (sim/nav.py)
        if odo is not None:
            est, r.sigma = nav.belief()
            r.estimate = np.asarray(est, dtype=np.float64)
        t4 = time.perf_counter()
        self._sync()
        est_h = float(nav.heading)
        if len(rims):
            # Source: the true crater whose edge lies within cam_match_tol_m of
            # the point placed at the true pose (none: a spurious edge). A
            # point is a false match unless its source is mapped and it pairs
            # with that crater's map row (sim/calibrate.py false_match_rate).
            tw = _to_world(rims, pose[0], pose[1], pose[2])
            trow = _edge_match(rig.true_tree, self.w.craters, tw, s.cam_match_tol_m)
            mt = self.map_true[mrow] if len(self.map_true) else np.full(len(rims), -1)
            wrong = ~((trow >= 0) & (mrow >= 0) & (mt == trow))
            if not used:
                wrong[:] = False          # the filter did not use them (start frame, camera off)
            matched = (mrow >= 0) & (mdist <= s.cam_match_tol_m)
            pw = _to_world(rims, self.ex, self.ey, est_h)   # sightings: the estimated frame after the update
            # The camera they were seen from, in the same frame: its xy offset
            # from the pose comes from the Scout's known tilt (Vision.axes).
            cam = _to_world(np.asarray(self.vis.axes["offset"], float).reshape(1, 2), self.ex, self.ey, est_h)[0]
        else:
            pw = np.zeros((0, 2))
            cam = np.array([self.ex, self.ey])
            mrow = trow = np.zeros(0, int)
            mdist = np.zeros(0)
            wrong = matched = np.zeros(0, bool)
        t5 = time.perf_counter()
        rig.t["render"] += t1 - t0
        rig.t["vision"] += t2 - t1
        rig.t["lidar"] += t3 - t2
        rig.t["filter"] += t4 - t3
        rig.t["labels"] += t5 - t4
        rig.steps += 1
        # ---- steps.npz rows
        w = nav._normalised()
        part = np.column_stack([nav.p[:, 0] - self.ex, nav.p[:, 1] - self.ey, w]).astype(np.float16)
        self.st["step"].append([self.t, pose[0], pose[1], pose[2], self.ex, self.ey, est_h, self.bound,
                                self.energy, self.act, self.goal_xy[0], self.goal_xy[1]])
        self.st["retrace"].append(int(self._row_retrace))
        self._row_retrace = False
        self.st["bound_stored"].append(self.bound_stored)
        self.st["particles"].append(part)
        self.st["rims"].append(np.asarray(rims, np.float16).reshape(-1, 2))
        self.st["rim_map"].append(rig.map_index(mrow))
        self.st["rim_map_m"].append(np.asarray(mdist, np.float16))
        self.st["rim_true"].append(rig.true_index(trow))
        self.st["rim_wrong"].append(wrong.astype(np.uint8))
        self.st_o["rim"].append(self.st_o["rim"][-1] + len(rims))
        ri = rng_img[::LIDAR_KEEP, ::LIDAR_KEEP]
        self.st["lidar"].append(np.where(np.isfinite(ri), np.clip(np.round(ri * 100), 1, 65535), 0).astype(np.uint16))
        self.st["haz"].append(np.asarray(hz, np.float16).reshape(-1, 2))
        self.st["haz_kind"].append(np.array([{"crater": 0, "slope": 1, "rock": 2}[k] for k in kinds], np.uint8))
        self.st_o["haz"].append(self.st_o["haz"][-1] + len(hz))
        self.st["map_ij"].append(map_ij)
        self.st["map_v"].append(map_v)
        self.st_o["map"].append(self.st_o["map"][-1] + len(map_v))
        plan = np.asarray(r.planned_route() if getattr(r, "local_plan", None) else [pose[:2]], np.float32)
        self.st["plan"].append(plan.reshape(-1, 2))
        self.st_o["plan"].append(self.st_o["plan"][-1] + len(plan))
        if used:
            paired = mrow >= 0
            self.n_rim_pts += int(paired.sum())          # paired rims: the false-match rate's denominator
            self.n_rim_unpaired += int((~paired).sum())  # no map crater in reach (an empty map)
            self.n_rim_wrong += int((wrong & paired).sum())
        self.n_rim_matched += int(matched.sum())
        return dict(pw=pw, cam=cam, mrow=mrow, trow=trow, wrong=wrong, matched=matched, used=bool(used))

    # ------------------------------------------------------------ passes
    def _pass_update(self, lab):
        n = len(lab["mrow"])
        if n:
            if self.pass_ is None:
                self.pass_ = dict(k0=self.k, err_before=self.err_prev, mrows=set(), trows=set(), pts=0,
                                  matched=0, wrong=[], free=[])
            p = self.pass_
            p["k1"] = self.k
            m = lab["matched"]
            p["mrows"].update(int(v) for v in lab["mrow"][m])
            p["trows"].update(int(v) for v in lab["trow"][lab["trow"] >= 0])
            p["pts"] += n
            p["matched"] += int(m.sum())
            for i in np.flatnonzero(lab["wrong"]):
                p["wrong"].append((int(lab["mrow"][i]), int(lab["trow"][i])))
            if (~m).any():
                f = lab["pw"][~m]
                p["free"].append(np.column_stack([f, np.broadcast_to(lab["cam"], f.shape)]))   # [x, y, cam x, cam y]
            self.gap = 0
            if p["k1"] - p["k0"] + 1 >= self.s.cam_pass_max_steps:
                self._end_pass()
        elif self.pass_ is not None:
            self.gap += 1
            if self.gap >= self.s.cam_pass_gap_steps:
                self._end_pass()

    def _before_dock(self):
        if self.pass_ is not None:
            self._end_pass()

    def _can_home(self, d_home):
        """A camera Scout skips return waypoints it cannot reach, so the end
        of its route is not the dock. It finds the dock (lit) when the dock lies inside the area it believes
        it is in, widened by what its lamp-lit camera sees."""
        return d_home <= self.bound + DOCK_SIGHT_M

    def _flat_reason(self):
        """"stuck" when the battery ran flat with the Scout held within
        STUCK_RADIUS_M of where it died for at least STUCK_MIN_H, else
        "battery". stuck_h: hours since it was last farther than that. The
        Scout's true positions decide it; this labels the loss and changes
        nothing the Scout does."""
        st = np.asarray(self.st["step"], float)
        if len(st) == 0:
            return {"reason": "battery"}
        far = np.hypot(st[:, 1] - st[-1, 1], st[:, 2] - st[-1, 2]) > STUCK_RADIUS_M
        t_left = st[np.nonzero(far)[0][-1] + 1, 0] if far.any() else self.t_launch
        held_h = (self.t - t_left) / 3600.0
        if held_h >= STUCK_MIN_H:
            return {"reason": "stuck", "stuck_h": rnd(held_h, 2)}
        return {"reason": "battery"}

    def _end_pass(self):
        p, self.pass_, self.gap = self.pass_, None, 0
        if not self.opportunistic:
            # Scheduled fixes: a pass corrects nothing and is no check; its
            # unmatched rims still feed map refinement (draft 4.3).
            if p["free"]:
                self._sightings(np.concatenate(p["free"]))
            return
        matched = len(p["mrows"])
        fixed = matched >= 1
        wrong = fixed and len(p["wrong"]) > 0.5 * p["pts"]
        cause = self._wrong_cause(p["wrong"]) if wrong else None
        self.n_checks += 1
        if fixed:
            self.b_fix, self.d_fix = stored_e_fix(self.s), 0.0   # draft 4.2 e(d) restarts at e_fix
            self.n_fixes += 1
            self.n_wrong += int(wrong)
        self.event("check", est=[rnd(self.ex, 2), rnd(self.ey, 2)], bound95=rnd(self.bound, 2),
                   wrong_match=bool(wrong), wrong_match_cause=cause, craters_detected=len(p["trows"]),
                   matched=matched, fixed=bool(fixed), reason="camera", points=p["pts"],
                   wrong_points=len(p["wrong"]), steps=[p["k0"], p["k1"]],
                   true_err_before_m=rnd(p["err_before"], 3), true_err_m=rnd(math.hypot(self.errx, self.erry), 3))
        if fixed:
            self.anchor = f"{self.sid}#{self.n_fixes}"
        if p["free"]:
            self._sightings(np.concatenate(p["free"]))

    def _sightings(self, pts):
        """Unmatched rim arcs -> circle fits -> sighting events (estimated frame).
        pts: (N, 4) [x, y, camera x, camera y] (_pass_update)."""
        s = self.s
        for cx, cy, d, rms, n, d_sigma in sighting_fits(pts, s):
            # Measurement part: crossing.make_sighting's model, assumed. It
            # scales with the diameter only and ignores the range the arc was
            # seen from. The fit's own covariance is not used: d_sigma reads
            # 5 to 7 times too small on the recorded rims.
            meas95 = R95_2D * math.hypot(s.rim_pos_noise_m, 0.5 * s.rim_size_err_frac * d)
            # Navigation part: the stored bound, draft 4.2's e(d), as readings
            # and finds store (the filter's own bound runs low under false matches).
            ev = self.event("sighting", est=[rnd(cx, 2), rnd(cy, 2)], d_est=rnd(d, 2),
                            bound95=rnd(math.hypot(self.bound_stored, meas95), 2), anchor=self.anchor,
                            points=n, fit_rms_m=rnd(rms, 3), d_sigma_m=rnd(d_sigma, 3))
            self.sightings.append(ev)

    # ------------------------------------------------------------ output
    def steps_arrays(self):
        sid = self.sid
        st, o = self.st, self.st_o

        def cat(key, dtype, cols):
            return np.concatenate(st[key]).astype(dtype) if st[key] else np.zeros((0,) + cols, dtype)
        return {
            f"{sid}.step": np.asarray(st["step"], np.float32).reshape(-1, 12),
            f"{sid}.bound_stored": np.asarray(st["bound_stored"], np.float32),
            f"{sid}.particles": np.stack(st["particles"]).astype(np.float16),
            f"{sid}.rim_o": np.asarray(o["rim"], np.int32),
            f"{sid}.rims": cat("rims", np.float16, (2,)),
            f"{sid}.rim_map": cat("rim_map", np.int32, ()),
            f"{sid}.rim_map_m": cat("rim_map_m", np.float16, ()),
            f"{sid}.rim_true": cat("rim_true", np.int32, ()),
            f"{sid}.rim_wrong": cat("rim_wrong", np.uint8, ()),
            f"{sid}.lidar": np.stack(st["lidar"]),
            f"{sid}.haz_o": np.asarray(o["haz"], np.int32),
            f"{sid}.haz": cat("haz", np.float16, (2,)),
            f"{sid}.haz_kind": cat("haz_kind", np.uint8, ()),
            f"{sid}.plan_o": np.asarray(o["plan"], np.int32),
            f"{sid}.plan": cat("plan", np.float32, (2,)),
            f"{sid}.map_o": np.asarray(o["map"], np.int32),
            f"{sid}.map_ij": cat("map_ij", np.int32, (2,)),
            f"{sid}.map_v": cat("map_v", np.uint8, ()),
            f"{sid}.steep": np.asarray(st["steep"], np.float32).reshape(-1, 5),
            f"{sid}.steep_why": np.asarray(st["steep_why"], np.uint8),
            f"{sid}.retrace": np.asarray(st["retrace"], np.uint8),
            f"{sid}.pingpong": np.asarray(st["pingpong"], np.int32).reshape(-1, 3),
            "map_cell_m": np.float32(self.lid.memory.c),
        }

    def release(self):
        """Keep the arrays, drop the per-sortie hazard grids and sensors."""
        self.arrays = self.steps_arrays()
        self.st = None
        r = self.rover
        r.haz_fine = r.haz_steep = r.haz_crater = None
        self.vis = self.lid = None
