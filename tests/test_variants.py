from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from photo_presets.cli import _photo_jobs
from photo_presets.definitions import DefinitionError, load_photos
from photo_presets.engine import apply_colour
from photo_presets.variants import (load_variants, look_photos, photo_sheet, private_files, slug,
                                    version_presets)

ROOT = Path(__file__).parents[1]
LOOKS = load_variants(ROOT)
STEPS = np.linspace(0.05, 0.95, 7)
COLOURS = np.stack(np.meshgrid(STEPS, STEPS, STEPS), axis=-1).reshape(-1, 3)


@pytest.mark.parametrize("name", LOOKS)
def test_each_look_offers_visibly_different_variants(name):
    variants = LOOKS[name]["variants"]
    assert len(variants) >= 2
    results = {k: apply_colour(COLOURS, v["preset"]) for k, v in variants.items()}
    for a, b in combinations(results, 2):
        assert np.abs(results[a] - results[b]).mean() * 255 > 4, f"{a} and {b} are too similar"


@pytest.mark.parametrize("name", LOOKS)
def test_each_look_is_judged_on_enough_suitable_photos(name):
    look = LOOKS[name]
    chosen = look_photos(look, load_photos(ROOT))
    assert len(chosen) >= 6
    assert all(set(p["types"]) & set(look["suits"]) for p in chosen)
    assert set(look["suits"]) <= {t for p in chosen for t in p["types"]}


def test_hand_picked_photos_win_and_unknown_ids_fail():
    photos = load_photos(ROOT)
    look = {"name": "X", "suits": ["night"], "photos": ["beach-day", "old-alley"]}
    assert [p["id"] for p in look_photos(look, photos)] == ["beach-day", "old-alley"]
    with pytest.raises(DefinitionError, match="unknown nope"):
        look_photos({**look, "photos": ["nope"]}, photos)


def test_private_images_are_found_only_for_their_look(tmp_path):
    folder = tmp_path / "private/pins-base/honey-to-neon"
    folder.mkdir(parents=True)
    (folder / "a.png").touch()
    (folder / "notes.txt").touch()
    assert [p.name for p in private_files(tmp_path, "honey-to-neon")] == ["a.png"]
    assert private_files(tmp_path, "ink") == []


@pytest.mark.parametrize("size, columns", [((300, 400), 5), ((400, 300), 3)])
def test_photo_sheet_fits_the_original_and_every_variant(tmp_path, size, columns):
    Image.new("RGB", size, "grey").save(tmp_path / "a.png")
    look = LOOKS["honey-to-neon"]
    sheet = photo_sheet(look, tmp_path / "a.png")
    tile = (480, 640) if columns == 5 else (800, 600)
    rows = -(-(len(look["variants"]) + 1) // columns)
    assert sheet.size == ((tile[0] + 12) * columns + 12, (tile[1] + 44) * rows + 12)


def test_private_images_only_reach_the_private_folder(tmp_path):
    folder = tmp_path / "private/pins-base/honey-to-neon"
    folder.mkdir(parents=True)
    (folder / "a.png").touch()
    jobs = _photo_jobs(tmp_path, load_photos(ROOT), "honey-to-neon", LOOKS["honey-to-neon"])
    private = [path for path, file in jobs if folder in file.parents]
    assert private == [tmp_path / "private/variants/honey-to-neon/pin-01.jpg"]


def test_every_version_becomes_a_preset_with_its_own_id_and_file_name():
    versions = list(version_presets(LOOKS))
    assert len({preset["id"] for _, preset in versions}) == len(versions) >= 14
    assert slug("Polaroid i-Type hazy") == "polaroid-i-type-hazy" and slug("Canon G7 X") == "canon-g7-x"
    look, preset = next(v for v in versions if v[1]["name"] == "Canon G7 X")
    assert (look, preset["id"], preset["group"]) == ("clear-day", "clear-day-canon-g7-x", "Clear Day")
    assert {look for look, _ in version_presets(LOOKS, "clear-day")} == {"clear-day"}


def test_two_versions_of_a_look_cannot_share_a_name(tmp_path):
    folder = tmp_path / "presets/variants"
    folder.mkdir(parents=True)
    text = (ROOT / "presets/variants/clear-day.yaml").read_text()
    folder.joinpath("clear-day.yaml").write_text(text.replace("label: Minimal", "label: airy!"))
    with pytest.raises(DefinitionError, match="clear-day.yaml: label"):
        load_variants(tmp_path)
