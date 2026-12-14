"""Ice deposits and neutron spectrometer readings, kept simple (docs/spec.md
"Kept simple" and step 6).

A deposit is a disc of radius R whose ice content falls from its peak at the
centre to zero at R as 1 - (r/R)^2 (shape assumed). Centres, radii and peaks
are the world's draws (sim/terrain.py campaign_world, WorldRanges). A reading
averages the ground over the spectrometer footprint
(Settings.footprint_radius_m) and adds Gaussian noise
(Settings.reading_sigma_wt, assumed).
"""
from __future__ import annotations

import numpy as np

# Footprint average: the centre and two rings, at 1/2 and 1 of the footprint
# radius (numerics).
_RING = np.array([[0.0, 0.0]] + [[0.5 * np.cos(a), 0.5 * np.sin(a)] for a in np.linspace(0, 2 * np.pi, 6, endpoint=False)]
                 + [[np.cos(a), np.sin(a)] for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)])


class Ice:
    def __init__(self, deposits, settings):
        self.dep = np.array([[d["x"], d["y"], d["radius"], d["peak"]] for d in deposits], np.float64).reshape(-1, 4)
        self.fp = settings.footprint_radius_m
        self.sigma = settings.reading_sigma_wt

    def true_wt(self, x, y):
        """Ice content (wt%) at points (x, y), arrays."""
        x = np.asarray(x, np.float64)[..., None]
        y = np.asarray(y, np.float64)[..., None]
        if not len(self.dep):
            return np.zeros(x.shape[:-1])
        r = np.hypot(x - self.dep[:, 0], y - self.dep[:, 1]) / self.dep[:, 2]
        return np.sum(self.dep[:, 3] * np.clip(1 - r * r, 0, None), axis=-1)

    def reading(self, x, y, rng):
        p = np.array([x, y]) + self.fp * _RING
        return float(self.true_wt(p[:, 0], p[:, 1]).mean() + rng.normal(0.0, self.sigma))
