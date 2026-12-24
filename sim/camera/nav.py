"""CameraNav: the camera fix behind the navigation interface of docs/handoffs.md.

Every image is rendered at the TRUE pose (render.py), run through ShadowNav's
stereo (stereo.py) and rim detection (rims.py). A fix image then updates
ShadowNav's particle filter (pf.py) against the mapped craters in view of the
believed pose; a drive frame does not. With fix_scoring "all_craters" both
kinds of frame are scored against every mapped crater near them
(joint.py). Both log sightings (sightings.py):
rims that lie near no mapped rim.

The Scout knows its heading and attitude exactly (docs/spec.md step 3), so
rims are placed in the level rover frame from the true attitude; only the
position is believed.
"""
from __future__ import annotations

import time
from dataclasses import replace

import numpy as np
from scipy.spatial import cKDTree

from sim.camera import draw, rims as rims_mod
from sim.camera.geometry import Intrinsics, camera_to_rover, rig, rover_to_world_xy
from sim.camera.joint import JointFilter
from sim.camera.pf import ParticleFilter, arc_distance, front_arcs
from sim.camera.render import Renderer
from sim.camera.sightings import sighting
from sim.camera.stereo import Stereo
from sim.settings import CameraModel, Settings, WorldRanges
from sim.orbital_map import landmark_r95_m, map_sigmas_m, with_map_err
from sim.terrain_display import build_for_ground

class CameraNav:
    def __init__(self, ground, settings: Settings, rng: np.random.Generator, cm: CameraModel | None = None,
                 renderer: Renderer | None = None):
        self.g, self.s, self.rng = ground, settings, rng
        self.cm = cm or CameraModel()
        self.K = Intrinsics.make(self.s, self.cm)
        self.R = renderer or Renderer(ground, build_for_ground(ground.path), self.s, self.cm)
        self.st = Stereo(self.K, self.s, self.cm)
        if self.s.fix_scoring:
            self.cm = replace(self.cm, fix_scoring=self.s.fix_scoring)
        self.cm = replace(self.cm, joint_fit_settled=self.s.joint_fit_settled)
        self.joint = self.cm.fix_scoring == "all_craters"
        if self.joint:
            self.pf = JointFilter(self.s.drift_frac, *map_sigmas_m(with_map_err(settings)), self.cm)
        elif self.cm.fix_scoring == "landmark":
            self.pf = ParticleFilter(self.cm.n_particles, self.cm.neff_thresh, self.cm.q_eps, self.s.drift_frac, rng,
                                     self.cm.filter_recovery, self.cm.amcl_alpha_slow, self.cm.amcl_alpha_fast)
        else:
            raise ValueError(self.cm.fix_scoring)
        if self.s.fix_wide_deg > 0 and not self.joint:
            raise ValueError("fix_wide_deg needs fix_scoring all_craters: the side frames do not show the landmark")
        if self.s.sighting_source not in ("frame", "filter"):
            raise ValueError(self.s.sighting_source)
        if self.s.sighting_source == "filter" and not self.joint:
            raise ValueError("sighting_source filter needs fix_scoring all_craters")
        self.lidar = None
        if self.s.lidar_nav:
            if not self.joint:
                raise ValueError("lidar_nav needs fix_scoring all_craters")
            from sim.camera.lidar_rims import LidarRims
            self.lidar = LidarRims(ground, build_for_ground(ground.path), self.s, self.cm)
        self.map = np.zeros((0, 3))
        self._tree = None
        # 95% radius of the mapped landmark's own error; it joins the bound once a fix has tied the belief
        # to a mapped landmark
        self.map_r95 = landmark_r95_m(with_map_err(settings))
        self.tied = False
        self.last: dict = {}
        # sizes a sighting may report: the craters a world holds (WorldRanges.crater_d_m, A24 sec. V-B), all of
        # which the orbital map can miss (below its orbital_map_min_d_m cut, or above it with missing_share_large)
        self._sight_d = WorldRanges().crater_d_m

    # ------------------------------------------------------------------ interface
    def start(self, est_xy, sigma_m, crater_map):
        self.map = np.asarray(crater_map, float).reshape(-1, 3)
        self._tree = cKDTree(self.map[:, :2]) if len(self.map) else None
        if self.joint:
            self.pf.set_map(self.map)
        self.pf.start(est_xy, float(sigma_m))
        self.tied = False

    def move(self, dx, dy):
        self.pf.move(float(dx), float(dy))

    def estimate(self):
        """Believed (x, y) and the 95% bound: the filter's own, and after a fix also the mapped
        landmark's error (map_r95), in quadrature. The filter places the Scout against the mapped arc,
        so its spread cannot hold the map's error."""
        m = self.pf.mean()
        return float(m[0]), float(m[1]), self.bound()

    def bound(self) -> float:
        r = self.pf.r95()
        if self.joint:
            return float(r)         # each crater's map error is already in the state
        return float(np.hypot(r, self.map_r95)) if self.tied else float(r)

    def fix_image(self, pose_true, landmark: int | None = None) -> dict:
        """One fix exposure. With landmark (a crater_map row), only that crater's front arc is scored:
        A24 sec. III-E2 labels only the planned landmark craters and ignores others along the way.
        The update still runs only if the landmark passes in_view's 20 m gate."""
        t0 = time.perf_counter()
        if self.joint:
            return self._score_wide(pose_true)
        fr = self._perceive(pose_true)
        rs, hdg = fr["rims"], float(pose_true[2])
        prior = self.pf.mean()
        view = self.in_view(prior, hdg)
        if landmark is not None:
            view = view[view == int(landmark)]
        used, matched, upd = False, [], None
        if rs.n and len(view):
            arcs = front_arcs(self.map[view], hdg)
            upd = self.pf.update(rs.rover[:, :2], hdg, arcs)
            used = self.tied = True
            post = rover_to_world_xy(rs.rover[:, :2], self.pf.mean(), hdg)
            _, k = arc_distance(post, arcs)
            matched = sorted({int(view[i]) for i in np.unique(k)})
        sights = self._sightings(fr, hdg)
        self.last = dict(fr, prior=prior, view=view, update=upd, used=used)
        return dict(rims=int(rs.n), used=used, matched=matched, sightings=sights,
                    thumb=draw.thumb(fr["enh"], rs.uv), seconds=time.perf_counter() - t0)

    def _score_wide(self, pose_true) -> dict:
        """A fix image with every crater scored and, with Settings.fix_wide_deg above 0, one more frame turned that
        far to each side from the same spot. The result is the forward frame's, with the matches, pieces and
        sightings of all three."""
        res = self._score_all(pose_true)
        last = self.last
        if self.lidar is not None:
            self._add(res, self.lidar_scan(pose_true))
        x, y, h = (float(v) for v in pose_true)
        for d in ((-self.s.fix_wide_deg, self.s.fix_wide_deg) if self.s.fix_wide_deg > 0 else ()):
            self._add(res, self._score_all((x, y, h + np.radians(d))))
        self.last = last
        return res

    @staticmethod
    def _add(res, r):
        res["used"] = res["used"] or r["used"]
        res["matched"] = sorted({*res["matched"], *r["matched"]})
        for k in ("pieces", "seconds", "filter_s", "sightings"):
            res[k] = res[k] + r[k]

    def lidar_scan(self, pose_true) -> dict:
        """Settings.lidar_nav: one lidar scan, its rims scored against every mapped crater near the belief."""
        t0 = time.perf_counter()
        pts, comp, feats = self.lidar.detect(pose_true, self.rng)
        t1 = time.perf_counter()
        upd = self.pf.update_pieces(self.pf.lidar_pieces(pts, comp, feats), float(pose_true[2]))
        used = bool(upd["matched"])
        self.tied = self.tied or used
        return dict(rims=len(pts), used=used, matched=upd["matched"], pieces=upd["pieces"], sightings=[],
                    seconds=time.perf_counter() - t0, filter_s=time.perf_counter() - t1)

    def _score_all(self, pose_true, landmark=None) -> dict:
        """One frame scored against every mapped crater near it (sim/camera/joint.py). `used` is true when a rim
        piece was matched to a mapped crater, for a fix image to its landmark or any other."""
        t0 = time.perf_counter()
        fr = self._perceive(pose_true)
        rs, hdg = fr["rims"], float(pose_true[2])
        prior = self.pf.mean()
        t1 = time.perf_counter()
        upd = self.pf.update_all(rs.rover[:, :2], rs.comp, hdg) if rs.n else dict(pieces=0, hypotheses=0, matched=[])
        t2 = time.perf_counter()
        used = bool(upd["matched"])
        self.tied = self.tied or used
        self.last = dict(fr, prior=prior, view=np.array(upd["matched"], int), update=upd, used=used)
        return dict(rims=int(rs.n), used=used, matched=upd["matched"], pieces=upd["pieces"],
                    sightings=self._sightings(fr, hdg), thumb=draw.thumb(fr["enh"], rs.uv),
                    seconds=time.perf_counter() - t0, filter_s=t2 - t1)

    def sighting_image(self, pose_true) -> dict:
        if self.joint:
            res = self._score_all(pose_true)        # every frame of the drive corrects the belief
            if self.lidar is not None:
                self._add(res, self.lidar_scan(pose_true))
            return res
        t0 = time.perf_counter()
        fr = self._perceive(pose_true)
        sights = self._sightings(fr, float(pose_true[2]))
        self.last = dict(fr, prior=self.pf.mean(), view=None, update=None, used=False)
        return dict(rims=int(fr["rims"].n), sightings=sights, thumb=draw.thumb(fr["enh"], fr["rims"].uv),
                    seconds=time.perf_counter() - t0)

    # ------------------------------------------------------------------ parts
    def _perceive(self, pose_true) -> dict:
        t = [time.perf_counter()]
        rg = rig(self.g, pose_true, self.s, self.cm)
        L, Rr, _ = self.R.render(rg, self.K, self.rng, ss=self.cm.supersample)
        t.append(time.perf_counter())
        le, disp, rng_m, cut = self.st.run(L, Rr)
        t.append(time.perf_counter())
        rs = rims_mod.detect(disp, rng_m, self.K, rg, self.s, self.cm)
        t.append(time.perf_counter())
        return dict(rig=rg, left=L, enh=le, disp=disp, range=rng_m, rims=rs,
                    t_render=t[1] - t[0], t_stereo=t[2] - t[1], t_rims=t[3] - t[2])

    def in_view(self, xy, heading) -> np.ndarray:
        """Map rows whose rim is within gate_m of the believed position (A24 sec. III-E2) and inside the
        horizontal field of view."""
        if self._tree is None:
            return np.zeros(0, int)
        dmax = float(self.map[:, 2].max()) / 2 if len(self.map) else 0.0
        cand = np.array(self._tree.query_ball_point(xy, self.cm.gate_m + dmax), int)
        if len(cand) == 0:
            return cand
        c = self.map[cand]
        v = c[:, :2] - np.asarray(xy)
        dist = np.hypot(v[:, 0], v[:, 1])
        r = c[:, 2] / 2
        bearing = np.abs((np.arctan2(v[:, 1], v[:, 0]) - heading + np.pi) % (2 * np.pi) - np.pi)
        half = np.radians(self.s.hfov_deg) / 2 + np.arcsin(np.clip(r / np.maximum(dist, 1e-6), 0, 1))
        ok = (dist - r <= self.cm.gate_m) & (dist > r) & (bearing <= half)
        return cand[ok]

    def drive_sightings(self) -> list:
        """Settings.sighting_source filter: the unmapped craters the joint filter placed over the drive whose
        centre is known to within Settings.sighting_tol_m at 95% (2.45 sigma, a 2D Gaussian), the test
        sightings.py puts on a single frame's fit, and whose size the camera detects. With Settings.corroborate the
        limit is corroborate_report_m, for craters matched in corroborate_looks rim pieces or more."""
        if self.s.sighting_source != "filter":
            return []
        lo, hi = self._sight_d
        tol, looks = ((self.s.corroborate_report_m, self.s.corroborate_looks) if self.s.corroborate
                      else (self.s.sighting_tol_m, 0))
        return [u for u in self.pf.unmapped() if 2.45 * u["sigma_xy"] <= tol and u["looks"] >= looks and lo <= u["d"] <= hi]

    def _sightings(self, fr: dict, heading: float) -> list:
        rs = fr["rims"]
        if rs.n == 0 or self.s.sighting_source != "frame":
            return []
        mean = self.pf.mean()
        r95 = self.bound()
        pts = rover_to_world_xy(rs.rover[:, :2], mean, heading)
        tol = max(self.cm.sight_match_m, r95)
        near = self.map[self._tree.query_ball_point(mean, 80.0)] if self._tree is not None else np.zeros((0, 3))
        # the left camera's position, the rays' origin, in the believed world frame
        cam_xy = rover_to_world_xy(camera_to_rover(fr["rig"], np.zeros((1, 3)))[:, :2], mean, heading)[0]
        out = []
        for c in range(rs.n_comp):
            sel = rs.comp == c
            if sel.sum() < self.cm.sight_min_px:
                continue
            p = pts[sel]
            if len(near):
                d = np.abs(np.hypot(p[:, None, 0] - near[None, :, 0], p[:, None, 1] - near[None, :, 1])
                           - near[None, :, 2] / 2).min(1)
                if np.median(d) <= tol:
                    continue
            sg = sighting(p, cam_xy, r95 / 2.45, self._sight_d, self.cm.sgbm_block, self.s.sighting_tol_m,
                          self.cm.range_rms_m, self.cm.range_shared_rms_m)
            if sg is not None:
                out.append(sg)
        return out
