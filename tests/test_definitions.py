import copy
from pathlib import Path

import pytest

from photo_presets.definitions import load_photos, load_presets, preset_problems

ROOT = Path(__file__).parents[1]
GOOD = {"id": "a-look", "name": "A Look", "family": "warm", "description": "Text.",
        "status": "draft"}


def problems(**changes):
    return preset_problems({**copy.deepcopy(GOOD), **changes}, "a-look.yaml")


def test_project_files_are_valid():
    assert load_photos(ROOT)
    assert load_presets(ROOT)


def test_minimal_preset_is_valid():
    assert problems() == []


@pytest.mark.parametrize(("changes", "field"), [
    ({"shine": 1}, "shine"),
    ({"light": {"glow": 1}}, "light.glow"),
    ({"light": {"exposure": 2.1}}, "light.exposure"),
    ({"light": {"contrast": True}}, "light.contrast"),
    ({"color": {"tint": "5"}}, "color.tint"),
    ({"color": 3}, "color"),
    ({"hsl": {"pink": {"hue": 1}}}, "hsl.pink"),
    ({"hsl": {"red": {"hue": 101}}}, "hsl.red.hue"),
    ({"grading": {"shadows": {"hue": 361}}}, "grading.shadows.hue"),
    ({"effects": {"grain": -1}}, "effects.grain"),
    ({"apple": {"warmth": 1}}, "apple"),
    ({"curve": {"master": [[0, 0], [0, 255]]}}, "curve.master"),
    ({"curve": {"master": [[0, 0], [255, 256]]}}, "curve.master"),
    ({"monochrome": "yes"}, "monochrome"),
    ({"family": "sepia"}, "family"),
    ({"status": "done"}, "status"),
    ({"name": ""}, "name"),
    ({"id": "A Look"}, "id"),
    ({"ratings": {"night": "great"}}, "ratings.night"),
    ({"ratings": {"moon": "good"}}, "ratings.moon"),
    ({"suits": ["moon"]}, "suits"),
])
def test_bad_values_name_file_and_field(changes, field):
    found = problems(**changes)
    assert len(found) == 1
    assert found[0].startswith(f"a-look.yaml: {field}:")


def test_approval_needs_a_rating_for_every_suited_type():
    assert "suits" in problems(status="approved")[0]
    suits = ["night", "food"]
    found = problems(status="approved", suits=suits, ratings={"night": "good"})
    assert found == ["a-look.yaml: ratings: missing food"]
    assert problems(status="approved", suits=suits, ratings=dict.fromkeys(suits, "good")) == []
