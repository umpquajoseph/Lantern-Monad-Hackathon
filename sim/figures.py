"""Figures 1a and 1b from a batch folder (summary.csv, by_sortie.csv, drills.csv).

    python -m sim.figures data/campaigns/<batch_id> [--by-world]

A series is one check policy at one fixed_row (the setting that sets the
'fixed' spacing, summary fix_spacing_m); with one fixed_row in the batch it
is labelled by the policy alone. Summaries without fixed_row are one series
per policy.
1a (draft 4.6): share of sorties home with the 25% reserve, and
    95th-percentile drill-site error from real drills, against crater
    density, one line per series, with the error while surveying (the
    error drills inherit) beside it. Panels share one x axis (never two y
    scales on one panel). Density is binned (DENSITY_BINS), or with
    --by-world each run is a point at its world's density, unjoined (the
    worlds differ in site, drift and dock error too).
1b (draft 4.3, 4.6): false-match rate and fixes per sortie against sortie
    number, with and without crater-map refinement, one column per series.
    Camera runs: the rim-point false-match rate the paper quotes (by_sortie
    false_match_rate); sampled runs: wrong matches per fix.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

from sim.settings import WorldRanges

# Figure 1a's density bins: the world draw range (WorldRanges
# crater_n_ge10_per_km2, Minton 2019) split log-evenly into 4
# (docs/batch-plan.md). A world outside the range falls in no bin.
DENSITY_BINS = 4

# Categorical slots 1-4 in fixed order (dataviz reference palette, validated
# light: CVD worst adjacent dE 9.1; aqua and yellow under 3:1 contrast, so
# every line carries a direct label and its own marker).
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
MARKERS = ["o", "s", "^", "D"]
INK, INK2, GRID = "#1f1f1d", "#5f5e58", "#e4e3de"
POLICY_ORDER = ["fixed", "p95", "before_work", "fixed_time", "filter"]
MIN_DRILLS = 20     # a density bin with fewer pooled drills is drawn hollow


def _read(path):
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _style(ax):
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=9)


def _label_end(ax, x, y, text, color):
    ok = np.isfinite(y)
    if ok.any():
        i = np.flatnonzero(ok)[-1]
        ax.annotate(text, (x[i], y[i]), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8.5, color=INK)


def _label_ends(ax, items):
    """Label each line [(x, y, text)] at its last point. Lines ending at one x
    get labels 10 pt apart, in the order of their end values (ties: drawing
    order)."""
    ends = []
    for k, (x, y, text) in enumerate(items):
        ok = np.isfinite(y)
        if ok.any():
            i = np.flatnonzero(ok)[-1]
            ends.append((x[i], y[i], k, text))
    for xe in dict.fromkeys(e[0] for e in ends):
        group = sorted((e for e in ends if e[0] == xe), key=lambda e: (-e[1], e[2]))
        for j, (x, y, _, text) in enumerate(group):
            ax.annotate(text, (x, y), xytext=(6, 5 * (len(group) - 1) - 10 * j), textcoords="offset points",
                        va="center", fontsize=8.5, color=INK)


def _home_reserve(r) -> int:
    """Sorties home with the reserve (summary sorties_home_reserve). Older
    summaries lack it; sorties_ok (home, no fault, at or above the reserve)
    is their nearest count."""
    v = r.get("sorties_home_reserve")
    return int(v) if v not in (None, "") else int(r["sorties_ok"])


def _key(r):
    return r["check_policy"], r.get("fixed_row") or ""


def _series(runs):
    """[(key, label)]: one per check policy and fixed_row, in POLICY_ORDER
    then by spacing."""
    def sp(k):
        v = [float(r["fix_spacing_m"]) for r in runs if _key(r) == k and r.get("fix_spacing_m") not in (None, "")]
        return v[0] if v else None
    keys = list(dict.fromkeys(_key(r) for r in runs))
    keys.sort(key=lambda k: (POLICY_ORDER.index(k[0]) if k[0] in POLICY_ORDER else len(POLICY_ORDER),
                             sp(k) if sp(k) is not None else np.inf, k[1]))
    many = len({k[1] for k in keys}) > 1
    out = []
    for k in keys:
        lab = k[0]
        if many:
            lab = f"{k[0]}, {sp(k):.0f} m" if sp(k) is not None else f"{k[0]}, row {k[1]}"
        out.append((k, lab))
    return out


def fig1a(bdir: Path, runs, drills, by_world: bool = False):
    sel = [r for r in runs if int(r["n_scouts"]) >= 2 and r["map_refinement"] == "True"] or runs
    series = _series(sel)
    dens = np.array([float(r["crater_n_ge10_per_km2"]) for r in sel])
    lo, hi = WorldRanges().crater_n_ge10_per_km2
    edges = np.geomspace(lo, hi, DENSITY_BINS + 1)
    mids = np.sqrt(edges[:-1] * edges[1:])
    by_run = {r["run_id"]: r for r in sel}
    lim = float(sel[0]["drill_limit_m"]) if sel else 10.0
    fig, (a1, a3, a2) = plt.subplots(3, 1, figsize=(7.2, 8.6), sharex=True, constrained_layout=True)
    ends = []
    for k, (key, pol) in enumerate(series):
        rs = [r for r in sel if _key(r) == key]
        if by_world:
            rs.sort(key=lambda r: float(r["crater_n_ge10_per_km2"]))
            xs = np.array([float(r["crater_n_ge10_per_km2"]) for r in rs])
            ok = np.array([_home_reserve(r) / int(r["sorties"]) if int(r["sorties"]) else np.nan for r in rs])
            sv = np.array([float(r["survey_err_p95_m"]) if r.get("survey_err_p95_m") else np.nan for r in rs])
            err = np.full(len(rs), np.nan)
            nd = np.zeros(len(rs), int)
            for i, r in enumerate(rs):
                e = [float(d["true_err_m"]) for d in drills if d["run_id"] == r["run_id"]]
                nd[i] = len(e)
                if e:
                    err[i] = np.percentile(e, 95)
            ends.append(_draw1a(a1, a2, a3, xs, ok, sv, err, nd, k, pol, line=False))
            continue
        sv = np.full(len(mids), np.nan)
        ok = np.full(len(mids), np.nan)
        err = np.full(len(mids), np.nan)
        nd = np.zeros(len(mids), int)
        for b in range(len(mids)):
            last = b == len(mids) - 1
            inb = [r for r in rs if edges[b] <= float(r["crater_n_ge10_per_km2"])
                   and (float(r["crater_n_ge10_per_km2"]) <= edges[b + 1] if last
                        else float(r["crater_n_ge10_per_km2"]) < edges[b + 1])]
            if inb:
                ok[b] = sum(_home_reserve(r) for r in inb) / sum(int(r["sorties"]) for r in inb)
            e_sv = [float(r["survey_err_p95_m"]) for r in inb if r.get("survey_err_p95_m")]
            if e_sv:
                sv[b] = np.median(e_sv)
            ids = {r["run_id"] for r in inb}
            e = [float(d["true_err_m"]) for d in drills if d["run_id"] in ids]
            nd[b] = len(e)
            if e:
                err[b] = np.percentile(e, 95)
        ends.append(_draw1a(a1, a2, a3, mids, ok, sv, err, nd, k, pol))
    for i, ax in enumerate((a1, a2, a3)):
        _label_ends(ax, [e[i] for e in ends])
    for ax in (a2, a3):
        ax.axhline(lim, color=INK2, lw=1, ls=(0, (4, 3)))
        ax.annotate(f"drill-site limit {lim:g} m", (edges[0], lim), xytext=(2, 4), textcoords="offset points",
                    fontsize=8.5, color=INK2)
        ax.set_yscale("log")
        y0, y1 = ax.get_ylim()
        top = max(y1, 2 * lim)
        if top > 2 * lim:
            top = 10 ** np.ceil(np.log10(top))   # a labelled tick above every point
        ax.set_ylim(min(y0, 1.0), top)   # at least the 1 m and 10 m ticks
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    a3.set_ylabel("Error while surveying, 95th pct (m)\n" + ("(each run)" if by_world else "(median over runs)"),
                  color=INK, fontsize=9.5)
    if not drills:
        a2.text(0.5, 0.3, "no drills in this batch (no find was confirmed)", transform=a2.transAxes,
                ha="center", va="center", fontsize=9, color=INK2)
    for ax in (a1, a2, a3):
        _style(ax)
        ax.set_xscale("log")
        ax.set_xlim(edges[0] / 1.1, edges[-1] * 1.6)
        ax.set_xticks(edges)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    a1.set_ylabel("Share of sorties home\nwith the 25% reserve", color=INK, fontsize=9.5)
    a1.set_ylim(min(0.0, np.nanmin([a1.get_ylim()[0]])), 1.02)
    a2.set_ylabel("Drill-site error, 95th pct (m)\n" + ("(the run's drills)" if by_world else "(pooled drills)"),
                  color=INK, fontsize=9.5)
    a2.set_xlabel("Craters ≥ 10 m per km² (" + ("each run at its world's draw" if by_world
                  else "world draw, log bins") + ")", color=INK, fontsize=9.5)
    a1.legend(frameon=False, fontsize=8.5, loc="lower right", title="check policy", title_fontsize=8.5)
    n_worlds = len({(r["seed"], r.get("site")) for r in sel})
    fig.suptitle(f"Figure 1a. {len(sel)} runs on {n_worlds} worlds, fleets of 2+ with refinement; hollow marker = "
                 f"under {MIN_DRILLS} drills in the " + ("run" if by_world else "bin"), fontsize=9.5, color=INK2)
    out = bdir / "fig1a.png"
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)
    return out


def _draw1a(a1, a2, a3, x, ok, sv, err, nd, k, lab, line=True):
    """One Figure 1a series on its three panels; drill points hollow under
    MIN_DRILLS. line False: points only (by world, where worlds differ in
    more than density). Returns its lines for _label_ends, per panel (a1,
    a2, a3)."""
    c, m = SERIES[k % 4], MARKERS[k % 4]
    lw = 2 if line else 0
    a1.plot(x, ok, color=c, lw=lw, marker=m, ms=7, mec="white", mew=1.2, label=lab)
    a2.plot(x, err, color=c, lw=lw, label=lab)
    full = nd >= MIN_DRILLS
    a2.plot(x[full], err[full], ls="none", marker=m, ms=7, color=c, mec="white", mew=1.2)
    a2.plot(x[~full], err[~full], ls="none", marker=m, ms=7, mfc="white", mec=c, mew=1.5)
    a3.plot(x, sv, color=c, lw=lw, marker=m, ms=7, mec="white", mew=1.2, label=lab)
    return [(x, ok, lab), (x, err, lab), (x, sv, lab)]


def fig1b(bdir: Path, runs, bys):
    meta = {r["run_id"]: r for r in runs}
    series = _series(runs)
    refs = [v for v in ("True", "False") if any(r["map_refinement"] == v for r in runs)]
    fig, axes = plt.subplots(2, len(series), figsize=(3.4 * len(series) + 0.6, 6.0), sharex=True, sharey="row",
                             squeeze=False, constrained_layout=True)
    for j, (key, pol) in enumerate(series):
        for k, ref in enumerate(refs):
            # per sortie number: [wrong, paired (rim points, or fixes in sampled runs), fixes, sorties]
            agg = defaultdict(lambda: [0.0, 0.0, 0, 0])
            for b in bys:
                m = meta.get(b["run_id"])
                if not m or _key(m) != key or m["map_refinement"] != ref:
                    continue
                a = agg[int(b["sortie_n"])]
                if b.get("rim_points") not in (None, ""):
                    pts = float(b["rim_points"])
                    a[0] += float(b.get("false_match_rate") or 0.0) * pts; a[1] += pts
                else:
                    a[0] += int(b["wrong_matches"]); a[1] += int(b["fixes"])
                a[2] += int(b["fixes"]); a[3] += int(b["sorties"])
            if not agg:
                continue
            n = np.array(sorted(agg))
            wr = np.array([agg[i][0] / agg[i][1] if agg[i][1] else np.nan for i in n])
            cps = np.array([agg[i][2] / agg[i][3] for i in n])
            c, mk = SERIES[k], MARKERS[k]
            lab = "refinement on" if ref == "True" else "refinement off"
            for ax, y in ((axes[0, j], wr), (axes[1, j], cps)):
                ax.plot(n, y, color=c, lw=2, marker=mk, ms=6, mec="white", mew=1.0, label=lab)
                _label_end(ax, n, y, lab.split()[1], c)
        axes[0, j].set_title(pol, fontsize=10, color=INK)
        axes[1, j].set_xlabel("Sortie number (per Scout)", color=INK, fontsize=9.5)
        for i in range(2):
            _style(axes[i, j])
            axes[i, j].set_xlim(0.5, max(int(b["sortie_n"]) for b in bys) + 2.5)
    axes[0, 0].set_ylabel("False-match rate\n(camera: rim points; sampled: per fix)", color=INK, fontsize=9.5)
    axes[1, 0].set_ylabel("Fixes per sortie", color=INK, fontsize=9.5)
    axes[0, 0].legend(frameon=False, fontsize=8.5, loc="upper right")
    for ax in axes[0]:
        ax.set_ylim(bottom=0)
    for ax in axes[1]:
        ax.set_ylim(bottom=0)
    nr = len({b["run_id"] for b in bys})
    fig.suptitle(f"Figure 1b. {nr} runs, all fleet sizes pooled", fontsize=9.5, color=INK2)
    out = bdir / "fig1b.png"
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)
    return out


def make(bdir, by_world: bool = False) -> list[Path]:
    bdir = Path(bdir)
    runs = _read(bdir / "summary.csv")
    bys = _read(bdir / "by_sortie.csv")
    drills = _read(bdir / "drills.csv")
    if not runs:
        return []
    out = [fig1a(bdir, runs, drills, by_world), fig1b(bdir, runs, bys)]
    if len({r.get("confirm_bound_max_m") for r in runs}) > 1 or len({r.get("p_wrong_per_missing") for r in runs}) > 1:
        out.append(fig_confirm(bdir, runs))
    return [o for o in out if o]


if __name__ == "__main__":
    for p in make(sys.argv[1], by_world="--by-world" in sys.argv[2:]):
        print(p)


def confirm_threshold(cap_m, s=None) -> float:
    """Largest believed wrong-match rate p at which a confirmation is possible
    at all: both Scouts just fixed, sqrt(2) * e95_after_fix(p) <= cap."""
    import math
    from sim.campaign import e95_mix
    from sim.settings import Settings
    s = s or Settings()
    ok = [p / 1000 for p in range(1001) if math.sqrt(2) * e95_mix(p / 1000, s) <= cap_m]
    return max(ok) if ok else 0.0


def fig_confirm(bdir: Path, runs):
    """Confirmation rate and false-confirmation rate against the run's
    realised wrong-match rate, one line per confirm_bound_max_m, one column
    per series (_series); dashed lines at each cap's best-case threshold."""
    if not runs or "confirm_bound_max_m" not in runs[0]:
        return None
    series = _series(runs)
    caps = sorted({float(r["confirm_bound_max_m"]) for r in runs})
    edges = np.linspace(0, 0.7, 8)
    mids = (edges[:-1] + edges[1:]) / 2
    fig, axes = plt.subplots(3, len(series), figsize=(3.6 * len(series) + 0.8, 8.4), sharex=True, sharey="row",
                             squeeze=False, constrained_layout=True)
    for j, (key, pol) in enumerate(series):
        for k, cap in enumerate(caps):
            rs = [r for r in runs if _key(r) == key and float(r["confirm_bound_max_m"]) == cap
                  and r.get("wrong_match_rate") and int(r.get("searches") or 0) > 0]
            conf = np.full(len(mids), np.nan)
            false = np.full(len(mids), np.nan)
            refused = np.full(len(mids), np.nan)
            nsr = np.zeros(len(mids), int)
            for b in range(len(mids)):
                inb = [r for r in rs if edges[b] <= float(r["wrong_match_rate"]) < edges[b + 1]]
                n = sum(int(r["searches"]) for r in inb)
                nsr[b] = n
                if n:
                    conf[b] = sum(int(r["confirmed"]) for r in inb) / n
                    false[b] = sum(int(r["false_confirmed"]) for r in inb) / n
                    refused[b] = sum(int(r.get("search_bound_over_limit") or r.get("search_bound_too_large") or 0)
                                     for r in inb) / n
            c, mk = SERIES[k % 4], MARKERS[k % 4]
            lab = f"limit {cap:g} m" if cap < 1e6 else "no limit"
            for ax, y in ((axes[0, j], conf), (axes[1, j], false), (axes[2, j], refused)):
                full = nsr >= 10
                ax.plot(mids, y, color=c, lw=2, label=lab)
                ax.plot(mids[full], y[full], ls="none", marker=mk, ms=7, color=c, mec="white", mew=1.2)
                ax.plot(mids[~full], y[~full], ls="none", marker=mk, ms=7, mfc="white", mec=c, mew=1.5)
                _label_end(ax, mids, y, lab, c)
            if cap >= 1e6:
                continue
            th = confirm_threshold(cap)
            for ax in axes[:, j]:
                ax.axvline(th, color=c, lw=1, ls=(0, (4, 3)))
            axes[0, j].annotate(f"{th:.2f}", (th, 1.0), xytext=(3, -2), textcoords="offset points",
                                fontsize=8, color=INK2, va="top")
        axes[0, j].set_title(pol, fontsize=10, color=INK)
        axes[2, j].set_xlabel("Wrong-match rate in the run (wrong / fixes)", color=INK, fontsize=9.5)
        for i in range(3):
            _style(axes[i, j])
            axes[i, j].set_xlim(0, 0.8)
            axes[i, j].set_ylim(0, 1.05 if i == 0 else None)
    axes[0, 0].set_ylabel("Searches confirmed", color=INK, fontsize=9.5)
    axes[1, 0].set_ylabel("Searches falsely confirmed", color=INK, fontsize=9.5)
    axes[1, 0].set_ylim(bottom=0)
    axes[2, 0].set_ylabel("Searches with the combined\nbound over the limit", color=INK, fontsize=9.5)
    axes[2, 0].set_ylim(0, 1.05)
    axes[0, 0].legend(frameon=False, fontsize=8.5, loc="upper right")
    fig.suptitle("Deposit check against false-match rate. Dashed: best-case limit (both Scouts just fixed); "
                 "hollow = under 10 searches in the bin", fontsize=9, color=INK2)
    out = bdir / "fig_confirm.png"
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)
    return out
