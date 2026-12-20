"""Run with python -m unittest discover -s tests after installing renderer dependencies."""

from pathlib import Path
import sys, unittest

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1] / "skills" / "split-flap-lyrics" / "scripts"
    ),
)
from splitflap import seconds, video_id
from plan import layout, animate
from camera import direct, fits


class Timing(unittest.TestCase):
    def test_times(self):
        self.assertEqual(seconds("1:02:03.250"), 3723.25)
        self.assertEqual(seconds("01:30"), 90)
        for t in ("0:61", "-1", "@1", "17:00:62", "nan"):
            with self.assertRaises(ValueError):
                seconds(t)

    def test_link(self):
        for url in (
            "https://youtu.be/abcdefghijk?t=4",
            "https://music.youtube.com/watch?v=abcdefghijk&list=other",
            "https://youtube.com/shorts/abcdefghijk",
        ):
            self.assertEqual(video_id(url), "abcdefghijk")
        with self.assertRaises(ValueError):
            video_id("https://other.example/?v=abcdefghijk")

    def test_layout(self):
        words = [
            {"text": s, "at": i * 0.4}
            for i, s in enumerate(["You", "hear", "that", "interstellar", "echo"])
        ]
        pages = layout(words, {"duration": 3})
        self.assertEqual(
            "".join(c for p in pages for r in p for w in r for c in w["tiles"]),
            "YOUHEARTHATINTERSTELLARECHO",
        )
        self.assertTrue(
            all(
                sum(len(w["tiles"]) for w in r) + len(r) - 1 <= 11
                for p in pages
                for r in p
            )
        )
        with self.assertRaises(ValueError):
            layout(words[::-1], {"duration": 3})

    def test_landings(self):
        for duration, page_count in [(2, 1), (8, 2), (28, 8), (35, 9)]:
            words = [
                {
                    "text": text,
                    "at": j * duration / page_count + 0.18 + k * 0.46,
                    "break": "page" if k == 0 else "",
                }
                for j in range(page_count)
                for k, text in enumerate(("Hold", "on", "tight"))
            ]
            info = {"duration": duration, "frames": duration * 24}
            pages = layout(words, info)
            labels = [""] + sorted(set("HOLDNTIG"))
            pose = animate(pages, labels, info)
            shots, frames = direct(pose)
            self.assertEqual(len(frames), duration * 24)
            self.assertEqual(sum(b - a for mode, a, b in shots), duration * 24)
            for (t, l, r, y), w in zip(pose["cues"], words):
                k = round(t * 24) + 2
                cells = pose["states"][k][y * 11 + l : y * 11 + r]
                self.assertEqual(
                    "".join(labels[cell[0] % len(labels)] for cell in cells),
                    w["text"].upper(),
                )
                self.assertTrue(
                    fits(
                        frames[k],
                        (
                            (l - 5) * 122 - 53,
                            (r - 6) * 122 + 53,
                            (1 - y) * 180 - 79,
                            (1 - y) * 180 + 79,
                        ),
                    )
                )
