"""Per-shot lens data and differential motion of the plane of the printing."""

import math
import numpy as np
from camera import projection


def initialize(pose):
    global track, shots
    track = pose["camera"]
    shots = pose["shots"]


def path(f):
    return track[f]


def camera_info(f):
    i, pos, aim, lens, stop, focus = path(f)
    pos, aim = np.array(pos), np.array(aim)
    norm = lambda x: x / np.linalg.norm(x)
    front = norm(aim - pos)
    planar = projection(track[f])
    # Treat the far background as a curved panorama.
    r = np.linalg.norm(pos[:2])
    centre_x = 0.497 + front[0] * 0.35 + aim[0] / 7000.0
    centre_y = 0.34 - 0.61 * front[2] - aim[2] / 3656.0
    width = (r + 2340.0) * 36.0 / (6370.0 * lens)
    coc = 1.24 + math.log2((lens / 50.0) ** 2 * (0.145 / stop) * (3220.0 / r) ** 1.5)
    return planar, (centre_x, centre_y, width, max(0.94, min(3.8, coc)))


def parameters(f):
    i, pos, aim, lens, stop, focus = path(f)
    _, start, end = next(s for s in shots if s[1] <= f < s[2])
    a = max(start, f - 1)
    b = min(end - 1, f + 1)
    ma, va = camera_info(a)
    mb, vb = camera_info(b)
    m, v = camera_info(f)
    # Shutter integral from the ray velocity. No samples ever cross a hard cut.
    dp = (mb - ma) @ np.linalg.inv(m) / max(1, b - a)
    data = np.zeros((6, 4), "f4")
    data[0] = v
    data[1] = (np.array(vb) - np.array(va)) / max(1, b - a)
    data[2:5, :3] = dp
    data[5] = [i, (f - start) / max(1, end - start - 1), pos[0] / 1000, pos[2] / 1000]
    return data
