import os, sys, time, json

from model import *

S.render.fps = 24
S.render.use_motion_blur = True
S.render.motion_blur_shutter = 0.33
S.render.resolution_percentage = 100
S.frame_start = 1
S.frame_end = N


def wheel(i, t, s):
    for at, span, a, b in pose["moves"][i]:
        if at <= t < at + span:
            r = []
            for dt in (-0.185, 0, 0.185):
                j = min(1.0, max(0.0, (t - at + dt / 24) / span))
                r.append(s + (pi - 0.055 - s) * (0.26 * j + 0.74 * j**1.77))
            return r
    return [s] * 3


def setup():
    for i, (top, bot, leaf, s) in enumerate(leaves):
        active = {n for n in range(N) if pose["states"][n][i][2] > 0}
        for n in sorted(
            active | {k - 1 for k in active} | {k + 1 for k in active} | {0, N - 1}
        ):
            if n not in active:
                for df in (-0.22, 0.22):
                    leaf.rotation_euler.x = s
                    leaf.keyframe_insert("rotation_euler", index=0, frame=n + 1 + df)
            else:
                for df, a in zip((-0.185, 0.0, 0.185), wheel(i, n / 24, s)):
                    leaf.rotation_euler.x = a
                    leaf.keyframe_insert("rotation_euler", index=0, frame=n + 1 + df)
