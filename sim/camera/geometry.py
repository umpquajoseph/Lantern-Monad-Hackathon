"""Camera, lamp and rover frames for one exposure.

Body frame: x forward, y left, z up, tilted with the Scout's footprint plane
(sim/footprint.py gradient at the mast). Camera optical frame: X right, Y down,
Z forward, pitched down from the body by CameraModel.pitch_deg. The stereo
pair sits on the body y axis, baseline Settings.stereo_baseline_m, the left
camera at +y. The lamp is Settings.lamp_below_camera_m below the pair's
midpoint along body z (A24 sec. IV: light 0.2 m below the camera). The mast
top is Settings.camera_height_m above the ground under the mast along body z.

Rover frame (docs/handoffs.md): x forward, y left, z up, level, origin on the
ground under the mast. Heading and attitude are exact (star tracker and
inertial unit, docs/spec.md step 3), so a point measured in the camera frame
is placed in the rover frame without error from attitude.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from sim.settings import CameraModel, Settings


@dataclass
class Intrinsics:
    w: int
    h: int
    f: float      # focal length, pixels (square pixels)
    cx: float
    cy: float

    @classmethod
    def make(cls, s: Settings, cm: CameraModel, width: int | None = None) -> "Intrinsics":
        w = int(width or cm.render_width_px)
        h = int(round(w * s.image_height_px / s.image_width_px))
        f = (w / 2.0) / np.tan(np.radians(s.hfov_deg) / 2.0)
        return cls(w, h, float(f), (w - 1) / 2.0, (h - 1) / 2.0)

    @property
    def vfov_rad(self) -> float:
        return 2.0 * np.arctan((self.h / 2.0) / self.f)


@dataclass
class Rig:
    """World-frame geometry of one exposure."""
    ground_xyz: np.ndarray   # (3,) ground under the mast
    heading: float
    R: np.ndarray            # (3, 3) camera -> world, columns X right, Y down, Z forward
    cam_l: np.ndarray        # (3,) left camera centre
    cam_r: np.ndarray        # (3,) right camera centre
    lamp: np.ndarray         # (3,)
    body: np.ndarray         # (3, 3) body -> world, columns x fwd, y left, z up
    baseline: float


def rig(ground, pose, s: Settings, cm: CameraModel) -> Rig:
    """The rig at a true pose (x, y, heading) on a Ground."""
    x, y, hdg = float(pose[0]), float(pose[1]), float(pose[2])
    i, j = ground.ij(x, y)
    gx, gy = float(ground.gx[i, j]), float(ground.gy[i, j])
    zb = np.array([-gx, -gy, 1.0])
    zb /= np.linalg.norm(zb)
    f0 = np.array([np.cos(hdg), np.sin(hdg), 0.0])
    xb = f0 - f0.dot(zb) * zb
    xb /= np.linalg.norm(xb)
    yb = np.cross(zb, xb)
    p = np.radians(cm.pitch_deg)
    Zc = np.cos(p) * xb - np.sin(p) * zb
    up = np.sin(p) * xb + np.cos(p) * zb
    R = np.column_stack([-yb, -up, Zc])
    g = np.array([x, y, float(ground.z(x, y))])
    mast = g + s.camera_height_m * zb
    b = s.stereo_baseline_m
    return Rig(g, hdg, R, mast + 0.5 * b * yb, mast - 0.5 * b * yb,
               mast - s.lamp_below_camera_m * zb, np.column_stack([xb, yb, zb]), b)


def project(rg: Rig, K: Intrinsics, pts_world: np.ndarray, cam: str = "l"):
    """Pixel (u, v) and depth Z of world points (N, 3) in one camera; Z <= 0 is behind."""
    c = rg.cam_l if cam == "l" else rg.cam_r
    pc = (np.asarray(pts_world, float) - c) @ rg.R
    z = pc[:, 2]
    zs = np.where(np.abs(z) < 1e-9, 1e-9, z)
    return K.f * pc[:, 0] / zs + K.cx, K.f * pc[:, 1] / zs + K.cy, z


def camera_to_rover(rg: Rig, pts_cam_l: np.ndarray) -> np.ndarray:
    """Left-camera-frame points (N, 3) -> level rover frame (N, 3)."""
    world_rel = pts_cam_l @ rg.R.T + (rg.cam_l - rg.ground_xyz)
    c, s_ = np.cos(rg.heading), np.sin(rg.heading)
    return np.column_stack([world_rel[:, 0] * c + world_rel[:, 1] * s_,
                            -world_rel[:, 0] * s_ + world_rel[:, 1] * c,
                            world_rel[:, 2]])


def rover_to_world_xy(xy_rover: np.ndarray, pos_xy, heading: float) -> np.ndarray:
    """Level rover-frame (N, 2) -> world (N, 2) for a position and heading."""
    c, s_ = np.cos(heading), np.sin(heading)
    xr, yr = xy_rover[:, 0], xy_rover[:, 1]
    return np.column_stack([pos_xy[0] + xr * c - yr * s_, pos_xy[1] + xr * s_ + yr * c])
