import pytest
import zxingcpp
from PIL import Image

from NiimPrintX.nimmy import models
from NiimPrintX.nimmy.printer import PrinterClient
from NiimPrintX.nimmy.qr import QrError, QrTooLarge, compose_label, fit_qr, make_qr, side_px

URL = "https://example.com/abc"


def decode(img, micro=False):
    fmt = zxingcpp.BarcodeFormat.MicroQRCode if micro else zxingcpp.BarcodeFormat.QRCode
    results = zxingcpp.read_barcodes(img.convert("L"), formats=fmt)
    return [r.text for r in results]


def printed_bitmap(image):
    """Rebuild the bitmap from the 0x85 line packets the printer would receive."""
    packets = list(PrinterClient._encode_image(None, image))
    width = image.width
    rows = []
    for pkt in packets:
        line = pkt.data[6:]  # 6-byte header: row number, 3 counts, 1
        bits = int.from_bytes(line, "big")
        # bit 1 = burn a dot (black). _encode_image right-aligns the row in its bytes, so when the
        # width is not a multiple of 8 the leading pad bits come first: pixel x is bit (width-1-x).
        rows.append(bytes(0 if (bits >> (width - 1 - x)) & 1 else 255 for x in range(width)))
    return Image.frombytes("L", (width, len(rows)), b"".join(rows))


def test_pixels_are_pure_black_and_white():
    code = make_qr(URL, module_px=3)
    assert code.image.mode == "L"
    assert set(code.image.getdata()) == {0, 255}


@pytest.mark.parametrize("module_px,quiet", [(1, 0), (2, 2), (3, 4)])
def test_size_is_whole_modules(module_px, quiet):
    code = make_qr(URL, module_px=module_px, quiet_zone=quiet)
    assert code.image.size == (side_px(code.modules, module_px, quiet),) * 2
    assert code.modules == 25  # version 2


def test_modules_are_solid_blocks():
    code = make_qr(URL, module_px=3, quiet_zone=0)
    px = code.image.load()
    for my in range(code.modules):
        for mx in range(code.modules):
            block = {px[mx * 3 + dx, my * 3 + dy] for dx in range(3) for dy in range(3)}
            assert len(block) == 1


def test_quiet_zone_is_white():
    code = make_qr(URL, module_px=2, quiet_zone=2)
    img = code.image
    border = 4
    for x in range(img.width):
        for y in list(range(border)) + list(range(img.height - border, img.height)):
            assert img.getpixel((x, y)) == 255
            assert img.getpixel((y, x)) == 255


def test_decodes():
    assert decode(make_qr(URL, module_px=2).image) == [URL]


def test_micro_decodes():
    code = make_qr("A1-B2-C3", micro=True, module_px=3)
    assert code.micro and code.designator.startswith("M")
    assert decode(code.image, micro=True) == ["A1-B2-C3"]


def test_fit_picks_largest_module():
    code = fit_qr(URL, 88)  # 25 + 2*2 = 29 modules -> 3 dots each
    assert code.module_px == 3
    assert code.size_px == 87


def test_fit_respects_max_module():
    assert fit_qr(URL, 500, max_module_px=4).module_px == 4


def test_fit_too_large():
    with pytest.raises(QrTooLarge, match="needs 66 dots"):
        fit_qr("https://github.com/labbots/NiimPrintX/releases/latest", 64)


def test_overflow_raises_too_large():
    with pytest.raises(QrTooLarge):
        make_qr("x" * 100, micro=True)


@pytest.mark.parametrize("kwargs", [{"error": "Z"}, {"module_px": 0}, {"quiet_zone": -1}])
def test_bad_options(kwargs):
    with pytest.raises(QrError):
        make_qr(URL, **kwargs)


def test_empty_data():
    with pytest.raises(QrError):
        make_qr("")


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_compose_label(align):
    code = make_qr(URL, module_px=2)
    label = compose_label(code.image, 319, 95, align=align)
    assert label.size == (319, 95)
    assert set(label.getdata()) == {0, 255}
    assert decode(label) == [URL]


def test_compose_label_too_small():
    with pytest.raises(QrTooLarge):
        compose_label(make_qr(URL, module_px=4).image, 319, 95)


@pytest.mark.parametrize("model,size,micro,data", [
    ("d110", (40, 12), False, URL),
    ("d110", (30, 15), False, URL),
    ("d11_h", (40, 12), False, "https://github.com/labbots/NiimPrintX/releases/latest"),
    ("d110", (40, 12), True, "A1-B2-C3"),
])
def test_survives_print_encoding(model, size, micro, data):
    """The bitmap sent to the printer (after rotation and 1-bit conversion) still decodes, bit-exact."""
    label_w, label_h, area_w, area_h = models.label_geometry(model, *size)
    code = fit_qr(data, min(area_w, area_h), micro=micro)
    label = compose_label(code.image, label_w, label_h)
    image = label.rotate(-90, Image.NEAREST, expand=True)  # as the CLI and GUI do

    printed = printed_bitmap(image)
    assert printed.tobytes() == image.tobytes()
    assert decode(printed, micro=micro) == [data]
