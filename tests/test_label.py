import pytest
import zxingcpp
from PIL import Image

from NiimPrintX.nimmy import models
from NiimPrintX.nimmy.label import MIN_CAPTION_PX, fit_text, load_font, qr_label, render_text
from NiimPrintX.nimmy.qr import QrError, QrTooLarge

URL = "https://example.com/niimprintx"


def geometry(size):
    return models.label_geometry("d110", *size)


def decode(img):
    return [r.text for r in zxingcpp.read_barcodes(img)]


def ink_rows(img):
    """Row indices that contain any black pixel."""
    px = img.load()
    return [y for y in range(img.height) if any(px[x, y] == 0 for x in range(img.width))]


def test_render_text_is_pure_black_and_white():
    img = render_text("Полиця B-3", load_font(20))
    assert img.mode == "L"
    assert set(img.getdata()) == {0, 255}


def test_render_text_has_full_line_height():
    font = load_font(20)
    ascent, descent = font.getmetrics()
    assert render_text("ace", font).height == render_text("Ágy", font).height == ascent + descent


def test_fit_text_shrinks_to_width():
    font = fit_text("a fairly long caption", 40, 100)
    assert font.size < 40
    assert font.getlength("a fairly long caption") <= 100


def test_fit_text_too_long():
    with pytest.raises(QrTooLarge, match="does not fit"):
        fit_text("x" * 200, 20, 50)
    assert MIN_CAPTION_PX >= 6


def test_fit_text_single_line_only():
    with pytest.raises(QrError, match="single line"):
        fit_text("two\nlines", 20, 500)


def test_unknown_font():
    with pytest.raises(QrError, match="Cannot load font"):
        load_font(20, "no-such-font-xyz.ttf")


def test_no_caption_same_as_plain_qr():
    label, code, font = qr_label(URL, *geometry((30, 15)))
    assert font is None and code.module_px == 3
    assert decode(label) == [URL]


def test_caption_below():
    label_w, label_h, area_w, area_h = geometry((30, 15))
    label, code, font = qr_label(URL, label_w, label_h, area_w, area_h, caption="example.com", caption_px=19)
    assert label.size == (label_w, label_h)
    assert set(label.getdata()) == {0, 255}
    assert decode(label) == [URL]
    # code shrank to leave room for the text, and everything stays inside the printable area
    assert code.module_px == 2
    rows = ink_rows(label)
    assert rows[-1] - rows[0] + 1 <= area_h
    # the text is below the code: there is ink under the code's bottom edge
    code_top = (label_h - (code.size_px + font.getmetrics()[0] + font.getmetrics()[1])) // 2
    assert rows[-1] > code_top + code.size_px


def test_caption_below_too_tall_suggests_right():
    with pytest.raises(QrTooLarge, match="caption-pos right"):
        qr_label(URL, *geometry((40, 12)), caption="Shelf B-3", caption_px=20)


def test_caption_right_on_narrow_label():
    label_w, label_h, area_w, area_h = geometry((40, 12))
    label, code, font = qr_label(URL, label_w, label_h, area_w, area_h,
                                 caption="Полиця B-3", caption_pos="right", caption_px=31)
    assert decode(label) == [URL]
    assert set(label.getdata()) == {0, 255}
    # ink to the right of the code
    px = label.load()
    code_right = (label_w - label.width) // 2 + code.size_px
    assert any(px[x, y] == 0 for x in range(code_right + 1, label_w) for y in range(label_h))


def test_caption_right_shrinks_text_to_fit():
    label, code, font = qr_label(URL, *geometry((30, 15)), caption="a much longer caption text",
                                 caption_pos="right", caption_px=40)
    assert font.size < 40
    assert decode(label) == [URL]


def test_fixed_module_too_big_for_caption():
    with pytest.raises(QrTooLarge, match="next to the caption"):
        qr_label(URL, *geometry((30, 15)), caption="x", module_px=3)


def test_bad_caption_position():
    with pytest.raises(QrError):
        qr_label(URL, *geometry((30, 15)), caption="x", caption_pos="above")


def test_caption_survives_rotation_for_printing():
    label, _, _ = qr_label(URL, *geometry((30, 15)), caption="example.com", caption_px=19)
    image = label.rotate(-90, Image.NEAREST, expand=True)
    assert set(image.getdata()) == {0, 255}
    assert decode(image) == [URL]


# --- regressions from code review ---------------------------------------------------------------

def test_caption_size_below_minimum_is_a_clear_error():
    with pytest.raises(QrError, match="too small"):
        qr_label(URL, *geometry((30, 15)), caption="A", caption_px=MIN_CAPTION_PX - 1)


def test_caption_right_never_taller_than_printable_area():
    label_w, label_h, area_w, area_h = geometry((40, 12))
    label, code, font = qr_label(URL, label_w, label_h, area_w, area_h,
                                 caption="B-3", caption_pos="right", caption_px=80)
    assert font.getmetrics()[0] + font.getmetrics()[1] <= area_h
    rows = ink_rows(label)
    margin = (label_h - area_h) // 2
    assert rows[0] >= margin and rows[-1] < label_h - margin


def test_caption_right_shrinks_code_to_make_room():
    # 40 'x' at the smallest font need 160 dots: too wide beside the full-height code (87 dots),
    # but they fit beside a code one module smaller
    label, code, font = qr_label(URL, *geometry((30, 15)), caption="x" * 40, caption_pos="right",
                                 caption_px=MIN_CAPTION_PX)
    assert code.module_px == 2
    assert decode(label) == [URL]


def test_caption_right_fixed_module_does_not_shrink():
    with pytest.raises(QrTooLarge):
        qr_label(URL, *geometry((30, 15)), caption="x" * 40, caption_pos="right",
                 caption_px=MIN_CAPTION_PX, module_px=3)


# --- regressions from the full code review ------------------------------------------------------

@pytest.mark.parametrize("align", ["left", "right"])
def test_wide_block_is_not_cut_off_at_label_edge(align):
    """Reproduced in review: a 298px wide block on a 319px label went to x=-5 (right) or past the
    edge (left), and PIL silently cropped the caption."""
    label_w, label_h, area_w, area_h = geometry((40, 12))
    caption = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123"
    label, code, font = qr_label("hi", label_w, label_h, area_w, area_h, caption=caption,
                                 caption_pos="right", caption_px=32, module_px=1, align=align)
    margin = (label_w - area_w) // 2
    px = label.load()
    ink_cols = [x for x in range(label_w) if any(px[x, y] == 0 for y in range(label_h))]
    assert ink_cols[0] >= margin and ink_cols[-1] < label_w - margin
    block_w = code.size_px + code.module_px + render_text(caption, font).width
    assert ink_cols[-1] - ink_cols[0] + 1 <= block_w


def test_left_align_keeps_square_margin_when_there_is_room():
    label_w, label_h, area_w, area_h = geometry((40, 12))
    label, code, _ = qr_label(URL, label_w, label_h, area_w, area_h, align="left")
    rows = ink_rows(label)
    px = label.load()
    first_col = next(x for x in range(label_w) if any(px[x, y] == 0 for y in range(label_h)))
    assert first_col == rows[0]  # same distance from the left as from the top


def test_render_text_keeps_overhanging_glyphs():
    font = load_font(40)
    for text in ("jump", "fj", "Wolf"):
        img = render_text(text, font)
        left, _, right, _ = font.getbbox(text, anchor="la")
        assert img.width >= right - min(0, left)
