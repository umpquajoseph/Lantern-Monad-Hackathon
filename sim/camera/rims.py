"""Crater leading-edge detection as ShadowNav does it (A24 sec. III-D).

1. Discontinuities: every column of the disparity image is searched from the
   bottom up, skipping holes. Where both the disparity drop and the range rise
   to the next valid pixel exceed thresholds (CameraModel.disc_disparity_px,
   disc_range_m), the pixel at the start of the jump (the near side, the rim)
   is marked.
2. Contours: the mask is dilated then eroded (CameraModel.close_px) to join
   noisy marks, and its connected outlines are found. Each is kept if it holds
   at least contour_min_px marks and its length, Eq. (1) of A24,
   W_m = W_px * R_m / f with R_m the mean range of its marks and W_px its
   width in pixels, is at least contour_min_m.
3. Rims in the rover frame: each kept mark's stereo point, rotated by the
   known attitude into the level rover frame (sim/camera/geometry.py).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numba as nb
import numpy as np

from sim.camera.geometry import Intrinsics, Rig, camera_to_rover
from sim.settings import CameraModel, Settings


@nb.njit(parallel=True, cache=True)
def _scan(disp, rng, td, tr, mask):
    h, w = disp.shape
    for j in nb.prange(w):
        pi = -1
        pd = 0.0
        pr = 0.0
        for i in range(h - 1, -1, -1):
            d = disp[i, j]
            if not np.isfinite(d):
                continue
            r = rng[i, j]
            if pi >= 0 and (pd - d) >= td and (r - pr) >= tr:
                mask[pi, j] = 1
            pi, pd, pr = i, d, r


@dataclass
class RimSet:
    """Detected rims of one frame."""
    uv: np.ndarray        # (N, 2) int pixel (u, v) of every kept mark
    rover: np.ndarray     # (N, 3) level rover-frame points
    comp: np.ndarray      # (N,) contour index of each mark
    n_comp: int
    raw_mask: np.ndarray  # (H, W) uint8 marks before the contour filter

    @property
    def n(self) -> int:
        return len(self.uv)


def detect(disp: np.ndarray, rng_m: np.ndarray, K: Intrinsics, rg: Rig, s: Settings, cm: CameraModel) -> RimSet:
    mask = np.zeros(disp.shape, np.uint8)
    _scan(disp, rng_m, np.float32(cm.disc_disparity_px), np.float32(cm.disc_range_m), mask)
    k = np.ones((cm.close_px, cm.close_px), np.uint8)
    closed = cv2.erode(cv2.dilate(mask, k), k)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    lab = np.zeros(disp.shape, np.int32)
    for c_i, c in enumerate(contours):
        cv2.drawContours(lab, [c], -1, c_i + 1, thickness=cv2.FILLED)
    vv, uu = np.nonzero(mask)
    ids = lab[vv, uu] - 1
    keep_uv, keep_c = [], []
    n_kept = 0
    for c_i in range(len(contours)):
        sel = ids == c_i
        n = int(sel.sum())
        if n < cm.contour_min_px:
            continue
        r_mean = float(np.mean(rng_m[vv[sel], uu[sel]]))
        x, y, wpx, hpx = cv2.boundingRect(contours[c_i])
        if wpx * r_mean / K.f < cm.contour_min_m:
            continue
        keep_uv.append(np.column_stack([uu[sel], vv[sel]]))
        keep_c.append(np.full(n, n_kept))
        n_kept += 1
    if not keep_uv:
        return RimSet(np.zeros((0, 2), int), np.zeros((0, 3)), np.zeros(0, int), 0, mask)
    uv = np.concatenate(keep_uv)
    comp = np.concatenate(keep_c)
    d = disp[uv[:, 1], uv[:, 0]].astype(np.float64)
    z = K.f * s.stereo_baseline_m / d
    pc = np.column_stack([(uv[:, 0] - K.cx) * z / K.f, (uv[:, 1] - K.cy) * z / K.f, z])
    return RimSet(uv, camera_to_rover(rg, pc), comp, n_kept, mask)
