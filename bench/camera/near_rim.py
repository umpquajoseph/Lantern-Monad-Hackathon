"""Why is a landmark's near rim not detected from 3 m? One fix image of a recorded sortie, four panels:

1. the raw left image (8-bit, as the sensor gives it); the landmark's true front rim in white;
2. stereo: grey where SGBM gave a disparity, red where saturated (255 DN, no range), blue where no match;
3. rim marks of the detector on stereo (green) and on the renderer's true depth (magenta);
4. the true depth, 0-20 m.

Printed: share of pixels within 1 m of the true front rim (on the ground) that are saturated, unmatched or ranged.

  python bench/camera/near_rim.py dev-camp-camera-a24 S2-01 14
"""
from __future__ import annotations

import json
import sys

import cv2
import numpy as np

from common import OUT, Frame, front_arc_points
from false_rims import truth_detect
from lost_frames import draw_line
from sim.camera.geometry import project
from sim.ground import Ground
from sim.terrain import DATA


def main():
    run, sid, frame = sys.argv[1], sys.argv[2], int(sys.argv[3])
    rec = json.loads((DATA / "runs" / run / "record.json").read_text())
    g = Ground.load(rec["ground"])
    fr = Frame(g)
    ev = [e for e in rec["events"] if e.get("sortie") == sid]
    e = [x for x in ev if x["type"] == "fix_image" and x["frame"] == frame][0]
    mid = [x for x in ev if x["type"] == "fix_start" and x["fix"] == e["fix"]][0]["map_id"]
    c = np.array(rec["crater_map_truth"][mid])
    true = np.array(e["true"])
    o = fr.run(tuple(true), np.random.default_rng(frame))
    K, rg = fr.K, o["rig"]
    arc = front_arc_points(c, true[2], 0.05)
    # pixels of the true front rim band (ground within 1 m outside the rim)
    band = np.zeros((K.h, K.w), np.uint8)
    for dr in np.linspace(-0.2, 1.0, 13):
        p = c[:2] + (arc - c[:2]) * (1 + dr / (c[2] / 2))
        z = np.array([g.z(x, y) for x, y in p]) + 0.02
        u, v, d = project(rg, K, np.column_stack([p, z]))
        ok = (d > 0) & (u >= 0) & (u < K.w) & (v >= 0) & (v < K.h)
        band[v[ok].astype(int), u[ok].astype(int)] = 1
    band = cv2.dilate(band, np.ones((3, 3), np.uint8))
    sat = o["left"] >= 255
    nomatch = ~np.isfinite(o["disp"]) & ~sat
    vis = band.astype(bool) & np.isfinite(o["depth"])
    n = vis.sum()
    rng_true = o["depth"][vis]
    print(f"{sid} frame {frame}: camera {np.hypot(*(true[:2] - c[:2])) - c[2] / 2:.1f} m from the rim of a "
          f"{c[2]:.1f} m crater; front-rim band {n} px at true depth {np.nanmedian(rng_true):.1f} m: "
          f"saturated {(sat & vis).sum() / max(n, 1):.0%}, unmatched {(nomatch & vis).sum() / max(n, 1):.0%}, "
          f"ranged {(np.isfinite(o['disp']) & vis).sum() / max(n, 1):.0%}")
    tr = truth_detect(fr, o)
    print(f"  rim marks kept: stereo {o['rims'].n}, of them in the band {band[o['rims'].uv[:, 1], o['rims'].uv[:, 0]].sum() if o['rims'].n else 0}; "
          f"true depth {tr.n}, in the band {band[tr.uv[:, 1], tr.uv[:, 0]].sum() if tr.n else 0}")
    p1 = cv2.cvtColor(o["left"], cv2.COLOR_GRAY2BGR)
    draw_line(p1, rg, K, g, arc, (255, 255, 255))
    p2 = np.full((K.h, K.w, 3), 90, np.uint8)
    p2[np.isfinite(o["disp"])] = (200, 200, 200)
    p2[sat] = (0, 0, 255)
    p2[nomatch] = (255, 80, 0)
    draw_line(p2, rg, K, g, arc, (255, 255, 255))
    p3 = cv2.cvtColor(o["enh"], cv2.COLOR_GRAY2BGR)
    for u, v in tr.uv:
        cv2.circle(p3, (int(u), int(v)), 2, (255, 0, 255), -1)
    for u, v in o["rims"].uv:
        cv2.circle(p3, (int(u), int(v)), 2, (0, 255, 0), -1)
    draw_line(p3, rg, K, g, arc, (255, 255, 255))
    d = np.nan_to_num(o["depth"], nan=20.0)
    p4 = cv2.applyColorMap((255 * np.clip(d / 20.0, 0, 1)).astype(np.uint8), cv2.COLORMAP_TURBO)
    draw_line(p4, rg, K, g, arc, (255, 255, 255))
    labels = ["raw left, true front rim white", "stereo: grey ranged, red saturated, blue no match",
              "rim marks: green stereo, magenta true depth", "true depth 0-20 m"]
    ps = []
    for p, t in zip((p1, p2, p3, p4), labels):
        p = cv2.resize(p, (K.w // 2, K.h // 2), interpolation=cv2.INTER_AREA)
        cv2.putText(p, t, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        ps.append(p)
    out = OUT / f"near_rim_{sid}_{frame}.jpg"
    cv2.imwrite(str(out), np.vstack([np.hstack(ps[:2]), np.hstack(ps[2:])]), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print("wrote", out)


if __name__ == "__main__":
    main()
