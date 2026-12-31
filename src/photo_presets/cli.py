"""Command line: check, render and export presets."""

import argparse
import os
import sys
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image

from .definitions import DefinitionError, load_photos, load_presets
from .engine import render
from .export_lightroom import export_lightroom
from .gallery import build_gallery, write_page
from .variants import (load_variants, look_photos, photo_sheet, private_files, slug, variant_sheet,
                       version_presets)


def _pick(items, wanted, kind):
    chosen = [i for i in items if wanted in (None, i["id"])]
    if not chosen:
        raise DefinitionError([f"{kind}: {wanted or 'none'} not found"])
    return chosen


def _render_photo(root, presets, photo):
    with Image.open(root / "photos/originals" / photo["file"]) as image:
        original = np.asarray(image.convert("RGB"), dtype=float) / 255
    for preset in presets:
        result = render(original, preset, zlib.crc32(photo["id"].encode()))
        path = root / "dist/gallery/images" / preset["id"] / photo["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.uint8(np.round(result * 255))).save(path, quality=88)


def _render(root, presets, photos):
    # A few workers only: each holds several full-size images in memory.
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1, len(photos))) as pool:
        list(pool.map(partial(_render_photo, root, presets), photos))
    print(f"Rendered {len(presets) * len(photos)} previews")


def _export(root, presets, draft):
    waiting = [p["id"] for p in presets if p["status"] == "draft"]
    if waiting and not draft:
        raise DefinitionError(
            [f"{i}.yaml: status: not approved; use --draft to export it" for i in waiting])
    for preset in presets:
        path = root / "dist/lightroom" / f"{preset['id']}.xmp"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(export_lightroom(preset), encoding="utf-8")
        print(path.relative_to(root))


def _export_versions(root, look):
    """A Lightroom preset for every version the owner kept, one folder per look."""
    looks = load_variants(root)
    if look and look not in looks:
        raise DefinitionError([f"look: {look} not found"])
    versions = list(version_presets(looks, look))
    for name, preset in versions:
        path = root / "dist/lightroom" / name / f"{slug(preset['name'])}.xmp"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(export_lightroom(preset), encoding="utf-8")
    print(f"dist/lightroom/: {len(versions)} files")


def _zip_presets(path, versions):
    """Presets in one folder per look; the same bytes for the same presets."""
    with zipfile.ZipFile(path, "w") as archive:
        for preset in versions:
            entry = zipfile.ZipInfo(f"{preset['group']}/{preset['name']}.xmp")  # always the same date
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, export_lightroom(preset))
    print(f"dist/release/{path.name}: {len(versions)} presets")


def _release(root):
    """The downloads: one ZIP per look, and one with every look."""
    looks = load_variants(root)
    folder = root / "dist/release"
    folder.mkdir(parents=True, exist_ok=True)
    for id, look in looks.items():
        _zip_presets(folder / f"{look['name'].replace(' ', '-')}.zip", [p for _, p in version_presets(looks, id)])
    _zip_presets(folder / "All-Filters.zip", [p for _, p in version_presets(looks)])


def _variant_file(root, photos, name, look, run):
    public = [root / "photos/originals" / p["file"] for p in look_photos(look, photos)]
    made = [(root / "dist/variants" / f"{name}.jpg", public)]
    private = private_files(root, name)
    if private:  # the owner's own images stay under private/
        made.append((root / "private/variants" / f"{name}.jpg", private + public))
    for path, files in made:
        path.parent.mkdir(parents=True, exist_ok=True)
        variant_sheet(look, files, run).save(path, quality=90)
    return [path.relative_to(root) for path, _ in made]


def _photo_file(look, job):
    path, file = job
    path.parent.mkdir(parents=True, exist_ok=True)
    photo_sheet(look, file).save(path, quality=92)


def _photo_jobs(root, photos, name, look):
    """One large comparison per photo; the owner's own images stay private."""
    jobs = [(root / "dist/variants" / name / f"{p['id']}.jpg", root / "photos/originals" / p["file"])
            for p in look_photos(look, photos)]
    jobs += [(root / "private/variants" / name / f"pin-{n:02}.jpg", file)
             for n, file in enumerate(private_files(root, name), 1)]
    return jobs


def _variants(root, look):
    looks, photos = load_variants(root), load_photos(root)
    if look and look not in looks:
        raise DefinitionError([f"look: {look} not found"])
    chosen = [(n, v) for n, v in looks.items() if look in (None, n)]
    with ProcessPoolExecutor(min(8, max(1, (os.cpu_count() or 1) // 2))) as pool:
        for name, item in chosen:
            print(*_variant_file(root, photos, name, item, pool.map), sep="\n")
        if look:
            jobs = _photo_jobs(root, photos, look, looks[look])
            list(pool.map(partial(_photo_file, looks[look]), jobs))
            for folder in sorted({path.parent for path, _ in jobs}):
                print(f"{folder.relative_to(root)}/")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="photo-presets")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="validate photos and presets")
    rendering = commands.add_parser("render", help="create previews")
    rendering.add_argument("--preset")
    rendering.add_argument("--photo")
    exporting = commands.add_parser("export", help="create the Lightroom presets")
    exporting.add_argument("--preset")
    exporting.add_argument("--draft", action="store_true", help="include unapproved presets")
    exporting.add_argument("--versions", action="store_true",
                           help="export every version of the looks, in one folder per look")
    exporting.add_argument("--look", help="with --versions: only this look")
    commands.add_parser("release", help="make the ZIP files people download")
    showing = commands.add_parser("gallery", help="build the gallery page and its pictures")
    showing.add_argument("--page", action="store_true", help="only the page, with the pictures it already has")
    comparing = commands.add_parser("variants", help="compare the variants of each look")
    comparing.add_argument("--look")
    args = parser.parse_args(argv)
    try:
        presets, photos = load_presets(args.root), load_photos(args.root)
        if args.command == "variants":
            _variants(args.root, args.look)
        elif args.command == "gallery" and args.page:
            write_page(args.root)
            print("dist/gallery/index.html")
        elif args.command == "gallery":
            print(f"dist/gallery/index.html: {build_gallery(args.root)} pictures")
        elif args.command == "release":
            _release(args.root)
        elif args.command == "check":
            print(f"{len(presets)} presets and {len(photos)} photos are valid")
        elif args.command == "render":
            _render(args.root, _pick(presets, args.preset, "preset"),
                    _pick(photos, args.photo, "photo"))
        elif args.versions:
            _export_versions(args.root, args.look)
        else:
            _export(args.root, _pick(presets, args.preset, "preset"), args.draft)
    except (DefinitionError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0
