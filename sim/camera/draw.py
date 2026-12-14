"""Pictures of one frame: the thumb the run record keeps, and A24 Fig. 8-style panels."""
from __future__ import annotations

import cv2
import numpy as np

from sim.camera.geometry import Intrinsics, Rig, project

GREEN = (0, 255, 0)      # detected rims (BGR)
RED = (0, 0, 255)        # true crater rims
CYAN = (255, 255, 0)     # mapped crater rims


def thumb(enhanced: np.ndarray, uv: np.ndarray, width: int = 640) -> np.ndarray:
    """Enhanced left image with detected rim pixels in green, RGB uint8, at most `width` wide."""
    img = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
    if len(uv):
        img[uv[:, 1], uv[:, 0]] = GREEN
        img = cv2.dilate(img, np.ones((2, 2), np.uint8)) if enhanced.shape[1] > width else img
    if img.shape[1] > width:
        h = int(round(img.shape[0] * width / img.shape[1]))
        img = cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA)
    return img[:, :, ::-1].copy()


def rim_polyline(rg: Rig, K: Intrinsics, ground, xyd, front_only: bool = False, n: int = 180):
    """Image polylines of crater rim circles (rows [x, y, d]) at ground height; list of (M, 2) int arrays,
    split where the circle leaves the frame or goes behind the camera."""
    out = []
    th = np.linspace(0, 2 * np.pi, n)
    hd = np.array([np.cos(rg.heading), np.sin(rg.heading)])
    for x, y, d in np.atleast_2d(xyd):
        px, py = x + d / 2 * np.cos(th), y + d / 2 * np.sin(th)
        ok = np.ones(n, bool)
        if front_only:
            ok = (np.cos(th) * hd[0] + np.sin(th) * hd[1]) <= 0
        P = np.column_stack([px, py, ground.z(px, py)])
        u, v, z = project(rg, K, P)
        ok &= (z > 0.3) & (u > -K.w) & (u < 2 * K.w) & (v > -K.h) & (v < 2 * K.h)
        seg = []
        for a, b, o in zip(u, v, ok):
            if o:
                seg.append((a, b))
            elif len(seg) > 1:
                out.append(np.round(seg).astype(np.int32)); seg = []
            else:
                seg = []
        if len(seg) > 1:
            out.append(np.round(seg).astype(np.int32))
    return out


def overlay(enhanced, uv, rg, K, ground, true_xyd=None, map_xyd=None, width=640, label=None):
    """Thumb plus true rims (red) and mapped rims (cyan) projected at the TRUE pose, BGR."""
    img = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
    sc = min(1.0, width / img.shape[1])
    if sc < 1:
        img = cv2.resize(img, (width, int(round(img.shape[0] * sc))), interpolation=cv2.INTER_AREA)
    for xyd, col in ((true_xyd, RED), (map_xyd, CYAN)):
        if xyd is None or len(xyd) == 0:
            continue
        for pl in rim_polyline(rg, K, ground, xyd):
            cv2.polylines(img, [(pl * sc).astype(np.int32)], False, col, 1, cv2.LINE_AA)
    if len(uv):
        p = np.unique((uv * sc).astype(np.int32), axis=0)
        p = p[(p[:, 0] < img.shape[1]) & (p[:, 1] < img.shape[0])]
        img[p[:, 1], p[:, 0]] = GREEN
    if label:
        cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return img


def range_color(rng_m, vmax=40.0):
    r = np.nan_to_num(rng_m, nan=0.0)
    c = cv2.applyColorMap(np.clip(r / vmax * 255, 0, 255).astype(np.uint8), cv2.COLORMAP_PLASMA)
    c[~np.isfinite(rng_m)] = 0
    return c
