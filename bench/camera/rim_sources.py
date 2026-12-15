"""Where do a half survey's rim points come from?

The same landmarks and survey poses as half_survey.py. Every detected rim
point is placed in the world at the TRUE pose twice: from its stereo range
(where the scorer puts it) and from the renderer's true depth at its pixel
(what the pixel actually sees). Each point gets the first class that fits:

  front arc      stereo point within 1 m of the landmark's front arc, the
                 points A24 Alg. 1 should score near zero
  stereo error   the pixel sees the front arc (true point within 1 m of it)
                 but its stereo range puts it more than 1 m off
  landmark back  the pixel sees inside the landmark: its back wall or far rim
  other crater   the pixel sees inside or on the rim (1 m) of another crater
  beyond 20 m    the pixel sees open ground more than 20 m away, or no
                 ground within the renderer's reach, past A24's tested
                 detection range (sec. V-B p. 11: 5-15 m, "potential for
                 performance out to 20 m")
  open ground    the pixel sees open ground within 20 m

Printed per class: share of points, mean distance to the landmark's front
arc (what Alg. 1 sums), share with a stereo range error over A24 Table 1's
%err thresholds (0.5/1/2/3 m in the 0-10/10-20/20-30/30-40 m bands), and the
image where the class is most numerous, drawn to out/rim_sources_<class>.png.

  python bench/camera/rim_sources.py --ground dev-s89_134e-w00001-c336 --n 8
"""
from __future__ import annotations

import argparse
import json

import cv2
import numpy as np

from common import OUT, Frame, cm_overrides, survey_poses
from half_survey import pick_landmarks
from sim.camera.geometry import camera_to_rover, rover_to_world_xy
from sim.camera.pf import arc_distance, front_arcs
from sim.ground import Ground
from sim.settings import CameraModel, Settings

CLASSES = ("front arc", "stereo error", "landmark back", "other crater", "beyond 20 m", "open ground")
COLORS = ((0, 255, 0), (255, 0, 255), (0, 128, 255), (0, 255, 255), (255, 128, 0), (0, 0, 255))   # BGR
A24_ERR = ((10.0, 0.5), (20.0, 1.0), (30.0, 2.0), (40.0, 3.0))   # A24 Table 1 p. 10 %err thresholds by band


def err_threshold(r):
    t = np.full(len(r), 3.0)
    for top, th in reversed(A24_ERR):
        t[r < top] = th
    return t


def classify(fr, pose, c, others, K):
    rs = fr["rims"]
    rg = fr["rig"]
    w = rover_to_world_xy(rs.rover[:, :2], pose[:2], pose[2])
    D = fr["depth"][rs.uv[:, 1], rs.uv[:, 0]].astype(np.float64)
    pc = np.column_stack([(rs.uv[:, 0] - K.cx) * D / K.f, (rs.uv[:, 1] - K.cy) * D / K.f, D])
    wt = rover_to_world_xy(camera_to_rover(rg, pc)[:, :2], pose[:2], pose[2])
    arcs = front_arcs(c[None, :], pose[2])
    d_front, _ = arc_distance(w, arcs)
    dt_front, _ = arc_distance(wt, arcs)
    cam = rover_to_world_xy(camera_to_rover(rg, np.zeros((1, 3)))[:, :2], pose[:2], pose[2])[0]
    r_true = np.hypot(*(wt - cam).T)
    r_st = np.hypot(*(w - cam).T)
    rng_err = np.abs(r_st - r_true)
    bad = rng_err > err_threshold(r_true)
    in_lm = np.hypot(*(wt - c[:2]).T) <= c[2] / 2 + 1.0
    if len(others):
        in_other = (np.hypot(wt[:, None, 0] - others[None, :, 0], wt[:, None, 1] - others[None, :, 1])
                    <= others[None, :, 2] / 2 + 1.0).any(1)
    else:
        in_other = np.zeros(len(w), bool)
    cls = np.full(len(w), 5)
    cls[r_true > 20.0] = 4
    cls[in_other] = 3
    cls[in_lm] = 2
    cls[dt_front <= 1.0] = 1
    cls[d_front <= 1.0] = 0
    nan = ~np.isfinite(D)
    cls[nan & (d_front > 1.0)] = 4
    return cls, d_front, bad, r_st


def picture(fr, cls, k, path, title):
    img = cv2.cvtColor(fr["enh"], cv2.COLOR_GRAY2BGR)
    uv = fr["rims"].uv
    for j, col in enumerate(COLORS):
        s = cls == j
        if j == k:
            continue
        img[uv[s, 1], uv[s, 0]] = (90, 90, 90)
    s = cls == k
    hl = np.zeros(img.shape[:2], np.uint8)
    hl[uv[s, 1], uv[s, 0]] = 1
    hl = cv2.dilate(hl, np.ones((3, 3), np.uint8)).astype(bool)
    img[hl] = COLORS[k]
    s0 = cls == 0
    if k != 0:
        img[uv[s0, 1], uv[s0, 0]] = COLORS[0]
    img = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)
    cv2.putText(img, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", default="dev-s89_134e-w00001-c336")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--tag", default="")
    ap.add_argument("--cm", nargs="*", default=[], metavar="KEY=VALUE",
                    help="CameraModel overrides, e.g. srgb=False fp_reject=True")
    a = ap.parse_args()
    g = Ground.load(a.ground)
    s = Settings()
    cm = cm_overrides(CameraModel(), a.cm)
    fr_ = Frame(g, cm=cm, s=s)
    rng = np.random.default_rng(7)
    noise = np.random.default_rng(1)
    lms = pick_landmarks(g, a.n, rng)
    tot = np.zeros(len(CLASSES))
    dsum = np.zeros(len(CLASSES))
    badn = np.zeros(len(CLASSES))
    best = [(-1, None) for _ in CLASSES]
    per_image = []
    rbins = np.zeros(5)
    for li, k in enumerate(lms):
        c = g.craters[k]
        poses = survey_poses(c, rng.uniform(0, 360), offset_m=s.fix_survey_offset_m, spacing_m=s.fix_survey_spacing_m)
        near = np.flatnonzero(np.hypot(*(g.craters[:, :2] - c[:2]).T) - g.craters[:, 2] / 2 < 150)
        others = g.craters[near[near != k]]
        for q, p in enumerate(poses):
            fr = fr_.run(p, noise)
            if fr["rims"].n == 0:
                per_image.append(dict(lm=li, img=q, n=0))
                continue
            cls, d, bad, r_st = classify(fr, p, c, others, fr_.K)
            rbins += np.histogram(r_st, bins=[0, 10, 20, 30, 40, 1e9])[0]
            n_c = np.bincount(cls, minlength=len(CLASSES))
            tot += n_c
            dsum += np.bincount(cls, weights=d, minlength=len(CLASSES))
            badn += np.bincount(cls, weights=bad.astype(float), minlength=len(CLASSES))
            per_image.append(dict(lm=li, img=q, n=int(len(cls)), mean_d=float(d.mean()),
                                  share=[float(x) for x in n_c / len(cls)]))
            for j in range(len(CLASSES)):
                if n_c[j] > best[j][0]:
                    best[j] = (int(n_c[j]), (li, q, fr, cls))
            print(f"landmark {li} image {q}: {len(cls)} points, mean distance to front arc {d.mean():.2f} m, "
                  + ", ".join(f"{CLASSES[j]} {n_c[j] / len(cls):.0%}" for j in range(len(CLASSES))), flush=True)
    n = tot.sum()
    print(f"\n{a.ground}: {len(lms)} landmarks, {len(per_image)} images, {int(n)} rim points")
    print("class          | share | mean dist to front arc | share of summed distance | range error over A24 Table 1")
    for j, name in enumerate(CLASSES):
        print(f"  {name:13s}| {tot[j] / n:5.1%} | {dsum[j] / max(tot[j], 1):6.2f} m | {dsum[j] / dsum.sum():5.1%} | "
              f"{badn[j] / max(tot[j], 1):5.1%}")
    md = [x["mean_d"] for x in per_image if x["n"]]
    print(f"mean distance to front arc per image at the true pose: median {np.median(md):.2f} m, "
          f"range {min(md):.2f}-{max(md):.2f} m (A24 p. 10: within 2 m, Q >= 0.4 i.e. <= 2.5 m)")
    print("stereo range of rim points 0-10/10-20/20-30/30-40/>40 m: "
          + " / ".join(f"{x / n:.0%}" for x in rbins))
    for j, (cnt, item) in enumerate(best):
        if item is None or cnt <= 0:
            continue
        li, q, fr, cls = item
        path = OUT / f"rim_sources{a.tag}_{CLASSES[j].replace(' ', '_')}.png"
        picture(fr, cls, j, path, f"{CLASSES[j]} (colour), front arc green, rest grey: landmark {li} image {q}, "
                                  f"{cnt} of {len(cls)} points")
        print(f"wrote {path}")
    (OUT / f"rim_sources{a.tag}.json").write_text(json.dumps(dict(
        ground=a.ground, classes=CLASSES, count=tot.tolist(), dist_sum=dsum.tolist(), bad=badn.tolist(),
        range_bins=rbins.tolist(), images=per_image), indent=1))


if __name__ == "__main__":
    main()
