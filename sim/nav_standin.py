"""A stand-in for the camera fix, for building the sortie and the harness.

NEVER used for a number in the paper. It meets the interface in
docs/handoffs.md without rendering anything:

- belief: a mean and a 95th-percentile radius that grows by drift_frac per
  metre driven (draft 4.1's linear model);
- a fix image corrects the belief when some mapped crater's true counterpart
  lies in the camera's view: the new mean is the true position, moved by that
  landmark's own map error (its centre's offset, and its radius error along
  the line from the crater to the Scout), plus Gaussian error whose
  95th-percentile radius is ShadowNav's best traverse, 2.8 m (draft Table 1).
  The bound after it is that 2.8 m and the map's landmark_r95_m in
  quadrature, as CameraNav reports it. No false matches;
- a sighting is every true crater in view that the map lacks, placed by the
  belief with an assumed 0.5 m centre and 10% diameter error.
"""
from __future__ import annotations

import math
import time

import numpy as np

from sim.orbital_map import landmark_r95_m, with_map_err
from sim.settings import CameraModel

R95_FIX_M = 2.8            # draft Table 1, traverse 3: 95th percentile after a fix
RAYLEIGH_95 = math.sqrt(-2 * math.log(0.05))   # r95 = sigma * 2.448 for a 2D Gaussian
VIEW_MIN_M = 4.0           # assumed: nearest rim in view below the 1.6 m mast


class StandinNav:
    def __init__(self, ground, settings, rng):
        self.g = ground
        self.s = settings
        self.rng = rng
        self.half_fov = math.radians(settings.hfov_deg) / 2
        self.map_r95 = landmark_r95_m(with_map_err(settings))
        self.view_max_m = CameraModel().gate_m    # farthest rim "seen": CameraNav's gate (A24 sec. III-E2)

    def start(self, est_xy, sigma_m, crater_map):
        self.mean = np.array(est_xy, np.float64)
        self.r95 = sigma_m * RAYLEIGH_95
        self.map = np.asarray(crater_map, np.float64)
        # the true crater each map row stands for (World.crater_map_truth), as a ground crater index
        tc = self.g.craters
        self.map_truth = np.full(len(self.map), -1)
        for k, (x, y, d) in enumerate(self.map_truth_xy[:len(self.map)]):
            dd = np.hypot(tc[:, 0] - x, tc[:, 1] - y)
            j = int(np.argmin(dd)) if len(dd) else -1
            if j >= 0 and dd[j] < 1e-3:
                self.map_truth[k] = j
        self.truth_mapped = np.zeros(len(tc), bool)
        self.truth_mapped[self.map_truth[self.map_truth >= 0]] = True

    def move(self, dx, dy):
        self.mean += (dx, dy)
        self.r95 += self.s.drift_frac * math.hypot(dx, dy)

    def _in_view(self, pose):
        x, y, h = pose
        tc = self.g.craters
        dx, dy = tc[:, 0] - x, tc[:, 1] - y
        rim = np.hypot(dx, dy) - tc[:, 2] / 2        # distance to the near rim
        a = (np.arctan2(dy, dx) - h + math.pi) % (2 * math.pi) - math.pi
        return np.flatnonzero((rim >= VIEW_MIN_M) & (rim <= self.view_max_m) & (np.abs(a) <= self.half_fov)
                              & (tc[:, 2] >= self.s.fix_crater_d_m[0]))

    def _sightings(self, pose, seen):
        err = self.mean - np.array(pose[:2])
        out = []
        for j in seen:
            if self.truth_mapped[j]:
                continue
            x, y, d = self.g.craters[j]
            out.append({"x": float(x + err[0] + self.rng.normal(0, 0.5)), "y": float(y + err[1] + self.rng.normal(0, 0.5)),
                        "d": float(d * (1 + self.rng.normal(0, 0.1))), "sigma_xy": 0.5, "sigma_d": 0.1 * float(d),
                        "n_points": 0})
        return out

    def fix_image(self, pose_true, landmark=None):
        t0 = time.perf_counter()
        seen = self._in_view(pose_true)
        mapped = [int(k) for k in np.flatnonzero(np.isin(self.map_truth, seen))]
        used = bool(mapped)
        sightings = self._sightings(pose_true, seen)
        if used:
            k = int(landmark) if landmark is not None and int(landmark) in mapped else min(
                mapped, key=lambda m: math.hypot(*(self.map_truth_xy[m][:2] - np.asarray(pose_true[:2]))))
            tx, ty, td = self.map_truth_xy[k]
            u = np.array(pose_true[:2], np.float64) - (tx, ty)
            u /= max(float(np.hypot(*u)), 1e-9)
            map_err = self.map[k, :2] - (tx, ty) + (self.map[k, 2] - td) / 2 * u
            sig = R95_FIX_M / RAYLEIGH_95
            self.mean = np.array(pose_true[:2], np.float64) + map_err + self.rng.normal(0, sig, 2)
            self.r95 = math.hypot(R95_FIX_M, self.map_r95)
        return {"rims": int(len(seen)), "used": used, "matched": mapped, "sightings": sightings,
                "thumb": None, "seconds": time.perf_counter() - t0}

    def sighting_image(self, pose_true):
        t0 = time.perf_counter()
        seen = self._in_view(pose_true)
        return {"rims": int(len(seen)), "sightings": self._sightings(pose_true, seen), "thumb": None,
                "seconds": time.perf_counter() - t0}

    def estimate(self):
        return float(self.mean[0]), float(self.mean[1]), float(self.r95)
