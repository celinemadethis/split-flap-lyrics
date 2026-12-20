"""Choose phrase cuts, rack focus with the vocal and project the card corners."""

import math
from math import sin, cos, radians
import numpy as np


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def mix(a, b, x):
    return a + (b - a) * x


def projection(cam):
    _, pos, aim, lens, _, _ = cam
    pos, aim = np.asarray(pos), np.asarray(aim)
    norm = lambda x: x / np.linalg.norm(x)
    front = norm(aim - pos)
    right = norm(np.cross(front, [0.0, 0.0, 1.0]))
    down = np.cross(front, right)
    persp = np.array(
        [front * 0.5 + right * lens / 36.0, front * 0.5 + down * lens / 20.25, front]
    )
    return persp @ np.stack(([1.0, 0.0, 0.0], [0.0, 0.0, 1.0], -pos), axis=1)


def fits(cam, rect):
    x0, x1, z0, z1 = rect
    q = projection(cam) @ np.array([[x, z, 1.0] for x in [x0, x1] for z in [z0, z1]]).T
    uv = q[:2] / q[2]
    return uv.min() > 0.039 and uv.max() < 0.961


def choose(pose):
    n = len(pose["states"])
    beats = [max(0, round((b["start"] - 0.32) * 24)) for b in pose["boards"]]
    count = max(1, min(len(beats), max(2 if n >= 140 else 1, round(n / 112))))
    if count == 1:
        return [[0, 0, n]]
    picks = [beats[round(j * len(beats) / count)] for j in range(1, count)]
    times = [0]
    for p in picks:
        if p - times[-1] >= 38 and n - p >= 38:
            times.append(p)
    times.append(n)
    shots = []
    for i, (a, b) in enumerate(zip(times, times[1:])):
        mode = [0, 1, 2, 3, 4, 1, 3, 4][i % 8]
        if i == len(times) - 2 and i > 0:
            mode = 5
        if len(times) in (3, 4) and i == 1 and b - a >= 64:
            cut = min(b - 33, a + 42)
            shots.append([2, a, cut])
            a = cut
        shots.append([mode, a, b])
    return shots


def direct(pose):
    shots = choose(pose)
    cues = pose["cues"]
    t0 = np.array([c[0] for c in cues])
    centres = np.array(
        [[(lo + hi - 11) * 61.0, (1 - row) * 180.0] for _, lo, hi, row in cues]
    )
    track = []
    for mode, a, b in shots:
        segment = []
        padding = 1.0
        for f in range(a, b):
            t = f / 24
            u = (f - a) / max(b - a - 1, 1)
            v = 0.77 * smooth(u) + 0.23 * u
            if mode == 5:
                v = smooth(u * 1.35)
            start, end, near, far, h0, h1, lens, iris = [
                (-28, -6, 3220, 2470, 585, 270, 50, 0.147),
                (30, -5, 3140, 3080, -205, -104, 61, 0.167),
                (-30, -14, 2460, 2580, 408, 212, 100, 0.17),
                (9, 29, 2750, 3690, 480, 730, 62, 0.163),
                (-34, -14, 3530, 3460, 408, 214, 76, 0.119),
                (-3, 0, 4090, 3715, 306, 206, 74, 0.178),
            ][mode]
            angle = radians(mix(start, end, v))
            radius = mix(near, far, 1 - (1 - u) ** 2.5 if mode == 3 else v)
            if mode == 1:
                radius -= 148 * sin(math.pi * u)
            h = mix(h0, h1, v)
            active = max(0, min(len(cues) - 1, int(np.searchsorted(t0, t + 0.065)) - 1))
            if mode == 2:
                active = max(
                    active, min(len(cues) - 1, int(np.searchsorted(t0, a / 24)))
                )
            # Smooth spatial focus without shifting any mechanical events.
            j = max(0, min(len(cues) - 1, int(np.searchsorted(t0, t + 0.015)) - 1))
            if mode == 2:
                j = max(j, min(len(cues) - 1, int(np.searchsorted(t0, a / 24))))
            k = min(j + 1, len(cues) - 1)
            u0 = max(t0[j], t0[k] - 0.49)
            blend = smooth((t + 0.015 - u0) / max(0.01, t0[k] - u0))
            fx, fz = centres[j] * (1 - blend) + centres[k] * blend
            if mode == 5:
                fx = fz = 0.0
            ax = 165 * sin(angle)
            az = -19.0
            if mode == 2:
                ax, az = fx * 0.86, fz * 0.87
            d = 1.0 - v if mode == 5 else 1.0
            cam = [
                mode,
                [
                    radius * sin(angle) + d * 1.8 * sin(t * 2.56),
                    -radius * cos(angle),
                    h + d * 1.85 * cos(t * 2.86),
                ],
                [ax + d * 0.65 * sin(t * 5.1), 10.0, az + d * 0.95 * sin(t * 3.4)],
                lens * (1.0 + 0.0045 * sin(angle) * fx / 500.0),
                iris,
                [fx, -7.0, fz],
            ]
            if mode == 2:
                visible = [c for c in cues if t - 0.18 <= c[0] <= t + 0.075] or [
                    cues[active]
                ]
                rect = (
                    min((c[1] - 5) * 122 - 55 for c in visible),
                    max((c[2] - 6) * 122 + 55 for c in visible),
                    min((1 - c[3]) * 180 - 85 for c in visible),
                    max((1 - c[3]) * 180 + 85 for c in visible),
                )
            else:
                rect = (-677, 677, -272, 272)
            segment.append((cam, rect))
        # A constant distance multiplier per shot avoids pumping during the pan.
        for _ in range(30):
            result = []
            for cam, rect in segment:
                base = np.asarray(cam[1])
                aim = np.asarray(cam[2])
                shot = [cam[0], (aim + padding * (base - aim)).tolist(), *cam[2:]]
                if not fits(shot, rect):
                    break
                result.append(shot)
            if len(result) == len(segment):
                break
            padding *= 1.04
        else:
            raise ValueError("Unable to frame this passage. Move the line breaks.")
        track.extend(result)
    return shots, track
