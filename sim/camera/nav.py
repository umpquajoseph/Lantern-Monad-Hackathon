"""CameraNav: the camera fix behind the navigation interface of docs/handoffs.md.

Every image is rendered at the TRUE pose (render.py), run through ShadowNav's
stereo (stereo.py) and rim detection (rims.py). A fix image then updates
ShadowNav's particle filter (pf.py) against the mapped craters in view of the
believed pose; a drive frame does not. Both log sightings (sightings.py):
rims that lie near no mapped rim.

The Scout knows its heading and attitude exactly (docs/spec.md step 3), so
rims are placed in the level rover frame from the true attitude; only the
position is believed.
"""
from __future__ import annotations

import time

import numpy as np
from scipy.spatial import cKDTree

from sim.camera import aim, draw, rims as rims_mod
from sim.camera.geometry import Intrinsics, camera_to_rover, rig, rover_to_world_xy
from sim.camera.pf import ParticleFilter, arc_distance, front_arcs
from sim.camera.render import Renderer
from sim.camera.sightings import sighting
from sim.camera.stereo import Stereo
from sim.settings import CameraModel, Settings, WorldRanges
from sim.orbital_map import landmark_r95_m, landmark_sigma_m, with_map_err
from sim.terrain_display import build_for_ground

class CameraNav:
    def __init__(self, ground, settings: Settings, rng: np.random.Generator, cm: CameraModel | None = None,
                 renderer: Renderer | None = None):
        self.g, self.s, self.rng = ground, settings, rng
        self.cm = cm or CameraModel()
        self.K = Intrinsics.make(self.s, self.cm)
        self.R = renderer or Renderer(ground, build_for_ground(ground.path), self.s, self.cm)
        self.st = Stereo(self.K, self.s, self.cm)
        self.pf = ParticleFilter(self.cm.n_particles, self.cm.neff_thresh, self.cm.q_eps, self.s.drift_frac, rng,
                                 self.cm.filter_recovery, self.cm.amcl_alpha_slow, self.cm.amcl_alpha_fast,
                                 step_noise=self.s.filter_spread == "matched")
        self.scored = None          # map row of the landmark last scored
        self.map = np.zeros((0, 3))
        self._tree = None
        # 95% radius of the mapped landmark's own error; it joins the bound once a fix has tied the belief
        # to a mapped landmark
        self.ranges = with_map_err(settings)
        self.map_r95 = landmark_r95_m(self.ranges)
        self.tied = False
        self.last: dict = {}
        # sizes a sighting may report: the craters a world holds (WorldRanges.crater_d_m, A24 sec. V-B), all of
        # which the orbital map can miss (below its orbital_map_min_d_m cut, or above it with missing_share_large)
        self._sight_d = WorldRanges().crater_d_m

    # ------------------------------------------------------------------ interface
    def start(self, est_xy, sigma_m, crater_map):
        self.map = np.asarray(crater_map, float).reshape(-1, 3)
        self._tree = cKDTree(self.map[:, :2]) if len(self.map) else None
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
        return float(np.hypot(r, self.map_r95)) if self.tied else float(r)

    def fix_image(self, pose_true, landmark: int | None = None, seen=None) -> dict:
        """One fix exposure. With landmark (a crater_map row), only that crater's front arc is scored:
        A24 sec. III-E2 labels only the planned landmark craters and ignores others along the way.
        The update still runs only if the landmark passes in_view's 20 m gate.

        With Settings.fix_follow other than "belief" the landmark is looked for in the picture: near seen, its
        centre in the believed frame as followed so far, or near its mapped place if it has not been found yet.
        The result's "seen" is its centre after the update, or None if this image does not show it. With
        Settings.fix_rims "seen" only its own rim pieces are scored, and an image that does not show it
        corrects nothing."""
        t0 = time.perf_counter()
        fr = self._perceive(pose_true)
        rs, hdg = fr["rims"], float(pose_true[2])
        if self.s.filter_spread == "matched" and landmark is not None and int(landmark) != self.scored:
            self.pf.b += self.rng.normal(0.0, landmark_sigma_m(self.ranges), self.pf.b.shape)
            self.scored = int(landmark)
        prior = self.pf.mean()
        view = self.in_view(prior, hdg)
        if landmark is not None:
            view = view[view == int(landmark)]
        used, matched, upd, hit = False, [], None, None
        pts = rs.rover[:, :2]
        if self.s.fix_follow != "belief" and landmark is not None:
            hit = (self._find([(fr, hdg)], int(landmark), self.map[int(landmark), :2], self._sigma_seek())
                   if seen is None else self._find([(fr, hdg)], int(landmark), seen, self.s.fix_track_sigma_m))
            if hit is not None:             # the landmark is in the picture whatever bearing the belief gives it
                c = self.map[int(landmark)]
                near = np.hypot(*(c[:2] - prior)) - c[2] / 2 <= self.cm.gate_m
                view = np.array([int(landmark)] if near else [], int)
            if self.s.fix_rims == "seen":
                pts = pts[np.isin(rs.comp, np.flatnonzero(hit["ties"]))] if hit is not None else pts[:0]
        if len(pts) and len(view):
            arcs = front_arcs(self.map[view], hdg)
            upd = self.pf.update(pts, hdg, arcs)
            used = self.tied = True
            post = rover_to_world_xy(pts, self.pf.mean(), hdg)
            _, k = arc_distance(post, arcs)
            matched = sorted({int(view[i]) for i in np.unique(k)})
        sights = self._sightings(fr, hdg)
        self.last = dict(fr, prior=prior, view=view, update=upd, used=used)
        return dict(rims=int(rs.n), used=used, matched=matched, sightings=sights,
                    seen=None if hit is None else hit["c"] + self.pf.mean() - prior,
                    thumb=draw.thumb(fr["enh"], rs.uv), seconds=time.perf_counter() - t0)

    def sighting_image(self, pose_true) -> dict:
        t0 = time.perf_counter()
        fr = self._perceive(pose_true)
        sights = self._sightings(fr, float(pose_true[2]))
        self.last = dict(fr, prior=self.pf.mean(), view=None, update=None, used=False)
        return dict(rims=int(fr["rims"].n), sightings=sights, thumb=draw.thumb(fr["enh"], fr["rims"].uv),
                    seconds=time.perf_counter() - t0)

    def seek(self, pose_true, landmark: int):
        """Settings.fix_follow: turned in place at the start of a fix, one frame toward the mapped landmark and
        one fix_pan_deg either side. Returns the landmark's centre in the believed frame, or None if no
        frame shows it. It is expected at its mapped place, to within the belief's spread and the map's
        own error."""
        x, y, h = (float(v) for v in pose_true)
        fr = [(self._perceive((x, y, h + d)), h + d) for d in np.radians([0.0, -self.s.fix_pan_deg, self.s.fix_pan_deg])]
        hit = self._find(fr, int(landmark), self.map[int(landmark), :2], self._sigma_seek())
        return None if hit is None else hit["c"]

    # ------------------------------------------------------------------ parts
    def _sigma_seek(self) -> float:
        """1-sigma per axis of a mapped landmark's place as seen from the belief: its spread and the map's error."""
        return float(np.sqrt(np.trace(self.pf.cov()) / 2 + landmark_sigma_m(self.ranges) ** 2))

    def _find(self, frames, landmark, c0, sigma):
        """aim.find over the rim pieces of frames [(perceived, heading)] from the believed position."""
        m = self.pf.mean()
        pieces = []
        for fr, h in frames:
            rs = fr["rims"]
            w = rover_to_world_xy(rs.rover[:, :2], m, h) if rs.n else np.zeros((0, 2))
            pieces += [w[rs.comp == k] for k in range(rs.n_comp)]
        w = self.ranges
        return aim.find(pieces, m, np.asarray(c0, float), float(self.map[landmark, 2]) / 2, sigma,
                        w.orbital_diam_err_px * w.orbital_dem_px_m / 2)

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

    def _sightings(self, fr: dict, heading: float) -> list:
        rs = fr["rims"]
        if rs.n == 0:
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
