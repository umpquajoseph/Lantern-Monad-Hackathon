"""Stereo against A24 Table 1: per true-range band, % holes (no range where the truth has one),
% gross errors (range error over 0.5/1/2/3 m in the 0-10/10-20/20-30/30-40 m bands) and RMS range error
of the rest, as A24 sec. V-A defines them (after Scharstein-Szeliski, in range).

  python bench/camera/stereo_check.py   -> printed table beside A24's 1.5 m and 2.5 m camera rows
"""
from __future__ import annotations

import numpy as np

from common import Frame, dev_ground
from rim_study import craters_sets, poses_for

BANDS = ((0, 10, 0.5), (10, 20, 1.0), (20, 30, 2.0), (30, 40, 3.0))
# A24 Table 1 (p. 10), SGBM rows with the lamp 0.2 m below the cameras
A24 = {"A24 1.5 m, med": [(6.71, 1.58, 0.22), (27.53, 24.94, 1.15), (50.30, 21.78, 1.48), (88.38, 21.51, 2.34)],
       "A24 2.5 m, high": [(6.82, 1.27, 0.28), (11.94, 18.06, 1.02), (34.67, 20.85, 1.47), (82.84, 8.90, 1.47)]}


def main(cm=None):
    g = dev_ground()
    fr = Frame(g, cm=cm)
    A, _ = craters_sets()
    rng = np.random.default_rng(0)
    acc = {b: [0, 0, 0, 0.0] for b in BANDS}     # gt px, holes, gross, sq err sum (non-hole)
    strip = np.arange(fr.K.w)[None, :] < fr.st.nd   # SGBM's left strip: no disparity is searched there
    acc_ns = {b: [0, 0] for b in BANDS}          # the same pixels outside the strip: gt px, holes
    for k in A:
        for a, r, pose in poses_for(g.craters[k]):
            if r % 5:
                continue
            o = fr.run(pose, rng)
            gt = o["depth"] * fr.st.ray_len
            est = o["range"]
            for b in BANDS:
                m = np.isfinite(gt) & (gt >= b[0]) & (gt < b[1])
                hole = m & ~np.isfinite(est)
                ok = m & np.isfinite(est)
                e = np.abs(est[ok] - gt[ok])
                acc[b][0] += m.sum(); acc[b][1] += hole.sum(); acc[b][2] += (e > b[2]).sum(); acc[b][3] += (e ** 2).sum()
                acc_ns[b][0] += (m & ~strip).sum(); acc_ns[b][1] += (hole & ~strip).sum()
    print("band     | Lantern %hole (outside strip) %err RMS     | " + " | ".join(f"{k} %hole %err RMS" for k in A24))
    for i, b in enumerate(BANDS):
        n, h, gr, se = acc[b]
        nv = max(n - h, 1)
        hs = 100 * acc_ns[b][1] / max(acc_ns[b][0], 1)
        row = f"{b[0]:2d}-{b[1]:2d} m  | {100 * h / n:6.1f} ({hs:5.1f}) {100 * gr / nv:5.1f} {np.sqrt(se / nv):5.2f}   | "
        row += " | ".join(f"{v[i][0]:6.1f} {v[i][1]:5.1f} {v[i][2]:5.2f}          " for v in A24.values())
        print(row)


if __name__ == "__main__":
    import argparse
    from dataclasses import replace
    from sim.settings import CameraModel
    ap = argparse.ArgumentParser()
    ap.add_argument("--exposure", type=float, nargs="*", help="exposure_full_m values to compare")
    ap.add_argument("--texture-gain", type=float, nargs="*", help="texture_gain values to compare")
    a = ap.parse_args()
    for e in a.exposure or [None]:
        for t in a.texture_gain or [None]:
            cm = CameraModel() if e is None else replace(CameraModel(), exposure_full_m=e)
            cm = cm if t is None else replace(cm, texture_gain=t)
            print(f"exposure_full_m {cm.exposure_full_m}, srgb {cm.srgb}, texture_gain {cm.texture_gain}", flush=True)
            main(cm)
