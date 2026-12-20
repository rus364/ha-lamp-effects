"""Generate timed light commands without any Home Assistant dependencies."""

from math import dist
from random import Random
from time import monotonic

NORMAL, CANDLE, FIRE, DAWN, RAINBOW, PARTY = (
    "Обычный",
    "Свеча",
    "Камин",
    "Рассвет",
    "Переливание",
    "Вечеринка",
)
COLOR = {"xy", "hs", "rgb", "rgbw", "rgbww"}
ENGLISH = {
    NORMAL: "Normal",
    CANDLE: "Candle",
    FIRE: "Fireplace",
    DAWN: "Sunrise",
    RAINBOW: "Colour loop",
    PARTY: "Party",
}
KEY = {CANDLE: "candle", FIRE: "fire", DAWN: "dawn", RAINBOW: "rainbow", PARTY: "party"}
DEFAULTS = {
    "candle": {
        "brightness": 40,
        "color": [255, 136, 0],
        "kelvin": 2000,
        "use_rgb": True,
        "depth": 60,
        "interval": 200,
        "smooth": 100,
    },
    "fire": {
        "brightness": 42,
        "color": [255, 149, 40],
        "kelvin": 2200,
        "use_rgb": True,
        "depth": 54,
        "interval": 600,
        "smooth": 90,
    },
    "dawn": {
        "brightness": 100,
        "minutes": 15,
        "start_kelvin": 2000,
        "end_kelvin": 5000,
    },
    "rainbow": {
        "brightness": 47,
        "seconds": 300,
        "saturation": 85,
        "interval": 1000,
        "smooth": 110,
    },
    "party": {"brightness": 55, "interval": 1200, "saturation": 95, "smooth": 85},
}


def minimum_interval(policy, *, direct, recorded):
    """Limit repeated targets without slowing down manual control."""
    if policy == "quiet":
        return 5
    if policy == "effect" or (direct and not recorded):
        return 0
    return 2


def options(attrs):
    modes = set(attrs.get("supported_color_modes") or ())
    if not modes.intersection(COLOR | {"brightness", "color_temp", "white"}):
        return []
    return [NORMAL, CANDLE, FIRE, DAWN] + ([RAINBOW, PARTY] if modes & COLOR else [])


def white(attrs, kelvin):
    modes = set(attrs["supported_color_modes"])
    if "color_temp" in modes:
        low = attrs.get("min_color_temp_kelvin") or 2700
        high = attrs.get("max_color_temp_kelvin") or 6500
        return {"color_temp_kelvin": max(low, min(high, kelvin))}
    if modes & COLOR:
        # HA converts Kelvin to a supported colour representation.
        return {"color_temp_kelvin": kelvin}
    return {}


def settings(mode, config):
    key = KEY[mode]
    return {**DEFAULTS[key], **config.get(key, {})}


def _uv(xy):
    """CIE 1976 u′v′ chromaticity coordinates."""
    x, y = xy
    d = 3 - 2 * x + 12 * y
    return 4 * x / d, 9 * y / d


def _xy_loop(attrs, saturation, hs_to_xy):
    """Travel equal distances in u′v′, starting near the current light colour."""
    points = [_uv(hs_to_xy(h, saturation)) for h in range(0, 360, 60)]
    origin = _uv(attrs["xy_color"]) if attrs.get("xy_color") else points[0]
    segments = []
    total = offset = 0.0
    best = float("inf")
    for a, b in zip(points, points[1:] + points[:1]):
        length = dist(a, b)
        if not length:
            continue
        du, dv = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        projection = (origin[0] - a[0]) * du + (origin[1] - a[1]) * dv
        along = max(0, min(length, projection))
        gap = dist(origin, (a[0] + du * along, a[1] + dv * along))
        if gap < best:
            best, offset = gap, total + along
        segments.append((a, du, dv, length))
        total += length

    def sample(phase):
        if not segments:
            return hs_to_xy(0, saturation)
        position = (offset + phase * total) % total
        for (u, v), du, dv, length in segments:
            if position <= length:
                u, v = u + du * position, v + dv * position
                d = 6 * u - 16 * v + 12
                return round(9 * u / d, 5), round(4 * v / d, 5)
            position -= length
        return hs_to_xy(0, saturation)

    return sample


def frames(mode, attrs, rng=None, clock=monotonic, config=None, *, hs_to_xy=None):
    """Yield (command, seconds until next target)."""
    rng = rng or Random()
    params = settings(mode, config or {})
    base = max(1, round(params["brightness"] * 255 / 100))
    start = clock()
    if mode == DAWN:
        duration = params["minutes"] * 60
        while True:
            elapsed = clock() - start
            fraction = min(1.0, elapsed / duration)
            kelvin = params["start_kelvin"] + fraction * (
                params["end_kelvin"] - params["start_kelvin"]
            )
            yield (
                {
                    "brightness": 1 + round((base - 1) * fraction**1.65),
                    **white(attrs, round(kelvin)),
                },
                max(0, min(10, duration / 90, duration - elapsed)),
            )
            if fraction >= 1:
                return
    elif mode == PARTY:
        hue = rng.randrange(360)
        while True:
            yield (
                {"hs_color": (hue, params["saturation"]), "brightness": base},
                params["interval"] / 1000,
            )
            # Skip similar colours and avoid crossing the white centre on XY bulbs.
            hue = (hue + rng.choice((-1, 1)) * rng.randint(70, 145)) % 360
    elif mode == RAINBOW:
        saturation = params["saturation"]
        duration = params["seconds"]
        delay = min(params["interval"] / 1000, max(0.2, round(duration / 180, 1)))
        xy = None
        if hs_to_xy and "xy" in attrs["supported_color_modes"]:
            xy = _xy_loop(attrs, saturation, hs_to_xy)
        initial = (attrs.get("hs_color") or (0, 0))[0]
        # Brightness is independent of hue. Re-sending it on every tick can
        # interrupt colour transitions on bridges with separate level commands.
        level = {"brightness": base}
        while True:
            phase = ((clock() - start) / duration) % 1
            if xy:
                color = {"xy_color": xy(phase)}
            else:
                color = {"hs_color": ((initial + phase * 360) % 360, saturation)}
            yield {**level, **color}, delay
            level = {}
    else:
        color = white(attrs, params["kelvin"])
        if params["use_rgb"] and set(attrs["supported_color_modes"]) & COLOR:
            color = {"rgb_color": params["color"]}
        interval = params["interval"] / 1000
        yield {"brightness": base, **color}, interval
        # A slowly drifting centre and a quicker, bounded fluctuation. The lamp
        # interpolates consecutive targets, including during deeper dips.
        drift = flutter = 0.0
        depth = params["depth"] / 100
        while True:
            drift = 0.78 * drift + 0.22 * rng.uniform(-1, 1)
            target = rng.triangular(-1, 1, 0.12)
            if rng.random() < 0.08:
                target = -1
            flutter = 0.34 * flutter + 0.66 * target
            movement = 0.55 * drift + 0.9 * flutter
            level = round(base * (1 + depth * max(-1, min(1, movement))))
            delay = max(0.2, round(interval * rng.uniform(0.76, 1.18), 1))
            yield {"brightness": max(1, min(255, level))}, delay
