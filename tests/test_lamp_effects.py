"""Standalone checks for the command stream. No Home Assistant required."""

import runpy
import unittest
from itertools import islice, pairwise
from math import dist
from pathlib import Path
from random import Random

fx = runpy.run_path(str(Path(__file__).parents[1] / "custom_components/lamp_effects/effects.py"))
bulb = {"supported_color_modes": ["color_temp", "xy"], "min_color_temp_kelvin": 2000}


class EffectsTest(unittest.TestCase):
    def test_capabilities(self):
        self.assertEqual(fx["options"]({}), [])
        self.assertEqual(fx["options"]({"supported_color_modes": ["onoff"]}), [])
        mono = {"supported_color_modes": ["brightness"]}
        self.assertNotIn("Переливание", fx["options"](mono))
        self.assertEqual(fx["white"](mono, 2000), {})
        self.assertEqual(
            fx["options"](bulb),
            ["Обычный", "Свеча", "Камин", "Рассвет", "Переливание", "Вечеринка"],
        )
        for mode in ("color_temp", "brightness", "white"):
            self.assertEqual(
                fx["options"]({"supported_color_modes": [mode]}),
                fx["options"](bulb)[:4],
            )
        for mode in ("xy", "rgb", "rgbw", "rgbww", "hs"):
            self.assertEqual(
                fx["options"]({"supported_color_modes": [mode]}), fx["options"](bulb)
            )

    def test_candle_baseline(self):
        frames = fx["frames"]("Свеча", bulb, Random(42))
        self.assertEqual(
            next(frames), ({"brightness": 102, "rgb_color": [255, 136, 0]}, 0.2)
        )
        levels = [d["brightness"] for d, _ in islice(frames, 500)]
        self.assertTrue(41 <= min(levels) < 102 < max(levels) <= 163)
        self.assertAlmostEqual(sum(levels) / len(levels), 102, delta=5)

    def test_party(self):
        config = {"party": {"interval": 900, "brightness": 60, "saturation": 75}}
        frames = fx["frames"]("Вечеринка", bulb, Random(17), config=config)
        hues = []
        for data, seconds in islice(frames, 80):
            hue, saturation = data["hs_color"]
            self.assertEqual((seconds, saturation, data["brightness"]), (0.9, 75, 153))
            self.assertTrue(0 <= hue < 360)
            if hues:
                step = abs((hue - hues[-1] + 180) % 360 - 180)
                self.assertTrue(70 <= step <= 145)
            hues.append(hue)
        self.assertEqual({hue // 60 for hue in hues}, set(range(6)))

    def test_flames(self):
        for mode in ("Свеча", "Камин"):
            frames = fx["frames"](mode, bulb, Random(42))
            first, _ = next(frames)
            self.assertIn("rgb_color", first)
            values = []
            for data, seconds in islice(frames, 300):
                self.assertEqual(set(data), {"brightness"})
                self.assertGreaterEqual(seconds, 0.2)
                values.append(data["brightness"])
            self.assertTrue(1 <= min(values) < max(values) <= 255)
            self.assertGreater(max(values), 1.35 * min(values))

    def test_lamp_settings(self):
        cfg = {
            "candle": {
                "brightness": 20,
                "depth": 0,
                "interval": 800,
                "use_rgb": False,
                "kelvin": 1800,
            }
        }
        seq = fx["frames"]("Свеча", bulb, Random(1), config=cfg)
        data, delay = next(seq)
        self.assertEqual(data, {"brightness": 51, "color_temp_kelvin": 2000})
        self.assertGreaterEqual(delay, 0.6)
        self.assertEqual(next(seq)[0], {"brightness": 51})
        self.assertTrue(fx["settings"]("Свеча", {})["use_rgb"])
        for modes, attr in [
            (["color_temp"], "color_temp_kelvin"),
            (["xy"], "rgb_color"),
            (["brightness"], "brightness"),
        ]:
            data, _ = next(fx["frames"]("Свеча", {"supported_color_modes": modes}))
            self.assertIn(attr, data)
        self.assertEqual(set(data), {"brightness"})

    def test_depth_changes_only_brightness_range(self):
        def sample(depth):
            seq = fx["frames"](
                "Свеча",
                bulb,
                Random(2),
                config={"candle": {"depth": depth, "interval": 200}},
            )
            rows = list(islice(seq, 150))
            return (
                [data["brightness"] for data, _ in rows],
                [dt for _, dt in rows],
                rows[0][0]["rgb_color"],
            )

        low, delays, rgb = sample(38)
        high, intervals, color = sample(60)
        self.assertEqual((rgb, delays), (color, intervals))
        self.assertGreater(max(high) - min(high), max(low) - min(low))

    def test_sunrise(self):
        attrs = dict(bulb, min_color_temp_kelvin=2700, max_color_temp_kelvin=4500)
        times = iter([0, 0, 450, 900])
        frames = list(fx["frames"]("Рассвет", attrs, clock=lambda: next(times)))
        self.assertEqual(frames[0][0], {"brightness": 1, "color_temp_kelvin": 2700})
        self.assertEqual(
            frames[-1], ({"brightness": 255, "color_temp_kelvin": 4500}, 0)
        )
        self.assertTrue(1 < frames[1][0]["brightness"] < 255)

    def test_fire_colour(self):
        fire = fx["frames"]("Камин", bulb)
        self.assertEqual(next(fire)[0]["rgb_color"], [255, 149, 40])
        other = {"fire": {"color": [244, 135, 66]}}
        self.assertEqual(
            next(fx["frames"]("Камин", bulb, config=other))[0]["rgb_color"],
            [244, 135, 66],
        )

    def test_rainbow_hue_wrap_and_speed(self):
        times = iter([0, 0, 1, 150, 300])
        attrs = {"supported_color_modes": ["hs"], "hs_color": (359, 75)}
        frames = fx["frames"]("Переливание", attrs, clock=lambda: next(times))
        for i, hue in enumerate([359, 0.2, 179, 359]):
            data, delay = next(frames)
            self.assertAlmostEqual(data["hs_color"][0], hue)
            self.assertEqual(delay, 1)
            self.assertEqual("brightness" in data, i == 0)

    def test_rainbow_xy_continuity(self):
        # HA's XY coordinates for the primary and secondary hues at 85%.
        points = [
            (0.678, 0.301),
            (0.44, 0.511),
            (0.182, 0.721),
            (0.156, 0.342),
            (0.144, 0.054),
            (0.384, 0.159),
        ]

        def convert(hue, saturation):
            self.assertEqual(saturation, 85)
            return points[hue // 60]

        times = iter([0, *range(301)])
        attrs = dict(bulb, xy_color=points[2])
        frames = fx["frames"](
            "Переливание", attrs, clock=lambda: next(times), hs_to_xy=convert
        )
        data = [next(frames)[0] for _ in range(301)]
        self.assertEqual(data[0], {"brightness": 120, "xy_color": points[2]})
        self.assertTrue(all(set(row) == {"xy_color"} for row in data[1:]))
        uv = [fx["_uv"](row["xy_color"]) for row in data]
        self.assertEqual(uv[0], uv[-1])
        steps = [dist(a, b) for a, b in pairwise(uv)]
        self.assertGreater(min(steps), 0)
        self.assertLess(max(steps), 0.006)
        self.assertEqual(len(set(uv)), 300)
        for point in points:
            self.assertLess(min(dist(fx["_uv"](point), p) for p in uv), 0.003)

    def test_rainbow_settings(self):
        config = {"rainbow": {"seconds": 120, "interval": 500, "saturation": 68}}
        times = iter([0, 0, 60, 120])
        frames = fx["frames"](
            "Переливание", bulb, clock=lambda: next(times), config=config
        )
        for hue in [0, 180, 0]:
            data, delay = next(frames)
            self.assertEqual((data["hs_color"], delay), ((hue, 68), 0.5))


if __name__ == "__main__":
    unittest.main()
