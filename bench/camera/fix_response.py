"""How far off can a Scout be and still be pulled back by one fix survey?

A fix survey as the sortie flies it (docs/spec.md step 4): the half circle is
planned 10 m outside the MAPPED landmark around the BELIEVED position, so the
true path is the planned one shifted by the Scout's error e. The belief starts
at the planned first pose with 1-sigma sigma_m (default 4 m, about the r95 of
10 m the campaign carries into a fix). Odometry is exact during the survey,
so only the starting error matters. Each image is rendered once at the true
pose and fed to several filters that differ in one thing each:

- stereo:      CameraNav as is (A24 Alg. 1-3 on the stereo rims);
- landmark:    stereo rims, scored only against the planned landmark's front
               arc (A24 sec. III-E2: only the landmark craters planned for are
               labelled);
- truedepth:   the detector run on the renderer's true depth (no stereo error,
               no stereo holes);
- oracle:      stereo rims with every point farther than 1 m from a true crater
               rim removed (no false points at all).

Printed: the median and 90th-percentile error after the survey, and the share
of surveys that end closer than they started, per starting error.

  python bench/camera/fix_response.py --ground dev-s89_134e-w00001 --n 16
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from common import OUT, dev_map, dist_to_rims, survey_poses
from sim.camera import CameraNav, rims as rims_mod
from sim.camera.geometry import rig, rover_to_world_xy
from sim.camera.pf import front_arcs
from sim.ground import Ground
from sim.settings import Settings

MODES = ("stereo", "landmark", "truedepth", "oracle")


def truth_rims(nav: CameraNav, fr: dict):
    fB = nav.K.f * nav.s.stereo_baseline_m
    _, _, D = fr["depth_pack"]
    disp = np.where(np.isfinite(D) & (D > 0), fB / D, np.nan).astype(np.float32)
    return rims_mod.detect(disp, D * nav.st.ray_len, nav.K, fr["rig"], nav.s, nav.cm)


def keep(rs, sel):
    return rims_mod.RimSet(rs.uv[sel], rs.rover[sel], rs.comp[sel], rs.n_comp, rs.raw_mask)


def update(nav: CameraNav, rs, hdg, landmark_row=None):
    prior = nav.pf.mean()
    view = nav.in_view(prior, hdg)
    if landmark_row is not None:
        view = view[view == landmark_row]
    if rs.n and len(view):
        nav.pf.update(rs.rover[:, :2], hdg, front_arcs(nav.map[view], hdg))
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--n", type=int, default=16, help="landmarks")
    ap.add_argument("--errors", default="0,3,6,9,12")
    ap.add_argument("--sigma", type=float, default=4.0)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    g = Ground.load(a.ground)
    M, rows = dev_map()
    s = Settings()
    rs_ = np.random.default_rng(5)
    lm = [i for i in range(len(M)) if 7.5 <= M[i, 2] <= 20]
    lm = list(rs_.choice(lm, a.n, replace=False))
    errs = [float(x) for x in a.errors.split(",")]
    navs = {m: CameraNav(g, s, np.random.default_rng(1)) for m in MODES}
    base = navs["stereo"]
    for m in MODES[1:]:
        navs[m].R = base.R
    res = {m: {e: [] for e in errs} for m in MODES}
    used = {m: {e: 0 for e in errs} for m in MODES}
    for li, i in enumerate(lm):
        start = rs_.uniform(0, 360)
        planned = survey_poses(M[i], start)
        for e in errs:
            ang = rs_.uniform(0, 2 * np.pi)
            off = e * np.array([np.cos(ang), np.sin(ang)])
            true = [(p[0] - off[0], p[1] - off[1], p[2]) for p in planned]
            seed = int(rs_.integers(1 << 30))
            for m in MODES:
                navs[m].pf.rng = np.random.default_rng(seed)
                navs[m].start(np.array(planned[0][:2]), a.sigma, M)
            img_rng = np.random.default_rng(seed + 1)
            for j, p in enumerate(true):
                if j:
                    for m in MODES:
                        navs[m].move(*(np.array(p[:2]) - np.array(true[j - 1][:2])))
                rg = rig(g, p, s, base.cm)
                L, Rr, D = base.R.render(rg, base.K, img_rng, ss=base.cm.supersample)
                le, disp, rng_m, _ = base.st.run(L, Rr)
                rs = rims_mod.detect(disp, rng_m, base.K, rg, s, base.cm)
                fr = dict(rig=rg, depth_pack=(L, Rr, D))
                w = rover_to_world_xy(rs.rover[:, :2], p[:2], p[2]) if rs.n else np.zeros((0, 2))
                near = g.craters[np.hypot(g.craters[:, 0] - p[0], g.craters[:, 1] - p[1]) < 150]
                ok = dist_to_rims(w, near) <= 1.0 if rs.n else np.zeros(0, bool)
                sets = dict(stereo=rs, landmark=rs, truedepth=truth_rims(base, fr), oracle=keep(rs, ok))
                for m in MODES:
                    u = update(navs[m], sets[m], p[2], landmark_row=i if m == "landmark" else None)
                    used[m][e] += int(u)
            for m in MODES:
                res[m][e].append(float(np.hypot(*(navs[m].pf.mean() - np.array(true[-1][:2])))))
        print(f"landmark {li + 1}/{len(lm)} D {M[i, 2]:.1f} m done", flush=True)
    print(f"\nground {a.ground}, {len(lm)} landmarks, belief sigma {a.sigma} m at the start")
    print("start err | " + " | ".join(f"{m:>22s}" for m in MODES))
    for e in errs:
        cells = []
        for m in MODES:
            v = np.array(res[m][e])
            better = np.mean(v < max(e, 1e-9)) if e > 0 else np.nan
            cells.append(f"{np.median(v):5.1f} / {np.percentile(v, 90):5.1f} m, {better:4.0%}")
        print(f"{e:6.0f} m  | " + " | ".join(f"{c:>22s}" for c in cells))
    print("(each cell: median / 90th pct final error, share of surveys ending closer than they started)")
    (OUT / f"fix_response{a.tag}.json").write_text(json.dumps(dict(ground=a.ground, sigma=a.sigma, landmarks=[int(x) for x in lm],
                                                                    res={m: {str(e): v for e, v in r.items()} for m, r in res.items()}), indent=1))


if __name__ == "__main__":
    main()
