"""Arrange word onsets, typeset the drums and allocate their rotations."""

import math, json, random, unicodedata
from pathlib import Path
import regex
from fontTools.ttLib import TTFont
from PIL import Image, ImageFont, ImageDraw
from splitflap import save, FPS

COLS = 11
CELLS = 33


def letters(text):
    s = unicodedata.normalize("NFC", text.strip().upper().replace("’", "'"))
    if not s or any(t.isspace() for t in s):
        raise ValueError(f"Expected one word, got {text!r}")
    if regex.search(r"[\p{Bidi_Class=R}\p{Bidi_Class=AL}]", s):
        raise ValueError(
            "This font renderer needs left-to-right text. Use an approved transliteration or supply shaped tiles."
        )
    groups = regex.findall(r"['‘]?\X", s)
    if len(groups) > 22:
        raise ValueError(f"Split {s!r} into smaller timed syllables for legibility")
    n = min(COLS, len(groups))
    return [
        "".join(groups[i * len(groups) // n : (i + 1) * len(groups) // n])
        for i in range(n)
    ]


def layout(words, info):
    pages = []
    lines = []
    row = []
    prev = -1
    size = 0
    for i, item in enumerate(words):
        if not isinstance(item, dict) or "text" not in item or "at" not in item:
            raise ValueError(f"Bad cue {i+1}")
        at = float(item["at"])
        if not 0 <= at < info["duration"] or at < prev:
            raise ValueError(f"Cue {i+1} must be ordered and inside the excerpt")
        tiles = letters(item["text"])
        br = item.get("break", "")
        if br not in ("", "line", "page"):
            raise ValueError("A break is line or page")
        turn = br == "page" or (prev >= 0 and at - prev >= 1.9 and not br)
        # One paired type slug lets a 12-character line fit without losing a word.
        if row and not br and not turn and size + 1 + len(tiles) == COLS + 1:
            for group in sorted(
                [w["tiles"] for w in row] + [tiles], key=len, reverse=True
            ):
                k = next(
                    (
                        k
                        for k in range(len(group) // 2, 0, -1)
                        if len(group[k]) + len(group[k - 1]) == 2
                    ),
                    None,
                )
                if k is not None:
                    group[k - 1 : k + 1] = ["".join(group[k - 1 : k + 1])]
                    if group is not tiles:
                        size -= 1
                    break
        if row and (
            turn
            or br == "line"
            or size + 1 + len(tiles) > COLS
            or (at - prev > 1 and size >= 6)
        ):
            lines.append(row)
            row = []
            size = 0
        if turn or len(lines) == 3:
            if lines:
                pages.append(lines)
            lines = []
        row.append(dict(at=at, text=item["text"], tiles=tiles))
        size += len(tiles) + (len(row) > 1)
        prev = at
    if row:
        lines.append(row)
    if lines:
        pages.append(lines)
    if not pages:
        raise ValueError("No timed lyrics in words.json")
    for page in pages:
        for r, row in enumerate(page):
            x = (COLS - sum(len(w["tiles"]) for w in row) - len(row) + 1) // 2
            for w in row:
                w.update(r=(1 if len(page) == 1 else r), x=x)
                x += len(w["tiles"]) + 1
    return pages


def atlas(labels, font):
    paths = (
        [font]
        if font
        else [
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
    )
    faces = []
    for p in paths:
        if not Path(p).is_file():
            continue
        i = 4 if str(p).endswith("/HelveticaNeue.ttc") else 0
        with TTFont(p, fontNumber=i, lazy=True) as data:
            cmap = set(data.getBestCmap() or {})
        faces.append((cmap, ImageFont.truetype(str(p), 430, index=i)))
    S = 3 if len(labels) < 180 else 2
    W, H = 122 * S, 180 * S
    rows = math.ceil(len(labels) / 12)
    if rows * H > 16384:
        raise ValueError("Too many unique tiles. Split this job into shorter excerpts.")
    img = Image.new("RGBA", (12 * W, rows * H), (255, 255, 255, 0))
    for n, label in enumerate(labels):
        if not label:
            continue
        face = next((f for cmap, f in faces if set(map(ord, label)) <= cmap), None)
        if face is None:
            raise ValueError(
                f"No font covers {label!r}. Supply --font path/to/font.ttf"
            )
        box = face.getbbox(label)
        mask = Image.new("L", (box[2] - box[0] + 8, box[3] - box[1] + 8))
        ImageDraw.Draw(mask).text((4 - box[0], 4 - box[1]), label, 255, font=face)
        if not mask.getbbox():
            raise ValueError(f"Invisible glyph {label!r}")
        mask = mask.crop(mask.getbbox())
        h = min(137, max(19, round(116 * mask.height / face.getmask("H").size[1])))
        w = min(94, round(h * mask.width / mask.height))
        if len(label) > 1:
            w = 99
        mask = mask.resize((max(1, w) * S, h * S), Image.Resampling.LANCZOS)
        x = n % 12 * W + (W - mask.width) // 2
        y = n // 12 * H + (H - mask.height) // 2
        if label in ",.":
            y += S * 45
        img.paste((255, 255, 255, 255), (x, y, x + mask.width, y + mask.height), mask)
    img.save("ink.png")
    return rows


def animate(pages, labels, info):
    stride = len(labels)
    ids = {c: i for i, c in enumerate(labels)}
    rng = random.Random(1729)
    moves = [[] for _ in range(CELLS)]
    old = [i // 11 * stride for i in range(CELLS)]
    first = old.copy()
    last_time = -1
    cues = []
    boards = []
    for page in pages:
        txt = [""] * CELLS
        onsets = [None] * CELLS
        start = page[0][0]["at"]
        if start - last_time < 0.13:
            raise ValueError(
                f"Page at {start}s is too close to the previous word. Regroup adjacent cues."
            )
        earliest = max(0.0, last_time + 0.086, start - 0.39)
        for row in page:
            for word in row:
                x, r, t = word["x"], word["r"], word["at"]
                chars = word["tiles"]
                cues.append([t, x, x + len(chars), r])
                for ix, c in enumerate(chars):
                    j = 11 * r + x + ix
                    txt[j] = c
                    onsets[j] = min(
                        info["duration"] - 1 / FPS,
                        t
                        + min(0.09, 0.02 * len(chars))
                        * ((ix + 0.5) / len(chars) - 0.5),
                    )
        goal = [ids[c] + i // 11 * stride for i, c in enumerate(txt)]
        boards.append(
            dict(
                start=start,
                lines=["".join(c or " " for c in txt[k : k + 11]) for k in (0, 11, 22)],
            )
        )
        for i, (before, after) in enumerate(zip(old, goal)):
            blank = i // 11 * stride
            end = onsets[i]
            t0 = earliest + 0.003 * (i % 11)
            if end is None:
                end = min(start + 0.03, t0 + 0.145, info["duration"] - 1 / FPS)
            end = max(0, end)
            if end < 0.045 and not moves[i]:
                first[i] = after
                continue
            if before == after and (after == blank or end - t0 < 0.35):
                continue
            if last_time >= 0 and end < last_time + 0.03:
                raise ValueError("Insufficient frames at the page boundary")
            t0 = min(t0, end - 0.025)

            def add(a, b, pre, post):
                if pre == post:
                    return
                if (
                    a < 0
                    or b <= a
                    or (moves[i] and a < moves[i][-1][0] + moves[i][-1][1] - 1e-6)
                ):
                    raise ValueError("Overlapping tile changes. Check page boundaries.")
                moves[i].append([a, b - a, pre, post])

            if end - t0 > 0.41 and before != blank:
                add(t0, t0 + 0.15, before, blank)
                before = blank
                t0 += 0.16
            if before == after:
                continue
            d = min(0.151 + rng.uniform(-0.009, 0.009), end - t0)
            if end - t0 > 0.32 and after != blank:
                mid = blank + rng.randint(1, stride - 1)
                if mid != after and mid != before:
                    add(end - 2 * d, end - d - 0.004, before, mid)
                    before = mid
            add(end - d, end, before, after)
        last_time = page[-1][-1]["at"]
        old = goal
    states = []
    heads = [0] * CELLS
    vals = first.copy()
    for f in range(info["frames"]):
        t = f / FPS
        row = []
        for i, seq in enumerate(moves):
            while heads[i] < len(seq) and sum(seq[heads[i]][:2]) <= t + 1e-9:
                vals[i] = seq[heads[i]][3]
                heads[i] += 1
            j = heads[i]
            if j < len(seq) and seq[j][0] <= t:
                a, d, x, y = seq[j]
                u = (t - a) / d
                row.append([x, y, math.pi * (0.26 * u + 0.74 * u**1.77), 0])
            else:
                elapsed = t - sum(seq[j - 1][:2]) if j else 1
                bounce = (
                    0.58 * math.exp(-40 * elapsed) * math.sin(118 * elapsed)
                    if elapsed < 0.06
                    else 0
                )
                row.append([vals[i], vals[i], 0, bounce])
        states.append(row)
    return {
        "states": states,
        "moves": moves,
        "stride": stride,
        "cues": cues,
        "boards": boards,
    }


def run(a):
    info = json.loads(Path("clip.json").read_text())
    words = json.loads(Path("words.json").read_text(encoding="utf8"))
    pages = layout(words, info)
    labels = [""] + sorted({c for p in pages for r in p for w in r for c in w["tiles"]})
    rows = atlas(labels, a.font)
    pose = animate(pages, labels, info)
    pose.update(theme=a.theme, rows=rows, plate=str(a.plate) if a.plate else None)
    from camera import direct

    pose["shots"], pose["camera"] = direct(pose)
    save("boards.json", pose["boards"])
    Path("pose.json").write_text(
        json.dumps(pose, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )
    print(
        len(words),
        "words,",
        len(pages),
        "boards,",
        len(pose["shots"]),
        "shots,",
        len(pose["camera"]),
        "frames",
    )
    for b in pose["boards"]:
        print("%7.2f" % b["start"], " | ".join(b["lines"]))
