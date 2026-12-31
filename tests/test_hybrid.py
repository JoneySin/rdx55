import random
import unittest
from unittest.mock import patch

import hybrid
import media_probe


def box(kind, data):
    return (len(data) + 8).to_bytes(4, "big") + kind + data


@unittest.skipUnless(hybrid.core, "build the Rust module to compare engines")
class HybridTests(unittest.TestCase):
    def test_movie_boxes(self):
        track = bytes(76) + (1920 << 16).to_bytes(4, "big") + (1080 << 16).to_bytes(4, "big")
        duration = bytes(12) + bytes.fromhex("000003e800002ee0")
        movie = box(b"moov", box(b"mvhd", duration) + box(b"trak", box(b"tkhd", track)))
        self.assertEqual(media_probe.parse_mp4(movie), (1920, 1080, 12))
        self.assertEqual(media_probe.parse_mp4_tail(bytes(32) + movie), (1920, 1080, 12))
        for end in range(len(movie) + 1):
            sample = movie[:end]
            with patch.object(media_probe, "core", None):
                expected = media_probe.parse_mp4(sample)
            self.assertEqual(media_probe.parse_mp4(sample), expected)

    def test_plans(self):
        from web import stream_routes as routes
        rng = random.Random(42)
        for size in (1, 4096, 1048577, 2**34):
            cases = ["", "other=0-", "bytes=3-1", "bytes=-0", "bytes=-10",
                     "bytes=0-0,4-6", "bytes=0-", "bytes=---", "bytes=5-9999999999999999999999"]
            for _ in range(200):
                a, b = sorted(rng.choices(range(size + 5), k=2))
                cases.append(f"bytes={a}-{b}")
            for header in cases:
                with patch.object(routes, "core", None):
                    expected = routes.stream_plan(header, size)
                self.assertEqual(routes.stream_plan(header, size), expected, header)

    def test_group_limits_and_order(self):
        from web import grouping
        for series in (True, False):
            for n in (1, 2, 29, 30, 31, 500, 501):
                keys = [(title, "", str(i % 2) if series else "") for i in range(n)
                        for title in ("z", "", "कहानी", "a")]
                maximum = 500 if series else 30
                with patch.object(grouping, "core", None):
                    expected = grouping._buckets(keys, series, maximum)
                self.assertEqual(grouping._buckets(keys, series, maximum), expected)

    def test_scan_reports_oversized_once(self):
        from web.grouping import auto_group_plan
        oversized = []
        rows = [{"_id": str(i), "name": "River 720p", "duration": 200} for i in range(31)]
        self.assertEqual(auto_group_plan(rows, oversized=oversized), [])
        self.assertEqual(oversized, [("river", 31)])

    def test_container_prefixes(self):
        import shutil
        import subprocess
        import tempfile
        from pathlib import Path

        if not shutil.which("ffmpeg"):
            self.skipTest("requires FFmpeg")
        with tempfile.TemporaryDirectory() as directory:
            for ext in ("mp4", "avi", "webm", "mkv"):
                path = Path(directory) / ("sample." + ext)
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                "color=size=320x180:rate=10:duration=1", "-threads", "1",
                                str(path)], check=True, timeout=30)
                parse = getattr(media_probe, "parse_" + ("mkv" if ext == "webm" else ext))
                data = path.read_bytes()
                self.assertEqual(parse(data)[:2], (320, 180))
                for n in range(0, len(data), 17):
                    with patch.object(media_probe, "core", None):
                        expected = parse(data[:n])
                    self.assertEqual(parse(data[:n]), expected, (ext, n))
