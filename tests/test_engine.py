import numpy as np
import pytest

from photo_presets.engine import apply_colour, apply_effects, curve_values, render

RNG = np.random.default_rng(1)
PIXELS = RNG.random((40, 60, 3))
GREY = np.repeat(np.linspace(0, 1, 101)[:, None], 3, axis=1)


def luma(rgb):
    return rgb @ [0.2126, 0.7152, 0.0722]


def colour_spread(rgb):
    return (rgb.max(-1) - rgb.min(-1)).mean()


def test_empty_preset_changes_nothing():
    np.testing.assert_allclose(render(PIXELS, {}), PIXELS, atol=1e-9)


def test_neutral_hsl_changes_nothing():
    np.testing.assert_allclose(apply_colour(PIXELS, {"hsl": {"red": {"hue": 0}}}), PIXELS, atol=1e-9)


@pytest.mark.parametrize(("key", "tone"), [
    ("exposure", 50), ("highlights", 70), ("shadows", 30), ("whites", 95), ("blacks", 5)])
def test_light_direction(key, tone):
    amount = 1 if key == "exposure" else 40
    up = apply_colour(GREY, {"light": {key: amount}})
    down = apply_colour(GREY, {"light": {key: -amount}})
    assert up[tone, 0] > GREY[tone, 0] > down[tone, 0]


def test_contrast_direction():
    out = apply_colour(GREY, {"light": {"contrast": 50}})
    assert out[25, 0] < 0.25 and out[75, 0] > 0.75


@pytest.mark.parametrize("light", [
    {"contrast": 100}, {"contrast": -100}, {"highlights": 100}, {"highlights": -100},
    {"shadows": 100}, {"shadows": -100}, {"exposure": 2}, {"exposure": -2}])
def test_tones_never_reverse(light):
    assert (np.diff(apply_colour(GREY, {"light": light})[:, 0]) >= -1e-9).all()


def test_temperature_and_tint_direction():
    warm = apply_colour(GREY, {"color": {"temperature": 40}})[50]
    assert warm[0] > warm[1] > warm[2]
    magenta = apply_colour(GREY, {"color": {"tint": 40}})[50]
    assert magenta[1] < magenta[0]


@pytest.mark.parametrize("key", ["saturation", "vibrance"])
def test_saturation_direction(key):
    more = colour_spread(apply_colour(PIXELS, {"color": {key: 40}}))
    less = colour_spread(apply_colour(PIXELS, {"color": {key: -40}}))
    assert more > colour_spread(PIXELS) > less


def test_hsl_changes_only_its_colour():
    blue, orange = np.array([[0.2, 0.2, 0.8]]), np.array([[0.8, 0.5, 0.2]])
    preset = {"hsl": {"blue": {"saturation": -50}}}
    assert colour_spread(apply_colour(blue, preset)) < colour_spread(blue)
    np.testing.assert_allclose(apply_colour(orange, preset), orange, atol=1e-9)


def test_hue_shift_turns_red_towards_yellow():
    out = apply_colour(np.array([[0.8, 0.2, 0.2]]), {"hsl": {"red": {"hue": 50}}})[0]
    assert out[1] > out[2]


def test_curve_passes_through_points_without_overshoot():
    points = [[0, 20], [64, 60], [192, 200], [255, 240]]
    x = np.linspace(0, 1, 256)
    y = curve_values(x, points)
    np.testing.assert_allclose(y[[0, 64, 192, 255]] * 255, [20, 60, 200, 240], atol=1e-6)
    assert (np.diff(y) >= 0).all()


def test_grading_puts_each_colour_in_its_zone():
    out = apply_colour(GREY, {"grading": {"shadows": {"hue": 240, "saturation": 60},
                                          "highlights": {"hue": 40, "saturation": 60}}})
    assert out[15, 2] > out[15, 0] and out[85, 0] > out[85, 2]


def test_monochrome_has_no_colour():
    assert colour_spread(apply_colour(PIXELS, {"monochrome": True})) == pytest.approx(0)


def test_effects():
    flat = np.full((80, 120, 3), 0.5)
    dark = apply_effects(flat, {"effects": {"vignette": -50}})
    assert dark[0, 0, 0] < 0.4 and dark[40, 60, 0] == pytest.approx(0.5, abs=0.01)
    grain = {"effects": {"grain": 50}}
    grainy = apply_effects(flat, grain, seed=3)
    assert grainy.std() > 0.02 and abs(luma(grainy).mean() - 0.5) < 0.01
    np.testing.assert_array_equal(grainy, apply_effects(flat, grain, seed=3))
