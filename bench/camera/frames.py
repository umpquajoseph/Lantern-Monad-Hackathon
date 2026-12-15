"""Check 1: a contact sheet of camera frames on the development ground.

Each tile is the CLAHE-enhanced left image with detected rims in green, and,
projected at the TRUE pose, true crater rims in red and mapped crater rims in
cyan (the map's own position and size error shows as cyan off red). Rows:
1-2  fix surveys of two mapped landmarks (first, middle and last image of the half circle)
3    unmapped craters 7.5-20 m seen from 10, 15 and 20 m off the rim
4    views with no crater in the field of view

  python bench/camera/frames.py      -> out/frames_sheet.jpg
"""
from __future__ import annotations

import cv2
import numpy as np

from common import (OUT, Frame, craters_near, dev_ground, dev_map, empty_view_poses, survey_poses,
                    unmapped_rows)
from sim.camera import draw


def main():
    g = dev_ground()
    M, rows = dev_map()
    fr = Frame(g)
    rng = np.random.default_rng(7)
    tiles = []

    def tile(pose, label):
        out = fr.run(pose, rng)
        near = craters_near(g, pose[:2], 60.0)
        mnear = M[np.hypot(M[:, 0] - pose[0], M[:, 1] - pose[1]) < 70.0]
        img = draw.overlay(out["enh"], out["rims"].uv, out["rig"], fr.K, g, true_xyd=g.craters[near],
                           map_xyd=mnear, width=480, label=f"{label}  rims {out['rims'].n}")
        tiles.append(img)
        print(label, "rim points", out["rims"].n, "contours", out["rims"].n_comp)

    lm = [i for i in range(len(M)) if 10 <= M[i, 2] <= 18]
    rs = np.random.default_rng(1)
    for i in rs.choice(lm, 2, replace=False):
        t = g.craters[rows[i]]
        ps = survey_poses(t, rs.uniform(0, 360))
        for j in (0, len(ps) // 2, len(ps) - 1):
            tile(ps[j], f"landmark D={t[2]:.1f} m, image {j + 1}/{len(ps)}")
    um = unmapped_rows()
    k = int(rs.choice(um))
    t = g.craters[k]
    a = rs.uniform(0, 2 * np.pi)
    for dist in (10.0, 15.0, 20.0):
        R = t[2] / 2 + dist
        tile((t[0] + R * np.cos(a), t[1] + R * np.sin(a), a + np.pi), f"unmapped D={t[2]:.1f} m at {dist:.0f} m")
    for p in empty_view_poses(3, seed=2):
        tile(p, "no crater in view")
    rows_img = [np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]
    sheet = np.vstack(rows_img)
    cv2.imwrite(str(OUT / "frames_sheet.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print("wrote", OUT / "frames_sheet.jpg", sheet.shape)


if __name__ == "__main__":
    main()
