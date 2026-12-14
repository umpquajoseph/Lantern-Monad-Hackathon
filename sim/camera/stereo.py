"""Stereo as ShadowNav does it (A24 sec. III-B, III-C).

1. CLAHE on both raw images (A24 sec. III-B).
2. SGBM disparity (Hirschmuller 2008; A24 sec. III-C), OpenCV's
   StereoSGBM in its 3-way mode, left image as reference. Pixels clipped at
   255 DN in the raw left image get no disparity (assumed; A24 does not say
   how its washed-out near range, its Fig. 8e, is handled).
3. Range for every valid pixel, then A24's far-range clean-up: the mean range
   of each image row is taken; going up the image from the first row whose
   mean is beyond CameraModel.refine_start_m, once the mean decreases row
   after row for a run of rows ("consistently"), every row above the peak
   where the run began is cleared. Row means are pooled over a window of
   the run's length first, and rows where under CameraModel.refine_min_valid
   of pixels have a range are skipped (both assumed; A24 does not say how
   noise in a single row's mean is handled).
"""
from __future__ import annotations

import cv2
import numpy as np

from sim.camera.geometry import Intrinsics
from sim.settings import CameraModel, Settings


def max_disparity(K: Intrinsics, s: Settings, cm: CameraModel) -> int:
    """SGBM search range: the nearest level ground in view (bottom row), with a quarter
    margin for ground rising toward the camera, rounded up to a multiple of 16."""
    half_v = K.vfov_rad / 2
    dep = np.radians(cm.pitch_deg) + half_v
    z_min = s.camera_height_m / np.sin(dep) * np.cos(half_v) / 1.25
    d = K.f * s.stereo_baseline_m / z_min
    return int(np.ceil(d / 16.0) * 16)


class Stereo:
    def __init__(self, K: Intrinsics, s: Settings, cm: CameraModel):
        self.K, self.s, self.cm = K, s, cm
        self.clahe = cv2.createCLAHE(clipLimit=cm.clahe_clip, tileGridSize=(cm.clahe_tiles, cm.clahe_tiles))
        b = cm.sgbm_block
        self.nd = max_disparity(K, s, cm)
        self.sgbm = cv2.StereoSGBM_create(
            minDisparity=0, numDisparities=self.nd, blockSize=b,
            P1=cm.sgbm_p1 * 3 * b * b, P2=cm.sgbm_p2 * 3 * b * b, disp12MaxDiff=1,
            uniquenessRatio=cm.sgbm_uniqueness, speckleWindowSize=cm.sgbm_speckle_window,
            speckleRange=cm.sgbm_speckle_range, mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
        u = (np.arange(K.w) - K.cx) / K.f
        v = (np.arange(K.h) - K.cy) / K.f
        self.ray_len = np.sqrt(1.0 + u[None, :] ** 2 + v[:, None] ** 2).astype(np.float32)

    def enhance(self, img: np.ndarray) -> np.ndarray:
        return self.clahe.apply(img)

    def disparity(self, left_e: np.ndarray, right_e: np.ndarray) -> np.ndarray:
        """Float disparity in pixels, NaN where SGBM found none."""
        d = self.sgbm.compute(left_e, right_e).astype(np.float32) / 16.0
        d[d <= 0] = np.nan
        return d

    def ranges(self, disp: np.ndarray) -> np.ndarray:
        """Euclidean range from the left camera, metres."""
        z = self.K.f * self.s.stereo_baseline_m / disp
        return z * self.ray_len

    def refine(self, disp: np.ndarray, rng_m: np.ndarray):
        """A24 sec. III-C far-range clean-up, in place. Returns the row index cut above (or -1)."""
        with np.errstate(all="ignore"):
            valid = np.isfinite(rng_m)
            cnt = valid.sum(1)
            tot = np.nansum(np.where(valid, rng_m, 0.0), 1)
        run = max(1, int(round(self.cm.refine_rows_frac * self.K.h)))
        # row means averaged over a window of `run` rows (valid pixels pooled), so a noisy row neither
        # starts nor breaks a run
        k = np.ones(run)
        tot_s = np.convolve(tot, k, mode="same")
        cnt_s = np.convolve(cnt.astype(float), k, mode="same")
        with np.errstate(all="ignore"):
            mean = np.where(cnt_s >= self.cm.refine_min_valid * run * self.K.w, tot_s / cnt_s, np.nan)
        started, prev, peak_i, dec = False, None, -1, 0
        for i in range(self.K.h - 1, -1, -1):     # bottom to top
            m = mean[i]
            if not np.isfinite(m):
                continue
            if not started:
                if m > self.cm.refine_start_m:
                    started, prev, peak_i = True, m, i
                continue
            if m < prev:
                dec += 1
                if dec >= run:
                    disp[:peak_i] = np.nan
                    rng_m[:peak_i] = np.nan
                    return peak_i
            else:
                dec, peak_i = 0, i
            prev = m
        return -1

    def run(self, left: np.ndarray, right: np.ndarray):
        le, re = self.enhance(left), self.enhance(right)
        disp = self.disparity(le, re)
        disp[left >= 255] = np.nan          # clipped pixels carry no match information
        r = self.ranges(disp)
        cut = self.refine(disp, r)
        return le, disp, r, cut
