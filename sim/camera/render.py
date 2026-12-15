"""Lamp-lit stereo rendering of a run ground, on the GPU (CuPy).

What is drawn, as ShadowNav's renders (C23 sec. 4A, A24 sec. IV-A):
- the ground: the run ground's 1 m height grid, interpolated (Catmull-Rom,
  C1), plus the camera texture of docs/terrain/position.md row 12 (the
  display tile of sim/terrain_display.py build_for_ground, fractal relief
  below two grid cells), tiled over the world, its relief scaled by
  CameraModel.texture_gain (docs/terrain/position.md row 12);
- reflectance: Hapke with Xu 2020's old-highland parameters (DisplayParams
  hapke_*; the same equations as sim/terrain_display.py hapke_radf, SHOE
  only, no CBOE, no macroscopic roughness);
- one point lamp below the cameras (sim/camera/geometry.py), irradiance
  falling as 1/r^2, with cast shadows;
- sensor: scaled so level ground CameraModel.exposure_full_m ahead reads
  255 DN, sRGB-encoded to 8 bits as Blender writes its renders
  (CameraModel.srgb), plus CameraModel.noise_dn Gaussian noise (A24 sec. V-A).

How: each pixel casts CameraModel.supersample^2 rays and averages them, as
a sensor bins. Rays march over the height grid resampled at
CameraModel.local_cell_m (bilinear), step sizes bounded by the height gap,
then refine by bisection. Shading uses the Catmull-Rom normal of the 1 m
grid plus the texture's slope, box-filtered to the ray's footprint on the
ground (a mip pyramid), so a coarse image shows what binning a fine one
shows. A second ray from each hit to the lamp decides shadow.
"""
from __future__ import annotations

import json
from pathlib import Path

import sys

import cupy as cp
import numpy as np

_SIM = str(Path(__file__).resolve().parents[1])
if _SIM not in sys.path:  # sim/terrain_display.py imports its sibling as `terrain`
    sys.path.append(_SIM)

from sim.camera.geometry import Intrinsics, Rig
from sim.settings import CameraModel, DisplayParams, Settings
from sim.terrain_display import hapke_radf

_SRC = r"""
#define MAXIT 600

__device__ __forceinline__ float bil(const float* L, int n, float fx, float fy, bool* ok) {
    if (fx < 0.f || fy < 0.f || fx > n - 1.001f || fy > n - 1.001f) { *ok = false; return 0.f; }
    int j = (int)fx, i = (int)fy;
    float tx = fx - j, ty = fy - i;
    const float* r0 = L + (size_t)i * n + j;
    const float* r1 = r0 + n;
    *ok = true;
    return (1.f - ty) * ((1.f - tx) * r0[0] + tx * r0[1]) + ty * ((1.f - tx) * r1[0] + tx * r1[1]);
}

__device__ __forceinline__ void cr_w(float t, float* w, float* dw) {
    float t2 = t * t, t3 = t2 * t;
    w[0] = 0.5f * (-t3 + 2.f * t2 - t);
    w[1] = 0.5f * (3.f * t3 - 5.f * t2 + 2.f);
    w[2] = 0.5f * (-3.f * t3 + 4.f * t2 + t);
    w[3] = 0.5f * (t3 - t2);
    dw[0] = 0.5f * (-3.f * t2 + 4.f * t - 1.f);
    dw[1] = 0.5f * (9.f * t2 - 10.f * t);
    dw[2] = 0.5f * (-9.f * t2 + 8.f * t + 1.f);
    dw[3] = 0.5f * (3.f * t2 - 2.f * t);
}

// Catmull-Rom height and gradient of the window grid at local (x, y).
__device__ void cr_eval(const float* Wg, int hw, int ww, float wx0, float wy0, float wc,
                        float x, float y, float* z, float* gx, float* gy) {
    float fx = (x - wx0) / wc, fy = (y - wy0) / wc;
    int j = (int)floorf(fx), i = (int)floorf(fy);
    float wxv[4], dwx[4], wyv[4], dwy[4];
    cr_w(fx - j, wxv, dwx);
    cr_w(fy - i, wyv, dwy);
    float s = 0.f, sx = 0.f, sy = 0.f;
    for (int a = 0; a < 4; ++a) {
        int ii = min(max(i - 1 + a, 0), hw - 1);
        float rx = 0.f, rdx = 0.f;
        for (int b = 0; b < 4; ++b) {
            int jj = min(max(j - 1 + b, 0), ww - 1);
            float v = Wg[(size_t)ii * ww + jj];
            rx += wxv[b] * v;
            rdx += dwx[b] * v;
        }
        s += wyv[a] * rx;
        sx += wyv[a] * rdx;
        sy += dwy[a] * rx;
    }
    *z = s; *gx = sx / wc; *gy = sy / wc;
}

extern "C" __global__ void upsample(const float* Wg, int hw, int ww, float wx0, float wy0, float wc,
                                    float* L, int n, float lx0, float ly0, float lc) {
    int j = blockIdx.x * blockDim.x + threadIdx.x;
    int i = blockIdx.y * blockDim.y + threadIdx.y;
    if (i >= n || j >= n) return;
    float z, gx, gy;
    cr_eval(Wg, hw, ww, wx0, wy0, wc, lx0 + j * lc, ly0 + i * lc, &z, &gx, &gy);
    L[(size_t)i * n + j] = z;
}

__device__ __forceinline__ float tile_fetch(const float* T, int N, float u, float v) {
    // bilinear, wrapping; u, v in texels of this level
    float fu = floorf(u), fv = floorf(v);
    int j = ((int)fu % N + N) % N, i = ((int)fv % N + N) % N;
    int j1 = (j + 1) % N, i1 = (i + 1) % N;
    float tx = u - fu, ty = v - fv;
    return (1.f - ty) * ((1.f - tx) * T[i * N + j] + tx * T[i * N + j1])
         + ty * ((1.f - tx) * T[i1 * N + j] + tx * T[i1 * N + j1]);
}

__device__ float Hf(float x, float w, float r0) {
    x = fmaxf(x, 1e-6f);
    return 1.f / (1.f - w * x * (r0 + (1.f - 2.f * r0 * x) * 0.5f * logf((1.f + x) / x)));
}

__device__ float hapke(float mu0, float mu, float cg, float w, float b, float bs0, float hs) {
    float r0 = (1.f - sqrtf(1.f - w)) / (1.f + sqrtf(1.f - w));
    float c = 3.29f * expf(-17.4f * b * b) - 0.98f;
    float b2 = b * b;
    float pg = 0.5f * (1.f + c) * (1.f - b2) / powf(1.f - 2.f * b * cg + b2, 1.5f)
             + 0.5f * (1.f - c) * (1.f - b2) / powf(1.f + 2.f * b * cg + b2, 1.5f);
    float g = acosf(fminf(fmaxf(cg, -1.f), 1.f));
    float bsg = 1.f / (1.f + tanf(0.5f * g) / hs);
    mu0 = fminf(fmaxf(mu0, 0.f), 1.f);
    mu = fminf(fmaxf(mu, 1e-4f), 1.f);
    float M = Hf(mu0, w, r0) * Hf(mu, w, r0) - 1.f;
    return w * 0.25f * mu0 / (mu0 + mu) * (pg * (1.f + bs0 * bsg) + M);
}

// P: 0-8 R row-major (camera->world), 9-11 left cam, 12-14 right cam, 15-17 lamp,
// 18 f, 19 cx, 20 cy, 21 gain, 22 max range, 23 lx0, 24 ly0, 25 lc, 26 wx0, 27 wy0, 28 wc,
// 29 tile period, 30 tile offx, 31 tile offy, 32 strength, 33-36 hapke w b bs0 hs, 37 slope bound
// I: 0 W, 1 H, 2 ss, 3 n, 4 hw, 5 ww, 6 tileN, 7 nlev
extern "C" __global__ void render(const float* P, const int* I, const float* L, const float* Wg,
                                  const float* TG, const int* toff,
                                  float* img, float* depth) {
    int u = blockIdx.x * blockDim.x + threadIdx.x;
    int v = blockIdx.y * blockDim.y + threadIdx.y;
    int cam = blockIdx.z;
    int W = I[0], H = I[1], ss = I[2], n = I[3], hw = I[4], ww = I[5], TN = I[6], nlev = I[7];
    if (u >= W || v >= H) return;
    float ox = P[9 + 3 * cam], oy = P[10 + 3 * cam], oz = P[11 + 3 * cam];
    float lmx = P[15], lmy = P[16], lmz = P[17];
    float f = P[18], cx = P[19], cy = P[20], gain = P[21], tmax = P[22];
    float lx0 = P[23], ly0 = P[24], lc = P[25];
    float wx0 = P[26], wy0 = P[27], wc = P[28];
    float per = P[29], offx = P[30], offy = P[31], str = P[32];
    float hw_ = P[33], hb = P[34], hbs0 = P[35], hhs = P[36], slope = P[37];
    float texel = per / TN;
    float acc = 0.f, dacc = 0.f;
    int nd = 0;
    for (int sa = 0; sa < ss; ++sa) for (int sb = 0; sb < ss; ++sb) {
        float xn = (u - 0.5f + (sb + 0.5f) / ss - cx) / f;
        float yn = (v - 0.5f + (sa + 0.5f) / ss - cy) / f;
        float dx = P[0] * xn + P[1] * yn + P[2];
        float dy = P[3] * xn + P[4] * yn + P[5];
        float dz = P[6] * xn + P[7] * yn + P[8];
        float nrm = rsqrtf(dx * dx + dy * dy + dz * dz);
        float zscale = 1.f / nrm;   // depth Z = t / |(xn, yn, 1)|
        dx *= nrm; dy *= nrm; dz *= nrm;
        float t = 0.05f, tp = t;
        bool hit = false, ok;
        for (int it = 0; it < MAXIT; ++it) {
            if (t > tmax) break;
            float px = ox + t * dx, py = oy + t * dy, pz = oz + t * dz;
            float gz = bil(L, n, (px - lx0) / lc, (py - ly0) / lc, &ok);
            if (!ok) break;
            float gap = pz - gz;
            if (gap < 0.f) { hit = true; break; }
            tp = t;
            t += fmaxf(0.9f * gap / (slope + fabsf(dz)), 0.01f + 0.002f * t);
        }
        if (!hit) continue;
        for (int k = 0; k < 12; ++k) {
            float tm = 0.5f * (tp + t);
            float px = ox + tm * dx, py = oy + tm * dy, pz = oz + tm * dz;
            float gz = bil(L, n, (px - lx0) / lc, (py - ly0) / lc, &ok);
            if (pz - gz < 0.f) t = tm; else tp = tm;
        }
        float hx = ox + t * dx, hy = oy + t * dy, hz = oz + t * dz;
        dacc += t / zscale; nd++;
        // shading normal: base grid (Catmull-Rom) plus texture slope at the ray's footprint
        float zb, gbx, gby;
        cr_eval(Wg, hw, ww, wx0, wy0, wc, hx, hy, &zb, &gbx, &gby);
        float nbx = -gbx, nby = -gby, nbz = 1.f;
        float ib = rsqrtf(nbx * nbx + nby * nby + 1.f);
        nbx *= ib; nby *= ib; nbz *= ib;
        float vx = -dx, vy = -dy, vz = -dz;
        float mub = fmaxf(nbx * vx + nby * vy + nbz * vz, 0.05f);
        float foot = t / (f * ss) / sqrtf(mub);
        float lev = fminf(fmaxf(log2f(fmaxf(foot / texel, 1.f)), 0.f), (float)(nlev - 1));
        int l0 = (int)lev; int l1 = min(l0 + 1, nlev - 1); float fl = lev - l0;
        float wxm = fmodf(hx + offx, per); if (wxm < 0.f) wxm += per;
        float wym = fmodf(hy + offy, per); if (wym < 0.f) wym += per;
        float tgx = 0.f, tgy = 0.f;
        for (int q = 0; q < 2; ++q) {
            int lv = q == 0 ? l0 : l1;
            float wq = q == 0 ? 1.f - fl : fl;
            if (wq == 0.f) continue;
            int Nk = TN >> lv;
            float uu = wxm / per * Nk - 0.5f, vv = wym / per * Nk - 0.5f;
            tgx += wq * tile_fetch(TG + toff[2 * lv], Nk, uu, vv);
            tgy += wq * tile_fetch(TG + toff[2 * lv + 1], Nk, uu, vv);
        }
        float nx = -(gbx + str * tgx), ny = -(gby + str * tgy), nz = 1.f;
        float in_ = rsqrtf(nx * nx + ny * ny + 1.f);
        nx *= in_; ny *= in_; nz *= in_;
        float lx = lmx - hx, ly = lmy - hy, lz = lmz - hz;
        float rl = sqrtf(lx * lx + ly * ly + lz * lz);
        lx /= rl; ly /= rl; lz /= rl;
        float mu0 = nx * lx + ny * ly + nz * lz;
        if (mu0 <= 0.f) continue;
        if (nbx * lx + nby * ly + nbz * lz <= 0.f) continue;
        // shadow ray toward the lamp
        float sx0 = hx + 0.005f * nbx, sy0 = hy + 0.005f * nby, sz0 = hz + 0.005f * nbz;
        float s = 0.02f;
        bool shad = false;
        for (int it = 0; it < MAXIT; ++it) {
            if (s > rl - 0.05f) break;
            float qx = sx0 + s * lx, qy = sy0 + s * ly, qz = sz0 + s * lz;
            float gz = bil(L, n, (qx - lx0) / lc, (qy - ly0) / lc, &ok);
            if (!ok) break;
            float gap = qz - gz;
            if (gap < 0.f) { shad = true; break; }
            s += fmaxf(0.9f * gap / (slope + fabsf(lz)), 0.01f + 0.002f * s);
        }
        if (shad) continue;
        float mu = nx * vx + ny * vy + nz * vz;
        float cg = lx * vx + ly * vy + lz * vz;
        acc += gain * hapke(mu0, mu, cg, hw_, hb, hbs0, hhs) / (rl * rl);
    }
    size_t o = (size_t)cam * W * H + (size_t)v * W + u;
    img[o] = acc / (ss * ss);
    depth[o] = nd > 0 ? dacc / nd : __int_as_float(0x7fc00000);
}
"""

_MOD = None


def _module():
    global _MOD
    if _MOD is None:
        _MOD = cp.RawModule(code=_SRC, options=("--use_fast_math",))
    return _MOD


def _tile_pyramid(tile_h: np.ndarray, period: float):
    """Slope of the display tile (m/m, x east, y north) and its 2x2 box-filtered levels."""
    n = tile_h.shape[0]
    px = period / n
    gx = (np.roll(tile_h, -1, 1) - np.roll(tile_h, 1, 1)) / (2 * px)
    gy = (np.roll(tile_h, -1, 0) - np.roll(tile_h, 1, 0)) / (2 * px)
    levels = [(gx.astype(np.float32), gy.astype(np.float32))]
    while levels[-1][0].shape[0] > 4:
        a, b = levels[-1]
        levels.append((a.reshape(a.shape[0] // 2, 2, -1, 2).mean((1, 3)).astype(np.float32),
                       b.reshape(b.shape[0] // 2, 2, -1, 2).mean((1, 3)).astype(np.float32)))
    flat, offs, o = [], [], 0
    for a, b in levels:
        for arr in (a, b):
            flat.append(arr.ravel())
            offs.append(o)
            o += arr.size
    return np.concatenate(flat), np.array(offs, np.int32), len(levels)


def exposure_gain(s: Settings, cm: CameraModel, dp: DisplayParams) -> float:
    """Gain making level ground exposure_full_m ahead of the mast read 255 DN."""
    d = cm.exposure_full_m
    hc, hl = s.camera_height_m, s.camera_height_m - s.lamp_below_camera_m
    rl, rc = np.hypot(d, hl), np.hypot(d, hc)
    l = np.array([-d, hl]) / rl
    v = np.array([-d, hc]) / rc
    g = np.arccos(np.clip(l @ v, -1, 1))
    return float(255.0 * rl * rl / hapke_radf(hl / rl, hc / rc, g, dp))


class Renderer:
    """Renders lamp-lit stereo pairs of one ground. Holds the GPU copies."""

    def __init__(self, ground, display_dir, s: Settings, cm: CameraModel):
        self.g, self.s, self.cm = ground, s, cm
        d = Path(display_dir)
        doc = json.loads((d / "display.json").read_text())
        self.dp = DisplayParams(**doc["params"])
        tile = np.load(d / "detail_height.npy").astype(np.float64)
        flat, offs, nlev = _tile_pyramid(tile, self.dp.tile_period_m)
        self.tg = cp.asarray(flat)
        self.toff = cp.asarray(offs)
        self.nlev = nlev
        self.tile_n = tile.shape[0]
        self.gain = exposure_gain(s, cm, self.dp)
        m = _module()
        self.k_up = m.get_function("upsample")
        self.k_render = m.get_function("render")

    def render(self, rg: Rig, K: Intrinsics, rng: np.random.Generator | None, ss: int | None = None):
        """Left and right images, uint8 (H, W), and the left camera's true depth Z (H, W, NaN where
        no ground). rng None: no noise, float images."""
        g, cm = self.g, self.cm
        ss = int(ss or cm.supersample)
        M = cm.max_range_m + 2.0
        gx0, gy0, z0 = rg.ground_xyz
        # window of the 1 m grid around the mast, in local coordinates (origin at the ground under the mast)
        j0 = int(np.floor((gx0 - M - g.x0) / g.cell)) - 2
        i0 = int(np.floor((gy0 - M - g.y0) / g.cell)) - 2
        nw = int(np.ceil(2 * M / g.cell)) + 6
        hh, ww = g.height.shape
        ii = np.clip(np.arange(i0, i0 + nw), 0, hh - 1)
        jj = np.clip(np.arange(j0, j0 + nw), 0, ww - 1)
        win = (g.height[np.ix_(ii, jj)].astype(np.float64) - z0).astype(np.float32)
        wx0 = g.x0 + j0 * g.cell - gx0
        wy0 = g.y0 + i0 * g.cell - gy0
        Wg = cp.asarray(win)
        lc = cm.local_cell_m
        n = int(np.ceil(2 * M / lc)) + 1
        L = cp.empty((n, n), cp.float32)
        self.k_up(((n + 15) // 16, (n + 15) // 16), (16, 16),
                  (Wg, np.int32(nw), np.int32(nw), np.float32(wx0), np.float32(wy0), np.float32(g.cell),
                   L, np.int32(n), np.float32(-M), np.float32(-M), np.float32(lc)))
        org = np.array([gx0, gy0, z0])
        per = self.dp.tile_period_m
        P = np.concatenate([
            rg.R.ravel(), rg.cam_l - org, rg.cam_r - org, rg.lamp - org,
            [K.f, K.cx, K.cy, self.gain, cm.max_range_m, -M, -M, lc, wx0, wy0, g.cell,
             per, np.mod(gx0, per), np.mod(gy0, per), self.dp.strength * cm.texture_gain,
             self.dp.hapke_w, self.dp.hapke_b, self.dp.hapke_bs0, self.dp.hapke_hs, 0.6]]).astype(np.float32)
        I = np.array([K.w, K.h, ss, n, nw, nw, self.tile_n, self.nlev], np.int32)
        img = cp.empty((2, K.h, K.w), cp.float32)
        dep = cp.empty((2, K.h, K.w), cp.float32)
        self.k_render(((K.w + 15) // 16, (K.h + 7) // 8, 2), (16, 8, 1),
                      (cp.asarray(P), cp.asarray(I), L, Wg, self.tg, self.toff, img, dep))
        if rng is None:
            out = cp.asnumpy(img)
            return out[0], out[1], cp.asnumpy(dep[0])
        if cm.srgb:
            v = cp.clip(img / 255.0, 0.0, 1.0)
            img = 255.0 * cp.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)
        seed = int(rng.integers(0, 2**31 - 1))
        noise = cp.random.RandomState(seed).standard_normal(img.shape, dtype=cp.float32) * cm.noise_dn
        dn = cp.clip(cp.rint(img + noise), 0, 255).astype(cp.uint8)
        out = cp.asnumpy(dn)
        return out[0], out[1], cp.asnumpy(dep[0])
