"""Render the assigned frames, composite in linear light and mux the same picture twice."""

from pathlib import Path
import hashlib, json, os, shutil, sys, subprocess, wave
import numpy as np
import moderngl as gl
from PIL import Image
import optics
from splitflap import ffmpeg, ROOT, FPS, RATE


def directory(draft):
    # Invalidate the expensive render after a camera, texture or geometry change.
    digest = hashlib.sha256()
    for p in [Path("pose.json"), Path("ink.png")] + [
        ROOT / i for i in ("model.py", "anim.py", "shoot.py")
    ]:
        digest.update(p.read_bytes())
    name = ("draft-" if draft else "master-") + digest.hexdigest()[:16]
    dest = Path("frames") / name
    dest.mkdir(exist_ok=True, parents=True)
    return dest


def blender(binary, draft, dest, frames):
    app = (
        binary
        or os.environ.get("BLENDER")
        or shutil.which("blender")
        or "/Applications/Blender.app/Contents/MacOS/Blender"
    )
    cmd = [
        app,
        "--factory-startup",
        "--background",
        "--python-exit-code",
        "1",
        "-P",
        str(ROOT / "shoot.py"),
        "--",
        *map(str, frames),
    ]
    if sys.platform == "darwin":
        cmd = ["/usr/bin/caffeinate", "-i"] + cmd
    subprocess.run(
        cmd,
        env=dict(os.environ, STEM=str(dest), SIZE="50" if draft else "100"),
        check=True,
    )


def foley(pose):
    with wave.open("song.wav", "rb") as src:
        data = (
            np.frombuffer(src.readframes(src.getnframes()), dtype="<i2")
            .astype(np.float32)
            .reshape(-1, 2)
            / 32768
        )
    fx = np.zeros_like(data)
    rng = np.random.default_rng(94)
    t = np.arange(round(0.078 * RATE)) / RATE
    for tile, moves in enumerate(pose["moves"]):
        pan = (tile % 11 - 5) * 0.105
        for begin, duration, _, _ in moves:
            pitch = rng.uniform(0.85, 1.16)
            snap = (
                rng.normal(size=len(t)) * 0.37
                + np.sin(t * 2 * np.pi * 907 * pitch) * 0.34
            ) * np.exp(-t / 0.0026)
            snap += 0.2 * np.sin(t * 2 * np.pi * 379 * pitch) * np.exp(-t / 0.010)
            snap += 0.08 * np.sin(t * 2 * np.pi * 2021 * pitch) * np.exp(-t / 0.004)
            for time, gain in (
                (begin, 0.19),
                (begin + duration, 1.0),
                (begin + duration + 0.018, 0.08),
            ):
                j = round(time * RATE)
                h = min(len(snap), len(fx) - j)
                if j >= 0 and h > 0:
                    fx[j : j + h] += snap[:h, None] * gain * np.sqrt([1 - pan, 1 + pan])
    level = np.clip(np.sqrt(np.mean(data**2)) * 0.73, 0.009, 0.08)
    mixed = data + level * np.tanh(fx)
    mixed *= min(1.0, 0.97 / max(float(abs(mixed).max()), 0.001))
    with wave.open("mix.wav", "wb") as out:
        out.setparams((2, 2, RATE, len(data), "NONE", ""))
        out.writeframes((mixed * 32767).astype("<i2").tobytes())


def backdrop(plate, total):
    if not plate:
        for _ in range(total):
            yield None
        return
    cmd = [
        ffmpeg(),
        "-nostdin",
        "-v",
        "error",
        "-stream_loop",
        "-1",
        "-i",
        plate,
        "-an",
        "-vf",
        "fps=24,scale=1344:768:force_original_aspect_ratio=increase,crop=1344:768",
        "-frames:v",
        str(total),
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            for _ in range(total):
                frame = proc.stdout.read(1344 * 768 * 3)
                if len(frame) != 1344 * 768 * 3:
                    raise ValueError(
                        "Backdrop ended unexpectedly. Supply a looping video or still."
                    )
                yield frame
        finally:
            if proc.poll() is None:
                proc.terminate()


def compositor(pose, size):
    optics.initialize(pose)
    try:
        ctx = gl.create_standalone_context(require=410)
    except Exception:
        if not sys.platform.startswith("linux"):
            raise
        ctx = gl.create_standalone_context(require=410, backend="egl")
    vs = """#version 410 core
    void main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}"""
    fs = (
        """#version 410 core
    uniform sampler2D iChannel0,iChannel1,iChannel2;
    uniform float iTime;
    uniform int iFrame;
    uniform vec3 iResolution;
    out vec4 colorOutput;
    """
        + (ROOT.parent / "assets/finish.glsl").read_text()
        + """
    void main(){mainImage(colorOutput,gl_FragCoord.xy);}"""
    )
    shader = ctx.program(vertex_shader=vs, fragment_shader=fs)
    draw = ctx.vertex_array(shader, [])
    surface = ctx.simple_framebuffer(size, components=4)
    surface.use()
    video = ctx.texture((1344, 768), 3)
    camera = ctx.texture(size, 4)
    meta = ctx.texture((6, 1), 4, dtype="f4")
    for i, tex in enumerate([video, camera, meta]):
        tex.filter = (
            (gl.LINEAR_MIPMAP_LINEAR, gl.LINEAR) if i < 2 else (gl.NEAREST, gl.NEAREST)
        )
        tex.repeat_x = tex.repeat_y = False
        shader[f"iChannel{i}"].value = i
    video.build_mipmaps(max_level=6)
    shader["iResolution"].value = (*size, 1.0)
    shader["usePlate"].value = int(bool(pose["plate"]))
    shader["winter"].value = int(pose["theme"] == "holiday")

    def render(i, frame, file):
        if frame is not None:
            video.write(frame)
            video.build_mipmaps(max_level=6)
        with Image.open(file) as layer:
            if layer.size != size or layer.mode != "RGBA":
                raise ValueError(f"Invalid frame {file}")
            camera.write(layer.tobytes())
        camera.build_mipmaps(max_level=6)
        meta.write(optics.parameters(i).astype("f4").tobytes())
        for j, tex in enumerate([video, camera, meta]):
            tex.use(location=j)
        shader["iTime"].value = i / FPS
        shader["iFrame"].value = i
        draw.render(vertices=3)
        return surface.read(components=3, alignment=1)

    return render


def check(file, n, size, samples):
    import re

    cmd = [
        ffmpeg(),
        "-hide_banner",
        "-nostdin",
        "-i",
        str(file),
        "-an",
        "-vf",
        "showinfo,scale=64:36",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    ]
    p = subprocess.run(cmd, capture_output=True, check=True)
    log = p.stderr.decode(errors="replace")
    times = np.array([float(x) for x in re.findall(r"pts_time:\s*([\d.e+-]+)", log)])
    if (
        len(times) != n
        or np.max(abs(times - np.arange(n) / FPS)) > 0.01
        or f"{size[0]}x{size[1]}" not in log
    ):
        raise ValueError(f"{file} failed frame or timestamp checks")
    pixels = np.frombuffer(p.stdout, "uint8").reshape(n, -1)
    if pixels.mean(1).min() < 6:
        raise ValueError("Black frame detected")
    raw = subprocess.check_output(
        [
            ffmpeg(),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(file),
            "-vn",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-f",
            "f32le",
            "-",
        ]
    )
    audio = np.frombuffer(raw, "<f4").reshape(-1, 2)
    if abs(len(audio) - samples) > 1024 or not np.any(audio):
        raise ValueError(f"Bad audio duration or silence in {file}")
    return audio


def run(a):
    pose = json.loads(Path("pose.json").read_text(encoding="utf8"))
    info = json.loads(Path("clip.json").read_text())
    n = info["frames"]
    dest = directory(a.draft)
    width, height = size = (960, 540) if a.draft else (1920, 1080)
    stem = "draft" if a.draft else "split-flap"
    render = compositor(pose, size)
    picks = sorted(
        {
            min(n - 1, max(0, x))
            for _, s, e in pose["shots"]
            for x in (s, (s + e) // 2, e - 1)
        }
        | {min(n - 1, int(c[0] * FPS) + 2) for c in pose["cues"]}
    )
    requested = picks if a.stills else list(range(n))
    if any(not (dest / f"{i:06d}.done").exists() for i in requested):
        blender(a.blender, a.draft, dest, picks if a.stills else [])
    review = Path(stem + "-checks")
    review.mkdir(exist_ok=True)
    cmd = [
        ffmpeg(),
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709:in_range=full:out_range=tv,format=yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        "16.5",
        "-preset",
        "medium",
        "-threads",
        "4",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        stem + "-picture.mp4",
    ]
    encoder = None if a.stills else subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i, bg in enumerate(backdrop(pose["plate"], n)):
            if encoder is None and i not in picks:
                continue
            data = render(i, bg, dest / f"{i:06d}.png")
            if i in picks:
                Image.frombytes("RGB", size, data).save(
                    review / f"{i:06d}.jpg", quality=93
                )
            if encoder:
                encoder.stdin.write(data)
    finally:
        if encoder:
            encoder.stdin.close()
            if encoder.wait():
                raise ValueError("Picture encode failed")
    if a.stills:
        print("Review", review.resolve())
        return
    foley(pose)
    for suffix, wav in [("", "mix.wav"), ("-song-only", "song.wav")]:
        out = stem + suffix + ".mp4"
        subprocess.run(
            [
                ffmpeg(),
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-i",
                stem + "-picture.mp4",
                "-i",
                wav,
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "256k",
                "-movflags",
                "+faststart",
                out,
            ],
            check=True,
        )
        with wave.open(wav, "rb") as w:
            ref = (
                np.frombuffer(w.readframes(w.getnframes()), "<i2")
                .astype("f4")
                .reshape(-1, 2)
            )
        audio = check(out, n, size, len(ref))
        end = min(len(audio), len(ref))
        corr = np.corrcoef(ref[:end].ravel(), audio[:end].ravel())[0, 1]
        if not np.isfinite(corr) or corr < 0.89:
            raise ValueError(f"Check audio synchronization for {out}")
        print(
            f"Validated {out}: {n} frames, {end/RATE:.3f} s, zero-lag correlation {corr:.4f}"
        )
