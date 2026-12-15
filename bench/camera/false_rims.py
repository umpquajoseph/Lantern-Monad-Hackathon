"""Where the false rim points come from, at four ground roughnesses.

Poses: every k-th fix image of the two-Scout camera campaign (its record's
`fix_image` true poses), so the views are the ones the filter was fed. Each
pose is rendered on grounds identical but for the fractal roughness
(docs/terrain/position.md row 3: 0, 0.021, 0.035, 0.048 m rms; the camera
texture scales with it, row 12), with the same image noise seed.

Each frame is run twice through the same detector (sim/camera/rims.py):
- on stereo (what the Scout gets);
- on the renderer's true depth turned into disparity (geometry alone).

A kept rim point is "true" if it lies within 1 m of a true crater rim
(any crater stamped in the ground), split into mapped and unmapped craters.
Every other kept stereo point is false, and is traced to one of:
- occlusion: the true depth has a discontinuity mark within 3 px: the ground
  itself hides ground behind it at this pose;
- hole: the next ranged pixel up its column is 2 or more rows away, so the
  jump is measured across a stereo hole (A24 sec. III-D searches "with holes
  removed");
- range: neither; adjacent ranged pixels disagree in range where the true
  surface is continuous.

  python bench/camera/false_rims.py --run dev-camp-camera-a24 --every 20
"""
from __future__ import annotations

import argparse
import json

import cv2
import numpy as np

from common import OUT, Frame, dev_map, dist_to_rims, world_rims
from sim.camera import rims as rims_mod
from sim.terrain import DATA
from sim.ground import Ground

GROUNDS = (("0.000", "rims-r000-s89_134e-w00001"), ("0.021", "rims-r021-s89_134e-w00001"),
           ("0.035", "dev-s89_134e-w00001"), ("0.048", "rims-r048-s89_134e-w00001"))
COLORS = {"true_mapped": (0, 255, 0), "true_unmapped": (255, 255, 0), "occlusion": (0, 0, 255),
          "hole": (0, 165, 255), "range": (255, 0, 255)}


def fix_poses(run_id, every):
    rec = json.loads((DATA / "runs" / run_id / "record.json").read_text())
    ev = [e for e in rec["events"] if e["type"] == "fix_image"]
    return [(e["frame"], e["sortie"], tuple(e["true"])) for e in ev[::every]]


def truth_detect(fr: Frame, o: dict):
    """The detector on the renderer's true depth (no stereo error, no holes but the sky)."""
    fB = fr.K.f * fr.s.stereo_baseline_m
    D = o["depth"].astype(np.float32)
    disp = np.where(np.isfinite(D) & (D > 0), fB / D, np.nan).astype(np.float32)
    rng_m = D * fr.st.ray_len
    return rims_mod.detect(disp, rng_m, fr.K, o["rig"], fr.s, fr.cm)


def classify(fr: Frame, g: Ground, o: dict, pose, mapped_rows: set):
    rs = o["rims"]
    w = world_rims(o, pose)
    near = np.flatnonzero(np.hypot(g.craters[:, 0] - pose[0], g.craters[:, 1] - pose[1]) - g.craters[:, 2] / 2 < 200)
    C = g.craters[near]
    d = np.abs(np.hypot(w[:, None, 0] - C[None, :, 0], w[:, None, 1] - C[None, :, 1]) - C[None, :, 2] / 2) \
        if len(C) else np.full((len(w), 1), np.inf)
    dmin = d.min(1)
    kc = near[d.argmin(1)] if len(C) else np.full(len(w), -1)
    tr = truth_detect(fr, o)
    occ = cv2.dilate(tr.raw_mask, np.ones((7, 7), np.uint8))
    disp = o["disp"]
    lab = np.empty(rs.n, dtype=object)
    for i, (u, v) in enumerate(rs.uv):
        if dmin[i] <= 1.0:
            lab[i] = "true_mapped" if int(kc[i]) in mapped_rows else "true_unmapped"
        elif occ[v, u]:
            lab[i] = "occlusion"
        else:
            col = disp[:v, u]
            ok = np.flatnonzero(np.isfinite(col))
            gap = v - ok[-1] if len(ok) else v + 1
            lab[i] = "hole" if gap >= 2 else "range"
    rng_pts = o["range"][rs.uv[:, 1], rs.uv[:, 0]]
    return lab, rng_pts, tr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="dev-camp-camera-a24")
    ap.add_argument("--every", type=int, default=20)
    ap.add_argument("--sheet", type=int, default=4, help="frames drawn per roughness in the sheet")
    a = ap.parse_args()
    poses = fix_poses(a.run, a.every)
    _, rows = dev_map()
    mapped = set(int(r) for r in rows)
    cats = list(COLORS)
    summary = {}
    sheet_rows = []
    for rough, name in GROUNDS:
        g = Ground.load(name)
        fr = Frame(g)
        tot = {c: 0 for c in cats}
        rng_by = {c: [] for c in cats}
        truth_false, truth_true, n_img = 0, 0, 0
        false_per_img = []
        tiles = []
        for k, (frame, sortie, pose) in enumerate(poses):
            o = fr.run(pose, np.random.default_rng(frame))
            lab, rp, tr = (classify(fr, g, o, pose, mapped) if o["rims"].n
                           else (np.array([], dtype=object), np.zeros(0), None))
            n_img += 1
            for c in cats:
                m = lab == c
                tot[c] += int(m.sum())
                rng_by[c] += list(rp[m])
            false_per_img.append(int(np.isin(lab, ["occlusion", "hole", "range"]).sum()))
            if tr is None:
                tr = truth_detect(fr, o)
            if tr.n:
                wt = (tr.rover[:, :2] @ np.array([[np.cos(pose[2]), np.sin(pose[2])],
                                                   [-np.sin(pose[2]), np.cos(pose[2])]])) + np.array(pose[:2])
                dt = dist_to_rims(wt, g.craters[np.hypot(*(g.craters[:, :2] - pose[:2]).T) < 250])
                truth_true += int((dt <= 1.0).sum())
                truth_false += int((dt > 1.0).sum())
            if k < a.sheet:
                img = cv2.cvtColor(o["enh"], cv2.COLOR_GRAY2BGR)
                for c in cats:
                    m = lab == c
                    for u, v in o["rims"].uv[m]:
                        cv2.circle(img, (int(u), int(v)), 2, COLORS[c], -1)
                img = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)
                cv2.putText(img, f"rough {rough} m  {sortie} frame {frame}", (8, 22), cv2.FONT_HERSHEY_SIMPLEX,
                            0.6, (255, 255, 255), 2)
                tiles.append(img)
        sheet_rows.append(np.hstack(tiles))
        n_true = tot["true_mapped"] + tot["true_unmapped"]
        n_false = tot["occlusion"] + tot["hole"] + tot["range"]
        summary[rough] = dict(images=n_img, per_image={c: tot[c] / n_img for c in cats},
                              false_share=n_false / max(1, n_true + n_false),
                              false_per_image_median=float(np.median(false_per_img)),
                              median_range_m={c: float(np.median(rng_by[c])) if rng_by[c] else None for c in cats},
                              truth_depth_false_per_image=truth_false / n_img,
                              truth_depth_true_per_image=truth_true / n_img)
        s = summary[rough]
        print(f"roughness {rough} m, {n_img} images: rim points per image "
              + ", ".join(f"{c} {s['per_image'][c]:.0f}" for c in cats)
              + f"; false share {s['false_share']:.0%}; geometry-only detector: "
              f"{s['truth_depth_true_per_image']:.0f} true, {s['truth_depth_false_per_image']:.0f} false per image",
              flush=True)
        print("   median range of points, m: " + ", ".join(
            f"{c} {v:.1f}" for c, v in s["median_range_m"].items() if v is not None), flush=True)
    (OUT / "false_rims.json").write_text(json.dumps(dict(run=a.run, every=a.every, summary=summary), indent=1))
    sheet = np.vstack(sheet_rows)
    key = np.zeros((40, sheet.shape[1], 3), np.uint8)
    x = 8
    for c, col in COLORS.items():
        cv2.circle(key, (x + 6, 20), 6, col, -1)
        cv2.putText(key, c, (x + 18, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        x += 220
    cv2.imwrite(str(OUT / "false_rims_sheet.jpg"), np.vstack([key, sheet]), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print("wrote", OUT / "false_rims_sheet.jpg")


if __name__ == "__main__":
    main()
