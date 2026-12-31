"""Compare several variants of a look side by side, so one can be chosen."""

import re
import zlib
from functools import partial
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .definitions import PHOTO_TYPES, DefinitionError, preset_problems
from .engine import render

WIDTH, HEIGHT, HEAD = 300, 225, 46
PER_TYPE = 5
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


def load_variants(root):
    looks, problems = {}, []
    for path in sorted((Path(root) / "presets/variants").glob("*.yaml")):
        look = yaml.safe_load(path.read_text(encoding="utf-8"))
        suits = look.get("suits") or []
        if not suits or set(suits) - set(PHOTO_TYPES):
            problems.append(f"{path.name}: suits: needs known photo types")
        if not isinstance(look.get("photos", []), list):
            problems.append(f"{path.name}: photos: must be a list of photo ids")
        names = [slug(variant.get("label", "")) for variant in look["variants"].values()]
        if "" in names or len(set(names)) < len(names):
            problems.append(f"{path.name}: label: every version needs a name of its own")
        for letter, variant in look["variants"].items():
            preset = {"id": path.stem, "name": look["name"], "family": look["family"],
                      "status": "draft", "description": variant["idea"],
                      **{k: v for k, v in variant.items() if k not in ("label", "idea")}}
            problems += preset_problems(preset, f"{path.name}: {letter}")
            variant["preset"] = preset
        looks[path.stem] = look
    if problems:
        raise DefinitionError(problems)
    return looks


def slug(label):
    """A version's name as part of a file name."""
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def version_presets(looks, wanted=None):
    """Every version as a preset of its own, for the export files: (look id, preset)."""
    for name, look in looks.items():
        if wanted in (None, name):
            for variant in look["variants"].values():
                yield name, {**variant["preset"], "id": f"{name}-{slug(variant['label'])}",
                             "name": variant["label"], "group": look["name"]}


def look_photos(look, photos):
    """The test photos a look is judged on.

    A hand-picked `photos` list wins. Without one, photos are taken by the
    types the look suits, phone photos first; a look for every type takes
    fewer of each, to keep its sheet readable.
    """
    if look.get("photos"):
        known = {p["id"]: p for p in photos}
        missing = [i for i in look["photos"] if i not in known]
        if missing:
            raise DefinitionError([f"{look['name']}: photos: unknown {', '.join(missing)}"])
        return [known[i] for i in look["photos"]]
    limit = 1 if len(look["suits"]) == len(PHOTO_TYPES) else PER_TYPE
    ordered = sorted(photos, key=lambda p: p["kind"] != "phone")
    chosen = []
    for kind in look["suits"]:
        chosen += [p for p in ordered if kind in p["types"]][:limit]
    return list({p["id"]: p for p in chosen}.values())


def private_files(root, name):
    """Images the owner saved for this look. They are never published."""
    folder = Path(root) / "private/pins-base" / name
    return sorted(p for p in folder.glob("*") if p.suffix.lower() in IMAGE_TYPES)


def _preview(preset, scale):
    """Soften grain to match how it looks in a full-size photo."""
    effects = preset.get("effects", {})
    return {**preset, "effects": {**effects, "grain": effects.get("grain", 0) * scale}}


def _tile(rgb):
    image = Image.fromarray(np.uint8(np.round(rgb * 255)))
    image.thumbnail((WIDTH - 6, HEIGHT - 6), Image.LANCZOS)
    tile = Image.new("RGB", (WIDTH, HEIGHT), "white")
    tile.paste(image, ((WIDTH - image.width) // 2, (HEIGHT - image.height) // 2))
    return tile


def _row(look, file):
    with Image.open(file) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        scale = 640 / max(image.size)
        image.thumbnail((640, 640), Image.LANCZOS)
        original = np.asarray(image, dtype=float) / 255
    seed = zlib.crc32(Path(file).stem.encode())
    return [_tile(original)] + [_tile(render(original, _preview(v["preset"], min(scale, 1)), seed))
                                for v in look["variants"].values()]


def variant_sheet(look, files, run=map):
    """One row per image file; the original first, then each variant.

    `run` maps the rows, so a process pool can share the work.
    """
    variants = look["variants"]
    sheet = Image.new("RGB", (WIDTH * (len(variants) + 1), HEAD + HEIGHT * len(files)), "white")
    draw, font = ImageDraw.Draw(sheet), ImageFont.load_default(20)
    heads = ["Original"] + [f"{letter}  {v['label']}" for letter, v in variants.items()]
    for column, head in enumerate(heads):
        draw.text((column * WIDTH + 8, 12), head, fill="black", font=font)
    for row, tiles in enumerate(run(partial(_row, look), files)):
        for column, tile in enumerate(tiles):
            sheet.paste(tile, (column * WIDTH, HEAD + row * HEIGHT))
    return sheet


def photo_sheet(look, file):
    """One image file in large tiles: the original first, then each variant."""
    with Image.open(file) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
    full = max(image.size)
    tall = image.height > image.width
    columns, box = (5, (480, 860)) if tall else (3, (800, 600))
    image = ImageOps.contain(image, box, Image.LANCZOS)
    scale = min(max(image.size) / full, 1)
    original = np.asarray(image, dtype=float) / 255
    seed = zlib.crc32(Path(file).stem.encode())
    tiles = [("Original", original)]
    for letter, variant in look["variants"].items():
        tiles.append((f"{letter}  {variant['label']}",
                      render(original, _preview(variant["preset"], scale), seed)))
    gap, head = 12, 44
    width, height = image.width + gap, image.height + head
    rows = -(-len(tiles) // columns)
    sheet = Image.new("RGB", (width * columns + gap, height * rows + gap), "white")
    draw, font = ImageDraw.Draw(sheet), ImageFont.load_default(28)
    for number, (label, tile) in enumerate(tiles):
        x, y = gap + number % columns * width, number // columns * height
        draw.text((x, y + 5), label, fill="black", font=font)
        sheet.paste(Image.fromarray(np.uint8(np.round(tile * 255))), (x, y + head))
    return sheet
