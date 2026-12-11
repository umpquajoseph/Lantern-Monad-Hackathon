"""Plot one sortie's path start to finish: where the Scout really drove,
where it believed it was, and the goals it was driving to.

    python bench/path_plot.py <batch> <run> <sortie> [--out file.png] [--t0 h --t1 h]

Left: the map. True track coloured by hours since launch, believed track
dashed grey, goals (the waypoints it was steering for, believed frame) as
small squares joined in order, fix landmarks as circles, given-up
waypoints as crosses, the find and the turn-back as labelled markers.
Right: true position error and the stored 95th-percentile bound against
time, with the activity underneath.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ACT_NAMES = ["descent", "survey", "return", "check", "reading", "drill", "search", "docked", "waiting"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("batch")
    ap.add_argument("run")
    ap.add_argument("sortie")
    ap.add_argument("--out", default=None)
    ap.add_argument("--t0", type=float, default=None, help="hours since launch, window start")
    ap.add_argument("--t1", type=float, default=None, help="hours since launch, window end")
    a = ap.parse_args()

    d = ROOT / "data" / "campaigns" / a.batch / a.run
    rec = json.loads((d / "record.json").read_text())
    st = np.load(d / "steps.npz")[f"{a.sortie}.step"].astype(np.float64)
    t0 = st[0, 0]
    h = (st[:, 0] - t0) / 3600.0
    keep = np.ones(len(st), bool)
    if a.t0 is not None:
        keep &= h >= a.t0
    if a.t1 is not None:
        keep &= h <= a.t1
    s, hk = st[keep], h[keep]
    tx, ty, ex, ey = s[:, 1], s[:, 2], s[:, 4], s[:, 5]
    gx, gy, act = s[:, 10], s[:, 11], s[:, 9].astype(int)
    ev = [e for e in rec["events"] if e["sortie_id"] == a.sortie
          and (a.t0 is None or (e["t"] - t0) / 3600 >= a.t0) and (a.t1 is None or (e["t"] - t0) / 3600 <= a.t1)]

    fig, (ax, bx) = plt.subplots(1, 2, figsize=(16, 9), gridspec_kw={"width_ratios": [1.3, 1]})
    pts = np.column_stack([tx, ty])
    seg = np.stack([pts[:-1], pts[1:]], axis=1)
    from matplotlib.collections import LineCollection
    lc = LineCollection(seg, cmap="viridis", array=hk[:-1], linewidths=1.6)
    ax.add_collection(lc)
    fig.colorbar(lc, ax=ax, label="hours since launch (true track)", shrink=0.7)
    ax.plot(ex, ey, "--", color="0.6", lw=0.8, label="believed track")
    # Goals in the order they were steered for.
    chg = np.r_[True, (np.diff(gx) != 0) | (np.diff(gy) != 0)]
    ax.plot(gx[chg], gy[chg], "-s", color="tab:red", ms=2.5, lw=0.5, alpha=0.6, label="goals (believed frame)")
    for e in ev:
        if e["type"] == "check" and e.get("landmark"):
            cx, cy, dd = e["landmark"]
            ax.add_patch(plt.Circle((cx, cy), dd / 2, fill=False, color="tab:green" if e["fixed"] else "tab:orange", lw=0.8))
        elif e["type"] == "waypoint_skipped":
            ax.plot(*e["goal"], "x", color="k", ms=6)
        elif e["type"] in ("find", "turn_back", "drill", "search_start"):
            ax.plot(e["x"], e["y"], "*", color="magenta", ms=14)
            ax.annotate(f'{e["type"]} {(e["t"] - t0) / 3600:.1f} h', (e["x"], e["y"]), fontsize=9, color="magenta",
                        xytext=(6, 6), textcoords="offset points")
    ax.plot(*rec["world"]["dock"][:2] if "world" in rec and "dock" in rec["world"] else (np.nan, np.nan), "kD")
    ax.plot([], [], "o", mfc="none", color="tab:green", label="fix landmark, fixed")
    ax.plot([], [], "o", mfc="none", color="tab:orange", label="fix landmark, no fix")
    ax.plot([], [], "x", color="k", label="waypoint given up")
    ax.set_aspect("equal")
    ax.autoscale()
    ax.legend(loc="best", fontsize=8)
    ax.set_title(f"{a.batch} {a.run} {a.sortie}: path")

    err = np.hypot(tx - ex, ty - ey)
    bx.plot(hk, err, color="k", lw=1, label="true error (m)")
    bx.plot(hk, np.load(d / "steps.npz")[f"{a.sortie}.bound_stored"][keep], color="tab:blue", lw=1,
            label="stored 95% bound (m)")
    top = max(1.0, float(np.nanmax(err)) * 1.1)
    for k, name in enumerate(ACT_NAMES):
        m = act == k
        if m.any():
            bx.scatter(hk[m], np.full(m.sum(), -0.04 * top * (1 + k % 4)), s=2, label=name)
    for e in ev:
        if e["type"] in ("find", "turn_back"):
            bx.axvline((e["t"] - t0) / 3600, color="magenta", lw=0.8)
    bx.set_xlabel("hours since launch")
    bx.set_ylim(-0.2 * top, top)
    bx.legend(fontsize=8, markerscale=4)
    bx.set_title("position error and activity")
    out = Path(a.out) if a.out else d / f"path_{a.sortie}.png"
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    print(out)


if __name__ == "__main__":
    main()
