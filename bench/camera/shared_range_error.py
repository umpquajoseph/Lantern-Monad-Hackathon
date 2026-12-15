"""The range error a whole rim piece shares, by range band.

Frames on the development ground: 10 views with no crater, and 60 views of
unmapped craters from 5 to 30 m off the rim. For each rim piece (a kept
contour with 20 marks or more): each mark's stereo range minus its true range
(the nearest of the true ranges in the mark's pixel and the two below it, so
a pixel that straddles the edge is not taken as far). Printed per band of the
piece's true range: the RMS of the pieces' median error (the error the piece
shares, which moves the whole arc along the view and does not average out
over its points) and the median spread within a piece.
CameraModel.range_shared_rms_m holds the shared column.

  python bench/camera/shared_range_error.py
"""
from __future__ import annotations

import warnings

import numpy as np

from common import Frame, dev_ground, empty_view_poses, unmapped_rows

BANDS = ((0, 10), (10, 20), (20, 30), (30, 40), (40, 80))


def main():
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    g = dev_ground()
    fr = Frame(g)
    rng = np.random.default_rng(9)
    um = unmapped_rows()
    poses = list(empty_view_poses(10, seed=7))
    while len(poses) < 70:
        t = g.craters[int(rng.choice(um))]
        th = rng.uniform(0, 2 * np.pi)
        R = t[2] / 2 + rng.uniform(5, 30)
        p = (t[0] + R * np.cos(th), t[1] + R * np.sin(th), th + np.pi)
        i, j = g.ij(*p[:2])
        if not g.interior[i, j]:
            poses.append(p)
    rows = []
    for p in poses:
        o = fr.run(p, rng)
        rs = o["rims"]
        gt = o["depth"] * fr.st.ray_len
        for c in range(rs.n_comp):
            sel = rs.comp == c
            if sel.sum() < 20:
                continue
            uv = rs.uv[sel]
            tr = np.nanmin(np.stack([gt[np.minimum(uv[:, 1] + q, gt.shape[0] - 1), uv[:, 0]] for q in range(3)]), 0)
            e = o["range"][uv[:, 1], uv[:, 0]] - tr
            if np.isfinite(e).sum() < 10:
                continue
            rows.append((np.nanmedian(tr), np.nanmedian(e), np.nanstd(e)))
    a = np.array(rows)
    print("true range | pieces | shared error RMS (m) | spread within a piece, median (m)")
    for lo, hi in BANDS:
        s = (a[:, 0] >= lo) & (a[:, 0] < hi)
        if s.sum():
            print(f"{lo:2d}-{hi:2d} m    | {s.sum():4d}   | {np.sqrt(np.mean(a[s, 1] ** 2)):6.2f}"
                  f"               | {np.median(a[s, 2]):6.2f}")


if __name__ == "__main__":
    main()
