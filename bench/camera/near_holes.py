"""Where do the 0-10 m stereo holes come from? One frame, every 0-10 m pixel accounted for.

A24 Table 1 (sec. V-A) counts a hole wherever the truth has a range and stereo has none. Its row
for a 1.5 m camera, lamp 0.2 m below, medium light: 6.71% holes at 0-10 m (2.5 m camera, high: 6.82%).

Each 0-10 m pixel of the left image is put in the first class it fits:
- strip:     its column is left of SGBM's disparity search range (u < numDisparities), where
             OpenCV's SGBM returns no disparity at any range;
- saturated: 255 DN in the raw left image (sim/camera/stereo.py drops these);
- no match:  SGBM gave none.
Then SGBM is rerun on the same pair with one filter off at a time (uniqueness, speckle,
left-right check) and with the pair padded on the left by numDisparities, to show what each
removes, with the gross-error rate (A24's >0.5 m) of what it adds.

  python bench/camera/near_holes.py [--crater 0] [--dist 10]
"""
from __future__ import annotations

import argparse

import cv2
import numpy as np

from common import OUT, Frame, dev_ground
from rim_study import craters_sets, poses_for


def sgbm(st, le, re, **over):
    cm, b = st.cm, st.cm.sgbm_block
    kw = dict(minDisparity=0, numDisparities=st.nd, blockSize=b, P1=cm.sgbm_p1 * 3 * b * b,
              P2=cm.sgbm_p2 * 3 * b * b, disp12MaxDiff=1, uniquenessRatio=cm.sgbm_uniqueness,
              speckleWindowSize=cm.sgbm_speckle_window, speckleRange=cm.sgbm_speckle_range,
              mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
    pad = over.pop("pad", 0)
    kw.update(over)
    m = cv2.StereoSGBM_create(**kw)
    if pad:
        le = cv2.copyMakeBorder(le, 0, 0, pad, 0, cv2.BORDER_CONSTANT, value=0)
        re = cv2.copyMakeBorder(re, 0, 0, pad, 0, cv2.BORDER_CONSTANT, value=0)
    d = m.compute(le, re).astype(np.float32) / 16.0
    d = d[:, pad:]
    d[d <= 0] = np.nan
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--crater", type=int, default=0)
    ap.add_argument("--dist", type=float, default=10.0)
    ap.add_argument("--angle", type=int, default=0)
    a = ap.parse_args()
    g = dev_ground()
    A, _ = craters_sets()
    c = g.craters[A[a.crater]]
    pose = [p for ang, r, p in poses_for(c) if ang == a.angle and r == a.dist]
    pose = pose[0] if pose else next(p for ang, r, p in poses_for(c))
    fr = Frame(g)
    o = fr.run(pose, np.random.default_rng(0))
    st, K = fr.st, fr.K
    gt = o["depth"] * st.ray_len
    band = np.isfinite(gt) & (gt < 10.0)
    n = band.sum()
    le, re = st.enhance(o["left"]), st.enhance(o["right"])
    cols = np.arange(K.w)[None, :].repeat(K.h, 0)
    strip = cols < st.nd
    sat = o["left"] >= 255
    nomatch = ~np.isfinite(o["disp"]) & ~sat & ~strip
    print(f"crater D {c[2]:.1f} m, camera {a.dist:.0f} m from the rim; image {K.w}x{K.h}, numDisparities {st.nd}, "
          f"0-10 m pixels {n} ({n / (K.w * K.h):.0%} of the image)")
    print(f"  holes at 0-10 m: {(band & ~np.isfinite(o['range'])).sum() / n:.1%}  "
          f"= strip {(band & strip).sum() / n:.1%} + saturated {(band & sat & ~strip).sum() / n:.1%} "
          f"+ no match {(band & nomatch).sum() / n:.1%}")

    def score(d, tag):
        d = d.copy()
        d[o["left"] >= 255] = np.nan
        r = K.f * fr.s.stereo_baseline_m / d * st.ray_len
        ok = band & np.isfinite(r)
        hole = 1 - ok.sum() / n
        nos = band & ~strip
        hole_ns = 1 - (ok & ~strip).sum() / nos.sum()
        err = np.mean(np.abs(r[ok] - gt[ok]) > 0.5)
        print(f"  {tag:34s} holes {hole:6.1%}  (outside the strip {hole_ns:6.1%})  gross >0.5 m {err:5.1%}")
        return ok

    score(o["disp"], "as run (sim/camera/stereo.py)")
    score(sgbm(st, le, re, uniquenessRatio=0), "uniqueness off")
    score(sgbm(st, le, re, speckleWindowSize=0), "speckle filter off")
    score(sgbm(st, le, re, disp12MaxDiff=-1), "left-right check off")
    score(sgbm(st, le, re, uniquenessRatio=0, speckleWindowSize=0, disp12MaxDiff=-1), "all three off")
    score(sgbm(st, le, re, pad=st.nd), "padded left by numDisparities")
    raw_l = o["left"]
    score(sgbm(st, raw_l, o["right"]), "no CLAHE")
    vis = cv2.cvtColor(o["left"], cv2.COLOR_GRAY2BGR)
    vis[band & strip] = (0, 200, 255)
    vis[band & sat & ~strip] = (0, 0, 255)
    vis[band & nomatch] = (255, 80, 0)
    cv2.putText(vis, "0-10 m holes: yellow strip, red saturated, blue no match", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    out = OUT / "near_holes.jpg"
    cv2.imwrite(str(out), cv2.resize(vis, (K.w // 2, K.h // 2), interpolation=cv2.INTER_AREA))
    print("wrote", out)


if __name__ == "__main__":
    main()


def render_variants(crater=0, dist=10.0, angle=0):
    """The same pose re-rendered with one image setting changed at a time: 0-10 m holes and gross errors
    of the stereo as run, and the image contrast there (std of the raw left image in 9x9 windows, DN)."""
    from dataclasses import replace
    from sim.settings import CameraModel
    g = dev_ground()
    A, _ = craters_sets()
    c = g.craters[A[crater]]
    pose = [p for ang, r, p in poses_for(c) if ang == angle and r == dist][0]
    base = Frame(g)
    variants = [("as run", {}, 1.0), ("texture x2", {}, 2.0), ("texture x4", {}, 4.0),
                ("no image noise", dict(noise_dn=0.0), 1.0), ("exposure full at 4 m", dict(exposure_full_m=4.0), 1.0),
                ("exposure full at 1 m", dict(exposure_full_m=1.0), 1.0), ("linear 8-bit, no sRGB", dict(srgb=False), 1.0)]
    s0 = base.R.dp.strength
    for tag, over, k in variants:
        cm = replace(CameraModel(), **over)
        fr = Frame(g, cm=cm, renderer=None if over else base.R)
        fr.R.dp.strength = s0 * k
        o = fr.run(pose, np.random.default_rng(0), cm)
        fr.R.dp.strength = s0
        gt = o["depth"] * fr.st.ray_len
        band = np.isfinite(gt) & (gt < 10.0) & (np.arange(fr.K.w)[None, :] >= fr.st.nd)
        ok = band & np.isfinite(o["range"])
        err = np.mean(np.abs(o["range"][ok] - gt[ok]) > 0.5)
        img = o["left"].astype(np.float32)
        mu = cv2.blur(img, (9, 9))
        sd = np.sqrt(np.maximum(cv2.blur(img * img, (9, 9)) - mu * mu, 0))
        print(f"  {tag:24s} holes outside the strip {1 - ok.sum() / band.sum():6.1%}  gross >0.5 m {err:5.1%}  "
              f"local contrast {np.median(sd[band]):4.1f} DN at mean {np.median(img[band]):5.1f} DN", flush=True)
