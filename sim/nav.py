"""Step 3, navigation: a ShadowNav particle filter that estimates position
from odometry and crater rim points, matched to the orbital crater map.

Follows Cauligi et al. 2023 (docs/sources/ShadowNav-Cauligi-2023.*):
  Alg. 1  Q-Score: mean distance from each observed rim point (moved into the
          world by the particle's pose) to the nearest mapped crater edge;
          Q = min(1, 1 / mean distance).
  Alg. 2  log-domain weights, w += log Q - min(log Q); resample when the
          effective number of particles falls below the threshold.
  Alg. 3  systematic resampling.
  Sec. 6B settings: Ns = 100 particles, Neff threshold 50, 2% odometry noise.

Interface (docs/handoffs.md, step 3):
  in   odometry (distance_m, dheading_rad) each step, rim points (M, 2)
       [x_forward, y_left] in the rover frame, the crater map (N, 3).
  out  estimate (x, y) in world metres and sigma = sqrt(trace(cov) / 2)
       of the particle cloud.
The filter never sees the true pose. It is given a starting belief (mean
and sigma) once, as a rover would be told where it was landed.

Heading is dead-reckoned from the odometry's heading changes; the spec
assumes heading is known well (star tracker), and the odometry heading noise
is small. With fixes off no measurement update runs, so the estimate is
plain dead reckoning and sigma grows with the 2% drift model.

The filter's motion model is its own (sim/settings.py pf_*), from ShadowNav,
not the truth's odometer (sim/rover.py, drift_frac and odom_*): each particle
carries an odometer scale error (C23 sec. 6B, 2%) and every step adds 2D
noise per axis (A24 sec. III-E1, eqs. 3-6). A24 applies w_k, sd 2% of the
translation, once per 10 m step between image captures (sec. V-C1, V-D);
the sim steps 2 m, so the noise is scaled to keep A24's variance per metre:
sd = p * sqrt(step_ref_m * d) for a step of d metres. PFNoise holds
it; sim/calibrate.py also runs the old model that copied the truth.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

# The filter's noise model is its own (sim/settings.py pf_*), never the
# truth's odometry model (odom_* and drift_frac, used by sim/rover.py).
try:
    from sim.settings import Settings as _Settings, FilterModel as _FilterModel
except ImportError:  # run as a script from sim/
    from settings import Settings as _Settings, FilterModel as _FilterModel
_F = _FilterModel()
# Cauligi et al. 2023, sec. 6B: "Ns = 100 particles ... Neff,thresh = 50".
N_PARTICLES = _F.n_particles   # sim/settings.py FilterModel.n_particles
NEFF_THRESH = _F.neff_thresh   # sim/settings.py FilterModel.neff_thresh
_S = _Settings()
# Cauligi et al. 2023, sec. 6B: "2% odometry noise". Modelled as a fixed
# scale error per particle, so the spread grows with distance (~20 m after
# 1 km), as the drift of a biased odometer does.
ODOM_DRIFT = _S.pf_drift_sigma
# Cauligi et al. 2023, sec. 1: "initial 3-sigma uncertainty of 3 m" -> 1 m.
# (Sec. 6B writes sigma_0 = 3 m; this follows sec. 1.)
SIGMA0_M = _S.pf_sigma0_m
# Alg. 1 line 1: a negligibly small positive value to avoid divide-by-zero.
Q_EPS = 1e-6

STEP_NOISE_FRAC = _S.pf_step_noise_frac     # A24 eqs. 3-6: 2D noise per axis, fraction of the step
STEP_REF_M = _S.pf_step_ref_m               # A24 sec. V-C1, V-D: the 10 m step that fraction applies to
HEADING_WALK_RAD = _S.pf_heading_walk_rad    # A24 sec. III-A: position-only filter, heading known (0)
SCALE_WALK = _S.pf_scale_walk                # assumed: per-step jitter of each particle's scale error
CRATER_NEIGHBOURS = _F.crater_neighbours   # sim/settings.py FilterModel.crater_neighbours
MATCH_MODES = ("front_half", "full_circle")
MATCH = _S.pf_match          # A24 sec. III-E2: rims are matched to the near half of each mapped rim
GATE_M = _S.pf_gate_m        # A24 sec. III-E2: no update unless the estimate is within 20 m of a mapped rim


def rim_distance(px, py, cx, cy, r, hx=None, hy=None):
    """Distance from points (px, py) to crater rims (centre cx, cy, radius r), arrays
    broadcast together. With a heading (hx, hy, unit vector) only the rim's near half
    counts (A24 sec. III-E2): the half facing back along the heading, toward the camera.
    A point on the near side of the crater's centre line is nearest some point of that
    half; one beyond it is nearest an end of the half circle."""
    vx, vy = px - cx, py - cy
    d_full = np.abs(np.hypot(vx, vy) - r)
    if hx is None:
        return d_full
    along = vx * hx + vy * hy
    # Ends of the near half: centre +- r along the left normal of the heading.
    ex, ey = -hy * r, hx * r
    d_end = np.minimum(np.hypot(vx - ex, vy - ey), np.hypot(vx + ex, vy + ey))
    return np.where(along <= 0, d_full, d_end)


@dataclass(frozen=True)
class PFNoise:
    """The filter's motion model. Defaults: sim/settings.py pf_* (sourced there).
    isotropic: step noise in x and y (A24 eq. 3) rather than along the track only.
    step_ref_m: the step length step_noise_frac is a fraction of; the noise on a
    step of d metres has sd step_noise_frac * sqrt(step_ref_m * d). None: sd
    step_noise_frac * d on every step, whatever its length."""
    drift_sigma: float = ODOM_DRIFT
    step_noise_frac: float = STEP_NOISE_FRAC
    step_ref_m: float | None = STEP_REF_M
    heading_walk_rad: float = HEADING_WALK_RAD
    scale_walk: float = SCALE_WALK
    sigma0_m: float = SIGMA0_M
    isotropic: bool = True


# A test case: the filter's noise copies the truth's
# odometer (sim/rover.py odom_noise_frac, odom_heading_noise_rad), along the
# track only. For sim/calibrate.py; never a default.
PF_NOISE_COPIED_TRUTH = PFNoise(drift_sigma=_S.drift_frac, step_noise_frac=_S.odom_noise_frac,
                                heading_walk_rad=_S.odom_heading_noise_rad, scale_walk=0.001,
                                isotropic=False, step_ref_m=None)


def step_noise_sd(nz: PFNoise, d: float) -> float:
    """1-sigma of the additive noise w_k on a step of d metres (A24 eq. 3)."""
    if nz.step_ref_m is None:
        return nz.step_noise_frac * d
    return nz.step_noise_frac * math.sqrt(nz.step_ref_m * d)

STANDIN = None  # this is the real step 3, not a stand-in


class ParticleNav:
    """ShadowNav particle filter. Drop-in for sim/standins.NavStandin.

    Construction matches NavStandin(fixes_on, rng). `err` is the start error
    the simulation applies to the rover's first belief (drawn here so the
    run's random streams are unchanged); the filter itself never uses it.
    """

    NAME = ("nav: ShadowNav particle filter (Cauligi et al. 2023, Algs. 1-3), 100 particles, "
            "on odometry and rim points only (sim/nav.py)")

    def __init__(self, fixes_on: bool, rng: np.random.Generator, craters=None, noise: PFNoise | None = None,
                 match: str | None = None, gate_m: float | None = None):
        """match: MATCH_MODES (default Settings.pf_match); gate_m: Settings.pf_gate_m by default, 0 = off."""
        self.match = MATCH if match is None else match
        if self.match not in MATCH_MODES:
            raise ValueError(f"match {self.match!r}: one of {MATCH_MODES}")
        self.gate_m = GATE_M if gate_m is None else float(gate_m)
        self.n_gated = 0
        self.fixes_on = fixes_on
        self.rng = rng
        self.noise = noise or PFNoise()
        self.err = rng.normal(0.0, self.noise.sigma0_m, 2)   # simulation: how wrong the landing belief is
        self.sigma = self.noise.sigma0_m
        self.craters = None
        self.tree = None
        if craters is not None:
            self.set_map(craters)
        self.p = None                              # particles (Ns, 2) world xy
        self.n_updates = 0
        self.n_resamples = 0

    # -- setup --------------------------------------------------------------
    def set_map(self, craters):
        c = np.asarray(craters, dtype=np.float64)
        self.craters = c
        self.tree = cKDTree(c[:, :2])
        self._r_max = float(c[:, 2].max()) / 2 if len(c) else 0.0

    def start(self, belief_xy, heading):
        """Starting belief: mean belief_xy, sigma noise.sigma0_m; heading as given.

        Particles come in mirrored pairs about the mean (antithetic), so with
        fixes off the mean stays exactly on the dead-reckoned track."""
        h = N_PARTICLES // 2
        off = self.rng.normal(0.0, self.noise.sigma0_m, (h, 2))
        s = self.rng.normal(0.0, self.noise.drift_sigma, h)
        th = np.zeros(h)
        self.p = np.asarray(belief_xy, float) + np.concatenate([off, -off])
        self.s = np.concatenate([s, -s])           # odometry scale error per particle
        self.th = np.concatenate([th, -th])        # heading error per particle
        self.heading = float(heading)
        self.logw = np.zeros(N_PARTICLES)

    # -- Alg. 2 ---------------------------------------------------------------
    def predict(self, d_odom, dh_odom, arc=False):
        """predict_step(), or with arc=True a step driven as one arc that turns
        the heading by dh_odom: the move is the arc's chord, d sin(dh/2) / (dh/2),
        on the mean heading (sim/rover.py Rover._arc_end moves the truth the
        same way)."""
        if arc and d_odom != 0 and abs(dh_odom) > 1e-9:
            half = 0.5 * dh_odom
            self.predict_step(d_odom * math.sin(half) / half, half)
            self.heading += half
            return
        self.predict_step(d_odom, dh_odom)

    def predict_step(self, d_odom, dh_odom):
        """Move every particle by the odometry, through its own error model.
        d_odom < 0: a step driven backwards (sim/rover.py, out of a dead end):
        the particles move against their heading by |d_odom|, with the same
        error model."""
        self.heading += dh_odom
        if d_odom == 0:
            return
        sign, d_odom = (1.0 if d_odom > 0 else -1.0), abs(d_odom)
        h = N_PARTICLES // 2
        nz = self.noise
        if nz.heading_walk_rad > 0:
            w_h = self.rng.normal(0.0, nz.heading_walk_rad, h)
            self.th = self.th + np.concatenate([w_h, -w_h])
        w_s = self.rng.normal(0.0, nz.scale_walk, h)
        self.s = self.s + np.concatenate([w_s, -w_s])
        a = self.heading + self.th
        if nz.isotropic:
            # A24 eq. 3: b_k+1 = b_k + s_k+1 + w_k, w_k zero mean in x and y (step_noise_sd).
            d = sign * d_odom * (1.0 - self.s)
            w = self.rng.normal(0.0, step_noise_sd(nz, d_odom), (h, 2))
            self.p = self.p + np.column_stack([d * np.cos(a), d * np.sin(a)]) + np.concatenate([w, -w])
        else:
            w_d = self.rng.normal(0.0, step_noise_sd(nz, d_odom), h)
            d = sign * (d_odom * (1.0 - self.s) + np.concatenate([w_d, -w_d]))
            self.p = self.p + np.column_stack([d * np.cos(a), d * np.sin(a)])

    def predict_xy(self, dx, dy, dh_odom):
        """predict() for an odometry step given as a world-frame vector (A24 eq. 3:
        b_k+1 = b_k + s_k+1 + w_k), as sim/calibrate.py's A24 truth reports it. Same
        per-particle scale error and isotropic noise as predict()."""
        self.heading += dh_odom
        d_odom = math.hypot(dx, dy)
        if d_odom <= 0:
            return
        h = N_PARTICLES // 2
        nz = self.noise
        if nz.heading_walk_rad > 0:
            w_h = self.rng.normal(0.0, nz.heading_walk_rad, h)
            self.th = self.th + np.concatenate([w_h, -w_h])
        w_s = self.rng.normal(0.0, nz.scale_walk, h)
        self.s = self.s + np.concatenate([w_s, -w_s])
        a = math.atan2(dy, dx) + self.th
        d = d_odom * (1.0 - self.s)
        w = self.rng.normal(0.0, step_noise_sd(nz, d_odom), (h, 2))
        self.p = self.p + np.column_stack([d * np.cos(a), d * np.sin(a)]) + np.concatenate([w, -w])

    def q_score_log(self, rims):
        """Alg. 1 for every particle at once: log Q, shape (Ns,)."""
        rims = np.asarray(rims, float).reshape(-1, 2)
        m = len(rims)
        a = self.heading + self.th                  # (Ns,)
        ca, sa = np.cos(a)[:, None], np.sin(a)[:, None]
        # Rover frame [x_forward, y_left] -> world, per particle (Alg. 1 line 3).
        wx = self.p[:, 0:1] + ca * rims[None, :, 0] - sa * rims[None, :, 1]
        wy = self.p[:, 1:2] + sa * rims[None, :, 0] + ca * rims[None, :, 1]
        pts = np.column_stack([wx.ravel(), wy.ravel()])
        k = min(CRATER_NEIGHBOURS, len(self.craters))
        _, idx = self.tree.query(pts, k=k)
        idx = np.asarray(idx).reshape(len(pts), k)
        c = self.craters[idx]                       # (P, k, 3)
        # Distance to each crater's edge, not its centre (Alg. 1 line 4); with
        # "front_half", to the half of the rim facing the particle's camera.
        if self.match == "front_half":
            hx = np.repeat(np.cos(a), m)[:, None]
            hy = np.repeat(np.sin(a), m)[:, None]
        else:
            hx = hy = None
        d_edge = rim_distance(pts[:, 0:1], pts[:, 1:2], c[..., 0], c[..., 1], c[..., 2] / 2, hx, hy)
        dcr = d_edge.min(axis=1).reshape(N_PARTICLES, m)
        q_inc = Q_EPS + dcr.sum(axis=1)             # Alg. 1 lines 1-6
        q = np.minimum(1.0, (q_inc / m) ** -1)      # Alg. 1 line 7
        return np.log(q)

    def near_landmark(self):
        """A24 sec. III-E2's gate: is the filter's mean within gate_m of a mapped rim?"""
        if self.gate_m <= 0:
            return True
        mu = self._normalised() @ self.p
        idx = self.tree.query_ball_point(mu, self.gate_m + self._r_max)
        if not idx:
            return False
        c = self.craters[idx]
        return bool(np.min(np.hypot(c[:, 0] - mu[0], c[:, 1] - mu[1]) - c[:, 2] / 2) <= self.gate_m)

    def correct(self, rims):
        """The measurement update. Returns False when the gate skips it (odometry alone, A24 sec. III-E2)."""
        if not self.near_landmark():
            self.n_gated += 1
            return False
        q = self.q_score_log(rims)                  # Alg. 2 line 9
        self.logw = self.logw + q - q.min()         # Alg. 2 lines 11-14
        self.n_updates += 1
        w = self._normalised()
        neff = 1.0 / np.sum(w * w)                  # Alg. 2 line 15
        if neff < NEFF_THRESH:                      # Alg. 2 lines 16-18
            keep = self._systematic(w)
            self.p, self.s, self.th = self.p[keep], self.s[keep], self.th[keep]
            self.logw = np.zeros(N_PARTICLES)
            self.n_resamples += 1
        return True

    def _normalised(self):
        w = np.exp(self.logw - self.logw.max())     # Alg. 3 lines 1-5, stable form
        return w / w.sum()

    def _systematic(self, w):
        """Alg. 3: one draw u0 in [0, 1/Ns), then evenly spaced picks."""
        q = np.cumsum(w)
        q[-1] = 1.0
        u = self.rng.uniform(0.0, 1.0 / N_PARTICLES) + np.arange(N_PARTICLES) / N_PARTICLES
        return np.searchsorted(q, u, side="left")

    def belief(self):
        """(estimate (x, y), sigma) with sigma = sqrt(trace(cov) / 2) (docs/handoffs.md)."""
        w = self._normalised()
        mu = w @ self.p
        dev = self.p - mu
        cov_trace = float(np.sum(w * np.einsum("ij,ij->i", dev, dev)))
        return mu, math.sqrt(cov_trace / 2.0)

    def covariance(self):
        """(mean (2,), weighted covariance (2, 2)) of the particles (C23 sec. 6B)."""
        w = self._normalised()
        mu = w @ self.p
        dev = self.p - mu
        return mu, (w[:, None] * dev).T @ dev

    def sigma_max(self):
        """C23 sec. 6B's reported uncertainty: sqrt of the largest covariance eigenvalue."""
        return math.sqrt(max(0.0, float(np.linalg.eigvalsh(self.covariance()[1])[-1])))

    # -- the per-step call ------------------------------------------------------
    def step(self, odom, rims):
        """One filter step: odometry (distance_m, dheading_rad), rims (M, 2).
        Returns (estimate (x, y), sigma)."""
        d, dh = odom
        self.predict(d, dh)
        if self.fixes_on and rims is not None and len(rims) > 0:
            self.correct(rims)
        est, self.sigma = self.belief()
        return est, self.sigma
