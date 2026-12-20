"""Prepare an excerpt, draft lyrics, design the machine and render the film."""

import argparse, json, math, os, re, shutil, subprocess, sys, tempfile, wave
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
RATE = 48000
FPS = 24


def seconds(s):
    parts = str(s).strip().split(":")
    if len(parts) > 3 or not re.fullmatch(
        r"(?:\d+:){0,2}\d+(?:\.\d+)?", str(s).strip()
    ):
        raise ValueError(f"Use seconds, MM:SS or HH:MM:SS, got {s!r}")
    t = 0.0
    for j, p in enumerate(parts):
        v = float(p)
        if not math.isfinite(v) or (j and v >= 60):
            raise ValueError(f"Invalid timestamp {s}")
        t = t * 60 + v
    return t


def video_id(url):
    u = urlparse(url)
    host = u.hostname or ""
    if u.scheme not in ("http", "https"):
        raise ValueError("Expected a YouTube link")
    parts = u.path.strip("/").split("/")
    if host == "youtu.be":
        key = parts[0]
    elif host in (
        "youtube.com",
        "www.youtube.com",
        "music.youtube.com",
        "m.youtube.com",
    ):
        key = (
            parts[1]
            if parts[0] in ("shorts", "embed", "live") and len(parts) > 1
            else parse_qs(u.query).get("v", [""])[0]
        )
    else:
        raise ValueError("Only YouTube or a local media file is supported")
    if not re.fullmatch("[-_A-Za-z0-9]{11}", key):
        raise ValueError("Missing or invalid YouTube video ID")
    return key


def ffmpeg():
    binary = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not binary:
        import imageio_ffmpeg

        binary = imageio_ffmpeg.get_ffmpeg_exe()
    return binary


def fetch(url, start, end, tmp):
    """For accessible sources. Never pass a playlist, cookies, or user configuration."""
    exe = shutil.which("yt-dlp")
    if not exe:
        raise ValueError("Install yt-dlp or use --capture with a local excerpt")
    link = "https://www.youtube.com/watch?v=" + video_id(url)
    tool = Path(tmp) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    shutil.copy2(ffmpeg(), tool)
    cmd = [
        exe,
        "--ignore-config",
        "--no-playlist",
        "--no-progress",
        "--retries",
        "1",
        "--fragment-retries",
        "1",
        "--ffmpeg-location",
        str(tmp),
        "-f",
        "bestaudio/best",
        "--download-sections",
        f"*{start:.6f}-{end:.6f}",
        "-o",
        str(Path(tmp) / "audio.%(ext)s"),
        link,
    ]
    ret = subprocess.run(cmd, capture_output=True, timeout=300)
    items = list(Path(tmp).glob("audio.*"))
    if ret.returncode or len(items) != 1:
        raise ValueError(
            "The YouTube section was unavailable. Use authorized direct playback capture or a supplied file. No sign-in data was used."
        )
    return items[0]


def save(name, info):
    Path(name).write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


def prepare(a):
    start, end = seconds(a.start), seconds(a.end)
    length = end - start
    if length < 1 / FPS:
        raise ValueError("End must follow start by at least one video frame")
    key = video_id(a.source) if "://" in a.source else None
    if a.offset and not a.capture:
        raise ValueError("--offset is only for pre-cut recordings")
    if a.job.exists() and any(a.job.iterdir()):
        raise ValueError("Use a new job directory to protect existing edits")
    with tempfile.TemporaryDirectory() as td:
        if a.capture:
            src = Path(a.capture).resolve(strict=True)
            offset = seconds(a.offset or "0")
        elif key:
            src = fetch(a.source, start, end, td)
            offset = 0
        else:
            src = Path(a.source).resolve(strict=True)
            offset = start
        wav = Path(td) / "excerpt.wav"
        samples = round(length * RATE)
        subprocess.run(
            [
                ffmpeg(),
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(src),
                "-ss",
                str(offset),
                "-t",
                f"{length:.8f}",
                "-map",
                "0:a:0",
                "-ac",
                "2",
                "-ar",
                str(RATE),
                "-c:a",
                "pcm_s16le",
                str(wav),
            ],
            check=True,
        )
        with wave.open(str(wav)) as w:
            n = w.getnframes()
            data = w.readframes(n)
        if n < samples - 960:
            raise ValueError(
                f"Requested {length:.3f}s, only {n/RATE:.3f}s available. Check the excerpt and offset."
            )
        if not any(data):
            raise ValueError("No audio detected in the requested excerpt")
        a.job.mkdir(exist_ok=True, parents=True)
        with wave.open(str(a.job / "song.wav"), "wb") as w:
            w.setparams((2, 2, RATE, samples, "NONE", "not compressed"))
            w.writeframes(data[: 4 * samples].ljust(4 * samples, b"\0"))
        info = {
            "youtube_id": key,
            "start": start,
            "end": end,
            "duration": samples / RATE,
            "fps": FPS,
            "frames": math.ceil(samples * FPS / RATE),
        }
        save(a.job / "clip.json", info)
        print(info)


def transcribe(a):
    from faster_whisper import WhisperModel

    if Path("words.json").exists():
        raise ValueError("words.json exists. Move it aside before retranscribing.")
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    segments, lang = model.transcribe(
        "song.wav",
        language=a.language,
        word_timestamps=True,
        condition_on_previous_text=False,
        vad_filter=False,
    )
    words = []
    for seg in segments:
        for w in seg.words or []:
            if w.word.strip():
                words.append(
                    {
                        "at": round(w.start, 3),
                        "text": w.word.strip(),
                        "confidence": round(w.probability, 2),
                    }
                )
    if not words:
        raise ValueError("No vocals detected. Check the clip or supply timed words.")
    save("words.json", words)
    print(
        f"{len(words)} draft cues ({lang.language}). Listen and correct words.json before planning."
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--job", required=True, type=Path, help="private working directory for one clip"
    )
    subs = p.add_subparsers(dest="mode", required=True)
    a = subs.add_parser("prepare")
    for s in ["source", "start", "end"]:
        a.add_argument(s)
    a.add_argument("--capture", help="local pre-cut recording with optional lead-in")
    a.add_argument(
        "--offset", help="seconds from recording start to the requested first sample"
    )
    a = subs.add_parser("transcribe")
    a.add_argument("--model", default="base")
    a.add_argument("--language")
    a = subs.add_parser("plan")
    a.add_argument("--theme", choices=["midnight", "holiday"], default="midnight")
    a.add_argument("--font", type=Path)
    a.add_argument(
        "--plate", type=Path, help="optional local backdrop image or looping video"
    )
    a = subs.add_parser("render")
    a.add_argument("--draft", action="store_true", help="960 by 540 quick pass")
    a.add_argument(
        "--stills", action="store_true", help="render representative frames only"
    )
    a.add_argument("--blender", help="Blender executable")
    a = p.parse_args()
    a.job = a.job.resolve()
    if a.mode == "prepare":
        return prepare(a)
    if a.mode == "plan":
        if a.font:
            a.font = a.font.resolve(strict=True)
        if a.plate:
            a.plate = a.plate.resolve(strict=True)
    os.chdir(a.job)
    if a.mode == "transcribe":
        return transcribe(a)
    if a.mode == "plan":
        import plan

        return plan.run(a)
    if a.mode == "render":
        import finish

        return finish.run(a)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(str(e))
