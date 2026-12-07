import pytest

from NiimPrintX.nimmy import models


@pytest.mark.parametrize("text,expected", [
    ("40x12", (40, 12)),
    ("40 x 12", (40, 12)),
    ("109mm x 12.5mm", (109, 12.5)),
    ("50X30", (50, 30)),
])
def test_parse_label_size(text, expected):
    assert models.parse_label_size(text) == expected


@pytest.mark.parametrize("text", ["40", "40x", "axb", "0x12", "40x12x3"])
def test_parse_label_size_invalid(text):
    with pytest.raises(ValueError):
        models.parse_label_size(text)


def test_geometry_matches_gui_canvas():
    # CanvasSelector: label 40x12 mm at 203 dpi, print area = label - 2 mm wide, - 4 mm high
    assert models.label_geometry("d110", 40, 12) == (319, 95, 319 - 15, 95 - 31)


def test_unknown_model_uses_203_dpi():
    assert models.model_dpi("b21") == 203
    assert models.model_dpi("d11_h") == 300


def test_every_label_model_has_printhead_width():
    assert set(models.LABEL_SIZES) <= set(models.PRINTHEAD_PX)
