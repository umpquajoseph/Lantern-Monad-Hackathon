"""What the map error costs: each test sortie beside its paper5 twin.

    python bench/maperr/analyse.py          # table, and out/maperr.png

Per sortie: the map's own error (1-sigma per axis and in diameter, measured
from the record), the outcome, the true position error where the sortie
ended, and the distance driven when the true error first passed 5, 10, 20 m.
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sim.record import RUNS_DIR

OUT = Path(__file__).parent / "out"
ERRS = (0.0, 0.5, 1.0)
PX_M = 2.0


def run_id(e, s, c, d):
    return (f"paper5-w{s}-c{c}-d{d}-n1-f108-on-r0" if e == 1.0 else f"maperr-e{round(e * 10):02d}-w{s}-c{c}-d{d}")


def read(e, s, c, d):
    p = RUNS_DIR / run_id(e, s, c, d)
    if not (p / "record.json").exists():
        return None
    r = json.loads((p / "record.json").read_text())
    k = {n: i for i, n in enumerate(r["pose_columns"])}
    P = np.load(p / "poses_S1-01.npy")
    odo, err = P[:, k["odo"]], np.hypot(P[:, k["x"]] - P[:, k["bx"]], P[:, k["y"]] - P[:, k["by"]])
    first = {m: (float(odo[np.argmax(err > m)]) if (err > m).any() else None) for m in (5, 10, 20)}
    m, t = np.array(r["crater_map_start"]), np.array(r["crater_map_truth"])
    so = r["sorties"][0]
    return dict(odo=odo, err=err, first=first, sig=(m - t).std(0), outcome=so["outcome"], km=odo[-1] / 1000,
                end=float(err[-1]), inside=float(np.mean(err <= P[:, k["r95"]])), n=len(m), truth=t,
                drift_dir=so["drift_dir_deg"], draws=r["world_draws"], box=r["ground_box"])


def inner(r):
    """The mapped craters 10 m or more inside the ground: a crater on the edge joins the map or not with its map error."""
    t, (x0, x1, y0, y1) = r["truth"], r["box"]
    return t[(t[:, 0] > x0 + 10) & (t[:, 0] < x1 - 10) & (t[:, 1] > y0 + 10) & (t[:, 1] < y1 - 10)]


def main():
    f = lambda v: "never" if v is None else f"{v / 1000:.1f}"
    rows = {}
    for d in (2, 1):
        print(f"\ntrue drift {d}%\nseed dens | map err px: measured sd x y d (m) | outcome km | end err m | first past 5, 10, 20 m (km) | inside bound")
        for s in (1, 2, 3):
            for c in (336, 1540):
                for e in ERRS:
                    r = read(e, s, c, d)
                    if r is None:
                        continue
                    rows[e, s, c, d] = r
                    twin = rows.get((ERRS[0], s, c, d))
                    if twin is not None:       # same craters and same drift direction as the exact-map twin
                        assert np.array_equal(inner(twin), inner(r)) and twin["draws"] == r["draws"]
                    print(f"{s} {c:5d} | {e:.1f}: {r['sig'][0]:.2f} {r['sig'][1]:.2f} {r['sig'][2]:.2f} | {r['outcome']:5s} "
                          f"{r['km']:.1f} | {r['end']:6.1f} | {f(r['first'][5])}, {f(r['first'][10])}, {f(r['first'][20])} | {r['inside']:.0%}")
        for e in ERRS:
            v = [r for (ee, s, c, dd), r in rows.items() if ee == e and dd == d]
            if v:
                q = [r["first"][20] / 1000 if r["first"][20] is not None else np.inf for r in v]
                print(f"  map error {e * PX_M:.0f} m: {sum(r['outcome'] == 'home' for r in v)} of {len(v)} home; first past 20 m, median "
                      f"{np.median(q):.1f} km; {sum(np.isinf(q))} never past 20 m")
    OUT.mkdir(exist_ok=True)
    col = {0.0: "#1b7837", 0.5: "#e08214", 1.0: "#7b3294"}
    ds = [d for d in (2, 1) if any(k[3] == d for k in rows)]
    fig, ax = plt.subplots(len(ds), 2, figsize=(11, 4 * len(ds)), squeeze=False, sharex=True, sharey=True)
    for i, d in enumerate(ds):
        for j, c in enumerate((336, 1540)):
            for (e, s, cc, dd), r in rows.items():
                if cc == c and dd == d:
                    ax[i, j].semilogy(r["odo"] / 1000, np.maximum(r["err"], 0.3), color=col[e], lw=1.1,
                                      ls={1: "-", 2: "--", 3: ":"}[s])
            ax[i, j].axhline(20, color="0.4", lw=0.8)
            ax[i, j].set_title(f"{d}% drift, {c} craters per km2", fontsize=10)
            ax[i, j].grid(alpha=0.25)
        ax[i, 0].set_ylabel("true position error, m")
    for a in ax[-1]:
        a.set_xlabel("distance driven, km")
    ax[0, 0].legend(handles=[plt.Line2D([], [], color=col[e], label=f"map error {e * PX_M:.0f} m") for e in ERRS]
                    + [plt.Line2D([], [], color="k", ls=l, label=f"seed {s}") for s, l in ((1, "-"), (2, "--"), (3, ":"))]
                    + [plt.Line2D([], [], color="0.4", lw=0.8, label="20 m")], fontsize=7, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "maperr.png", dpi=110)


if __name__ == "__main__":
    main()
