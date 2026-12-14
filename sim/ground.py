"""The true ground of one run: a run ground (sim/site_ground.py) loaded once.

    g = Ground.load("dev-s89_134e-w00001")     # name under DATA/terrain/run_ground/, or a path
    g.z(x, y)            # bilinear height, metres, world frame
    g.craters            # (N, 3) true craters [x, y, d] stamped in this ground
    g.depth              # (N,) rim-to-floor depth of each
    g.tilt               # (H, W) float32 deg, footprint-plane tilt (sim/footprint.py)
    g.gx, g.gy           # (H, W) footprint-plane gradient
    g.interior           # (H, W) bool, inside a true crater's rim

World frame: south polar stereographic metres, the terrain's own frame. Grid
cell [i, j] has its centre at x = x0 + j*cell, y = y0 + i*cell; rows run
north. Nothing here knows what a Scout believes: this is the truth the
simulation drives, renders and scans.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from sim.footprint import tilt_grad
from sim.settings import Footprint
from sim.terrain import TERRAIN_DIR, load_terrain

RUN_GROUND_DIR = TERRAIN_DIR / "run_ground"


def ground_path(name_or_path) -> Path:
    p = Path(name_or_path)
    if p.suffix == ".npz" and p.exists():
        return p
    return RUN_GROUND_DIR / f"{name_or_path}.npz"


@dataclass
class Ground:
    path: Path
    height: np.ndarray
    craters: np.ndarray
    depth: np.ndarray
    x0: float
    y0: float
    cell: float
    meta: dict
    gx: np.ndarray = field(repr=False, default=None)
    gy: np.ndarray = field(repr=False, default=None)
    tilt: np.ndarray = field(repr=False, default=None)
    interior: np.ndarray = field(repr=False, default=None)

    @classmethod
    def load(cls, name_or_path) -> "Ground":
        path = ground_path(name_or_path)
        height, craters, x0, y0, cell = load_terrain(path)
        with np.load(path) as f:
            depth = f["crater_depth"].astype(np.float64)
            meta = json.loads(str(f["meta"]))
        g = cls(path, height, craters, depth, float(x0), float(y0), float(cell), meta)
        g.gx, g.gy = tilt_grad(height, cell, Footprint().side_m)
        g.tilt = np.degrees(np.arctan(np.hypot(g.gx, g.gy))).astype(np.float32)
        g.interior = g._interior_mask()
        return g

    # ---------------------------------------------------------------- geometry
    @property
    def shape(self):
        return self.height.shape

    @property
    def x_max(self) -> float:
        return self.x0 + (self.height.shape[1] - 1) * self.cell

    @property
    def y_max(self) -> float:
        return self.y0 + (self.height.shape[0] - 1) * self.cell

    def ij(self, x, y):
        """Nearest cell (i, j) of world point(s) (x, y), clipped to the grid."""
        j = np.clip(np.rint((np.asarray(x) - self.x0) / self.cell), 0, self.height.shape[1] - 1).astype(np.int64)
        i = np.clip(np.rint((np.asarray(y) - self.y0) / self.cell), 0, self.height.shape[0] - 1).astype(np.int64)
        return i, j

    def xy(self, i, j):
        return self.x0 + np.asarray(j) * self.cell, self.y0 + np.asarray(i) * self.cell

    def inside(self, x, y, margin: float = 0.0) -> bool:
        return (self.x0 + margin <= x <= self.x_max - margin) and (self.y0 + margin <= y <= self.y_max - margin)

    def z(self, x, y):
        """Bilinear height at world point(s)."""
        fx = (np.asarray(x, dtype=np.float64) - self.x0) / self.cell
        fy = (np.asarray(y, dtype=np.float64) - self.y0) / self.cell
        h, w = self.height.shape
        j = np.clip(np.floor(fx).astype(np.int64), 0, w - 2)
        i = np.clip(np.floor(fy).astype(np.int64), 0, h - 2)
        tx = np.clip(fx - j, 0.0, 1.0)
        ty = np.clip(fy - i, 0.0, 1.0)
        H = self.height
        return ((1 - ty) * ((1 - tx) * H[i, j] + tx * H[i, j + 1])
                + ty * ((1 - tx) * H[i + 1, j] + tx * H[i + 1, j + 1]))

    def _interior_mask(self) -> np.ndarray:
        """Cells inside a true crater's rim crest (radius d/2)."""
        m = np.zeros(self.height.shape, bool)
        c = self.cell
        for x, y, d in self.craters:
            r = d / 2.0
            i0, j0 = self.ij(x - r, y - r)
            i1, j1 = self.ij(x + r, y + r)
            if i1 < i0 or j1 < j0:
                continue
            yy = self.y0 + np.arange(i0, i1 + 1) * c - y
            xx = self.x0 + np.arange(j0, j1 + 1) * c - x
            m[i0:i1 + 1, j0:j1 + 1] |= (xx[None, :] ** 2 + yy[:, None] ** 2) <= r * r
        return m
