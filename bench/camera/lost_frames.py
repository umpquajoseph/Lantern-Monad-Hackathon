"""What the camera saw while a sortie got lost: one fix image per fix, re-rendered at its true pose.

Drawn on each frame (the frame's own stereo rims, classified as in false_rims.py):
- green: rim points within 1 m of a mapped crater's true rim; cyan: of an
  unmapped crater's; red / orange / magenta: false points from a true
  occlusion / a stereo hole / a stereo range error;
- white line: the landmark's true front rim;
- yellow line: the landmark's front rim as the filter expects to see it, i.e.
  its mapped position moved by the belief's error (map point - belief + truth).
  The update pulls the rims toward the yellow line.

Title: fix number, landmark diameter, the belief's error before and after this image.

  python bench/camera/lost_frames.py dev-camp-camera-a24 S2-01 --fixes 1,2,3,4,5,6,7,8
"""
from __future__ import annotations

import argparse
import json

import cv2
import numpy as np

from common import OUT, Frame, dev_map, front_arc_points
from false_rims import COLORS, classify
from sim.camera.geometry import project
from sim.ground import Ground
from sim.terrain import DATA


def draw_line(img, rg, K, g, xy, color):
    z = np.array([g.z(x, y) for x, y in xy]) + 0.05
    u, v, d = project(rg, K, np.column_stack([xy, z]))
    pts = [(int(a), int(b)) for a, b, c in zip(u, v, d) if c > 0 and 0 <= a < K.w and 0 <= b < K.h]
    for p, q in zip(pts[:-1], pts[1:]):
        if abs(p[0] - q[0]) < 60:
            cv2.line(img, p, q, color, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("sortie")
    ap.add_argument("--fixes", default="1,2,3,4,5,6,7,8")
    a = ap.parse_args()
    rec = json.loads((DATA / "runs" / a.run / "record.json").read_text())
    g = Ground.load(rec["ground"])
    fr = Frame(g)
    cmap = np.array(rec["crater_map_start"])
    ctruth = np.array(rec["crater_map_truth"])
    _, rows = dev_map()
    mapped = set(int(r) for r in rows)
    ev = [e for e in rec["events"] if e.get("sortie") == a.sortie]
    tiles = []
    for fx in [int(x) for x in a.fixes.split(",")]:
        imgs = [e for e in ev if e["type"] == "fix_image" and e["fix"] == fx]
        st = [e for e in ev if e["type"] == "fix_start" and e["fix"] == fx]
        if not imgs or not st:
            continue
        e = imgs[len(imgs) // 2]
        mid = st[0]["map_id"]
        true = np.array(e["true"])
        bel = np.array(e["before"][:2])
        o = fr.run(tuple(true), np.random.default_rng(e["frame"]))
        img = cv2.cvtColor(o["enh"], cv2.COLOR_GRAY2BGR)
        if o["rims"].n:
            lab, _, _ = classify(fr, g, o, tuple(true), mapped)
            for c, col in COLORS.items():
                for u, v in o["rims"].uv[lab == c]:
                    cv2.circle(img, (int(u), int(v)), 2, col, -1)
        draw_line(img, o["rig"], fr.K, g, front_arc_points(ctruth[mid], true[2]), (255, 255, 255))
        draw_line(img, o["rig"], fr.K, g, front_arc_points(cmap[mid], true[2]) - bel + true[:2], (0, 255, 255))
        img = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)[:300]
        e0 = np.hypot(*(np.array(e["before"][:2]) - true[:2]))
        e1 = np.hypot(*(np.array(e["after"][:2]) - true[:2]))
        cv2.putText(img, f"{a.sortie} fix {fx}  D {cmap[mid, 2]:.1f} m  err {e0:.1f} -> {e1:.1f} m",
                    (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        tiles.append(img)
        print(f"fix {fx}: frame {e['frame']}, landmark {mid} D {cmap[mid, 2]:.1f} m, error {e0:.1f} -> {e1:.1f} m, "
              f"rims {o['rims'].n}", flush=True)
    if len(tiles) % 2:
        tiles.append(np.zeros_like(tiles[0]))
    sheet = np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])
    out = OUT / f"lost_frames_{a.run}_{a.sortie}.jpg"
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print("wrote", out)


if __name__ == "__main__":
    main()
