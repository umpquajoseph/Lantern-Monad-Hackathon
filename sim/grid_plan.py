"""Shortest paths on a blocked/free grid: A*, line-of-sight shortening and a
distance field. Pure numerics; the grids and their meaning are sim/plan.py's.

All functions take `blocked` (H, W) bool, rows = i, columns = j, and cells
as (i, j). Moves are 8-connected with octile costs (1 and sqrt 2, in cells).
"""
from __future__ import annotations

import heapq

import numpy as np
from numba import njit

SQ2 = np.sqrt(2.0)
_DI = np.array([-1, -1, -1, 0, 0, 1, 1, 1], np.int64)
_DJ = np.array([-1, 0, 1, -1, 1, -1, 0, 1], np.int64)
_DC = np.array([SQ2, 1.0, SQ2, 1.0, 1.0, SQ2, 1.0, SQ2])


@njit(cache=True)
def _astar(blocked, si, sj, gi, gj, i0, j0, i1, j1):
    """A* from (si, sj) to (gi, gj) inside rows i0..i1-1, cols j0..j1-1.
    Returns the path as (n, 2) int64, empty when there is none."""
    H = i1 - i0
    W = j1 - j0
    n = H * W
    g = np.full(n, np.inf)
    came = np.full(n, -1, np.int64)
    closed = np.zeros(n, np.bool_)
    s = (si - i0) * W + (sj - j0)
    goal = (gi - i0) * W + (gj - j0)
    g[s] = 0.0
    # binary heap of (f, node)
    hf = np.empty(n * 2 + 16)
    hn = np.empty(n * 2 + 16, np.int64)
    size = 0
    dx = abs(gj - sj)
    dy = abs(gi - si)
    hf[0] = max(dx, dy) + (SQ2 - 1.0) * min(dx, dy)
    hn[0] = s
    size = 1
    found = False
    while size > 0:
        # pop min
        f = hf[0]
        u = hn[0]
        size -= 1
        if size > 0:
            lf = hf[size]
            ln = hn[size]
            k = 0
            while True:
                c = 2 * k + 1
                if c >= size:
                    break
                if c + 1 < size and hf[c + 1] < hf[c]:
                    c += 1
                if hf[c] < lf:
                    hf[k] = hf[c]
                    hn[k] = hn[c]
                    k = c
                else:
                    break
            hf[k] = lf
            hn[k] = ln
        if closed[u]:
            continue
        closed[u] = True
        if u == goal:
            found = True
            break
        ui = u // W
        uj = u - ui * W
        for d in range(8):
            vi = ui + _DI[d]
            vj = uj + _DJ[d]
            if vi < 0 or vj < 0 or vi >= H or vj >= W:
                continue
            if blocked[vi + i0, vj + j0]:
                continue
            if _DC[d] > 1.0:   # no corner cutting past a blocked cell
                if blocked[ui + i0, vj + j0] or blocked[vi + i0, uj + j0]:
                    continue
            v = vi * W + vj
            if closed[v]:
                continue
            ng = g[u] + _DC[d]
            if ng < g[v]:
                g[v] = ng
                came[v] = u
                ddx = abs((gj - j0) - vj)
                ddy = abs((gi - i0) - vi)
                hv = ng + max(ddx, ddy) + (SQ2 - 1.0) * min(ddx, ddy)
                # push
                if size >= hf.shape[0]:
                    nf = np.empty(hf.shape[0] * 2)
                    nn = np.empty(hf.shape[0] * 2, np.int64)
                    nf[:size] = hf[:size]
                    nn[:size] = hn[:size]
                    hf = nf
                    hn = nn
                k = size
                size += 1
                while k > 0:
                    p = (k - 1) // 2
                    if hf[p] > hv:
                        hf[k] = hf[p]
                        hn[k] = hn[p]
                        k = p
                    else:
                        break
                hf[k] = hv
                hn[k] = v
    if not found:
        return np.empty((0, 2), np.int64)
    m = 0
    u = goal
    while u != -1:
        m += 1
        u = came[u]
    out = np.empty((m, 2), np.int64)
    u = goal
    k = m - 1
    while u != -1:
        out[k, 0] = u // W + i0
        out[k, 1] = u - (u // W) * W + j0
        k -= 1
        u = came[u]
    return out


def astar(blocked, start, goal, window=None):
    """Path of cells from start to goal, or None. window = (i0, j0, i1, j1)
    limits the search (clipped to the grid); start and goal must lie in it."""
    H, W = blocked.shape
    if window is None:
        i0, j0, i1, j1 = 0, 0, H, W
    else:
        i0, j0, i1, j1 = max(0, window[0]), max(0, window[1]), min(H, window[2]), min(W, window[3])
    si, sj = int(start[0]), int(start[1])
    gi, gj = int(goal[0]), int(goal[1])
    if not (i0 <= si < i1 and j0 <= sj < j1 and i0 <= gi < i1 and j0 <= gj < j1):
        return None
    if blocked[si, sj] or blocked[gi, gj]:
        return None
    p = _astar(blocked, si, sj, gi, gj, i0, j0, i1, j1)
    return p if len(p) else None


@njit(cache=True)
def line_free(blocked, i0, j0, i1, j1):
    """True when the straight segment between two cell centres crosses no
    blocked cell, sampled every eighth of a cell. Blocked grids are already
    widened by the Scout's half width (sim/plan.py), so the centre line is
    what is tested."""
    di = i1 - i0
    dj = j1 - j0
    n = int(max(abs(di), abs(dj)) * 8) + 1
    for k in range(n + 1):
        t = k / n
        i = int(np.floor(i0 + di * t + 0.5))
        j = int(np.floor(j0 + dj * t + 0.5))
        if blocked[i, j]:
            return False
    return True


@njit(cache=True)
def _shorten(blocked, path):
    n = path.shape[0]
    keep = np.zeros(n, np.bool_)
    keep[0] = True
    a = 0
    while a < n - 1:
        b = n - 1
        while b > a + 1 and not line_free(blocked, path[a, 0], path[a, 1], path[b, 0], path[b, 1]):
            b -= 1
        keep[b] = True
        a = b
    return path[keep]


def shorten(blocked, path):
    """Drop cells while a straight line between the kept ones stays free:
    a path of straight segments."""
    if path is None or len(path) < 3:
        return path
    return _shorten(blocked, np.ascontiguousarray(path, np.int64))


@njit(cache=True)
def distance_field(blocked, si, sj):
    """Driving distance (cells) from (si, sj) to every free cell; inf where
    unreachable. Dijkstra, 8-connected, no corner cutting."""
    H, W = blocked.shape
    n = H * W
    dist = np.full(n, np.inf)
    done = np.zeros(n, np.bool_)
    hf = np.empty(n * 2 + 16)
    hn = np.empty(n * 2 + 16, np.int64)
    s = si * W + sj
    dist[s] = 0.0
    hf[0] = 0.0
    hn[0] = s
    size = 1
    while size > 0:
        f = hf[0]
        u = hn[0]
        size -= 1
        if size > 0:
            lf = hf[size]
            ln = hn[size]
            k = 0
            while True:
                c = 2 * k + 1
                if c >= size:
                    break
                if c + 1 < size and hf[c + 1] < hf[c]:
                    c += 1
                if hf[c] < lf:
                    hf[k] = hf[c]
                    hn[k] = hn[c]
                    k = c
                else:
                    break
            hf[k] = lf
            hn[k] = ln
        if done[u]:
            continue
        done[u] = True
        ui = u // W
        uj = u - ui * W
        for d in range(8):
            vi = ui + _DI[d]
            vj = uj + _DJ[d]
            if vi < 0 or vj < 0 or vi >= H or vj >= W:
                continue
            if blocked[vi, vj]:
                continue
            if _DC[d] > 1.0:
                if blocked[ui, vj] or blocked[vi, uj]:
                    continue
            v = vi * W + vj
            nd = dist[u] + _DC[d]
            if nd < dist[v]:
                dist[v] = nd
                if size >= hf.shape[0]:
                    nf = np.empty(hf.shape[0] * 2)
                    nn = np.empty(hf.shape[0] * 2, np.int64)
                    nf[:size] = hf[:size]
                    nn[:size] = hn[:size]
                    hf = nf
                    hn = nn
                k = size
                size += 1
                while k > 0:
                    p = (k - 1) // 2
                    if hf[p] > nd:
                        hf[k] = hf[p]
                        hn[k] = hn[p]
                        k = p
                    else:
                        break
                hf[k] = nd
                hn[k] = v
    return dist.reshape(H, W)


def nearest_free(blocked, cell, max_r=50):
    """The free cell nearest `cell` (Chebyshev rings), or None."""
    i, j = int(cell[0]), int(cell[1])
    H, W = blocked.shape
    if 0 <= i < H and 0 <= j < W and not blocked[i, j]:
        return (i, j)
    for r in range(1, max_r + 1):
        best, bd = None, np.inf
        for di in range(-r, r + 1):
            for dj in (-r, r) if abs(di) != r else range(-r, r + 1):
                a, b = i + di, j + dj
                if 0 <= a < H and 0 <= b < W and not blocked[a, b]:
                    d = di * di + dj * dj
                    if d < bd:
                        best, bd = (a, b), d
        if best is not None:
            return best
    return None
