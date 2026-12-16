"""How far does one half survey pull the belief toward the truth?

The Scout drives the paper's survey around one landmark: a half circle 10 m
outside the TRUE rim (ideal stand-off, draft 4.1), an image every 10 m, the
body turned to the crater centre. The landmark is mapped at its true place,
so only the filter is tested. The belief starts e m off the truth (e = 2, 5,
8 m, in 8 directions), as a cloud of CameraModel.n_particles particles with
1-sigma 3 m per axis (C23 sec. 6B: sigma0 = 3 m, Ns = 100, Neff,thresh = 50),
each with its own drift rate as sim/camera/pf.py draws it. Odometry
over-counts every step by 2% (draft 4.6 slip; Settings.drift_frac).

Every image goes through CameraNav.fix_image, the sortie's own path, with
landmark-only scoring (A24 sec. III-E2). Images are rendered once per
landmark and reused for every starting error.

Also printed, per landmark: the survey's summed log Q-score (A24 Alg. 1) over
a grid of constant position offsets, to show where the measurements put the
Scout and how sharply.

  python bench/camera/half_survey.py --ground dev-s89_134e-w00001-c336 --n 8
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from common import OUT, cm_overrides, survey_poses
from sim.camera import CameraNav
from sim.camera.geometry import rover_to_world_xy
from sim.camera.pf import arc_distance, front_arcs
from sim.camera.rims import RimSet
from sim.ground import Ground
from sim.settings import CameraModel, Settings

SLIP = 0.02          # draft 4.6, odometry over-count along track
SIGMA0 = 3.0         # C23 sec. 6B
ERRORS = (2.0, 5.0, 8.0)
DIRS = 8


def pick_landmarks(g, n, rng):
    c = g.craters
    mid = np.array([(g.x0 + g.x_max) / 2, (g.y0 + g.y_max) / 2])
    ok = (c[:, 2] >= 10) & (c[:, 2] <= 20) & (np.hypot(*(c[:, :2] - mid).T) < 900)
    return list(rng.choice(np.flatnonzero(ok), n, replace=False))


def on_front(w, c, heading):
    """Points within 1 m of crater c's front-half rim as seen along heading."""
    d, _ = arc_distance(w, front_arcs(c[None, :], heading))
    return d <= 1.0


def landscape(pf, rims, poses, arcs_list, half=12.0, step=0.5):
    """Summed log Q over the survey for a grid of constant offsets from the truth (A24 Alg. 1)."""
    o = np.arange(-half, half + 1e-9, step)
    gx, gy = np.meshgrid(o, o)
    tot = np.zeros(gx.shape)
    b0 = pf.b
    for rs, p, arcs in zip(rims, poses, arcs_list):
        if rs is None or rs.n == 0:
            continue
        pf.b = np.column_stack([p[0] + gx.ravel(), p[1] + gy.ravel()])
        tot += pf.log_q(rs.rover[:, :2], p[2], arcs).reshape(gx.shape)
    pf.b = b0
    return o, tot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", default="dev-s89_134e-w00001-c336")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--particles", type=int, default=None, help="override CameraModel.n_particles")
    ap.add_argument("--clean", action="store_true",
                    help="diagnosis: keep only rim points within 1 m of the landmark's true front arc")
    ap.add_argument("--tag", default="")
    ap.add_argument("--plan-belief", action="store_true",
                    help="plan the half circle about the believed position, as a sortie does: the true path is "
                         "the planned one shifted by the starting error (A24 replays a true path at 7-13 m)")
    ap.add_argument("--slip", type=float, default=SLIP, help="odometry over-count along track")
    ap.add_argument("--cm", nargs="*", default=[], metavar="KEY=VALUE",
                    help="CameraModel overrides, e.g. srgb=False fp_reject=True")
    ap.add_argument("--picture", type=int, default=0, help="landmark index whose e=5 m case is drawn")
    a = ap.parse_args()
    g = Ground.load(a.ground)
    s = Settings()
    cm = cm_overrides(CameraModel() if a.particles is None else CameraModel(n_particles=a.particles), a.cm)
    rng = np.random.default_rng(7)
    nav = CameraNav(g, s, np.random.default_rng(1), cm)
    lms = pick_landmarks(g, a.n, rng)
    out = {"ground": a.ground, "particles": cm.n_particles, "cases": [], "landscape": []}
    for li, k in enumerate(lms):
        c = g.craters[k]
        near = np.flatnonzero(np.hypot(*(g.craters[:, :2] - c[:2]).T) < 300)
        cmap = g.craters[near]
        row = int(np.flatnonzero(near == k)[0])
        poses = survey_poses(c, rng.uniform(0, 360), offset_m=s.fix_survey_offset_m, spacing_m=s.fix_survey_spacing_m)
        cache = {}
        real_perceive = CameraNav._perceive

        def perceive(pose, _c=cache):
            key = tuple(np.round(pose, 6))
            if key not in _c:
                fr = real_perceive(nav, pose)
                rs = fr["rims"]
                if rs.n:
                    w = rover_to_world_xy(rs.rover[:, :2], pose[:2], pose[2])
                    near = on_front(w, c, pose[2])
                    d, _ = arc_distance(w, front_arcs(c[None, :], pose[2]))
                    fr = dict(fr, near_share=float(near.mean()), mean_d=float(d.mean()))
                    if a.clean:
                        fr["rims"] = RimSet(rs.uv[near], rs.rover[near], rs.comp[near], rs.n_comp, rs.raw_mask)
                _c[key] = fr
            return _c[key]
        nav._perceive = perceive
        # landscape: where do this survey's images put the Scout?
        nav.start(np.array(poses[0][:2]), SIGMA0, cmap)
        frs = [perceive(p) for p in poses]
        rims = [f["rims"] for f in frs]
        arcs = [front_arcs(cmap[[row]], p[2]) for p in poses]
        o, tot = landscape(nav.pf, rims, poses, arcs)
        iy, ix = np.unravel_index(np.argmax(tot), tot.shape)
        i0 = len(o) // 2
        ring = {e: float(np.mean([tot[i0 + int(round(e * np.sin(t) / 0.5)), i0 + int(round(e * np.cos(t) / 0.5))]
                                  for t in np.linspace(0, 2 * np.pi, 16, endpoint=False)])) for e in (2.0, 5.0, 8.0)}
        out["landscape"].append(dict(crater=int(k), d=float(c[2]), images=len(poses), rim_points=[int(r.n) for r in rims],
                                     peak=[float(o[ix]), float(o[iy])], at_truth=float(tot[i0, i0]),
                                     peak_value=float(tot.max()), ring_mean=ring))
        share = [f.get("near_share", 0.0) for f in frs]
        out["landscape"][-1]["near_share"] = share
        out["landscape"][-1]["mean_d"] = [f.get("mean_d") for f in frs]
        print(f"landmark {li} crater {k} d {c[2]:.1f} m: {len(poses)} images, rim points {[int(r.n) for r in rims]}, "
              f"share within 1 m of its true front arc {np.mean(share):.0%}; "
              f"summed log Q peak at offset ({o[ix]:+.1f}, {o[iy]:+.1f}) m = {tot.max():.2f}; at truth {tot[i0, i0]:.2f}; "
              f"mean on rings 2/5/8 m: {ring[2.0]:.2f} / {ring[5.0]:.2f} / {ring[8.0]:.2f}", flush=True)
        for e in ERRORS:
            for j in range(DIRS):
                t = 2 * np.pi * j / DIRS
                off = e * np.array([np.cos(t), np.sin(t)])
                nav.pf.rng = np.random.default_rng(1000 * li + 10 * j + int(e))
                pz = [(x - off[0], y - off[1], h) for x, y, h in poses] if a.plan_belief else poses
                nav.start(np.array(pz[0][:2]) + off, SIGMA0, cmap)
                before = np.array(nav.estimate())
                cloud0 = nav.pf.b.copy()
                used = 0
                for q, p in enumerate(pz):
                    if q:
                        step = np.array(p[:2]) - np.array(pz[q - 1][:2])
                        nav.move(*(step * (1 + a.slip)))
                    used += int(nav.fix_image(p, landmark=row)["used"])
                after = np.array(nav.estimate())
                eb = float(np.hypot(*(before[:2] - pz[0][:2])))
                ea = float(np.hypot(*(after[:2] - pz[-1][:2])))
                out["cases"].append(dict(lm=li, e=e, dir=j, err_before=eb, err_after=ea, r95_before=float(before[2]),
                                         r95_after=float(after[2]), used=used, images=len(poses)))
                if li == a.picture and e == 5.0 and j == 0:
                    pic = dict(c=c, poses=poses, cloud0=cloud0, w0=np.ones(len(cloud0)), cloud1=nav.pf.b.copy(),
                               w1=nav.pf.weights(), before=before, after=after, o=o, tot=tot, rims=frs)
        nav._perceive = real_perceive.__get__(nav)
    print(f"\n{a.ground}, {cm.n_particles} particles, sigma0 {SIGMA0} m, slip {a.slip:.1%}, {len(lms)} landmarks x {DIRS} directions, "
          f"path {'planned about the belief' if a.plan_belief else 'at the ideal stand-off'}")
    md = [x for L in out["landscape"] for x in L["mean_d"] if x is not None]
    print(f"mean distance of rim points to the landmark's front arc at the true pose, per image: median {np.median(md):.2f} m, "
          f"quartiles {np.percentile(md, 25):.2f}-{np.percentile(md, 75):.2f} m, {len(md)} images with rims "
          f"(A24 sec. V-B p. 9-10: Q >= 0.4, 'within 2 m')")
    print("start error | error after, median / 90th pct | share closer | r95 after, median | inside r95 after | images used")
    for e in ERRORS:
        k = [x for x in out["cases"] if x["e"] == e]
        ea = np.array([x["err_after"] for x in k])
        eb = np.array([x["err_before"] for x in k])
        print(f"  {e:4.0f} m ({np.median(eb):.1f}) | {np.median(ea):5.1f} / {np.percentile(ea, 90):5.1f} m | "
              f"{np.mean(ea < eb):4.0%} | {np.median([x['r95_after'] for x in k]):5.1f} m | "
              f"{np.mean([x['err_after'] <= x['r95_after'] for x in k]):4.0%} | "
              f"{sum(x['used'] for x in k)}/{sum(x['images'] for x in k)}")
    (OUT / f"half_survey{a.tag}.json").write_text(json.dumps(out, indent=1))
    if "pic" in locals():
        draw(pic, OUT / f"half_survey{a.tag}_cloud.png")


def draw(p, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    c, poses = p["c"], np.array(p["poses"])
    fig, ax = plt.subplots(1, 3, figsize=(17, 5.6))
    for a_, cl, w, est, title, pose in ((ax[0], p["cloud0"], p["w0"], p["before"], "before the survey", poses[0]),
                                        (ax[1], p["cloud1"], p["w1"], p["after"], "after the survey", poses[-1])):
        t = np.linspace(0, 2 * np.pi, 200)
        a_.plot(c[0] + c[2] / 2 * np.cos(t), c[1] + c[2] / 2 * np.sin(t), "k-", lw=1)
        a_.plot(poses[:, 0], poses[:, 1], "o-", color="0.6", ms=3, label="true survey path")
        a_.scatter(cl[:, 0], cl[:, 1], s=8 + 400 * w / w.max(), c="tab:blue", alpha=0.5, label="particles (size: weight)")
        a_.plot(*pose[:2], "r*", ms=14, label="true position")
        a_.plot(*est[:2], "bx", ms=12, mew=2, label=f"belief mean, {np.hypot(*(est[:2] - pose[:2])):.1f} m off")
        a_.set_aspect("equal")
        a_.set_title(f"{title}: r95 {est[2]:.1f} m")
        a_.legend(fontsize=7, loc="lower left")
    o, tot = p["o"], p["tot"]
    im = ax[2].imshow(tot, origin="lower", extent=[o[0], o[-1], o[0], o[-1]], cmap="viridis")
    ax[2].plot(0, 0, "r*", ms=12)
    ax[2].set_title("survey's summed log Q against position offset from the truth, m")
    fig.colorbar(im, ax=ax[2])
    fig.suptitle("One half survey, belief starting 5 m off, 2% slip (A24 Alg. 1-3 via CameraNav.fix_image)")
    fig.tight_layout()
    fig.savefig(path, dpi=80)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
