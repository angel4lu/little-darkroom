"""Export a preset as a Lightroom XMP preset."""

import uuid
import xml.etree.ElementTree as ET

from .definitions import COLOURS

GROUP = "Photo Presets"
X = "adobe:ns:meta/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"
_XML = "http://www.w3.org/XML/1998/namespace"
_IDS = uuid.UUID("5f0c1c0e-6f0b-4b52-9a55-2d1c1f1b7a10")

for _prefix, _uri in (("x", X), ("rdf", RDF), ("crs", CRS)):
    ET.register_namespace(_prefix, _uri)


def preset_uuid(preset):
    """The same preset id always gives the same Lightroom id."""
    return uuid.uuid5(_IDS, preset["id"]).hex.upper()


def _signed(value):
    return f"{value:+d}" if isinstance(value, int) and value else str(value)


def settings(preset):
    light, color = preset.get("light", {}), preset.get("color", {})
    out = {"ProcessVersion": "11.0"}
    if light.get("exposure"):
        out["Exposure2012"] = f"{light['exposure']:+.2f}"
    for key in ("contrast", "highlights", "shadows", "whites", "blacks"):
        if key in light:
            out[f"{key.title()}2012"] = _signed(light[key])
    if color.get("temperature") or color.get("tint"):
        # Relative values, for JPEG and HEIC photos.
        out["WhiteBalance"] = "Custom"
        out["IncrementalTemperature"] = _signed(color.get("temperature", 0))
        out["IncrementalTint"] = _signed(color.get("tint", 0))
    for key in ("saturation", "vibrance"):
        if key in color:
            out[key.title()] = _signed(color[key])
    if preset.get("monochrome"):
        out["ConvertToGrayscale"] = "True"
    else:
        for colour in COLOURS:
            for key, value in preset.get("hsl", {}).get(colour, {}).items():
                out[f"{key.title()}Adjustment{colour.title()}"] = _signed(value)
    grading = preset.get("grading", {})
    if grading:
        for zone, hue, saturation in (
                ("shadows", "SplitToningShadowHue", "SplitToningShadowSaturation"),
                ("midtones", "ColorGradeMidtoneHue", "ColorGradeMidtoneSat"),
                ("highlights", "SplitToningHighlightHue", "SplitToningHighlightSaturation")):
            out[hue] = str(grading.get(zone, {}).get("hue", 0))
            out[saturation] = str(grading.get(zone, {}).get("saturation", 0))
        out["SplitToningBalance"] = "0"
        out["ColorGradeBlending"] = "50"
    effects = preset.get("effects", {})
    if effects.get("grain"):
        out.update(GrainAmount=str(effects["grain"]), GrainSize="25", GrainFrequency="50")
    if effects.get("vignette"):
        out.update(PostCropVignetteAmount=_signed(effects["vignette"]),
                   PostCropVignetteMidpoint="50", PostCropVignetteFeather="50",
                   PostCropVignetteRoundness="0", PostCropVignetteStyle="1",
                   PostCropVignetteHighlightContrast="0")
    if preset.get("curve"):
        out["ToneCurveName2012"] = "Custom"
    return out


def _text(parent, name, value):
    alt = ET.SubElement(ET.SubElement(parent, f"{{{CRS}}}{name}"), f"{{{RDF}}}Alt")
    item = ET.SubElement(alt, f"{{{RDF}}}li", {f"{{{_XML}}}lang": "x-default"})
    item.text = value


def export_lightroom(preset):
    root = ET.Element(f"{{{X}}}xmpmeta")
    description = ET.SubElement(ET.SubElement(root, f"{{{RDF}}}RDF"), f"{{{RDF}}}Description",
                                {f"{{{RDF}}}about": ""})
    header = {
        "PresetType": "Normal", "Cluster": "", "UUID": preset_uuid(preset),
        "SupportsAmount": "True", "SupportsColor": "True", "SupportsMonochrome": "True",
        "SupportsHighDynamicRange": "True", "SupportsNormalDynamicRange": "True",
        "SupportsSceneReferred": "True", "SupportsOutputReferred": "True",
        "CameraModelRestriction": "", "Copyright": "", "ContactInfo": "", "Version": "15.0",
    }
    for key, value in {**header, **settings(preset), "HasSettings": "True"}.items():
        description.set(f"{{{CRS}}}{key}", value)
    _text(description, "Name", preset["name"])
    _text(description, "ShortName", "")
    _text(description, "SortName", "")
    _text(description, "Group", preset.get("group", GROUP))
    _text(description, "Description", preset["description"])
    for channel, points in preset.get("curve", {}).items():
        suffix = "" if channel == "master" else channel.title()
        curve = ET.SubElement(description, f"{{{CRS}}}ToneCurvePV2012{suffix}")
        sequence = ET.SubElement(curve, f"{{{RDF}}}Seq")
        for x, y in points:
            ET.SubElement(sequence, f"{{{RDF}}}li").text = f"{x}, {y}"
    ET.indent(root, " ")
    return ET.tostring(root, encoding="unicode") + "\n"
