"""Path check: measures how each sortie's true track was driven and flags
driving that wastes the sortie, with a picture that marks where.

    python -m sim.pathcheck RUN_ID [--sortie S1-01]

Writes DATA/runs/<run_id>/look/<sortie>_path.txt and <sortie>_path.png, and
prints one line per sortie. Every check reads the true track, so it judges
what the Scout actually drove.

Checks (limits are named below, all assumed: they mark driving worth a look,
not a result):

  redriven   distance driven within REDRIVE_M of ground the Scout had
             already driven at least REDRIVE_GAP_M earlier, as a share of
             the sortie's distance, outside the drive home, counted only
             where the Scout drives along that earlier track: its heading
             within REDRIVE_HEADING_DEG of the earlier track's, either way.
             Crossing an earlier track at an angle is not re-driving. Survey
             lanes sit 5 m apart, so neighbouring lanes are not counted.
  revisits   fixes at a landmark this sortie had already fixed at, counted
             only where an unused landmark was no dearer to reach when the
             fix was chosen (the fix_start event's waste_m and
             unused_waste_m); runs without those fields count every repeat.
  fix share  distance driven on fixes, as a share of each phase (out,
             survey). A survey's fixes should cost no more than the drive
             out's.
  dwell      longest time the Scout stays inside one DWELL_R_M disc.
  churn      distance driven in windows of CHURN_WIN_M of which less than
             CHURN_NET is new ground (not within REDRIVE_M of track driven
             REDRIVE_GAP_M earlier, at any angle): circling or dithering
             over ground already driven. Lanes packed in a small pocket
             cover new ground, so they do not count; nor do windows that are
             mostly fix driving (a full circle after a missed fix is in the
             spec).
  jumps      steps between consecutive poses longer than JUMP_M.
  belief     share of poses where the true position is inside the believed
             position's 95% bound, and the largest error. Reported, not
             flagged here: rules.py and the camera work judge it.

Picture: the true track grey and the believed track cyan (docs/spec.md
"Seeing a run"), re-driven stretches red, churn windows magenta, revisited
landmarks labelled with their fix count, the dwell disc dashed orange. The
checks read the true track; where the two tracks part, the Scout was lost and
its plan was drawn in the believed frame.
"""
from __future__ import annotations

import argparse
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

from sim.look import C, Look  # noqa: E402
from sim.record import ACTIVITIES  # noqa: E402

REDRIVE_M = 2.0        # assumed; under half the 5 m lane spacing
REDRIVE_GAP_M = 30.0   # assumed; driving this far back along the track is not a revisit
REDRIVE_MAX = 0.10     # assumed; flag above this share of distance re-driven
REDRIVE_HEADING_DEG = 30.0   # assumed; tracks within this of parallel (either way) run along each other
REVISIT_MAX = 1        # assumed; flag more than this many repeat fixes at one landmark
FIX_SHARE_SLACK = 0.10  # assumed; survey fix share may exceed the drive out's by this much
DWELL_R_M = 50.0       # assumed
DWELL_MAX_H = 2.0      # assumed
CHURN_WIN_M = 150.0    # assumed; longer than a fix half circle (pi x 17 m = 53 m)
CHURN_NET = 0.25       # assumed; least share of a window on new ground
CHURN_MAX = 0.05       # assumed; flag above this share of distance in churn windows
JUMP_M = 5.0           # assumed; poses are logged about every metre

A = {k: i for i, k in enumerate(ACTIVITIES)}


def check(L: Look, sid: str):
    P = L.r["poses"][sid]
    x, y, t = P[:, C["x"]], P[:, C["y"]], P[:, C["t"]]
    act = P[:, C["activity"]].astype(int)
    step = np.r_[0.0, np.hypot(np.diff(x), np.diff(y))]
    s = np.cumsum(step)
    total = s[-1]
    lines, flags = [], []

    def row(name, ok, text):
        lines.append(f"{'PASS' if ok else 'FLAG'}  {name:10s} {text}")
        if not ok:
            flags.append(name)

    # re-driven ground, outside the drive home
    xy = np.c_[x, y]
    tree = cKDTree(xy)
    # direction of travel at each pose, over the poses 2 either side (the body
    # faces the landmark while crabbing round a fix, so not the body heading)
    k2 = np.clip(np.arange(len(P)) + 2, 0, len(P) - 1)
    k0 = np.clip(np.arange(len(P)) - 2, 0, len(P) - 1)
    hd = np.arctan2(y[k2] - y[k0], x[k2] - x[k0])
    moving = np.hypot(y[k2] - y[k0], x[k2] - x[k0]) > 1e-6
    cos_lim = np.cos(np.radians(REDRIVE_HEADING_DEG))
    old = np.zeros(len(P), bool)        # within REDRIVE_M of track driven REDRIVE_GAP_M earlier
    red = np.zeros(len(P), bool)        # and driving along it
    for i, nb in enumerate(tree.query_ball_point(xy, REDRIVE_M)):
        nb = np.asarray(nb, int)
        nb = nb[s[i] - s[nb] > REDRIVE_GAP_M] if len(nb) else nb
        if not len(nb):
            continue
        old[i] = True
        nb = nb[moving[nb]]
        if moving[i] and len(nb) and (np.abs(np.cos(hd[nb] - hd[i])) >= cos_lim).any():
            red[i] = True
    away = act != A["home"]
    red_m = step[red & away].sum()
    away_m = step[away].sum()
    home_red = step[red & ~away].sum() / max(step[~away].sum(), 1)
    row("redriven", red_m <= REDRIVE_MAX * away_m,
        f"{red_m:.0f} m of {away_m:.0f} m away from home re-driven ({red_m / max(away_m, 1):.0%}); "
        f"drive home {home_red:.0%} on earlier ground; by activity: "
        + ", ".join(f"{a} {step[red & (act == A[a])].sum():.0f} m" for a in ("out", "survey", "fix", "search")
                    if a in A))

    # landmark revisits
    starts = L.events(sid, "fix_start")
    per = Counter(e["map_id"] for e in starts)
    worst = per.most_common(3)
    repeats = sum(n - 1 for n in per.values())
    seen, avoid = set(), Counter()      # repeats an unused landmark no dearer could have replaced
    for e in starts:
        if e["map_id"] in seen:
            w, uw = e.get("waste_m"), e.get("unused_waste_m")
            if w is None or (uw is not None and uw <= w):
                avoid[e["map_id"]] += 1
        seen.add(e["map_id"])
    row("revisits", all(n <= REVISIT_MAX for n in avoid.values()),
        f"{len(starts)} fixes at {len(per)} landmarks; {repeats} repeats, {sum(avoid.values())} with an unused "
        f"landmark no dearer; most used " + ", ".join(f"#{k} x{n}" for k, n in worst))

    # fix share by the phase each fix interrupted
    phase_of = []
    for e in starts:
        k = int(np.searchsorted(t, e["t"])) - 1
        while k > 0 and act[k] == A["fix"]:
            k -= 1
        phase_of.append(ACTIVITIES[act[max(k, 0)]])
    fix_rows = act == A["fix"]
    fid = P[:, C["fix"]].astype(int)
    share = {}
    for ph in ("out", "survey"):
        ids = {e["fix"] for e, p in zip(starts, phase_of) if p == ph}
        fm = step[fix_rows & np.isin(fid, list(ids))].sum() if ids else 0.0
        pm = step[act == A[ph]].sum()
        share[ph] = fm / max(fm + pm, 1)
    ok = share["survey"] <= share["out"] + FIX_SHARE_SLACK or step[act == A["survey"]].sum() < 200
    row("fix share", ok, f"fixes take {share['out']:.0%} of the drive out, {share['survey']:.0%} of the survey")

    # dwell: longest stay inside one disc
    best = (0.0, 0)
    j = 0
    for i in range(0, len(P), 10):
        d = np.hypot(x[i:] - x[i], y[i:] - y[i])
        out = np.nonzero(d > DWELL_R_M)[0]
        end = i + (out[0] if len(out) else len(d) - 1)
        if t[end] - t[i] > best[0]:
            best = (t[end] - t[i], i)
        j = end
    dwell_h, di = best[0] / 3600, best[1]
    row("dwell", dwell_h <= DWELL_MAX_H, f"longest stay within {DWELL_R_M:.0f} m of one spot: {dwell_h:.1f} h "
        f"at ({x[di]:.0f}, {y[di]:.0f})")

    # churn: windows that go nowhere
    churn = np.zeros(len(P), bool)
    k = 0
    for i in range(len(P)):
        while k < len(P) - 1 and s[k] - s[i] < CHURN_WIN_M:
            k += 1
        if s[k] - s[i] < CHURN_WIN_M:
            break
        new = step[i + 1:k + 1][~old[i + 1:k + 1]].sum()
        fixed = step[i:k + 1][act[i:k + 1] == A["fix"]].sum()
        if new < CHURN_NET * (s[k] - s[i]) and fixed < 0.5 * (s[k] - s[i]):
            churn[i:k + 1] = True
    churn_m = step[churn].sum()
    row("churn", churn_m <= CHURN_MAX * total, f"{churn_m:.0f} m ({churn_m / total:.0%}) in {CHURN_WIN_M:.0f} m "
        f"windows less than {CHURN_NET:.0%} on new ground")

    jumps = int((step > JUMP_M).sum())
    row("jumps", jumps == 0, f"{jumps} steps over {JUMP_M:.0f} m between poses")

    err = np.hypot(x - P[:, C["bx"]], y - P[:, C["by"]])
    inside = float((err <= P[:, C["r95"]]).mean())
    lines.append(f"INFO  belief     true position inside the 95% bound {inside:.0%} of the time; "
                 f"largest error {err.max():.1f} m; at the end {err[-1]:.1f} m")

    # picture
    pad = 40
    bxs, bys = P[:, C["bx"]], P[:, C["by"]]
    x0, x1 = min(x.min(), bxs.min()) - pad, max(x.max(), bxs.max()) + pad
    y0, y1 = min(y.min(), bys.min()) - pad, max(y.max(), bys.max()) + pad
    side = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    fig, ax = plt.subplots(figsize=(12, 12), dpi=150)
    L.ground(ax, (cx - side / 2, cx + side / 2, cy - side / 2, cy + side / 2), detail=side < 900)
    ax.plot(x, y, "-", color="#dddddd", lw=0.8, label="true track")
    ax.plot(bxs, bys, "-", color="#33ccff", lw=0.6, alpha=0.8, label="believed track")
    for mask, col, lab in ((red & away, "#ff3030", "re-driven"), (churn, "#ff4dff", "going nowhere")):
        seg = np.where(mask, y, np.nan)
        ax.plot(x, seg, "-", color=col, lw=2.0, alpha=0.8, label=lab)
    for e in starts:
        if per[e["map_id"]] > 1 + REVISIT_MAX:
            ax.add_patch(Circle(e["centre"], e["r"], fill=False, ec="#ffb300", lw=1.0))
    for k_, n in per.items():
        if n > 1 + REVISIT_MAX:
            c = next(e["centre"] for e in starts if e["map_id"] == k_)
            ax.annotate(f"x{n}", c, color="#ffb300", fontsize=11, fontweight="bold", ha="center", va="center")
    ax.add_patch(Circle((x[di], y[di]), DWELL_R_M, fill=False, ec="orange", lw=1.5, ls="--"))
    ax.set_title(f"{L.r['run_id']}  {sid}  path check: " + (", ".join(flags) if flags else "no flags"), fontsize=10)
    ax.legend(loc="upper right", fontsize=8)
    png = L.save(fig, f"{sid}_path.png")
    (L.out / f"{sid}_path.txt").write_text("\n".join(lines) + "\n")
    return flags, lines, png


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--sortie")
    a = ap.parse_args()
    L = Look(a.run)
    for sid in [a.sortie] if a.sortie else [x["sortie_id"] for x in L.r["sorties"]]:
        flags, lines, png = check(L, sid)
        print(f"{sid} path: {'FLAG ' + ', '.join(flags) if flags else 'no flags'}")
        for ln in lines:
            print("   " + ln)
        print("   " + str(png))


if __name__ == "__main__":
    main()
