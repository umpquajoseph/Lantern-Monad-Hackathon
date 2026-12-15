"""Check 3: the particle filter on a map, one panel per fix image.

Fix surveys on the development ground (docs/spec.md step 4: a half circle
10 m outside a mapped landmark, an image every 10 m, body turned to it). The
belief starts off the truth by a draw from N(0, sigma) per axis, sigma =
2% of a fix spacing (Settings.fix_spacing_m), as drift since the last fix.

Each panel, top-down, world metres:
- red star: true pose; red circles: true craters
- cyan circles: mapped craters (the map's own error included); thick cyan:
  the front arcs the update scored against
- grey dots / grey x: particles and mean before the image
- blue dots / blue x: after
- green dots: the frame's rims placed from the mean after the image

  python bench/camera/filter_map.py      -> out/filter_map_<n>.png, printed errors
"""
from __future__ import annotations

import numpy as np

from common import OUT, craters_near, dev_ground, dev_map, survey_poses
from sim.camera import CameraNav
from sim.camera.geometry import rover_to_world_xy
from sim.camera.pf import front_arcs
from sim.settings import Settings


def survey(nav, g, M, rows, i_map, start_deg, sigma, rng, tag):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = g.craters[rows[i_map]]
    ps = survey_poses(t, start_deg)
    nav.start(np.array(ps[0][:2]) + rng.normal(0, sigma, 2), sigma, M)
    n = len(ps)
    fig, axs = plt.subplots(1, n, figsize=(3.3 * n, 3.6))
    axs = np.atleast_1d(axs)
    errs = []
    for j, p in enumerate(ps):
        if j:
            step = np.array(p[:2]) - np.array(ps[j - 1][:2])
            nav.move(*step)          # odometry exact during the survey; the error is the start offset
        before = nav.pf.b.copy()
        mb = nav.pf.mean()
        r = nav.fix_image(p)
        after = nav.pf.b.copy()
        ma = nav.pf.mean()
        L = nav.last
        ax = axs[j]
        near = craters_near(g, p[:2], 45.0)
        for c in g.craters[near]:
            ax.add_patch(plt.Circle(c[:2], c[2] / 2, fill=False, color="r", lw=1))
        mn = M[np.hypot(M[:, 0] - p[0], M[:, 1] - p[1]) < 50]
        for c in mn:
            ax.add_patch(plt.Circle(c[:2], c[2] / 2, fill=False, color="c", lw=1, ls="--"))
        if L["view"] is not None and len(L["view"]):
            for a in front_arcs(M[L["view"]], p[2]):
                ph = np.linspace(a[3] - a[4], a[3] + a[4], 50)
                ax.plot(a[0] + a[2] * np.cos(ph), a[1] + a[2] * np.sin(ph), "c-", lw=3, alpha=.6)
        ax.plot(before[:, 0], before[:, 1], ".", color="0.6", ms=3)
        ax.plot(after[:, 0], after[:, 1], ".", color="b", ms=3)
        if L["rims"].n:
            w = rover_to_world_xy(L["rims"].rover[:, :2], ma, p[2])
            ax.plot(w[::3, 0], w[::3, 1], ".", color="g", ms=1.5)
        ax.plot(*mb, "x", color="0.4", ms=9, mew=2)
        ax.plot(*ma, "bx", ms=9, mew=2)
        ax.plot(p[0], p[1], "r*", ms=12)
        ax.arrow(p[0], p[1], 3 * np.cos(p[2]), 3 * np.sin(p[2]), color="r", width=0.15)
        e0 = np.hypot(*(mb - p[:2]))
        e1 = np.hypot(*(ma - p[:2]))
        errs.append((e0, e1))
        ax.set_title(f"image {j + 1}: err {e0:.1f} -> {e1:.1f} m\nrims {r['rims']}, used {r['used']}", fontsize=8)
        ax.set_aspect("equal")
        ax.set_xlim(t[0] - 30, t[0] + 30)
        ax.set_ylim(t[1] - 30, t[1] + 30)
        ax.tick_params(labelsize=6)
    fig.suptitle(f"Fix survey {tag}: landmark D = {t[2]:.1f} m (map D = {M[i_map, 2]:.1f} m), start sigma "
                 f"{sigma:.1f} m. Red truth, cyan map, grey before, blue after, green rims at belief", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / f"filter_map_{tag}.png", dpi=70)
    plt.close(fig)
    print(f"survey {tag}: D {t[2]:.1f} m, error before/after each image:",
          " ".join(f"{a:.1f}->{b:.1f}" for a, b in errs))
    return errs


def main():
    g = dev_ground()
    M, rows = dev_map()
    s = Settings()
    rng = np.random.default_rng(11)
    nav = CameraNav(g, s, rng)
    sigma = s.drift_frac * s.fix_spacing_m
    # landmarks: one with an unmapped crater within 25 m of its rim (false-match case), others clean
    lm = [i for i in range(len(M)) if 10 <= M[i, 2] <= 18]
    mapped = set(rows.tolist())
    busy, clean = [], []
    for i in lm:
        t = g.craters[rows[i]]
        nb = [k for k in craters_near(g, t[:2], t[2] / 2 + 25) if k != rows[i]]
        (busy if any(k not in mapped and g.craters[k, 2] >= 5 for k in nb) else clean if not nb else []).append(i)
    pick = [clean[3], clean[17], busy[2], busy[9]]
    for n, i in enumerate(pick):
        survey(nav, g, M, rows, i, rng.uniform(0, 360), sigma, rng, f"{n + 1}")


if __name__ == "__main__":
    main()
