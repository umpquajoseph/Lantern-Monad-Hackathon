"""Render every camera frame along a recorded sortie's true track once and keep the detected rims.

A filter variant can then be replayed over the same images in seconds
(bench/camera/track_replay.py). Frames: one every Settings.sighting_spacing_m of the
odometer (the drive frames of docs/spec.md step 5) and every recorded fix image, each at
its recorded true pose and heading.

  python bench/camera/perceive_track.py paper5-w1-c336-d1-n1-f108-on-r0 [more runs] [--turn 50]
--turn DEG adds, at every spot, a frame turned DEG to each side (frames column 6: the turn, degrees).
Out: DATA/camera_bench/tracks/<run>[-turn<DEG>].npz
"""
from __future__ import annotations

import argparse
import time

import numpy as np

import common  # noqa: F401  (puts the repo on sys.path)
from sim import record
from sim.camera import CameraNav
from sim.ground import Ground
from sim.settings import Settings
from sim.terrain import DATA

OUT = DATA / "camera_bench" / "tracks"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--turn", type=float, default=0.0)
    a = ap.parse_args()
    for run in a.runs:
        rec = record.load(run)
        g = Ground.load(rec["ground"])
        nav = CameraNav(g, Settings(), np.random.default_rng(1))
        sid = rec["sorties"][0]["sortie_id"]
        P = rec["poses"][sid].astype(float)         # t x y bx by heading r95 energy activity odo since_fix fix
        frames = []                                 # (odo, x, y, heading, is_fix)
        nxt = 10.0
        for row in P:
            if row[9] >= nxt:
                frames.append((row[9], row[1], row[2], row[5], 0, -1))
                nxt = row[9] + 10.0
        t_odo = (P[:, 0], P[:, 9])
        fix_map = {}
        for e in rec["events"]:
            if e["type"] in ("fix_start", "pass_start"):
                fix_map[e["fix"]] = e["map_id"]
            if e["type"] == "fix_image":
                frames.append((float(np.interp(e["t"], *t_odo)), *e["true"], 1, fix_map.get(e["fix"], -1)))
        frames.sort()
        turns = (0.0, -a.turn, a.turn) if a.turn > 0 else (0.0,)
        frames = [(*f[:3], f[3] + np.radians(d), *f[4:], d) for f in frames for d in turns]
        t0 = time.perf_counter()
        pts, comp, idx = [], [], []
        for i, f in enumerate(frames):
            rs = nav._perceive((f[1], f[2], f[3]))["rims"]
            if rs.n:
                pts.append(rs.rover[:, :2])
                comp.append(rs.comp)
                idx.append(np.full(rs.n, i))
            if i % 300 == 0:
                print(f"  {run}: {i}/{len(frames)} frames, {time.perf_counter() - t0:.0f} s", flush=True)
        np.savez(OUT / f"{run}{f'-turn{a.turn:g}' if a.turn > 0 else ''}.npz", frames=np.array(frames), pts=np.concatenate(pts), comp=np.concatenate(comp),
                 idx=np.concatenate(idx), track=P[:, [9, 1, 2]], cmap=np.array(rec["crater_map_start"]),
                 cmap_truth=np.array(rec["crater_map_truth"]), craters=g.craters,
                 map_err_px=rec["settings"].get("map_err_px", 1.0))
        print(f"{run}: {len(frames)} frames, {time.perf_counter() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
