"""Figure 1a, Figure 1b and the section 4.5 numbers from one batch
(docs/spec.md, "What Lantern produces").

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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch", required=True, help="batch name under DATA/runs/batches/")
    a = ap.parse_args()
    d = RUNS_DIR / "batches"
    b = json.loads((d / f"{a.batch}.json").read_text())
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
