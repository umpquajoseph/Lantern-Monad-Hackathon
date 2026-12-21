"""Every camera frame of a recorded sortie, rendered again and kept as rim points.

Frames are the sortie's own: each fix image at its recorded true pose, and a
drive frame every Settings.sighting_spacing_m driven outside fixes. Each frame
holds the true pose, the odometry displacement since the last frame (world
frame, heading exact) and the rim points in the level rover frame, so a
filter can be replayed on a sortie in seconds.

  python bench/recovery/cache_frames.py paper5-w1-c336-d2-n1-f108-on-r0
Out: DATA/runs/recover-cache/<run>.npz
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sim.camera import CameraNav  # noqa: E402
from sim.ground import Ground  # noqa: E402
from sim.record import POSE_COLUMNS, RUNS_DIR, load  # noqa: E402
from sim.settings import Settings  # noqa: E402

C = {k: i for i, k in enumerate(POSE_COLUMNS)}


def main(run):
    r = load(run)
    P = np.asarray(next(iter(r["poses"].values())), np.float64)
    im = [e for e in r["events"] if e["type"] == "fix_image"]
    odo = P[:, C["odo"]]
    d = np.diff(odo, prepend=odo[0])
    b = P[:, [C["bx"], C["by"]]]
    db = np.diff(b, axis=0, prepend=b[:1])
    n = np.hypot(*db.T)
    # a step's displacement by odometry: its length along the believed direction of motion
    step = np.where((d > 1e-6)[:, None] & (n > 1e-9)[:, None], db / np.maximum(n, 1e-9)[:, None] * d[:, None], 0.0)
    nav = CameraNav(Ground.load(r["ground"]), Settings(), np.random.default_rng(1))
    lm = {}
    for e in r["events"]:
        if e["type"] in ("fix_start", "pass_start"):
            lm[e["fix"]] = e["map_id"]
    frames, pts, acc, k_im = [], [], np.zeros(2), 0
    nxt = 10.0
    t0 = time.perf_counter()
    for i in range(len(P)):
        acc += step[i]
        # a fix image writes its own pose row: no driving since the row before
        if k_im < len(im) and i > 0 and d[i] <= 1e-6 and np.hypot(*(P[i, 1:3] - im[k_im]["true"][:2])) < 0.01:
            e = im[k_im]
            k_im += 1
            pose, kind, land = tuple(e["true"]), 1, lm.get(e["fix"], -1)
        elif odo[i] >= nxt and P[i, C["fix"]] < 0:
            pose, kind, land = (P[i, 1], P[i, 2], P[i, C["heading"]]), 0, -1
        else:
            if odo[i] >= nxt:
                nxt += 10.0
            continue
        if odo[i] >= nxt:
            nxt += 10.0
        rs = nav._perceive(pose)["rims"]
        sel = np.arange(rs.n)
        frames.append([odo[i], *pose, *acc, kind, land, *b[i], P[i, C["r95"]], len(sel)])
        pts.append(np.column_stack([rs.rover[sel, :2], rs.comp[sel]]) if len(sel) else np.zeros((0, 3)))
        acc = np.zeros(2)
    out = RUNS_DIR / "recover-cache"
    out.mkdir(exist_ok=True)
    np.savez_compressed(out / f"{run}.npz", frames=np.array(frames), pts=np.concatenate(pts).astype(np.float32),
                        map=np.asarray(r["crater_map_start"]), truth=np.asarray(r["crater_map_truth"]),
                        dock=np.asarray(r["dock_map"]))
    print(run, len(frames), "frames,", k_im, "of", len(im), "fix images,", f"{time.perf_counter() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    for a in sys.argv[1:]:
        main(a)
