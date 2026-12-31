"""Load and validate test photos and preset definitions."""

import re
from pathlib import Path

import yaml
from PIL import Image

PHOTO_TYPES = (
    "face-closeup", "person-landscape", "selfie", "group", "landscape-day",
    "landscape-cloudy", "sunset", "night", "city", "object", "food",
    "indoor-warm", "backlit",
)
FAMILIES = (
    "minimal", "warm", "cool-moody", "night", "retro-camera", "faded-film",
    "undertone", "black-and-white",
)
STATUSES = ("draft", "approved", "published")
RATINGS = ("good", "okay", "avoid")
COLOURS = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")
CHANNELS = ("master", "red", "green", "blue")

_FULL = (-100, 100)
_RANGES = {
    "light": {"exposure": (-2, 2), "contrast": _FULL, "highlights": _FULL,
              "shadows": _FULL, "whites": _FULL, "blacks": _FULL},
    "color": {k: _FULL for k in ("temperature", "tint", "saturation", "vibrance")},
    "effects": {"grain": (0, 100), "vignette": _FULL},
}
_NESTED = {
    "hsl": (COLOURS, {"hue": _FULL, "saturation": _FULL, "luminance": _FULL}),
    "grading": (("shadows", "midtones", "highlights"),
                {"hue": (0, 360), "saturation": (0, 100)}),
}
_TEXT = ("id", "name", "family", "description", "status")
_FIELDS = {*_TEXT, *_RANGES, *_NESTED, "curve", "monochrome", "suits", "ratings"}
_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_PHOTO_REQUIRED = ("id", "file", "types", "author", "source_url", "licence",
                   "licence_url", "retrieved", "kind")


class DefinitionError(ValueError):
    """One or more problems, each naming its file and field."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def _check_numbers(value, ranges, where, problems):
    if not isinstance(value, dict):
        problems.append(f"{where}: must be a group of fields")
        return
    for key, number in value.items():
        if key not in ranges:
            problems.append(f"{where}.{key}: unknown field")
            continue
        low, high = ranges[key]
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            problems.append(f"{where}.{key}: must be a number")
        elif not low <= number <= high:
            problems.append(f"{where}.{key}: {number} is outside {low} to {high}")


def _check_curve(curve, where, problems):
    if not isinstance(curve, dict):
        problems.append(f"{where}: must be a group of fields")
        return
    for channel, points in curve.items():
        spot = f"{where}.{channel}"
        if channel not in CHANNELS:
            problems.append(f"{spot}: unknown field")
            continue
        valid = isinstance(points, list) and len(points) >= 2 and all(
            isinstance(p, list) and len(p) == 2
            and all(type(v) is int and 0 <= v <= 255 for v in p) for p in points)
        if not valid:
            problems.append(f"{spot}: needs two or more [input, output] points from 0 to 255")
        elif any(b[0] <= a[0] for a, b in zip(points, points[1:])):
            problems.append(f"{spot}: input values must increase")


def _check_ratings(ratings, suits, status, where, problems):
    if not isinstance(ratings, dict):
        problems.append(f"{where}: must be a group of fields")
        return
    for kind, rating in ratings.items():
        if kind not in PHOTO_TYPES:
            problems.append(f"{where}.{kind}: unknown photo type")
            continue
        value = rating
        if isinstance(rating, dict):
            value = rating.get("rating")
            if set(rating) - {"rating", "note"}:
                problems.append(f"{where}.{kind}: only rating and note are allowed")
        if value not in RATINGS:
            problems.append(f"{where}.{kind}: must be one of {', '.join(RATINGS)}")
    missing = [k for k in suits if k not in ratings]
    if status in ("approved", "published") and missing:
        problems.append(f"{where}: missing {', '.join(missing)}")


def preset_problems(preset, file):
    """Return every problem in a preset definition."""
    if not isinstance(preset, dict):
        return [f"{file}: must be a group of fields"]
    problems = [f"{file}: {k}: unknown field" for k in preset if k not in _FIELDS]
    for key in _TEXT:
        if not isinstance(preset.get(key), str) or not preset[key].strip():
            problems.append(f"{file}: {key}: required text")
    if isinstance(preset.get("id"), str) and not _ID.fullmatch(preset["id"]):
        problems.append(f"{file}: id: use lowercase words joined by hyphens")
    for key, allowed in (("family", FAMILIES), ("status", STATUSES)):
        if isinstance(preset.get(key), str) and preset[key] not in allowed:
            problems.append(f"{file}: {key}: must be one of {', '.join(allowed)}")
    for key, ranges in _RANGES.items():
        if key in preset:
            _check_numbers(preset[key], ranges, f"{file}: {key}", problems)
    for key, (names, ranges) in _NESTED.items():
        if key not in preset:
            continue
        if not isinstance(preset[key], dict):
            problems.append(f"{file}: {key}: must be a group of fields")
            continue
        for name, value in preset[key].items():
            if name not in names:
                problems.append(f"{file}: {key}.{name}: unknown field")
            else:
                _check_numbers(value, ranges, f"{file}: {key}.{name}", problems)
    if "curve" in preset:
        _check_curve(preset["curve"], f"{file}: curve", problems)
    if not isinstance(preset.get("monochrome", False), bool):
        problems.append(f"{file}: monochrome: must be true or false")
    suits = preset.get("suits", [])
    if not isinstance(suits, list) or any(kind not in PHOTO_TYPES for kind in suits):
        problems.append(f"{file}: suits: must be a list of known photo types")
        suits = []
    elif not suits and preset.get("status") in ("approved", "published"):
        problems.append(f"{file}: suits: needs at least one photo type")
    _check_ratings(preset.get("ratings", {}), suits, preset.get("status"),
                   f"{file}: ratings", problems)
    return problems


def load_presets(root):
    """Load every preset, or raise with all the problems found."""
    presets, problems, names = [], [], {}
    for path in sorted((Path(root) / "presets").glob("*.yaml")):
        try:
            preset = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            problems.append(f"{path.name}: not valid YAML: {error}")
            continue
        found = preset_problems(preset, path.name)
        if not found:
            if preset["id"] != path.stem:
                found.append(f"{path.name}: id: must match the file name")
            other = names.setdefault(preset["name"].casefold(), path.name)
            if other != path.name:
                found.append(f"{path.name}: name: already used in {other}")
        problems += found
        presets.append(preset)
    if problems:
        raise DefinitionError(problems)
    return presets


def load_photos(root):
    """Load the test photo list, or raise with all the problems found."""
    folder = Path(root) / "photos"
    photos = yaml.safe_load((folder / "photos.yaml").read_text(encoding="utf-8"))
    problems, seen = [], set()
    for photo in photos:
        where = f"photos.yaml: {photo.get('id', '(no id)')}"
        problems += [f"{where}: {k}: required" for k in _PHOTO_REQUIRED if not photo.get(k)]
        if photo.get("id") in seen:
            problems.append(f"{where}: id: used twice")
        seen.add(photo.get("id"))
        problems += [f"{where}: types: unknown type {t}"
                     for t in photo.get("types") or [] if t not in PHOTO_TYPES]
        path = folder / "originals" / str(photo.get("file"))
        if not path.is_file():
            problems.append(f"{where}: file: {path.name} not found")
            continue
        with Image.open(path) as image:
            if image.getexif() or "xmp" in image.info:
                problems.append(f"{where}: file: contains metadata")
    listed = {p.get("file") for p in photos}
    problems += [f"photos.yaml: {p.name} has no entry"
                 for p in sorted((folder / "originals").glob("*")) if p.name not in listed]
    if 2 * sum(p.get("kind") == "phone" for p in photos) <= len(photos):
        problems.append("photos.yaml: most photos must be of kind phone")
    covered = {t for p in photos for t in p.get("types") or []}
    problems += [f"photos.yaml: no photo of type {t}" for t in PHOTO_TYPES if t not in covered]
    if problems:
        raise DefinitionError(problems)
    return photos
