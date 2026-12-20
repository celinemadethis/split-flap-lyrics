import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)
import os, sys, bpy as B, math, time, random, json
from mathutils import Vector, Matrix
from math import pi, sin, cos
from pathlib import Path

pose = json.loads(Path("pose.json").read_text(encoding="utf8"))
N = len(pose["camera"])
stride = pose["stride"]
scale = float(4 * stride)
holiday = pose["theme"] == "holiday"
random.seed(454)
out = lambda *a: print(*a, flush=True)
B.ops.wm.read_factory_settings(use_empty=True)
S = B.context.scene
root = S.collection.objects
S.render.engine = "CYCLES"
prefs = B.context.preferences.addons["cycles"].preferences
S.cycles.device = "CPU"
for kind in (
    ["METAL"] if sys.platform == "darwin" else ["OPTIX", "CUDA", "HIP", "ONEAPI"]
):
    try:
        prefs.compute_device_type = kind
        prefs.refresh_devices()
        for dev in prefs.devices:
            dev.use = dev.type == kind
        if any(dev.use for dev in prefs.devices):
            S.cycles.device = "GPU"
            break
    except (TypeError, RuntimeError):
        pass
S.render.use_persistent_data = True
S.render.resolution_x = 1920
S.render.resolution_y = 1080
S.render.resolution_percentage = int(os.getenv("SIZE", "66"))
S.render.film_transparent = True
S.render.image_settings.file_format = "PNG"
S.render.image_settings.compression = 10
S.render.image_settings.color_mode = "RGBA"
S.render.image_settings.color_depth = "8"
S.cycles.samples = int(os.getenv("SPP", "8"))
S.cycles.max_bounces = 4
S.cycles.diffuse_bounces = 2
S.cycles.glossy_bounces = 3
S.cycles.sample_clamp_indirect = 8
S.cycles.use_denoising = True
S.cycles.denoising_use_gpu = True
S.cycles.denoising_prefilter = "FAST"
S.cycles.use_adaptive_sampling = False
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.view_settings.exposure = -0.78


def new(nodes, t, **kw):
    n = nodes.new("ShaderNode" + t)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def plug(links, x, y):
    if isinstance(x, B.types.NodeSocket):
        links.new(x, y)
    else:
        y.default_value = x


def mat(name, col, rough=0.32, metal=0.0, coat=0.0, scale=0.0, bump=0.12):
    m = B.data.materials.new(name)
    m.use_nodes = True
    n = m.node_tree.nodes
    link = m.node_tree.links
    s = n.get("Principled BSDF")
    for k, v in {
        "Base Color": (*col, 1),
        "Roughness": rough,
        "Metallic": metal,
        "Coat Weight": coat,
        "Coat Roughness": 0.17,
    }.items():
        s.inputs[k].default_value = v
    if scale:
        local = new(n, "TexCoord").outputs["Object"]
        grain = new(n, "TexNoise")
        plug(link, local, grain.inputs[0])
        grain.inputs["Scale"].default_value = scale
        grain.inputs["Detail"].default_value = 3.5
        b = new(n, "Bump")
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = 0.0021
        link.new(grain.outputs[0], b.inputs["Height"])
        link.new(b.outputs[0], s.inputs["Normal"])
        link.new(b.outputs[0], s.inputs["Coat Normal"])
        ramp = new(n, "ValToRGB")
        ramp.color_ramp.elements[0].position = 0.2
        ramp.color_ramp.elements[1].position = 0.8
        for e, mul in zip(ramp.color_ramp.elements, (0.59, 1.44)):
            e.color = (rough * mul, rough * mul, rough * mul, 1)
        link.new(grain.outputs[0], ramp.inputs[0])
        link.new(ramp.outputs[0], s.inputs["Roughness"])
    return m


red = mat(
    "Garnet enamel",
    (0.246, 0.006, 0.007) if holiday else (0.009, 0.042, 0.071),
    0.253,
    0.29,
    0.34,
    58,
    0.07,
)
red2 = mat(
    "Oxblood back",
    (0.14, 0.004, 0.005) if holiday else (0.004, 0.016, 0.035),
    0.3,
    0.24,
    0.15,
    52,
    0.07,
)
gold = mat(
    "Aged lathe turned brass", (0.79, 0.45, 0.142), 0.278, 0.947, 0.045, 120, 0.24
)
gilt = mat("Electroplated brass", (0.83, 0.5, 0.195), 0.16, 0.955, 0.2, 86, 0.075)
bronze = mat("Hammer bronze", (0.29, 0.14, 0.052), 0.29, 0.92, 0.05, 105, 0.14)
dark = mat("Graphite", (0.009, 0.011, 0.012), 0.37, 0.61, 0.0, 52)
slot = mat("Apertures", (0.0022, 0.0018, 0.0016), 0.69)
rubber = mat("Rubber", (0.009, 0.008, 0.008), 0.69, 0.0, 0, 69)
zinc = mat("Blacked zinc", (0.082, 0.076, 0.067), 0.32, 0.77, 0.0, 62, 0.105)
steel = mat("Steel rails", (0.32, 0.295, 0.258), 0.219, 0.89, 0.0, 125, 0.24)
bakelite = mat("Vulcanite", (0.017, 0.02, 0.021), 0.44, 0.13, 0, 90, 0.08)


# One physical unit = 5 centimeters. Units of the mechanical drawings are 0.5 mm.
def obj(name, mesh, loc):
    o = B.data.objects.new(name, mesh)
    root.link(o)
    o.location = Vector(loc) * 0.01
    return o


def finish(o, mat, bev=0, segs=3):
    o.data.materials.append(mat)
    if bev:
        b = o.modifiers.new("Tool radius", "BEVEL")
        b.width = bev * 0.01
        b.segments = segs
        b.limit_method = "ANGLE"
        b.harden_normals = True
        m = o.modifiers.new("Machined flats", "WEIGHTED_NORMAL")
        m.keep_sharp = True
    return o


def mesh(name, verts, faces, loc, m, bev=0, segs=3):
    me = B.data.meshes.new(name)
    me.from_pydata([tuple(v * 0.01 for v in p) for p in verts], [], faces)
    me.update()
    return finish(obj(name, me, loc), m, bev, segs)


def loop(w, h, r, y, n=12):
    return [
        (
            sx * (w * 0.5 - r) + r * cos((k + j / n) * pi / 2),
            y,
            sz * (h * 0.5 - r) + r * sin((k + j / n) * pi / 2),
        )
        for k, (sx, sz) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)])
        for j in range(n + 1)
    ]


def section(name, loc, profiles, m, n=12):
    loops = [loop(*a, n) for a in profiles]
    count = len(loops[0])
    vv = sum(loops, [])
    ff = []
    for i in range(len(loops)):
        for j in range(count):
            k = (j + 1) % count
            u = i * count
            v = ((i + 1) % len(loops)) * count
            ff.append((u + j, v + j, v + k, u + k))
    o = mesh(name, vv, ff, loc, m)
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def rim(name, w, h, r, front, back, thick, b, m):
    p = []
    for x, y in [
        (thick - b, front + b),
        (b, front + b),
        (b, back - b),
        (thick - b, back - b),
    ]:
        kk = len(p) // 7
        for i in range(7):
            a = (kk + i / 6) * pi / 2
            off = x + b * cos(a)
            yy = y - b * sin(a)
            p.append((w - 2 * off, h - 2 * off, max(0.7, r - off), yy))
    return section(name, (0, 0, 0), p, m, 16)


def slab(name, loc, w, d, h, r, m, bev=0, n=6, shift=0):
    v = loop(w, h, r, -d / 2, n) + loop(w, h, r, d / 2, n)
    if shift:
        v = [(a, b, c + shift) for a, b, c in v]
    N = len(v) // 2
    ff = [tuple(range(N)), tuple(reversed(range(N, 2 * N)))]
    for j in range(N):
        k = (j + 1) % N
        ff.append((k, j, j + N, k + N))
    return mesh(name, v, ff, loc, m, bev, 4)


def cyl(name, loc, r, length, axis, m, b=0, n=32):
    vv = []
    ff = []
    for i in [-1, 1]:
        for j in range(n):
            a = 2 * pi * j / n
            vv.append((r * cos(a), r * sin(a), i * length * 0.5))
    for i in range(n):
        j = (i + 1) % n
        ff.append((i, j, j + n, i + n))
    ff.extend([tuple(reversed(range(n))), tuple(range(n, n * 2))])
    o = mesh(name, vv, ff, loc, m, b)
    for p in list(o.data.polygons)[:n]:
        p.use_smooth = True
    if axis == "x":
        o.rotation_euler.y = pi / 2
    if axis == "y":
        o.rotation_euler.x = pi / 2
    return o


def screw(x, y, z, r):
    cyl("Countersink", (x, y, z), r * 1.22, 2.9, "y", slot, 0.85)
    cyl("Ferrule", (x, y - 1, z), r * 1.106, 2.9, "y", bronze, 0.6)
    cyl("Screw head", (x, y - 2, z), r, 4, "y", gilt, 1.43)
    o = slab("Coin slot", (x, y - 4.04, z), r * 1.7, 0.21, r * 0.31, 0.64, slot)
    o.rotation_euler.y = random.random() * pi


rim("Deep drawn front shell", 1482, 689, 59, -42, 58, 51, 17, red)
rim("Back shell", 1478, 685, 57, 58, 208, 60, 12, red2)
rim("Seam strip", 1479, 686, 58, 55, 62, 12, 2.8, bronze)
rim("Beaded edge", 1393, 599, 26, -38, -4, 15, 5.4, gilt)
rim("Inner reveal", 1370, 576, 17, -31, 34, 11, 4.7, dark)
slab("Drum tray", (0, 67, 0), 1417, 62, 647, 42, slot, 9)
slab("Back", (0, 190, 0), 1465, 40, 665, 55, red2, 13)
for side in [-1, 1]:
    for half in [-1, 1]:
        screw(side * 704, -42, half * 308, 9.6)
    for y, mt in [(4, gold), (155, bronze)]:
        for z, w, h, m in [
            (-353, 59, 21, dark),
            (-364, 53, 19, mt),
            (-371, 54, 4, bronze),
            (-375, 56, 4, mt),
            (-381, 51, 13, rubber),
        ]:
            cyl("Adjustable foot", (552 * side, y, z), w, h, "z", m, 1.75, 48)
    for z in [-231, 231]:
        cyl("Case pin", (side * 739, 171, z), 7, 3, "x", bronze, 1)
    for i in range(12):
        item = slab(
            "Motor ventilation",
            (side * 739, 83 + i * 8, 65),
            4,
            1.9,
            192,
            1.75,
            slot,
            0.7,
        )
        item.rotation_euler.z = pi / 2
for i in range(-8, 9):
    o = slab("Breather", (i * 22, 126, 342.7), 8, 1, 89, 3, slot, 0.25)
    o.rotation_euler.x = pi / 2
for y in [-90, 90]:
    slab("Bank divider", (0, 10, y), 1344, 41, 5.4, 2, dark, 1.7)
    slab("Rail rim", (0, -10, y - 1.1), 1341, 2, 1.6, 0.71, zinc, 0.48)
for i in range(12):
    x = (i - 5.5) * 122
    slab("Chassis", (x, 8, 0), 5.4, 49, 541, 1.7, dark, 1.8)
    for j in range(3):
        z = (1 - j) * 180
        cyl("Axle", (x, -7, z), 4.3, 23, "x", steel, 0.75, 16)
        cyl("Hub", (x, -10, z), 10.1, 8.7, "x", zinc, 1.3, 24)
        for side in [1, -1]:
            cyl("Bearing", (x + side * 5.72, -10, z), 7.8, 3.4, "x", bronze, 0.66, 16)
            cyl(
                "Bearing lip",
                (x + side * 7.52, -10, z),
                6.5,
                1.65,
                "x",
                steel,
                0.36,
                16,
            )
            slab(
                "Stop tab",
                (x + side * 6.3, -10.1, z + 77),
                5.9,
                7.3,
                16,
                2.1,
                zinc,
                1.25,
            )


# Rotating leaves are textured on both sides in local space. Surface assignment
# for each drum comes from its time-indexed pair of type-wheel positions.
def leafstock():
    matl = mat("Screen-printed ABS", (0.02, 0.02, 0.02), 0.465, 0.02, 0, 109, 0.085)
    n = matl.node_tree.nodes
    L = matl.node_tree.links

    def calc(op, a, b):
        node = new(n, "Math", operation=op)
        plug(L, a, node.inputs[0])
        plug(L, b, node.inputs[1])
        return node.outputs[0]

    def mix(a, b, t):
        node = new(n, "MixRGB")
        for u, v in zip([t, a, b], node.inputs):
            plug(L, u, v)
        return node.outputs[0]

    def split(v):
        node = new(n, "SeparateXYZ")
        plug(L, v, node.inputs[0])
        return list(node.outputs)

    x, y, z = split(new(n, "TexCoord").outputs["Object"])
    a, b, c = split(new(n, "ObjectInfo").outputs["Color"])
    flag = new(n, "NewGeometry").outputs["Backfacing"]
    idx = calc(
        "ROUND",
        calc(
            "MULTIPLY",
            calc("ADD", a, calc("MULTIPLY", calc("SUBTRACT", b, a), flag)),
            scale,
        ),
        0.0,
    )
    glyph = calc("MODULO", idx, float(stride))
    col = calc("MODULO", glyph, 12.0)
    row = calc("FLOOR", calc("DIVIDE", glyph, 12.0), 0.0)
    x = calc(
        "DIVIDE", calc("ADD", calc("ADD", calc("DIVIDE", x, 1.22), 0.5), col), 12.0
    )
    signed = calc("MULTIPLY", z, calc("SUBTRACT", 1.0, calc("MULTIPLY", flag, 2.0)))
    y = calc(
        "SUBTRACT",
        1.0,
        calc(
            "DIVIDE",
            calc("SUBTRACT", calc("ADD", row, 0.5), calc("DIVIDE", signed, 1.8)),
            float(pose["rows"]),
        ),
    )
    uv = new(n, "CombineXYZ")
    plug(L, x, uv.inputs[0])
    plug(L, y, uv.inputs[1])
    im = new(n, "TexImage")
    im.image = B.data.images.load(os.path.abspath("ink.png"))
    plug(L, uv.outputs[0], im.inputs[0])
    face = mix(
        (0.009, 0.011, 0.013, 1),
        (0.007, 0.065, 0.042, 1) if holiday else (0.005, 0.057, 0.061, 1),
        calc("GREATER_THAN", idx, stride - 0.5),
    )
    face = mix(
        face,
        (0.303, 0.014, 0.010, 1) if holiday else (0.062, 0.019, 0.016, 1),
        calc("GREATER_THAN", idx, 2 * stride - 0.5),
    )
    color = (0.91, 0.826, 0.64, 1)
    plug(
        L,
        mix(face, color, im.outputs["Alpha"]),
        n.get("Principled BSDF").inputs["Base Color"],
    )
    return matl


surface = leafstock()
leaves = []
for i in range(33):
    x, z = (i % 11 - 5) * 122, (1 - i // 11) * 180
    z += random.uniform(-0.67, 0.67)
    x += random.uniform(-0.28, 0.28)
    yp = random.uniform(-0.95, 0.4)
    top = slab(
        "Next top", (x, yp + 1.3, z), 113.6, 2.57, 81.92, 4.82, surface, 0.65, 5, 43.96
    )
    bottom = slab(
        "Previous bottom",
        (x, yp + 1.3, z),
        113.6,
        2.57,
        81.92,
        4.82,
        surface,
        0.65,
        5,
        -43.96,
    )
    flying = slab(
        "Turning leaf",
        (x, yp - 1.63, z),
        113.6,
        2.56,
        81.92,
        4.82,
        surface,
        0.65,
        5,
        43.96,
    )
    top.rotation_euler.x = -0.056 + random.uniform(-0.016, 0.016)
    bottom.rotation_euler.x = 0.048 + random.uniform(-0.013, 0.013)
    leaves.append((top, bottom, flying, random.uniform(0.004, 0.022)))
    for sign in [-1, 1]:
        s = slab(
            "Spare leaf",
            (x, yp + 9, z),
            114.2,
            2.8,
            83.0,
            4.4,
            bakelite,
            0.8,
            4,
            sign * 44.0,
        )
        s.rotation_euler.x = sign * (-0.082)
# Studio lighting. Area sources plus a rim from the practical tree bulbs.
world = B.data.worlds.new("Workshop")
S.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
hdri = Path(B.utils.system_resource("DATAFILES")) / "studiolights/world/interior.exr"
if hdri.exists():
    env = new(world.node_tree.nodes, "TexEnvironment")
    env.image = B.data.images.load(str(hdri))
    world.node_tree.links.new(env.outputs[0], bg.inputs[0])
else:
    bg.inputs[0].default_value = (0.38, 0.34, 0.32, 1.0)
bg.inputs[1].default_value = 0.45


def light(name, pos, power, color, w, h, target=(0, 0, 0)):
    l = B.data.lights.new(name, "AREA")
    l.energy = power
    l.color = color
    l.shape = "RECTANGLE"
    l.size = w
    l.size_y = h
    o = obj(name, l, pos)
    o.rotation_euler = (
        (Vector(target) * 0.01 - o.location).to_track_quat("-Z", "Y").to_euler()
    )
    return o


light("Window", (-826, -749, 980), 4900, (1.0, 0.798, 0.607), 6.0, 5.4)
light("Daylight", (1047, -456, 553), 1760, (0.60, 0.75, 1.0), 5, 4)
light("Lantern", (-354, 432, 759), 5100, (1.0, 0.43, 0.15), 6, 3)
light("Strip", (899, 117, 540), 2600, (1.0, 0.694, 0.372), 3, 3)
light("Card", (0, -1230, 148), 1420, (1.0, 0.857, 0.74), 9, 5)
for k in range(11):
    light(
        "Fairy",
        (-1080, -671 + 138 * k, 484 + 98 * sin(k * 0.65)),
        28,
        (1, 0.475, 0.13),
        0.128,
        0.14,
    )
# Shadow plane matches table
floorMat = mat("Walnut", (0.118, 0.039, 0.013), 0.398)
ground = slab("Table", (0, 20, -402.5), 6300, 4300, 30, 11, floorMat)
ground.is_shadow_catcher = True
camobj = B.data.cameras.new("Photographic lens")
camera = obj("Camera", camobj, (0, -5000, 0))
S.camera = camera
camobj.sensor_width = 36
camobj.dof.use_dof = True
camobj.dof.aperture_blades = 9
camobj.dof.aperture_fstop = 0.136
camobj.clip_end = 250


def shoot(loc=(-1205, -3580, 598), target=(-47, 29, -16), lens=72):
    camera.location = Vector(loc) * 0.01
    heading = Vector(target) * 0.01 - camera.location
    camera.rotation_euler = heading.to_track_quat("-Z", "Y").to_euler()
    camobj.lens = lens
    camobj.dof.focus_distance = heading.length - 0.4


def show(f):
    for i, (top, bot, leaf, s) in enumerate(leaves):
        a, b, p, u = pose["states"][f][i]
        top.color = (b / scale, b / scale, 0.0, 1.0)
        bot.color = (a / scale, a / scale, 0.0, 1.0)
        leaf.color = (a / scale, b / scale, 0.0, 1.0)
        leaf.rotation_euler.x = p + s
        bot.location.z = ((1 - i // 11) * 180 + u) * 0.01
