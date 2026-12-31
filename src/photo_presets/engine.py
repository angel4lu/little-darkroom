"""Apply a preset to an image.

Colour steps depend only on a pixel's own colour.
Grain and vignette depend on position and are applied separately.
Images are float arrays of sRGB values from 0 to 1.
"""

import numpy as np

from .definitions import COLOURS

LUMA = np.array([0.2126, 0.7152, 0.0722])
_CENTRES = dict(zip(COLOURS, (0, 30, 60, 120, 180, 240, 280, 320)))


def _luma(rgb):
    return rgb @ LUMA


def _to_linear(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _to_srgb(v):
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)


def _exposure_and_white_balance(rgb, stops, temperature, tint):
    if not (stops or temperature or tint):
        return rgb
    t, g = temperature / 100, tint / 100
    gains = 2.0 ** np.array([0.35 * t, -0.2 * g, -0.45 * t])
    gains *= 2.0 ** stops / (gains @ LUMA)
    linear = _to_linear(rgb)
    # Keeps white at white, so highlights roll off instead of clipping.
    return _to_srgb(gains * linear / (1 + (gains - 1) * linear))


def _tones(rgb, light):
    contrast = light.get("contrast", 0) / 200
    rgb = rgb + contrast * (rgb - 0.5) * 4 * rgb * (1 - rgb)
    y = _luma(rgb)
    delta = (
        light.get("highlights", 0) / 100 * 0.14 * 6.75 * y**2 * (1 - y)
        + light.get("shadows", 0) / 100 * 0.14 * 6.75 * (1 - y) ** 2 * y
        + light.get("whites", 0) / 100 * 0.1 * y**3
        + light.get("blacks", 0) / 100 * 0.1 * (1 - y) ** 3
    )
    return np.clip(rgb + delta[..., None], 0, 1)


def curve_values(x, points):
    """Smooth curve through the points that never overshoots them."""
    px, py = np.array(points, dtype=float).T / 255
    h, slope = np.diff(px), np.diff(py) / np.diff(px)
    m = np.concatenate([slope[:1], (slope[:-1] + slope[1:]) / 2, slope[-1:]])
    m[1:-1][slope[:-1] * slope[1:] <= 0] = 0
    for i, s in enumerate(slope):
        if s == 0:
            m[i] = m[i + 1] = 0
        else:
            size = np.hypot(m[i] / s, m[i + 1] / s)
            if size > 3:
                m[i] *= 3 / size
                m[i + 1] *= 3 / size
    x = np.clip(x, px[0], px[-1])
    i = np.clip(np.searchsorted(px, x, side="right") - 1, 0, len(h) - 1)
    t = (x - px[i]) / h[i]
    return ((1 + 2 * t) * (1 - t) ** 2 * py[i] + t * (1 - t) ** 2 * h[i] * m[i]
            + t**2 * (3 - 2 * t) * py[i + 1] + t**2 * (t - 1) * h[i] * m[i + 1])


def _curves(rgb, curve):
    if "master" in curve:
        rgb = curve_values(rgb, curve["master"])
    channels = [curve_values(rgb[..., i], curve[name]) if name in curve else rgb[..., i]
                for i, name in enumerate(("red", "green", "blue"))]
    return np.stack(channels, axis=-1)


def _hue_and_chroma(rgb):
    high, low = rgb.max(-1), rgb.min(-1)
    chroma = high - low
    safe = np.where(chroma > 1e-9, chroma, 1)
    r, g, b = np.moveaxis(rgb, -1, 0)
    hue = np.where(high == r, ((g - b) / safe) % 6,
                   np.where(high == g, (b - r) / safe + 2, (r - g) / safe + 4))
    return np.where(chroma > 1e-9, hue * 60, 0), chroma


def _from_hue(hue):
    """Fully saturated colour for each hue in degrees."""
    offsets = np.array([0, 240, 120])
    return np.clip(np.abs((np.asarray(hue)[..., None] + offsets) % 360 - 180) / 60 - 1, 0, 1)


def _colour_weights(hue):
    names, centres = list(_CENTRES), list(_CENTRES.values()) + [360]
    for i, name in enumerate(names):
        previous = centres[i - 1] if i else centres[-2] - 360
        weight = np.interp(hue, [previous, centres[i], centres[i + 1]], [0, 1, 0])
        if i == 0:
            weight = np.maximum(weight, np.interp(hue, [centres[-2], 360], [0, 1]))
        yield name, weight


def _hsl(rgb, hsl):
    if not hsl:
        return rgb
    hue, chroma = _hue_and_chroma(rgb)
    turn, saturation, lift = np.zeros_like(hue), np.zeros_like(hue), np.zeros_like(hue)
    for name, weight in _colour_weights(hue):
        change = hsl.get(name, {})
        turn += weight * change.get("hue", 0) * 0.3
        saturation += weight * change.get("saturation", 0) / 100
        lift += weight * change.get("luminance", 0) / 100
    low = rgb.min(-1)
    rgb = low[..., None] + chroma[..., None] * _from_hue((hue + turn) % 360)
    y = _luma(rgb)[..., None]
    rgb = y + (rgb - y) * (1 + saturation[..., None])
    return np.clip(rgb + (0.25 * lift * chroma)[..., None], 0, 1)


def _saturation(rgb, saturation, vibrance):
    if not (saturation or vibrance):
        return rgb
    hue, chroma = _hue_and_chroma(rgb)
    # Vibrance favours muted colours and goes easier on skin hues.
    skin = np.interp(hue, [0, 15, 40, 60], [0, 0.5, 0.5, 0])
    factor = (1 + saturation / 100) * (1 + vibrance / 100 * (1 - chroma) * (1 - skin))
    y = _luma(rgb)[..., None]
    return np.clip(y + (rgb - y) * factor[..., None], 0, 1)


def _grading(rgb, grading):
    y = _luma(rgb)
    masks = {"shadows": (1 - y) ** 2, "midtones": 4 * y * (1 - y), "highlights": y**2}
    for zone, settings in grading.items():
        colour = _from_hue(settings.get("hue", 0))
        tint = (colour - colour @ LUMA) * settings.get("saturation", 0) / 100 * 0.25
        rgb = rgb + masks[zone][..., None] * tint
    return np.clip(rgb, 0, 1)


def apply_colour(rgb, preset):
    """Apply every colour step: all but grain and vignette."""
    light, color = preset.get("light", {}), preset.get("color", {})
    rgb = _exposure_and_white_balance(
        np.asarray(rgb, dtype=float), light.get("exposure", 0),
        color.get("temperature", 0), color.get("tint", 0))
    rgb = _curves(_tones(rgb, light), preset.get("curve", {}))
    if preset.get("monochrome"):
        rgb = np.repeat(_luma(rgb)[..., None], 3, axis=-1)
    else:
        rgb = _hsl(rgb, preset.get("hsl", {}))
        rgb = _saturation(rgb, color.get("saturation", 0), color.get("vibrance", 0))
    return _grading(rgb, preset.get("grading", {}))


def apply_effects(rgb, preset, seed=0):
    """Apply grain and vignette to an image of height x width x 3."""
    effects = preset.get("effects", {})
    height, width = rgb.shape[:2]
    if effects.get("vignette"):
        y, x = np.mgrid[-1:1:height * 1j, -1:1:width * 1j]
        edge = np.clip((x**2 + y**2) / 2, 0, 1) ** 1.5
        rgb = rgb * (1 + effects["vignette"] / 100 * 0.7 * edge)[..., None]
    if effects.get("grain"):
        noise = np.random.default_rng(seed).standard_normal((height, width))
        noise = (noise + np.roll(noise, 1, 0) + np.roll(noise, 1, 1)
                 + np.roll(noise, (1, 1), (0, 1))) / 2
        strength = effects["grain"] / 100 * 0.12 * (0.35 + 2.6 * _luma(rgb) * (1 - _luma(rgb)))
        rgb = rgb + (noise * strength)[..., None]
    return np.clip(rgb, 0, 1)


def render(rgb, preset, seed=0):
    return apply_effects(apply_colour(rgb, preset), preset, seed)
