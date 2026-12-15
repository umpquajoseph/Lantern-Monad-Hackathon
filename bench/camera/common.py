"""Shared pieces of the camera benches: the development ground, its crater map,
one-frame perception, and A24's detection metrics.

Run every bench from the repo root, e.g. `python bench/camera/frames.py`.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sim.camera import rims as rims_mod  # noqa: E402
from sim.camera.geometry import Intrinsics, rig, rover_to_world_xy  # noqa: E402
from sim.camera.render import Renderer  # noqa: E402
from sim.camera.stereo import Stereo  # noqa: E402
from sim.ground import Ground  # noqa: E402
from sim.settings import CameraModel, Settings  # noqa: E402
from sim.terrain_display import build_for_ground  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
DEV = "dev-s89_134e-w00001"
DEV_SITE, DEV_SEED = "s89_134e", 1


@lru_cache(None)
def dev_ground() -> Ground:
    return Ground.load(DEV)


@lru_cache(None)
def dev_map():
    """(map (M, 3), truth row of each map row (M,)) for the dev ground: the world's starting map
    (sim/terrain.py campaign_world) restricted to the ground's craters."""
    from scipy.spatial import cKDTree
    from sim.terrain import campaign_world
    g = dev_ground()
    w = campaign_world(DEV_SITE, DEV_SEED)
    _, gi = cKDTree(g.craters[:, :2]).query(w.craters[w.map_index, :2])
    gx = g.craters[gi, :2]
    keep = np.hypot(*(gx - w.craters[w.map_index, :2]).T) < 1e-6
    return w.map_start[keep], gi[keep]


class Frame:
    """Render + stereo + rims at one true pose, keeping every intermediate."""

    def __init__(self, ground: Ground, width: int | None = None, cm: CameraModel | None = None,
                 s: Settings | None = None, renderer: Renderer | None = None):
        self.g = ground
        self.s = s or Settings()
        self.cm = cm or CameraModel()
        self.K = Intrinsics.make(self.s, self.cm, width)
        self.R = renderer or Renderer(ground, build_for_ground(ground.path), self.s, self.cm)
        self.st = Stereo(self.K, self.s, self.cm)

    def run(self, pose, rng, cm: CameraModel | None = None):
        cm = cm or self.cm
        rg = rig(self.g, pose, self.s, cm)
        L, Rr, D = self.R.render(rg, self.K, rng, ss=cm.supersample)
        le, disp, r, cut = self.st.run(L, Rr)
        rs = rims_mod.detect(disp, r, self.K, rg, self.s, cm)
        return dict(rig=rg, left=L, right=Rr, depth=D, enh=le, disp=disp, range=r, cut=cut, rims=rs)


def front_arc_points(c, heading, step_m=0.25):
    """World points on the front half of a crater's rim circle as seen with the camera heading
    (A24 sec. III-E2: the front half is set by the camera's heading)."""
    x, y, d = c
    r = d / 2
    n = max(8, int(np.pi * r / step_m))
    phi = np.arctan2(-np.sin(heading), -np.cos(heading)) + np.linspace(-np.pi / 2, np.pi / 2, n)
    return np.column_stack([x + r * np.cos(phi), y + r * np.sin(phi)])


def rim_metrics(rim_world, gt_pts, gate_m=None):
    """A24 Eq. (7): percent of ground-truth front-arc points that are the closest ground-truth point
    of at least one detection (gate_m None: any distance, as A24; else only detections within gate_m).
    Also the Q-score of the detections against those points (A24 Alg. 1 at the true pose)."""
    if len(rim_world) == 0:
        return 0.0, 0.0
    d = np.hypot(rim_world[:, None, 0] - gt_pts[None, :, 0], rim_world[:, None, 1] - gt_pts[None, :, 1])
    near = d.argmin(1)
    dmin = d.min(1)
    if gate_m is not None:
        near = near[dmin <= gate_m]
    pct = 100.0 * len(np.unique(near)) / len(gt_pts)
    q = min(1.0, 1.0 / max(dmin.mean(), 1e-9))
    return pct, q


def world_rims(fr: dict, pose) -> np.ndarray:
    rs = fr["rims"]
    return rover_to_world_xy(rs.rover[:, :2], pose[:2], pose[2]) if rs.n else np.zeros((0, 2))


def dist_to_rims(pts, craters):
    """Distance of each world point (N, 2) to the nearest full rim circle of craters (K, 3)."""
    if len(pts) == 0 or len(craters) == 0:
        return np.full(len(pts), np.inf)
    d = np.abs(np.hypot(pts[:, None, 0] - craters[None, :, 0], pts[:, None, 1] - craters[None, :, 1])
               - craters[None, :, 2] / 2)
    return d.min(1)


def craters_near(g: Ground, xy, radius):
    c = g.craters
    return np.flatnonzero(np.hypot(c[:, 0] - xy[0], c[:, 1] - xy[1]) - c[:, 2] / 2 <= radius)


def flat_landmarks(g: Ground, dmin=7.5, dmax=20.0, n=8, max_tilt=4.0, clear_m=30.0, seed=0):
    """Craters dmin-dmax across whose surroundings are gentle and hold no other crater within clear_m of
    the rim, spread over the ground: a stand-in for A24's crater-matching set (sec. IV-A1)."""
    c = g.craters
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero((c[:, 2] >= dmin) & (c[:, 2] <= dmax))
    rng.shuffle(idx)
    out = []
    for k in idx:
        i, j = g.ij(c[k, 0], c[k, 1])
        h, w = g.height.shape
        if not (60 < i < h - 60 and 60 < j < w - 60):
            continue
        if np.median(g.tilt[i - 30:i + 30, j - 30:j + 30]) > max_tilt:
            continue
        others = craters_near(g, c[k, :2], c[k, 2] / 2 + clear_m)
        if len(others) > 1:
            continue
        out.append(int(k))
        if len(out) >= n:
            break
    return out


def survey_poses(c, start_deg, offset_m=10.0, spacing_m=10.0, half=True):
    """True poses of a fix survey (docs/spec.md step 4): a half circle offset_m outside the rim of crater
    c = (x, y, d), an image every spacing_m, the body turned to the crater centre."""
    R = c[2] / 2 + offset_m
    span = np.pi if half else 2 * np.pi
    n = int(np.floor(R * span / spacing_m)) + 1
    th = np.radians(start_deg) + np.arange(n) * spacing_m / R
    return [(c[0] + R * np.cos(t), c[1] + R * np.sin(t), t + np.pi) for t in th]


def unmapped_rows(dmin=7.5, dmax=20.0):
    g = dev_ground()
    _, rows = dev_map()
    m = np.ones(len(g.craters), bool)
    m[rows] = False
    return np.flatnonzero(m & (g.craters[:, 2] >= dmin) & (g.craters[:, 2] <= dmax))


def empty_view_poses(n, seed=0, reach=None, half_fov_deg=40.0):
    """True poses with no true crater rim in the field of view (30 deg half-width plus a margin) out to
    reach, which defaults to the renderer's full reach, CameraModel.max_range_m."""
    reach = CameraModel().max_range_m if reach is None else reach
    g = dev_ground()
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        x = rng.uniform(g.x0 + 300, g.x_max - 300)
        y = rng.uniform(g.y0 + 300, g.y_max - 300)
        h = rng.uniform(-np.pi, np.pi)
        i, j = g.ij(x, y)
        if g.interior[i, j] or g.tilt[i, j] > 8:
            continue
        ks = craters_near(g, (x, y), reach)
        v = g.craters[ks, :2] - (x, y)
        b = np.abs((np.arctan2(v[:, 1], v[:, 0]) - h + np.pi) % (2 * np.pi) - np.pi)
        if np.all(b > np.radians(half_fov_deg) + np.arcsin(np.clip(g.craters[ks, 2] / 2 / np.maximum(np.hypot(*v.T), 1e-6), 0, 1))):
            out.append((x, y, h))
    return out


def cm_overrides(cm: CameraModel, items) -> CameraModel:
    """CameraModel with KEY=VALUE overrides from the command line (values parsed as Python literals)."""
    import ast
    import dataclasses
    kw = {}
    for it in items or []:
        k, v = it.split("=", 1)
        kw[k] = ast.literal_eval(v)
    return dataclasses.replace(cm, **kw) if kw else cm
