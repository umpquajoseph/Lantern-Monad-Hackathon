"""The paper's figures and numbers from a batch (docs/spec.md, "What Lantern
produces").

    python -m sim.figures --batch paper5
    python -m sim.figures --batch paper5 --improved paper6

A batch swept over true wheel drift (sim/batch.py --drift, one Scout and one
sortie a run) gives, in docs/paper/figures/ (--out), one row or panel per
batch when --improved names more:

    <name>_home.png    share of Scouts home with the reserve against drift,
                       by crater density and by fix spacing
    <name>_error.png   true position error against distance driven, by
                       drift, with the filter's own 95% bound and the error
                       of drift alone (drift times distance, A24 Eqs. 4-5)
    <name>_miss.png    distance from the true dock at the end, every Scout
                       that turned home
    <name>_fixes.png   fixes per sortie, share of driving spent on fixes,
                       share of fix images that truly show their landmark
    <name>_numbers.csv every number above, per setting and pooled

With more batches the name is <batch>-vs-<improved>, and so on.

Any other batch gives Figure 1a, Figure 1b and the section 4.5 numbers:

    python -m sim.figures --batch sweep1

Reads DATA/runs/batches/<name>.json (sim/batch.py) and every run record it
lists. Writes, beside the batch file:

    <name>_fig1a.png   probability of returning with the reserve, and
                       95th-percentile drill-site error, against crater
                       density, one line per fix spacing
    <name>_fig1b.png   false-match rate and fixes per sortie against sortie
                       number, with and without map refinement
    <name>_numbers.txt the section 4.5 numbers, and the fix overhead per spacing

Definitions:
- Crater density: the run's world draw crater_n_ge10_per_km2 (craters
  >= 10 m per km2), set per ground by sim/batch.py --density.
- Returning with the reserve: the sortie's home event has outcome "home" and
  energy at least Settings.reserve_frac of the battery.
- Drill-site error: true_err_m of each drill event. Find error: distance
  between the believed and true position at each find event.
- Sortie number: the n-th sortie of its Scout (S2-03 is sortie 3).
- False match: a fix image that corrected the belief (used) although none
  of the mapped craters it paired its rims with (matched) truly lies in the
  camera's view from the true pose: inside the horizontal field of view and
  within VIEW_RANGE_M. A pairing that includes the right crater as well as
  wrong ones is not counted, so this is a lower bound.
- Share of driving in fixes: odometer spent inside fixes (fix_end
  odo_spent: out to the circle, the half circle, a full circle when the
  half saw no rim) over the sortie's odometer. The drive back from the
  circle to the route is not inside the fix and is not counted.

Every figure of a batch on the stand-in navigation is labelled "stand-in
navigation, not for the paper".
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from sim.record import RUNS_DIR, fix_counts, load

# lantern-camera sim/settings.py CameraModel.max_range_m (120 m): the lamp's
# light falls under 0.5 DN beyond it, so no rim is seen further. Assumed as
# the far edge of "in view" for the false-match test.
VIEW_RANGE_M = 120.0
STANDIN_LABEL = "stand-in navigation, not for the paper"


def sortie_no(sid):
    return int(sid.split("-")[1])


def map_truth_rows(r):
    """True crater [x, y, d] of each crater-map row, in row order: the start
    map's rows, then each crater_added in the order the dock added them."""
    rows = [list(t) for t in r["crater_map_truth"]]
    rows += [e["true"] for e in r["events"] if e["type"] == "crater_added"]
    return np.asarray(rows, np.float64).reshape(-1, 3)


def in_view(pose, crater, half_fov):
    x, y, h = pose
    dx, dy = crater[0] - x, crater[1] - y
    dist = math.hypot(dx, dy)
    if dist > VIEW_RANGE_M + crater[2] / 2:
        return False
    a = (math.atan2(dy, dx) - h + math.pi) % (2 * math.pi) - math.pi
    return abs(a) <= half_fov + math.atan2(crater[2] / 2, max(dist, 1e-6))


def run_stats(rid):
    """Per-sortie numbers of one run record."""
    r = load(rid)
    s = r["settings"]
    reserve = s["battery_kwh"] * 1000 * s["reserve_frac"]
    half_fov = math.radians(s["hfov_deg"]) / 2
    truth = map_truth_rows(r)
    by = defaultdict(list)
    for e in r["events"]:
        if e.get("sortie"):
            by[e["sortie"]].append(e)
    out = []
    for so in r["sorties"]:
        sid = so["sortie_id"]
        ev = by[sid]
        home = [e for e in ev if e["type"] == "home"]
        used = false = 0
        for e in ev:
            if e["type"] == "fix_image" and e["used"]:
                used += 1
                rows = [k for k in e["matched"] if k < len(truth)]
                if not any(in_view(e["true"], truth[k], half_fov) for k in rows):
                    false += 1
        starts = [e for e in ev if e["type"] == "fix_start"]
        circles, passes = fix_counts(ev)
        out.append({
            "sortie": sid, "n": sortie_no(sid), "outcome": so["outcome"],
            "with_reserve": bool(home and home[0]["outcome"] == "home" and home[0]["energy_wh"] >= reserve),
            "lost": so["outcome"] == "lost",
            # fixes that took an image (sim/record.py fix_counts): half circles plus counted passes;
            # the summary's "fixes" numbers every fix and pass started
            "odo_m": so["odo_m"], "fixes": circles + passes,
            "half_circles": circles, "passes_counted": passes,
            "fix_m": sum(e["odo_spent"] for e in ev if e["type"] == "fix_end"),
            "late": sum(1 for e in starts if e.get("late")),
            "since_fix_at_start": [e["since_fix"] for e in starts],
            "max_gap_m": so.get("max_gap_m", float("nan")),
            "used_images": used, "false_images": false,
            "drill_err": [e["true_err_m"] for e in ev if e["type"] == "drill"],
            "find_err": [math.hypot(e["believed"][0] - e["true"][0], e["believed"][1] - e["true"][1])
                         for e in ev if e["type"] == "find"],
        })
    finds = r.get("finds", [])
    status = [f.get("status", "") for f in finds]
    docks = [e for e in r["events"] if e["type"] == "dock"]
    return {"id": rid, "nav": r["nav"], "spacing": s["fix_spacing_m"], "limit": s["drill_limit_m"],
            "density": r["world_draws"]["crater_n_ge10_per_km2"], "refine": r.get("refine", True),
            "scouts": r.get("n_scouts"), "sorties": out,
            "finds": len(finds), "confirmed": sum(st in ("confirmed", "drilled") for st in status),
            "rejected": sum(st == "rejected" for st in status),
            "map_start": len(r["crater_map_start"]), "map_end": docks[-1]["map_size"] if docks else len(
                r["crater_map_start"]),
            "map_by_sortie": [(e["sortie"], e["map_size"]) for e in docks]}


def p95(v):
    return float(np.percentile(v, 95)) if len(v) else float("nan")


def label(standin, ax_or_fig):
    if standin:
        ax_or_fig.text(0.5, 0.5, STANDIN_LABEL, transform=ax_or_fig.transFigure, ha="center", va="center",
                       fontsize=26, color="red", alpha=0.25, rotation=20)


def fig1a(runs, path, standin):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    spacings = sorted({r["spacing"] for r in runs})
    fig, ax = plt.subplots(1, 2, figsize=(13, 5.2))
    colors = plt.cm.viridis(np.linspace(0, 0.9, len(spacings)))
    rows = []
    for f, col in zip(spacings, colors):
        rr = [r for r in runs if r["spacing"] == f]
        dens = sorted({r["density"] for r in rr})
        pr, de, fe = [], [], []
        for c in dens:
            so = [s for r in rr if r["density"] == c for s in r["sorties"]]
            pr.append(np.mean([s["with_reserve"] for s in so]) if so else np.nan)
            de.append(p95([e for s in so for e in s["drill_err"]]))
            fe.append(p95([e for s in so for e in s["find_err"]]))
            rows.append((f, c, len(so), pr[-1], sum(s["lost"] for s in so),
                         len([e for s in so for e in s["drill_err"]]), de[-1], fe[-1]))
        lim = rr[0]["limit"]
        # spacings sharing a value would hide each other: shift each a little along x
        k = spacings.index(f) - (len(spacings) - 1) / 2
        xs = [c * 1.04 ** k for c in dens]
        ls = "-" if lim <= 5 else "--"
        ax[0].plot(xs, pr, "o" + ls, color=col, label=f"{f:g} m ({lim:g} m limit)")
        for x, c, y in zip(xs, dens, pr):
            so = [s for r in rr if r["density"] == c for s in r["sorties"]]
            lost, stuck = sum(s["lost"] for s in so), sum(s["outcome"] == "stuck" for s in so)
            flat = sum(s["outcome"] == "flat" for s in so)
            edge = sum(s["outcome"] == "edge" for s in so)
            tag = " ".join(t for t in (f"L{lost}" if lost else "", f"S{stuck}" if stuck else "",
                                       f"F{flat}" if flat else "", f"E{edge}" if edge else "") if t)
            if tag:
                ax[0].annotate(tag, (x, y), textcoords="offset points", xytext=(4, 4 + 7 * k), fontsize=7,
                               color=col)
        ax[1].plot(xs, de, "o" + ls, color=col, label=f"{f:g} m")
        ax[1].plot(xs, fe, "x:", color=col, alpha=0.6)
    for lim in sorted({r["limit"] for r in runs}):
        ax[1].axhline(lim, color="k", ls=":", lw=1)
        ax[1].text(min(r["density"] for r in runs), lim, f" {lim:g} m limit",
                   va="bottom", fontsize=8)
    ax[0].text(0.01, 0.01, "labels: L = sorties lost, S = sorties stuck (no route found), F = battery emptied on the way",
               transform=ax[0].transAxes, fontsize=7)
    ax[1].text(0.01, 0.97, "o drill sites, x finds", transform=ax[1].transAxes, fontsize=8, va="top")
    ax[0].set_ylabel("probability of returning with the 25% reserve")
    ax[0].set_ylim(-0.05, 1.05)
    ax[1].set_ylabel("95th-percentile position error, m")
    dmin, dmax = min(r["density"] for r in runs), max(r["density"] for r in runs)
    for a in ax:
        a.set_xscale("log")
        a.set_xlim(dmin / 1.3, dmax * 1.3)
        a.set_xlabel("crater density, craters >= 10 m per km$^2$")
        a.grid(alpha=0.3)
    ax[0].legend(title="fix spacing", fontsize=8)
    ax[1].legend(title="fix spacing", fontsize=8)
    n = sum(len(r["sorties"]) for r in runs)
    fig.suptitle(f"Figure 1a. Return with reserve and drill-site error against crater density ({len(runs)} runs, "
                 f"{n} sorties)" + (f"\n{STANDIN_LABEL.upper()}" if standin else ""),
                 color="red" if standin else "k")
    label(standin, fig)
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)
    return rows


def fig1b(runs, path, standin):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(13, 5.2))
    rows = []
    for refine, col in ((True, "tab:blue"), (False, "tab:orange")):
        so = [s for r in runs if r["refine"] == refine for s in r["sorties"]]
        if not so:
            continue
        ns = sorted({s["n"] for s in so})
        fm, fx = [], []
        for n in ns:
            k = [s for s in so if s["n"] == n]
            used = sum(s["used_images"] for s in k)
            fm.append(sum(s["false_images"] for s in k) / used if used else np.nan)
            fx.append(np.mean([s["fixes"] for s in k]))
            rows.append((refine, n, len(k), fm[-1], fx[-1]))
        name = "map refinement on" if refine else "map refinement off"
        ax[0].plot(ns, fm, "o-", color=col, label=name)
        ax[1].plot(ns, fx, "o-", color=col, label=name)
        for n, y in zip(ns, fx):
            ax[1].annotate(f"{sum(1 for s in so if s['n'] == n)}", (n, y), textcoords="offset points",
                           xytext=(4, -12 if refine else 6), fontsize=7, color=col)
    ax[0].set_ylabel("false-match rate (share of used fix images)")
    ax[1].set_ylabel("fixes per sortie")
    for a in ax:
        a.set_xlabel("sortie number (of its Scout)")
        a.grid(alpha=0.3)
        a.legend(fontsize=8)
        a.xaxis.get_major_locator().set_params(integer=True)
    ax[1].text(0.01, 0.01, "number beside a point: sorties in it. A Scout lost or stuck flies no later sortie, "
               "so later sorties are the survivors", transform=ax[1].transAxes, fontsize=7)
    ax[0].set_ylim(bottom=0)
    ax[1].set_ylim(bottom=0)
    fig.suptitle("Figure 1b. False-match rate and fixes per sortie against sortie number, pooled over spacings "
                 "and densities" + (f"\n{STANDIN_LABEL.upper()}" if standin else ""),
                 color="red" if standin else "k")
    label(standin, fig)
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)
    return rows


def numbers(runs, rows_a, rows_b, standin):
    L = []
    w = L.append
    if standin:
        w(f"*** {STANDIN_LABEL.upper()} ***")
    so = [s for r in runs for s in r["sorties"]]
    w(f"{len(runs)} runs, {len(so)} sorties")
    w("")
    w("Section 4.5 numbers, pooled over the batch")
    w(f"  probability of returning with the reserve: {np.mean([s['with_reserve'] for s in so]):.2f} "
      f"({sum(s['with_reserve'] for s in so)}/{len(so)}; lost {sum(s['lost'] for s in so)})")
    de = [e for s in so for e in s["drill_err"]]
    fe = [e for s in so for e in s["find_err"]]
    w(f"  95th-percentile position error at finds: {p95(fe):.1f} m ({len(fe)} finds)")
    w(f"  95th-percentile position error at drill sites: {p95(de):.1f} m ({len(de)} drills)")
    w(f"  fixes per sortie: {np.mean([s['fixes'] for s in so]):.1f} (half circles "
      f"{np.mean([s['half_circles'] for s in so]):.1f}, counted passes {np.mean([s['passes_counted'] for s in so]):.1f})")
    gap = np.array([s["max_gap_m"] for s in so], float)
    w(f"  longest driving between used corrections, per sortie: median {np.nanmedian(gap):.0f} m, "
      f"max {np.nanmax(gap):.0f} m" if np.isfinite(gap).any() else
      "  longest driving between used corrections: not in these records")
    nf = sum(r["finds"] for r in runs)
    w(f"  share of finds confirmed: {sum(r['confirmed'] for r in runs) / nf:.2f} "
      f"({sum(r['confirmed'] for r in runs)} confirmed, {sum(r['rejected'] for r in runs)} rejected, of {nf})"
      if nf else "  share of finds confirmed: no finds")
    on = [r for r in runs if r["refine"]]
    if on:
        g = [(r["map_end"] - r["map_start"]) / r["map_start"] for r in on if r["map_start"]]
        w(f"  growth of the shared crater map (refinement on): mean {100 * np.mean(g):.1f}% over the campaign "
          f"(+{np.mean([r['map_end'] - r['map_start'] for r in on]):.0f} craters on {np.mean([r['map_start'] for r in on]):.0f})")
    w("")
    w("Fix overhead per spacing (all densities, Scouts and refinement)")
    w("  spacing  limit  sorties  km/sortie  fixes/sortie  m driven per fix  share in fixes  late fixes  "
      "since-fix at fix start, median / max  longest gap, median / max")
    for f in sorted({r["spacing"] for r in runs}):
        k = [s for r in runs if r["spacing"] == f for s in r["sorties"]]
        odo = sum(s["odo_m"] for s in k)
        fixes = sum(s["fixes"] for s in k)
        sf = [v for s in k for v in s["since_fix_at_start"]]
        lim = next(r["limit"] for r in runs if r["spacing"] == f)
        w(f"  {f:6g} m  {lim:4g} m  {len(k):7d}  {odo / len(k) / 1000:9.2f}  {fixes / len(k):12.1f}  "
          f"{odo / max(fixes, 1):16.1f}  {sum(s['fix_m'] for s in k) / odo:13.0%}  "
          f"{sum(s['late'] for s in k) / max(fixes, 1):10.0%}  {np.median(sf):.0f} / {np.max(sf):.0f} m  "
          f"{np.nanmedian([s['max_gap_m'] for s in k]):.0f} / {np.nanmax([s['max_gap_m'] for s in k]):.0f} m")
    w("")
    w("Fix overhead per spacing and density: share of driving in fixes (fixes per sortie)")
    dens = sorted({r["density"] for r in runs})
    w("  spacing  " + "  ".join(f"{c:>12g}" for c in dens))
    for f in sorted({r["spacing"] for r in runs}):
        cells = []
        for c in dens:
            k = [s for r in runs if r["spacing"] == f and r["density"] == c for s in r["sorties"]]
            odo = sum(s["odo_m"] for s in k)
            cells.append(f"{sum(s['fix_m'] for s in k) / odo:5.0%} ({sum(s['fixes'] for s in k) / len(k):4.0f})"
                         if k else "-")
        w(f"  {f:6g} m  " + "  ".join(f"{x:>12}" for x in cells))
    w("")
    w("Figure 1a: spacing, density, sorties, P(return with reserve), lost, drills, drill p95 m, find p95 m")
    for f, c, n, pr, lost, nd, d95, f95 in rows_a:
        w(f"  {f:6g} m  {c:7g}  {n:3d}  {pr:.2f}  {lost:2d}  {nd:3d}  {d95:6.1f}  {f95:6.1f}")
    w("Lowest swept density at and above which no sortie was lost, and the drill p95 meets the limit")
    for f in sorted({r["spacing"] for r in runs}):
        k = [x for x in rows_a if x[0] == f]
        lim = next(r["limit"] for r in runs if r["spacing"] == f)
        ok_lost = [x[1] for i, x in enumerate(k) if all(y[4] == 0 for y in k[i:])]
        ok_drill = [x[1] for i, x in enumerate(k) if all(y[5] and y[6] <= lim for y in k[i:])]
        w(f"  {f:6g} m: not lost from {min(ok_lost):g}" if ok_lost else f"  {f:6g} m: lost at every density")
        L[-1] += (f"; drill limit {lim:g} m met from {min(ok_drill):g}" if ok_drill
                  else f"; drill limit {lim:g} m not shown (drills missing or over the limit)")
    w("")
    w("Figure 1b: refinement, sortie number, sorties, false-match rate, fixes per sortie")
    for rf, n, k, fm, fx in rows_b:
        w(f"  {'on ' if rf else 'off'}  {n:2d}  {k:3d}  {fm:.3f}  {fx:.1f}")
    return "\n".join(L)


# ---------------------------------------------------------------- batches swept over true drift
# Colours: one ordered ramp per setting, light to dark as the value rises (dataviz reference palette;
# lightness order, hue and contrast checked with its validator).
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
DENSITY_RAMP = ("#84b9f3", "#257de0", "#0e3d7e")
SPACING_RAMP = ("#f39a63", "#d9591a", "#7d2e08")
ERR_COLOR, BOUND_COLOR = "#257de0", "#f47230"
GRID_M = 100.0          # spacing along the odometer at which each sortie's error is sampled for the curves
CURVE_MIN_SHARE = 0.95  # assumed: a curve stops where fewer than this share of its sorties are still driving,
#                         so sorties that end early do not move the median


def drift_stats(row):
    """One sortie of a drift-swept batch (batch file row, one Scout and one sortie per run)."""
    rid = row["id"]
    r = load(rid)
    if len(r["sorties"]) != 1:
        raise ValueError(f"{rid}: {len(r['sorties'])} sorties; the drift figures take one-sortie runs")
    st = r["settings"]
    so = r["sorties"][0]
    P = r["poses"][so["sortie_id"]].astype(np.float64)
    c = {k: i for i, k in enumerate(r["pose_columns"])}
    odo = P[:, c["odo"]]
    err = np.hypot(P[:, c["x"]] - P[:, c["bx"]], P[:, c["y"]] - P[:, c["by"]])
    g = np.arange(0.0, 20000.0 + GRID_M, GRID_M)
    k = np.minimum(np.searchsorted(odo, g), len(odo) - 1)
    driving = g <= odo[-1]
    ev = r["events"]
    home = [e for e in ev if e["type"] == "home"]
    reserve = st["battery_kwh"] * 1000 * st["reserve_frac"]
    # does each fix image show its planned landmark: rim within the camera gate (CameraModel.gate_m, A24
    # sec. III-E2) of the true position, and part of the crater inside the true field of view
    truth = map_truth_rows(r)
    lm = {e["fix"]: e["map_id"] for e in ev if e["type"] in ("fix_start", "pass_start")}
    images = shown = used = used_blind = 0
    half = math.radians(st["hfov_deg"]) / 2
    gate = r["camera_model"]["gate_m"]
    for e in ev:
        if e["type"] != "fix_image" or e["fix"] not in lm:
            continue
        x, y, h = e["true"]
        cx, cy, d = truth[lm[e["fix"]]]
        dist = math.hypot(cx - x, cy - y)
        off = abs((math.atan2(cy - y, cx - x) - h + math.pi) % (2 * math.pi) - math.pi)
        sees = dist - d / 2 <= gate and off <= half + math.asin(min(d / 2 / max(dist, 1e-6), 1.0))
        images += 1
        shown += sees
        used += e["used"]
        used_blind += e["used"] and not sees
    circles, passes = fix_counts(ev)
    out = np.flatnonzero(err > st["dock_find_m"])
    return {
        "id": rid, "nav": r["nav"], "cell": (row["seed"], row["density"], row["drift"], row["spacing"], row["rep"]),
        "seed": row["seed"], "density": row["density"], "drift": row["drift"], "spacing": row["spacing"],
        "outcome": so["outcome"],
        "home": bool(home and home[0]["outcome"] == "home" and home[0]["energy_wh"] >= reserve),
        "returning": any(e["type"] == "turn_home" for e in ev),
        "miss_m": float(np.hypot(P[-1, c["x"]] - r["dock_true"][0], P[-1, c["y"]] - r["dock_true"][1])),
        "find_m": st["dock_find_m"], "odo_m": so["odo_m"],
        "err": np.where(driving, err[k], np.nan), "bound": np.where(driving, P[k, c["r95"]], np.nan),
        "inside": float((err <= P[:, c["r95"]]).mean()),
        "past_find_odo": float(odo[out[0]]) if len(out) else float("nan"),
        "fixes": circles + passes, "circles": circles, "passes": passes,
        "fix_m": sum(e["odo_spent"] for e in ev if e["type"] == "fix_end"),
        "images": images, "shown": shown, "used": used, "used_blind": used_blind,
    }


def load_drift_batch(name):
    from concurrent.futures import ProcessPoolExecutor
    b = json.loads((RUNS_DIR / "batches" / f"{name}.json").read_text())
    rows = [r for r in b["runs"] if (RUNS_DIR / r["id"] / "record.json").exists()]
    with ProcessPoolExecutor(4) as ex:
        return list(ex.map(drift_stats, rows, chunksize=4))


def drift_axes(nrow, ncol, w, h, **kw):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
                         "font.size": 8, "axes.titlesize": 8.5, "axes.labelcolor": INK2, "xtick.color": INK2,
                         "ytick.color": INK2, "text.color": INK, "axes.edgecolor": AXIS, "axes.titlecolor": INK})
    fig, ax = plt.subplots(nrow, ncol, figsize=(w, h), squeeze=False, layout="constrained", **kw)
    for a in ax.flat:
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", color=GRID, lw=0.6)
        a.set_axisbelow(True)
        a.tick_params(length=0)
    return fig, ax


def drift_save(fig, path, standin):
    import matplotlib.pyplot as plt
    label(standin, fig)
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)
    print(f"wrote {path}")


def drift_bars(ax, sorties, xkey, xs, skey, ss, ramp, value, tag):
    """Columns grouped over xs, one per value of skey; tag(list of sorties) writes the label on the cap."""
    w = 0.8 / len(ss)
    for i, v in enumerate(ss):
        for j, x in enumerate(xs):
            k = [s for s in sorties if s[skey] == v and s[xkey] == x]
            if not k:
                continue
            y = value(k)
            at = j + (i - (len(ss) - 1) / 2) * w
            ax.bar(at, y, w * 0.9, color=ramp[i], label=f"{v:,g}" if j == 0 else None)
            ax.annotate(tag(k, y), (at, y), textcoords="offset points", xytext=(0, 2), ha="center", fontsize=6.5,
                        color=INK2)
    ax.set_xticks(range(len(xs)))


def row_title(ax, name, text, many):
    ax.set_title(f"{name}: {text}" if many else text, loc="left")


SETTINGS = (("density", DENSITY_RAMP, "craters per km$^2$"), ("spacing", SPACING_RAMP, "metres between fixes"))


def fig_home(batches, path, standin):
    """Share of Scouts home with the reserve against drift, by crater density and by fix spacing."""
    fig, ax = drift_axes(len(batches), 2, 7.2, 2.6 * len(batches) + 0.4, sharey=True)
    for a, (name, so) in zip(ax, batches):
        for p, (key, ramp, unit) in zip(a, SETTINGS):
            xs = sorted({s["drift"] for s in so})
            drift_bars(p, so, "drift", xs, key, sorted({s[key] for s in so}), ramp,
                       lambda k: np.mean([s["home"] for s in k]), lambda k, y: f"{sum(s['home'] for s in k)}/{len(k)}")
            p.set_xticklabels([f"{x:g}%" for x in xs])
            p.set_xlabel("true wheel drift")
            p.set_ylim(0, 1.05)
            p.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
            row_title(p, name, "by crater density" if key == "density" else "by fix spacing", len(batches) > 1)
            if p in ax[0]:      # above the column, clear of every bar
                p.legend(title=unit, frameon=False, fontsize=7, title_fontsize=7, ncols=3, loc="lower left",
                         bbox_to_anchor=(0, 1.1), borderaxespad=0)
        a[0].set_ylabel("Scouts home with the reserve")
    drift_save(fig, path, standin)


def curve(sorties, key):
    """Quartiles over sorties of a sampled column, cut where too few are still driving."""
    M = np.array([s[key] for s in sorties])
    n = np.sum(~np.isnan(M), 0)
    m = max(int(np.argmax(n < CURVE_MIN_SHARE * len(M))), 1)
    return np.arange(m) * GRID_M / 1000, np.nanpercentile(M[:, :m], [25, 50, 75], axis=0)


def fig_error(batches, path, standin):
    """True position error against distance driven, with the filter's own 95% bound, one panel per drift."""
    drifts = sorted({s["drift"] for _, so in batches for s in so})
    fig, ax = drift_axes(len(batches), len(drifts), 7.2, 2.7 * len(batches) + 0.3, sharey=True, sharex=True)
    ends = []
    for a, (name, so) in zip(ax, batches):
        for p, d in zip(a, drifts):
            k = [s for s in so if s["drift"] == d]
            p.set_title(f"{d:g}% drift", loc="left")
            if not k:
                continue
            x, q = curve(k, "err")
            p.plot(x, d / 100 * x * 1000, color=INK2, lw=1.2, ls=(0, (4, 3)), label="drift alone, no fixes")
            p.fill_between(x, q[0], q[2], color=ERR_COLOR, alpha=0.18, lw=0, label="true error, middle half of Scouts")
            p.plot(x, q[1], color=ERR_COLOR, lw=2, label="true error, median")
            xb, b = curve(k, "bound")
            p.plot(xb, b[1], color=BOUND_COLOR, lw=2, label="filter's own 95% bound, median")
            ends.append((p, (x[-1], q[1][-1]), (xb[-1], b[1][-1])))
        a[0].set_ylabel((f"{name}\n" if len(batches) > 1 else "") + "position error, m")
    ax[0][0].set_ylim(bottom=0)     # shared by every panel, so set once all are drawn
    fig.canvas.draw()
    for p, e, b in ends:
        # the two end labels, kept 9 points apart where the lines end closer than that
        ye, yb = (p.transData.transform(v)[1] * 72 / fig.dpi for v in (e, b))
        up = 0.5 * max(9 - abs(ye - yb), 0) * (1 if ye >= yb else -1)
        for v, dy, col in ((e, up, ERR_COLOR), (b, -up, BOUND_COLOR)):
            near = up != 0
            p.annotate(f"{v[1]:.0f} m", v, textcoords="offset points", xytext=(8 if near else 3, dy + (4 if near else 0)),
                       va="center", fontsize=7, color=INK, annotation_clip=False,
                       arrowprops=dict(arrowstyle="-", color=col, lw=1, shrinkA=0, shrinkB=1) if near else None)
    for p in ax[-1]:
        p.set_xlabel("distance driven, km")
    h, lab = ax[0][0].get_legend_handles_labels()
    fig.legend(h, lab, loc="outside upper left", ncols=4, frameon=False, fontsize=7)
    drift_save(fig, path, standin)


def fig_miss(batches, path, standin):
    """How far from the dock every Scout that turned home ended, by drift and crater density."""
    from matplotlib.lines import Line2D
    fig, ax = drift_axes(1, len(batches), min(3.6 * len(batches) + 1.2, 9.6), 3.2, sharey=True)
    find = batches[0][1][0]["find_m"]
    for p, (name, so) in zip(ax[0], batches):
        drifts, dens = sorted({s["drift"] for s in so}), sorted({s["density"] for s in so})
        for i, c in enumerate(dens):
            for j, d in enumerate(drifts):
                v = sorted(s["miss_m"] for s in so if s["density"] == c and s["drift"] == d and s["returning"])
                at = j + (i - (len(dens) - 1) / 2) * 0.25 + np.linspace(-0.07, 0.07, len(v))
                p.plot(at, v, "o", ms=5, color=DENSITY_RAMP[i], mec="white", mew=0.6)
        p.axhline(find, color=INK2, lw=1.2, ls=(0, (4, 3)), zorder=1)
        if p is ax[0][0]:       # the baseline's panel, the one with no points under the line at the right
            p.annotate(f"dock found within {find:g} m (assumed)", (1, find), xycoords=("axes fraction", "data"),
                       textcoords="offset points", xytext=(0, -9), ha="right", fontsize=7, color=INK2)
        p.set_yscale("log")
        p.set_yticks([1, 3, 10, 30, 100, 300], ["1", "3", "10", "30", "100", "300"])
        p.minorticks_off()
        p.set_xticks(range(len(drifts)), [f"{d:g}%" for d in drifts])
        p.set_xlabel("true wheel drift")
        left = sum(not s["returning"] for s in so)
        row_title(p, name, f"{len(so) - left} Scouts that turned home", len(batches) > 1)
    ax[0][0].set_ylabel("distance from the dock at the end, m")
    fig.legend([Line2D([], [], marker="o", ls="", color=DENSITY_RAMP[i], ms=5) for i in range(len(dens))],
               [f"{c:,g}" for c in dens], title="craters per km$^2$", frameon=False, fontsize=7, title_fontsize=7,
               loc="outside right center")
    drift_save(fig, path, standin)


def fig_fixes(batches, path, standin):
    """Fixes per sortie, the share of driving they take, and the share of fix images that show the landmark."""
    fig, ax = drift_axes(len(batches), 3, 7.2, 2.6 * len(batches), sharey="col")
    for a, (name, so) in zip(ax, batches):
        sp, dens, drifts = (sorted({s[k] for s in so}) for k in ("spacing", "density", "drift"))
        drift_bars(a[0], so, "spacing", sp, "density", dens, DENSITY_RAMP,
                   lambda k: np.mean([s["fixes"] for s in k]), lambda k, y: f"{y:.0f}")
        drift_bars(a[1], so, "spacing", sp, "density", dens, DENSITY_RAMP,
                   lambda k: sum(s["fix_m"] for s in k) / sum(s["odo_m"] for s in k), lambda k, y: f"{100 * y:.0f}")
        drift_bars(a[2], so, "drift", drifts, "density", dens, DENSITY_RAMP,
                   lambda k: sum(s["shown"] for s in k) / max(sum(s["images"] for s in k), 1),
                   lambda k, y: f"{100 * y:.0f}")
        for p in a[:2]:
            p.set_xticklabels([f"{x:g} m" for x in sp])
            p.set_xlabel("fix spacing")
        a[2].set_xticklabels([f"{x:g}%" for x in drifts])
        a[2].set_xlabel("true wheel drift")
        a[2].set_ylim(0, 1.08)          # room for the labels over full bars
        a[2].set_yticks(np.arange(0, 1.01, 0.2))
        for p, t in zip(a, ("fixes per sortie", "driving spent on fixes", "images showing their landmark")):
            p.set_title(t, loc="left")
        for p in a[1:]:
            p.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        if len(batches) > 1:
            a[0].set_ylabel(name, color=INK)
    h, lab = ax[0][0].get_legend_handles_labels()
    fig.legend(h, lab, title="craters per km$^2$", ncols=3, frameon=False, fontsize=7, title_fontsize=7,
               loc="outside upper left")
    drift_save(fig, path, standin)


def drift_table(batches, path):
    """One row per batch, drift, density and spacing, and per pooling ("all") of each."""
    import csv
    cols = ["batch", "drift_pct", "craters_per_km2", "fix_spacing_m", "sorties", "home_with_reserve", "lost", "stuck",
            "edge", "flat", "median_end_distance_from_dock_m", "median_error_2km_m", "median_error_4km_m",
            "median_error_6km_m", "median_bound_6km_m", "drift_alone_6km_m", "time_inside_95_bound_pct",
            "median_km_to_first_error_over_dock_find", "fixes_per_sortie", "half_circles_per_sortie",
            "driving_on_fixes_pct", "fix_images", "images_showing_landmark_pct", "used_images_not_showing_landmark_pct"]

    def med(v):
        v = [x for x in v if not math.isnan(x)]
        return round(float(np.median(v)), 1) if v else ""

    def pct(a, b):
        return round(100 * a / b, 1) if b else ""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for name, so in batches:
            opts = [["all"] + sorted({s[k] for s in so}) for k in ("drift", "density", "spacing")]
            for d in opts[0]:
                for c in opts[1]:
                    for sp in opts[2]:
                        k = [s for s in so if d in ("all", s["drift"]) and c in ("all", s["density"])
                             and sp in ("all", s["spacing"])]
                        if not k:
                            continue
                        n = len(k)
                        out = [sum(s["outcome"] == o for s in k) for o in ("lost", "stuck", "edge", "flat")]
                        # a Scout never past the dock-finding distance counts as beyond every other one
                        past = float(np.median([np.inf if math.isnan(s["past_find_odo"]) else s["past_find_odo"]
                                                for s in k]))
                        w.writerow([name, d, c, sp, n, sum(s["home"] for s in k), *out,
                                    med([s["miss_m"] for s in k if s["returning"]]),
                                    *(med([s["err"][int(m / GRID_M)] for s in k]) for m in (2000, 4000, 6000)),
                                    med([s["bound"][int(6000 / GRID_M)] for s in k]),
                                    "" if d == "all" else round(d / 100 * 6000, 1),
                                    round(100 * float(np.mean([s["inside"] for s in k])), 1),
                                    round(past / 1000, 2) if math.isfinite(past) else "not reached",
                                    round(float(np.mean([s["fixes"] for s in k])), 1),
                                    round(float(np.mean([s["circles"] for s in k])), 1),
                                    pct(sum(s["fix_m"] for s in k), sum(s["odo_m"] for s in k)),
                                    sum(s["images"] for s in k),
                                    pct(sum(s["shown"] for s in k), sum(s["images"] for s in k)),
                                    pct(sum(s["used_blind"] for s in k), sum(s["used"] for s in k))])
    print(f"wrote {path}")


def drift_figures(names, labels, out_dir):
    """The paper's figures from one drift-swept batch, or a baseline and its improvements drawn alike."""
    batches = [(lab, load_drift_batch(n)) for n, lab in zip(names, labels)]
    for (lab, so), n in zip(batches, names):
        print(f"{lab} ({n}): {len(so)} sorties, {sum(s['home'] for s in so)} home with the reserve")
    for (la, sa), (lb, sb) in zip(batches, batches[1:]):
        a, b = ({s["cell"]: s for s in so} for so in (sa, sb))
        both = sorted(a.keys() & b.keys())
        print(f"{la} -> {lb}: {len(both)} cells in both (figures draw every cell of each batch)")
        for d in sorted({c[2] for c in both}):
            k = [c for c in both if c[2] == d]
            print(f"  {d:g}% drift: home {sum(a[c]['home'] for c in k)} -> {sum(b[c]['home'] for c in k)} of {len(k)}; "
                  f"gained {sum(b[c]['home'] and not a[c]['home'] for c in k)}, "
                  f"lost {sum(a[c]['home'] and not b[c]['home'] for c in k)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    standin = any(s["nav"] == "standin" for _, so in batches for s in so)
    stem = "-vs-".join(names)
    for tag, fn in (("home", fig_home), ("error", fig_error), ("miss", fig_miss), ("fixes", fig_fixes)):
        fn(batches, out_dir / f"{stem}_{tag}.png", standin)
    drift_table(batches, out_dir / f"{stem}_numbers.csv")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch", required=True, help="batch name under DATA/runs/batches/")
    ap.add_argument("--improved", nargs="+", default=[],
                    help="more batches, drawn after --batch in this order (drift-swept batches only)")
    ap.add_argument("--labels", nargs="+", help="a name for each batch, in the figures and the table")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "docs" / "paper" / "figures",
                    help="folder of the drift figures")
    a = ap.parse_args()
    d = RUNS_DIR / "batches"
    b = json.loads((d / f"{a.batch}.json").read_text())
    if b["args"].get("drift"):
        names = [a.batch, *a.improved]
        labels = a.labels or ["Published method", "Improved"][:len(names)]
        if len(labels) != len(names):
            ap.error(f"--labels needs {len(names)} names, one for each batch")
        drift_figures(names, labels, a.out)
        return
    if a.improved:
        ap.error(f"--improved needs a drift-swept batch; {a.batch} has no --drift axis")
    runs = [run_stats(r["id"]) for r in b["runs"] if (RUNS_DIR / r["id"] / "record.json").exists()]
    standin = any(r["nav"] == "standin" for r in runs)
    ra = fig1a(runs, d / f"{a.batch}_fig1a.png", standin)
    rb = fig1b(runs, d / f"{a.batch}_fig1b.png", standin)
    txt = numbers(runs, ra, rb, standin)
    (d / f"{a.batch}_numbers.txt").write_text(txt)
    print(txt)
    print(f"\nwrote {d / f'{a.batch}_fig1a.png'}, {d / f'{a.batch}_fig1b.png'}, {d / f'{a.batch}_numbers.txt'}")


if __name__ == "__main__":
    main()
