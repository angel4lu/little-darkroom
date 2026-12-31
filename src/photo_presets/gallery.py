"""Build the gallery: every version of each look beside the original, on the public test photos only."""

import html
import os
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image

from .definitions import load_photos
from .engine import render
from .variants import load_variants, look_photos, slug, version_presets

SIZE = 1000
TYPE_NAMES = {
    "face-closeup": "Face close-up", "person-landscape": "Person in a landscape", "selfie": "Selfie",
    "group": "Group", "landscape-day": "Daytime landscape", "landscape-cloudy": "Cloudy landscape",
    "sunset": "Sunset", "night": "Night", "city": "City", "object": "Object", "food": "Food",
    "indoor-warm": "Warm indoor light", "backlit": "Light from behind",
}

RATING_TITLES = {"good": "Best for", "okay": "Also fine", "avoid": "Avoid"}
RATING_WORDS = {"good": "Good here", "okay": "Okay here", "avoid": "Avoid here"}


def _save(rgb, path):
    image = Image.fromarray(np.uint8(np.round(rgb * 255)))
    image.thumbnail((SIZE, SIZE), Image.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=84)  # a new file, so it carries no data about place or device


def _draw(root, folder, job):
    """One photo with every version of the looks it is used for, made at full size and then reduced."""
    photo, versions = job
    file = root / "photos/originals" / photo["file"]
    with Image.open(file) as image:
        original = np.asarray(image.convert("RGB"), dtype=float) / 255
    seed = zlib.crc32(file.stem.encode())
    made = [folder / "original" / f"{photo['id']}.jpg"]
    _save(original, made[0])
    for look, preset in versions:
        path = folder / look / f"{slug(preset['name'])}-{photo['id']}.jpg"
        _save(render(original, preset, seed), path)
        made.append(path)
    return made


def _photo_name(photo):
    return f"{TYPE_NAMES[photo['types'][0]]}, photo by {' '.join(photo['author'].split())}"


def _badge(rating):
    """How well the version suits the photo shown; empty when that type is not rated."""
    return f'<span class="badge {rating or ""}">{RATING_WORDS.get(rating, "")}</span>'


def _card(look, preset, photo):
    e, name = html.escape, preset["name"]
    file = slug(name)
    ratings = {k: r if isinstance(r, dict) else {"rating": r} for k, r in preset.get("ratings", {}).items()}
    lines = ""
    for rating, title in RATING_TITLES.items():
        kinds = [TYPE_NAMES[k] + (f" ({r['note']})" if r.get("note") else "")
                 for k, r in ratings.items() if r["rating"] == rating]
        if kinds:
            lines += f'<li class="{rating}"><b>{title}:</b> {e(", ".join(kinds).capitalize())}</li>'
    marks = " ".join(f"{k}:{r['rating']}" for k, r in ratings.items())
    badge = _badge(ratings.get(photo["types"][0], {}).get("rating"))
    return (f'<article class="card" data-file="{file}" data-name="{e(name)}" data-ratings="{marks}">'
            f'<button type="button" class="shot" aria-label="Compare {e(name)} with the original">'
            f'<img loading="lazy" src="photos/{look}/{file}-{photo["id"]}.jpg" alt="{e(name)}: {e(_photo_name(photo))}"></button>'
            f'<h3>{e(name)} {badge}</h3><p>{e(preset["description"])}</p>'
            + (f'<ul class="ratings">{lines}</ul>' if lines else "")
            + f'<p class="files"><a href="../lightroom/{look}/{file}.xmp" download>Lightroom preset</a></p></article>')


def _section(name, look, photos, presets):
    e, first = html.escape, photos[0]
    thumbs = "".join(
        f'<button type="button" data-photo="{p["id"]}" data-types="{" ".join(p["types"])}" data-name="{e(_photo_name(p))}" '
        f'aria-pressed="{"true" if p is first else "false"}"><img loading="lazy" src="photos/original/{p["id"]}.jpg" alt="{e(_photo_name(p))}"></button>'
        for p in photos)
    original = (f'<div class="card original"><img src="photos/original/{first["id"]}.jpg" alt="Original: {e(_photo_name(first))}">'
                '<h3>Original</h3><p>The photo without any filter.</p></div>')
    return (f'<section id="{name}" data-look="{name}" data-suits="{" ".join(look["suits"])}"><h2>{e(look["name"])}</h2>'
            f'<div class="thumbs" role="group" aria-label="Photo for {e(look["name"])}">{thumbs}</div>'
            f'<div class="grid">{original}{"".join(_card(name, p, first) for p in presets)}</div></section>')


def _credits(photos):
    e = html.escape
    return "".join(
        f'<li><a href="{e(p["source_url"])}">{e(TYPE_NAMES[p["types"][0]])}</a> by {e(" ".join(p["author"].split()))}, '
        f'<a href="{e(p["licence_url"])}">{e(p["licence"])}</a></li>' for p in photos)


def gallery_page(looks, photos):
    e = html.escape
    chosen = {name: look_photos(look, photos) for name, look in looks.items()}
    used = {p["id"] for group in chosen.values() for p in group}
    sections = [_section(name, look, chosen[name], [p for _, p in version_presets(looks, name)])
                for name, look in looks.items()]
    kinds = [k for k in TYPE_NAMES if any(k in look["suits"] for look in looks.values())]
    count = sum(len(look["variants"]) for look in looks.values())
    return _PAGE.format(
        count=f"{len(looks)} looks, {count} versions",
        options="".join(f'<option value="{k}">{e(TYPE_NAMES[k])}</option>' for k in kinds),
        links="".join(f'<a href="#{n}">{e(look["name"])}</a>' for n, look in looks.items()),
        sections="".join(sections), credits=_credits([p for p in photos if p["id"] in used]))


def write_page(root):
    """Write only the page: for new words or ratings, when the pictures stay the same."""
    root = Path(root)
    page = root / "dist/gallery/index.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(gallery_page(load_variants(root), load_photos(root)), encoding="utf-8")


def build_gallery(root):
    """Write dist/gallery/index.html and its pictures; return how many pictures it has."""
    root = Path(root)
    looks, photos = load_variants(root), load_photos(root)
    versions = {}
    for name, preset in version_presets(looks):
        for photo in look_photos(looks[name], photos):
            versions.setdefault(photo["id"], []).append((name, preset))
    folder = root / "dist/gallery/photos"
    jobs = [(p, versions[p["id"]]) for p in photos if p["id"] in versions]
    with ProcessPoolExecutor(min(8, max(1, (os.cpu_count() or 1) // 2), len(jobs))) as pool:
        made = {path for paths in pool.map(partial(_draw, root, folder), jobs) for path in paths}
    for path in folder.rglob("*.jpg"):  # pictures of versions that no longer exist
        if path not in made:
            path.unlink()
    write_page(root)
    return len(made)


_STYLE = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#ececec;color:#1a1a1a;font:16px/1.5 system-ui,sans-serif}
header,main,footer{max-width:1500px;margin:auto;padding:24px}
h1{font-size:32px;line-height:1.2;margin:0 0 8px}
h2{font-size:26px;margin:0 0 12px}
h3{font-size:17px;margin:10px 0 2px}
p{margin:0 0 8px;max-width:70ch}
a{color:#0b4f8a}
:focus-visible{outline:3px solid #0b4f8a;outline-offset:2px}
.bar{position:sticky;top:0;z-index:2;background:#ececec;border-bottom:1px solid #c4c4c4}
.bar div{max-width:1500px;margin:auto;padding:10px 24px;display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center}
select{font:inherit;padding:6px 8px;max-width:100%}
section{padding:28px 0 36px;border-bottom:1px solid #c4c4c4;scroll-margin-top:110px}
.thumbs{display:flex;gap:8px;overflow-x:auto;padding:4px 4px 10px}
.thumbs button{flex:none;padding:0;border:3px solid transparent;border-radius:6px;background:none;cursor:pointer}
.thumbs button[aria-pressed=true]{border-color:#1a1a1a}
.thumbs img{display:block;width:84px;height:84px;object-fit:cover;border-radius:3px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:28px 20px;align-items:start}
.card img{display:block;width:auto;max-width:100%;height:auto;max-height:400px}
.shot{display:block;width:100%;padding:0;border:0;background:none;cursor:zoom-in}
.card p{font-size:15px}
.files{display:flex;flex-wrap:wrap;gap:4px 16px}
.ratings li{margin-bottom:2px}
.badge{display:inline-block;margin-left:4px;padding:1px 8px;border-radius:4px;font-size:13px;font-weight:600;background:#fff;color:#333}
.badge.good{background:#1d5c34;color:#fff}
.badge.avoid{background:#9b1c1c;color:#fff}
.badge:empty{display:none}
.ratings{margin:0 0 8px;padding:0;list-style:none;font-size:14px}
dialog{width:min(1500px,96vw);max-width:none;max-height:96vh;border:0;border-radius:8px;padding:18px;background:#ececec;color:inherit}
dialog::backdrop{background:rgb(0 0 0/.65)}
.top{display:flex;justify-content:space-between;gap:16px;align-items:start;margin-bottom:10px}
.top h2{margin:0}
.top button{font:inherit;padding:8px 16px;cursor:pointer}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
figure{margin:0}
.pair img{display:block;width:100%;max-height:76vh;object-fit:contain;object-position:left top}
footer li{margin-bottom:2px;overflow-wrap:anywhere}
[hidden]{display:none!important}
@media(max-width:700px){.pair{grid-template-columns:1fr}.pair img{max-height:none}.bar{position:static}section{scroll-margin-top:0}}
"""

_SCRIPT = """
const box=document.querySelector('dialog'),kind=document.querySelector('select');
const words={good:'Good here',okay:'Okay here',avoid:'Avoid here'};
function show(section){
  const photo=section.querySelector('.thumbs [aria-pressed=true]'),id=photo.dataset.photo,name=photo.dataset.name;
  const first=section.querySelector('.original img');
  first.src=`photos/original/${id}.jpg`;first.alt=`Original: ${name}`;
  for(const card of section.querySelectorAll('.shot')){
    const c=card.parentElement,img=card.firstElementChild;
    const types=photo.dataset.types.split(' '),type=types.includes(kind.value)?kind.value:types[0];
    const rating=c.dataset.ratings.split(' ').find(r=>r.startsWith(type+':'))?.split(':')[1]||'',badge=c.querySelector('.badge');
    badge.className='badge '+rating;badge.textContent=words[rating]||'';
    img.src=`photos/${section.dataset.look}/${c.dataset.file}-${id}.jpg`;img.alt=`${c.dataset.name}: ${name}`;
  }
}
function pick(button){
  for(const b of button.parentElement.children)b.setAttribute('aria-pressed',b===button);
  show(button.closest('section'));
}
for(const section of document.querySelectorAll('section')){
  section.querySelector('.thumbs').addEventListener('click',e=>{const b=e.target.closest('button');if(b)pick(b)});
  section.querySelector('.grid').addEventListener('click',e=>{
    const shot=e.target.closest('.shot');if(!shot)return;
    const [before,after]=box.querySelectorAll('img'),first=section.querySelector('.original img');
    box.querySelector('h2').textContent=shot.parentElement.dataset.name;
    before.src=first.src;before.alt=first.alt;after.src=shot.firstElementChild.src;after.alt=shot.firstElementChild.alt;
    box.showModal();
  });
}
box.addEventListener('click',e=>{if(e.target===box||e.target.closest('button'))box.close()});
kind.addEventListener('change',()=>{
  for(const section of document.querySelectorAll('section')){
    section.hidden=Boolean(kind.value)&&!section.dataset.suits.split(' ').includes(kind.value);
    document.querySelector(`nav a[href="#${section.id}"]`).hidden=section.hidden;
    const match=[...section.querySelectorAll('.thumbs button')].find(b=>b.dataset.types.split(' ').includes(kind.value));
    if(match)pick(match);
  }
});
"""

_PAGE = ("""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Photo Presets</title><style>""" + _STYLE.replace("{", "{{").replace("}", "}}") + """</style></head><body>
<header><h1>Photo Presets</h1><p>{count}. Choose a photo to see every version of a look on it. Select a version to compare it with the original in large. The label beside each name says how well the version suits the photo you see.</p>
<p>The pictures are approximations: Lightroom can give a slightly different result.</p></header>
<div class="bar"><div><label>What is in your photo? <select><option value="">Show every look</option>{options}</select></label><nav aria-label="Looks" style="display:flex;flex-wrap:wrap;gap:4px 16px">{links}</nav></div></div>
<main>{sections}</main>
<footer><h2>Photo credits</h2><p>Every photo was made smaller and every version has a filter applied. Edited versions of CC BY-SA photos keep that same licence.</p><ul>{credits}</ul></footer>
<dialog aria-label="Compare with the original"><div class="top"><h2></h2><button type="button">Close</button></div><div class="pair"><figure><img alt=""><figcaption>Original</figcaption></figure><figure><img alt=""><figcaption>With the filter</figcaption></figure></div></dialog>
<script>""" + _SCRIPT.replace("{", "{{").replace("}", "}}") + """</script></body></html>
""")
