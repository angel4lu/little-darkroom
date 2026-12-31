import xml.etree.ElementTree as ET

from photo_presets.export_lightroom import CRS, GROUP, RDF, export_lightroom

LOOK = {"id": "a-look", "name": "Salt & <Light>", "description": "Text.",
        "light": {"exposure": 0.1, "highlights": -22}, "color": {"temperature": 16},
        "curve": {"master": [[0, 6], [255, 252]], "blue": [[0, 10], [255, 255]]},
        "hsl": {"orange": {"luminance": 6}},
        "grading": {"highlights": {"hue": 42, "saturation": 18}},
        "effects": {"grain": 6, "vignette": -8}}


def parse(preset):
    return ET.fromstring(export_lightroom(preset)).find(f".//{{{RDF}}}Description")


def value(node, key):
    return node.get(f"{{{CRS}}}{key}")


def text(node, key):
    return node.find(f"{{{CRS}}}{key}//{{{RDF}}}li").text


def test_names_and_group_survive_special_characters():
    node = parse(LOOK)
    assert text(node, "Name") == "Salt & <Light>"
    assert text(node, "Group") == GROUP


def test_id_is_stable_and_unique():
    first = value(parse(LOOK), "UUID")
    assert len(first) == 32
    assert first == value(parse({**LOOK, "name": "Other"}), "UUID")
    assert first != value(parse({**LOOK, "id": "b-look"}), "UUID")


def test_values_are_mapped():
    node = parse(LOOK)
    expected = {"Exposure2012": "+0.10", "Highlights2012": "-22", "IncrementalTemperature": "+16",
                "LuminanceAdjustmentOrange": "+6", "SplitToningHighlightHue": "42",
                "SplitToningHighlightSaturation": "18", "GrainAmount": "6",
                "PostCropVignetteAmount": "-8"}
    assert {k: value(node, k) for k in expected} == expected


def test_curves_are_mapped():
    node = parse(LOOK)
    points = [i.text for i in node.findall(f"{{{CRS}}}ToneCurvePV2012//{{{RDF}}}li")]
    assert points == ["0, 6", "255, 252"]
    assert node.find(f"{{{CRS}}}ToneCurvePV2012Blue") is not None


def test_monochrome():
    node = parse({**LOOK, "monochrome": True})
    assert value(node, "ConvertToGrayscale") == "True"
    assert value(node, "LuminanceAdjustmentOrange") is None


def test_a_version_sits_in_the_group_of_its_look():
    node = parse({**LOOK, "name": "Polaroid 600", "group": "Flash and Film"})
    assert text(node, "Name") == "Polaroid 600" and text(node, "Group") == "Flash and Film"
    assert text(node, "Description") == "Text."
