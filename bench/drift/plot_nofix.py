"""True position error against distance driven, for runs of bench/drift/nofix.py.

    python bench/drift/plot_nofix.py OUT.png RUN_ID [RUN_ID ...]

One row per run: left, the error |true - believed| against the odometer,
with the drift model's line (drift rate x distance, A24 Eq. 5) and the
activity at turn-home marked; right, the true and believed tracks.
"""
import math
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sim.record import POSE_COLUMNS, load

C = {k: i for i, k in enumerate(POSE_COLUMNS)}
HOME = 3


def main():
    out, runs = sys.argv[1], sys.argv[2:]
    fig, ax = plt.subplots(len(runs), 2, figsize=(13, 4.6 * len(runs)), squeeze=False)
    for row, rid in enumerate(runs):
        r = load(rid)
        sid, P = next(iter(r["poses"].items()))
        so = next(s for s in r["sorties"] if s["sortie_id"] == sid)
        slip = so["slip"]
        odo = P[:, C["odo"]]
        ex, ey = P[:, C["bx"]] - P[:, C["x"]], P[:, C["by"]] - P[:, C["y"]]
        err = np.hypot(ex, ey)
        a = ax[row, 0]
        a.plot(odo / 1000, err, lw=1, label="true error |believed - true|")
        a.plot(odo / 1000, slip * odo, "k--", lw=1, label=f"drift rate x distance ({100 * slip:.1f}%)")
        if "drift_dir_deg" in so:
            th = math.radians(so["drift_dir_deg"])
            a.plot(odo / 1000, ex * math.cos(th) + ey * math.sin(th), lw=0.8, alpha=0.7,
                   label=f"error along the drawn direction ({so['drift_dir_deg']:.0f} deg)")
        home = np.flatnonzero(P[:, C["activity"]] == HOME)
        if len(home):
            a.axvline(odo[home[0]] / 1000, color="r", lw=0.8, label="turn home")
        a.set_xlabel("distance driven, km")
        a.set_ylabel("m")
        a.set_title(f"{rid}: {so['outcome']}, end error {err[-1]:.1f} m after {odo[-1] / 1000:.2f} km")
        a.legend(fontsize=8, loc="upper left")
        a.grid(alpha=0.3)
        b = ax[row, 1]
        b.plot(P[:, C["x"]], P[:, C["y"]], lw=0.8, label="true")
        b.plot(P[:, C["bx"]], P[:, C["by"]], lw=0.8, alpha=0.7, label="believed (dead reckoning)")
        b.plot(*r["dock_true"], "k*", ms=10, label="dock")
        b.set_aspect("equal")
        b.legend(fontsize=8)
        b.set_title("tracks, world frame (m)")
    fig.tight_layout()
    fig.savefig(out, dpi=90)
    print(out)


if __name__ == "__main__":
    main()
