import sys, os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from anim import *

S.render.resolution_percentage = int(os.environ.get("SIZE", 100))
ground.hide_render = True
wood = mat("Polished walnut", (0.089, 0.027, 0.012), 0.318, 0.03, 0.15)
nd = wood.node_tree.nodes
lk = wood.node_tree.links
bs = nd.get("Principled BSDF")
xyz = new(nd, "TexCoord")
dist = new(nd, "VectorMath", operation="MULTIPLY")
dist.inputs[1].default_value = (0.081, 1.87, 1.7)
lk.new(xyz.outputs["Object"], dist.inputs[0])
tex = new(nd, "TexNoise")
lk.new(dist.outputs[0], tex.inputs[0])
tex.inputs["Scale"].default_value = 2.15
tex.inputs["Roughness"].default_value = 0.61
tex.inputs["Detail"].default_value = 6
tex.inputs["Distortion"].default_value = 0.18
v = new(nd, "ValToRGB")
v.color_ramp.elements[0].position = 0.19
v.color_ramp.elements[1].position = 0.81
v.color_ramp.elements[0].color = (0.031, 0.008, 0.003, 1)
v.color_ramp.elements[1].color = (0.214, 0.071, 0.023, 1)
lk.new(tex.outputs[0], v.inputs[0])
lk.new(v.outputs[0], bs.inputs["Base Color"])
bump = new(nd, "Bump")
bump.inputs["Distance"].default_value = 0.0026
bump.inputs["Strength"].default_value = 0.19
lk.new(tex.outputs[0], bump.inputs["Height"])
lk.new(bump.outputs[0], bs.inputs["Normal"])
w = slab("Lacquered counter", (0, -381, -407.5), 5600, 2130, 40, 30, wood, 3.0)
# Brushed edge reflections and practical lights beyond the right edge.
light(
    "Upper kick",
    (-1136, 320, 271),
    860,
    (1.0, 0.31, 0.075),
    1.0,
    4.0,
    target=(-690, 0, 80),
)
light(
    "Side strip",
    (1295, -800, 98),
    490,
    (1.0, 0.71, 0.44),
    0.4,
    7.3,
    target=(601, 0, 20),
)
for i in range(7):
    light(
        "Bulb",
        (1144, 390 - 197 * i, 151 + 102 * cos(1.4 * i)),
        23,
        (1.0, 0.44, 0.10),
        0.145,
        0.14,
    )
S.cycles.max_bounces = 3
S.cycles.diffuse_bounces = 1
S.cycles.use_adaptive_sampling = True
S.cycles.adaptive_min_samples = 3
S.cycles.adaptive_threshold = 0.085
S.cycles.sample_clamp_indirect = 6.0
S.cycles.filter_width = 1.3


def rig(n):
    idx, loc, aim, lens, aperture, focus = pose["camera"][n]
    shoot(loc, aim, lens)
    camobj.dof.aperture_fstop = aperture
    camobj.dof.focus_distance = (Vector(focus) * 0.01 - camera.location).dot(
        (Vector(aim) * 0.01 - camera.location).normalized()
    )
    show(n)
    B.context.view_layer.update()
    return idx


def film(n, stem):
    S.frame_set(n + 1)
    idx = rig(n)
    active = any(x[2] != 0 for x in pose["states"][n])
    S.render.use_motion_blur = active
    S.cycles.samples = (
        4
        if S.render.resolution_percentage < 100
        else (10 if idx == 2 else 7 if active or idx == 4 else 6)
    )
    S.render.filepath = os.path.abspath(stem + "/%06d.png" % n)
    ts = time.monotonic()
    B.ops.render.render(write_still=True)
    Path(stem + "/%06d.done" % n).touch()
    out("frame", n, idx, round(time.monotonic() - ts, 3))


if __name__ == "__main__":
    setup()
    sel = [int(k) for k in sys.argv[sys.argv.index("--") + 1 :]]
    stem = os.environ["STEM"]
    os.makedirs(stem, exist_ok=True)
    for f in sel or range(N):
        if not os.path.exists(stem + "/%06d.done" % f):
            film(f, stem)
