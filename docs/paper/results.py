"""The navigation section's numbers and figure from the three batches (docs/paper/build_area3.py reads them).

    python docs/paper/results.py            # paper6-base (published), paper6-all (every crater in
                                            # view), paper6-wide (that and an image to each side)

Writes docs/paper/results.json and docs/paper/figures/section4_fig1.png. Only cells finished
in EVERY batch are counted, so part-finished batches are compared like for like; "complete" says
whether every cell is in.
"""
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sim.record import RUNS_DIR

HERE = Path(__file__).parent
BATCHES = {"published": "paper6-base", "joint": "paper6-all", "side": "paper6-wide"}
TURN_DEG, TURN_DEG_S = 200.0, 5.0      # out to 50 deg one side, across to the other and back; the rate is assumed
SEEDS, DENS, DRIFT, SPACING = (1, 2, 3), (106, 336, 1540), (1, 2, 3, 4), (80, 108, 348)
GRID = np.arange(0.0, 9001.0, 50.0)


def one(job):
    """One sortie (one Scout, one sortie a run), from its record."""
    key, rid = job
    d = RUNS_DIR / rid
    try:
        r = json.loads((d / "record.json").read_text())
        P = np.load(d / "poses_S1-01.npy").astype(float)
    except FileNotFoundError:
        return key, None
    c = {k: i for i, k in enumerate(r["pose_columns"])}
    odo, err = P[:, c["odo"]], np.hypot(P[:, c["x"]] - P[:, c["bx"]], P[:, c["y"]] - P[:, c["by"]])
    s, so = r["settings"], r["sorties"][0]
    home = [e for e in r["events"] if e["type"] == "home"]
    ok = bool(home and home[0]["outcome"] == "home"
              and home[0]["energy_wh"] >= s["battery_kwh"] * 1000 * s["reserve_frac"])
    cut = [e["odo_spent"] for e in r["events"] if e["type"] == "fix_end"]
    k = np.minimum(np.searchsorted(odo, GRID), len(odo) - 1)
    finds = [float(np.hypot(e["believed"][0] - e["true"][0], e["believed"][1] - e["true"][1]))
             for e in r["events"] if e["type"] == "find"]
    return key, dict(home=ok, outcome=so["outcome"], km=float(odo[-1] / 1000), end=float(err[-1]), max=float(err.max()),
                     median=float(np.median(err)), inside=float(np.mean(err <= P[:, c["r95"]])),
                     bound=float(np.median(P[:, c["r95"]])), circle_m=float(sum(cut)), finds=finds,
                     images=sum(e["type"] == "fix_image" for e in r["events"]),
                     hours=float(so["t_end"] - so["t_start"]) / 3600,
                     past10=(float(odo[np.argmax(err > 10)]) if (err > 10).any() else None),
                     back5=bool((err > 10).any() and (err[np.argmax(err > 10):] < 5).any()),
                     err=[None if g > odo[-1] else round(float(err[i]), 2) for g, i in zip(GRID, k)])


def load():
    jobs = [((m, s, c, d, f), f"{b}-w{s}-c{c}-d{d}-n1-f{f}-on-r0") for m, b in BATCHES.items()
            for s in SEEDS for c in DENS for d in DRIFT for f in SPACING]
    with ProcessPoolExecutor(3) as ex:
        got = {k: v for k, v in ex.map(one, jobs, chunksize=6) if v}
    cells = [(s, c, d, f) for s in SEEDS for c in DENS for d in DRIFT for f in SPACING
             if all((m, s, c, d, f) in got for m in BATCHES)]
    return got, cells


def summary(got, cells):
    def group(m, pick):
        v = [got[(m, *k)] for k in cells if pick(*k)]
        if not v:
            return None
        return dict(n=len(v), home=sum(x["home"] for x in v), end_median=float(np.median([x["end"] for x in v])),
                    inside_median=float(np.median([x["inside"] for x in v])),
                    inside_mean=float(np.mean([x["inside"] for x in v])),
                    past20=sum(x["max"] > 20 for x in v), past20_home=sum(x["home"] and x["max"] > 20 for x in v),
                    bound_median=float(np.median([x["bound"] for x in v])),
                    circle_share=float(sum(x["circle_m"] for x in v) / sum(x["km"] * 1000 for x in v)),
                    past10=sum(x["past10"] is not None for x in v),
                    past10_home=sum(x["home"] and x["past10"] is not None for x in v), back5=sum(x["back5"] for x in v),
                    hours_median=float(np.median([x["hours"] for x in v])),
                    hours_turn=float(np.median([x["hours"] + x["images"] * TURN_DEG / TURN_DEG_S / 3600 for x in v])),
                    hours_1min=float(np.median([x["hours"] + x["images"] / 60 for x in v])),
                    hours_3min=float(np.median([x["hours"] + 3 * x["images"] / 60 for x in v])),
                    images_median=float(np.median([x["images"] for x in v])))
    out = {"complete": len(cells) == 108, "cells": len(cells)}
    for m in BATCHES:
        o = out[m] = {"all": group(m, lambda s, c, d, f: True)}
        o["home_only_end_max"] = max([got[(m, *k)]["end"] for k in cells if got[(m, *k)]["home"]], default=None)
        for d in DRIFT:
            o[f"d{d}"] = group(m, lambda s, c, dd, f: dd == d)
            for c in DENS:
                o[f"c{c}-d{d}"] = group(m, lambda s, cc, dd, f: (cc, dd) == (c, d))
            for f in SPACING:
                o[f"f{f}-d{d}"] = group(m, lambda s, c, dd, ff: (ff, dd) == (f, d))
                for c in DENS:
                    o[f"c{c}-f{f}-d{d}"] = group(m, lambda s, cc, dd, ff: (cc, ff, dd) == (c, f, d))
        for f in SPACING:
            o[f"f{f}"] = group(m, lambda s, c, d, ff: ff == f)
        for s in SEEDS:
            o[f"s{s}"] = group(m, lambda ss, c, d, f: ss == s)
        for k in ("home", "lost"):
            v = [got[(m, *q)] for q in cells if got[(m, *q)]["home"] == (k == "home")]
            o[f"inside_{k}"] = float(np.median([x["inside"] for x in v])) if v else None
            f = sum((x["finds"] for x in v), [])
            o[f"finds_{k}"] = dict(n=len(f), p95=float(np.percentile(f, 95)) if f else None)
    out["side_vs_joint"] = {f"d{d}": dict(
        gained=sum(got[("side", *k)]["home"] and not got[("joint", *k)]["home"] for k in cells if k[2] == d),
        lost=sum(got[("joint", *k)]["home"] and not got[("side", *k)]["home"] for k in cells if k[2] == d)) for d in DRIFT}
    return out


def home_counts(pattern):
    """Scouts home with the reserve and Scouts flown, over every single-sortie run whose name matches."""
    n = home = 0
    for p in RUNS_DIR.iterdir():
        if re.fullmatch(pattern, p.name) and (p / "record.json").exists():
            r = json.loads((p / "record.json").read_text())
            need = r["settings"]["battery_kwh"] * 1000 * r["settings"]["reserve_frac"]
            home += any(e["type"] == "home" and e["outcome"] == "home" and e["energy_wh"] >= need for e in r["events"])
            n += 1
    return dict(n=n, home=home)


def images_h(pattern):
    """Median hours of a sortie before drilling with a 1 min stop at every image position, at fixes and between them."""
    h = []
    for q in RUNS_DIR.iterdir():
        if re.fullmatch(pattern, q.name) and (q / "record.json").exists():
            r = json.loads((q / "record.json").read_text())
            so = r["sorties"][0]
            h.append((so["t_end"] - so["t_start"]) / 3600 + sum(e["type"] in ("fix_image", "drive_image") for e in r["events"]) / 60)
    return float(np.median(h))


def new_fields():
    """Sorties on crater fields outside Table 1, at 336 and 1,540 craters per km2 with fixes from 80 and 108 m.

    camera-*: map-wide matching on fields 4 to 6, two draws of camera noise. lidar-*: fields 11 to 16 at 3% drift, with
    and without the lidar finding position; both use the corrected filter arithmetic (joint_fit_settled).
    side-*: fields 7 to 12 at 3% drift, with and without side images along the whole drive (drive_wide_deg) and routes
    out and home from mapped crater to mapped crater (stepping_stones).
    """
    cell = r"-w{}-c(336|1540)-d{}-n1-f(80|108)-on-r\d"
    out = {f"camera-d{d}": home_counts("(confirm-all|draw2-start)" + cell.format("[456]", d)) for d in (2, 3)}
    out["lidar-off"] = home_counts("fit" + cell.format(r"1\d", 3))
    out["lidar-on"] = home_counts("lidfit" + cell.format(r"1\d", 3))
    side = cell.format("([7-9]|1[0-2])", 3).replace(r"-r\d", "-r0")
    out["side-off"], out["side-on"] = home_counts("h3-base" + side), home_counts("h3-stones" + side)
    out["side-on"]["hours_1min"] = images_h("h3-stones" + side)
    return out


def shared_map():
    """Craters added to the shared map in the three-Scout campaigns where a second Scout checks reported craters."""
    recs = [json.loads((p / "record.json").read_text()) for p in RUNS_DIR.iterdir()
            if re.fullmatch(r"corr(3-a|3-b|4-on)-w\d-.*", p.name) and (p / "record.json").exists()]
    return dict(sorties=sum(len(r["sorties"]) for r in recs),
                added=sum(e["type"] == "crater_added" for r in recs for e in r["events"]))


# One hue a method; the two PROSPECT methods take the cool pair (palette validator: all checks pass on white).
COL = {"published": "#eb6834", "joint": "#2a78d6", "side": "#4a3aa7"}
NAME = {"published": "Published method [2, 8]", "joint": "Map-wide matching",
        "side": "Map-wide, side images"}
INK, INK2, GRIDC = "#0b0b0b", "#52514e", "#e1e0d9"


def figure(got, cells, path):
    """(a) position error along the sortie at 2% drift; (b) share home against drift. 11 pt type at full size."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"], "font.size": 11,
                         "axes.titlesize": 11, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.5, 3.0), layout="constrained", gridspec_kw=dict(width_ratios=[1.12, 1]))
    x = GRID / 1000
    for m in ("published", "joint"):
        E = np.array([[np.nan if v is None else v for v in got[(m, *k)]["err"]] for k in cells if k[2] == 2], float)
        if not len(E):
            continue
        for e in E:
            a.plot(x, np.maximum(e, 0.5), color=COL[m], lw=0.5, alpha=0.28)
        n = np.sum(~np.isnan(E), 0)
        w = max(int(np.argmax(n < 0.95 * len(E))), 1)       # the median stops when 5% of the Scouts have
        a.plot(x[:w], np.nanmedian(E[:, :w], 0), color=COL[m], lw=2.2)
    a.axhline(20, color=INK2, lw=0.9, ls=(0, (4, 3)))
    a.text(8.0, 21.5, "20 m", ha="right", va="bottom", color=INK2)
    a.set(yscale="log", ylim=(0.5, 400), xlim=(0, 8), xlabel="distance driven, km", ylabel="position error, m")
    a.set_yticks([1, 10, 100], ["1", "10", "100"])
    a.set_title("(a) Error at 2% drift", loc="left", color=INK)
    a.grid(axis="y", color=GRIDC, lw=0.6)
    for i, m in enumerate(BATCHES):
        for j, d in enumerate(DRIFT):
            v = [got[(m, *k)]["home"] for k in cells if k[2] == d]
            if v:
                h, at, per_drift = sum(v), j + (i - 1) * 0.29, len(v)
                b.bar(at, h, 0.26, color=COL[m], label=NAME[m] if j == 0 else None)
                b.annotate(f"{sum(v)}", (at, h), textcoords="offset points", xytext=(0, 2), ha="center", color=INK, fontsize=9.5)
    b.set_xticks(range(4), [f"{d}%" for d in DRIFT])
    b.set(ylim=(0, per_drift * 1.12), xlabel="odometry drift", ylabel=f"Scouts home, out of {per_drift}")
    b.set_yticks([0, per_drift // 3, 2 * per_drift // 3, per_drift])
    b.set_title(f"(b) Home with the reserve, out of {per_drift}", loc="left", color=INK)
    b.grid(axis="y", color=GRIDC, lw=0.6)
    for p in (a, b):
        p.set_axisbelow(True)
        p.spines[["top", "right"]].set_visible(False)
    fig.legend(*b.get_legend_handles_labels(), handlelength=1.2, columnspacing=1.2, loc="outside upper center", ncol=3, frameon=False)
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, dpi=220, facecolor="white")


def main():
    got, cells = load()
    out = summary(got, cells)
    out["new_fields"], out["shared_map"] = new_fields(), shared_map()
    print(out["new_fields"], out["shared_map"])
    (HERE / "results.json").write_text(json.dumps(out, indent=1))
    figure(got, cells, HERE / "figures" / "section4_fig1.png")
    print(f"{len(cells)} of 108 cells in every batch")
    print("side images against map-wide alone", out["side_vs_joint"])
    for m in BATCHES:
        print(m, "all", out[m]["all"], "| inside bound, home and lost:", out[m]["inside_home"], out[m]["inside_lost"],
              "| worst end error of those home", out[m]["home_only_end_max"])
        for c in DENS:
            print(f"  {c:5d}: " + "  ".join(f"{d}%: " + (f"{q['home']}/{q['n']}" if (q := out[m][f'c{c}-d{d}']) else "-")
                                             + " (" + " ".join(f"{q['home']}/{q['n']}" if (q := out[m][f'c{c}-f{f}-d{d}']) else "-" for f in SPACING) + ")"
                                             for d in DRIFT))
        print("  by seed", {s: (out[m][f"s{s}"] or {}).get("home") for s in SEEDS})


if __name__ == "__main__":
    main()
