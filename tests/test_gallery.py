import re
from pathlib import Path

import numpy as np
from PIL import Image

from photo_presets.definitions import PHOTO_TYPES, load_photos
from photo_presets.gallery import _draw, gallery_page
from photo_presets.variants import load_variants, version_presets

ROOT = Path(__file__).parents[1]
LOOKS, PHOTOS = load_variants(ROOT), load_photos(ROOT)


def test_page_has_every_version_credits_and_the_approximation_label():
    page = gallery_page(LOOKS, PHOTOS)
    assert page.count('<article class="card"') == len(list(version_presets(LOOKS)))
    assert "approximations" in page
    credits = page[page.index("<h2>Photo credits"):]
    shown = set(re.findall(r'data-photo="([^"]+)"', page))
    for photo in PHOTOS:
        assert (photo["source_url"].replace("&", "&amp;").replace("'", "&#x27;") in credits) == (photo["id"] in shown)
    assert "private" not in page and not re.search(r'src="(https?:|/)', page)


def test_every_version_gets_a_picture(tmp_path):
    (tmp_path / "photos/originals").mkdir(parents=True)
    Image.fromarray(np.full((90, 120, 3), 120, np.uint8)).save(tmp_path / "photos/originals/a.jpg")
    versions = [(look, p) for look, p in version_presets(LOOKS) if p["name"] in ("Airy", "Canon G7 X")]
    made = _draw(tmp_path, tmp_path / "out", ({"id": "a", "file": "a.jpg"}, versions))
    assert {p.relative_to(tmp_path / "out").as_posix() for p in made} == {
        "original/a.jpg", "clear-day/airy-a.jpg", "clear-day/canon-g7-x-a.jpg"}
    assert all(p.is_file() for p in made)


def test_every_version_is_rated_for_each_type_its_look_suits():
    made, good = dict.fromkeys(PHOTO_TYPES, 0), dict.fromkeys(PHOTO_TYPES, 0)
    for look, preset in version_presets(LOOKS):
        assert set(preset["ratings"]) == set(LOOKS[look]["suits"]), preset["name"]
        for kind, rating in preset["ratings"].items():
            made[kind] += 1
            good[kind] += rating == "good"
            assert rating in ("good", "okay") or rating["note"]
    assert min(made.values()) >= 3, made
    assert min(good.values()) >= 1, good


def test_ratings_are_grouped_with_the_reason_to_avoid():
    page = gallery_page(LOOKS, PHOTOS)
    sepia = page[page.index('data-file="sepia"'):page.index('data-file="white-minimal"')]
    assert "<b>Best for:</b> Face close-up, " in sepia and "night:avoid" in sepia
    assert "<b>Avoid:</b> Night (the dark sky turns muddy brown)" in sepia
    assert '<span class="badge good">Good here</span>' in sepia
