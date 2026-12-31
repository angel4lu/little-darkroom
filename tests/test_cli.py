from pathlib import Path
from shutil import copytree
from zipfile import ZipFile

import yaml

from photo_presets.cli import main

ROOT = Path(__file__).parents[1]


def project(tmp_path):
    for name in ("photos", "presets"):
        copytree(ROOT / name, tmp_path / name)
    return tmp_path


def test_drafts_need_the_draft_option(tmp_path, capsys):
    root = project(tmp_path)
    path = root / "presets/honey-hour.yaml"
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "status": "draft"}))
    command = ["--root", str(root), "export", "--preset", "honey-hour"]
    assert main(command) == 1
    assert "honey-hour.yaml: status" in capsys.readouterr().err
    assert not (root / "dist").exists()
    assert main([*command, "--draft"]) == 0
    made = {p.relative_to(root / "dist").as_posix() for p in (root / "dist").rglob("*.*")}
    assert made == {"lightroom/honey-hour.xmp"}


def test_check_reports_file_and_field(tmp_path, capsys):
    root = project(tmp_path)
    (root / "photos/originals/food-bowl.jpg").unlink()
    (root / "presets/broken.yaml").write_text("id: broken\nshine: 1\n")
    assert main(["--root", str(root), "check"]) == 1
    assert "broken.yaml: shine: unknown field" in capsys.readouterr().err
    (root / "presets/broken.yaml").unlink()
    assert main(["--root", str(root), "check"]) == 1
    assert "food-bowl: file" in capsys.readouterr().err


def test_unknown_preset_fails(tmp_path, capsys):
    assert main(["--root", str(project(tmp_path)), "render", "--preset", "nope"]) == 1
    assert "nope not found" in capsys.readouterr().err


def test_every_version_is_exported_in_the_folder_of_its_look(tmp_path, capsys):
    root = project(tmp_path)
    assert main(["--root", str(root), "export", "--versions", "--look", "nope"]) == 1
    assert "nope not found" in capsys.readouterr().err
    assert main(["--root", str(root), "export", "--versions", "--look", "clear-day"]) == 0
    made = {p.relative_to(root / "dist").as_posix() for p in (root / "dist").rglob("*.*")}
    assert made == {f"lightroom/clear-day/{name}.xmp" for name in ("minimal", "airy", "kodak-easyshare",
                                                                    "canon-g7-x", "classic", "blue-ccd")}


def test_release_makes_one_zip_per_look_and_one_with_all(tmp_path):
    root = project(tmp_path)
    assert main(["--root", str(root), "release"]) == 0
    files = {p.name: ZipFile(p).namelist() for p in (root / "dist/release").iterdir()}
    assert {name: len(presets) for name, presets in files.items()} == {
        "Clear-Day.zip": 6, "Honey-to-Neon.zip": 9, "Flash-and-Film.zip": 8, "After-Rain.zip": 4, "Pencil-and-Ink.zip": 5,
        "All-Filters.zip": 32}
    assert "Clear Day/Canon G7 X.xmp" in files["Clear-Day.zip"]
    assert sorted(files.pop("All-Filters.zip")) == sorted(n for names in files.values() for n in names)
    readme = (Path(__file__).parents[1] / "README.md").read_text()
    assert all(f"/{name})" in readme for name in [*files, "All-Filters.zip"])
