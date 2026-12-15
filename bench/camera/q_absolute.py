"""Does an image tell the filter that its whole belief is wrong?

Fix-survey images of 12 mapped landmarks on the development ground. For each
image, the belief is placed at the truth, or 20 or 40 m off in a random
direction; the reference arcs are those in view of that belief (as the
filter takes them), and the best log Q-score (A24 Alg. 1) over a 13 x 13
grid of positions within 6 m of the belief is printed. A24 Alg. 2 line 13
subtracts each image's lowest score, so this absolute level never reaches
the weights.

  python bench/camera/q_absolute.py
"""
import sys
import numpy as np
from common import dev_ground, dev_map, survey_poses
from sim.camera.pf import ParticleFilter, front_arcs
from sim.camera.nav import CameraNav
from sim.settings import Settings
g = dev_ground(); M, rows = dev_map()
nav = CameraNav(g, Settings(), np.random.default_rng(0)); nav.start((0, 0), 1, M)
rng = np.random.default_rng(8)
lm = [i for i in range(len(M)) if 10 <= M[i, 2] <= 18]
gx, gy = np.meshgrid(np.arange(-6, 6.1, 1.0), np.arange(-6, 6.1, 1.0)); grid = np.column_stack([gx.ravel(), gy.ravel()])
out = {0: [], 20: [], 40: []}
for i in rng.choice(lm, 12, replace=False):
    t = g.craters[rows[i]]
    for p in survey_poses(t, rng.uniform(0, 360))[::2]:
        rs = nav._perceive(p)["rims"]
        if rs.n < 10: continue
        for off in out:
            a = rng.uniform(0, 2*np.pi); c = np.array([p[0] + off*np.cos(a), p[1] + off*np.sin(a)])
            view = nav.in_view(c, p[2])
            if not len(view): out[off].append(np.nan); continue
            pf = ParticleFilter(len(grid), 1, 1e-6, 0.02, rng); pf.b = c + grid
            out[off].append(pf.log_q(rs.rover[:, :2], p[2], front_arcs(M[view], p[2])).max())
for off, v in out.items():
    v = np.array(v); f = np.isfinite(v)
    print(f"belief {off:2d} m off: images with a mapped rim in view {f.mean():.0%}; best logQ within 6 m: median {np.median(v[f]):+.2f}, p10 {np.percentile(v[f],10):+.2f}, p90 {np.percentile(v[f],90):+.2f}")
