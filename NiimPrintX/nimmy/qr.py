"""QR code rendering for thermal labels.

A thermal printer prints whole dots, and the print path turns grey pixels into
dither noise. So a QR code is drawn here pixel-exact: every module is a whole
number of dots and every pixel is pure black (0) or pure white (255).
"""
from dataclasses import dataclass

import segno
from PIL import Image

ERROR_LEVELS = ("L", "M", "Q", "H")


class QrError(ValueError):
    """The QR code cannot be made from the given data and options."""


class QrTooLarge(QrError):
    """The QR code does not fit the available space."""


@dataclass(frozen=True)
class QrCode:
    image: Image.Image   # mode "L", only 0 and 255
    designator: str      # e.g. "2-L" or "M3-M"
    micro: bool
    modules: int         # symbol side in modules, without the quiet zone
    module_px: int
    quiet_zone: int      # in modules

    @property
    def size_px(self):
        return self.image.width


def _symbol(data, micro, error):
    if not data:
        raise QrError("QR data is empty")
    error = error.upper()
    if error not in ERROR_LEVELS:
        raise QrError(f"Error correction must be one of {', '.join(ERROR_LEVELS)}, got {error!r}")
    try:
        if micro:
            return segno.make_micro(data, error=error)
        return segno.make_qr(data, error=error)
    except segno.DataOverflowError as e:
        kind = "Micro QR" if micro else "QR"
        raise QrTooLarge(f"Data too long for {kind} with error correction {error}: {e}") from e
    except ValueError as e:
        # e.g. error level H is not available for Micro QR
        raise QrError(str(e)) from e


def side_px(modules, module_px, quiet_zone):
    return (modules + 2 * quiet_zone) * module_px


def _render(symbol, module_px, quiet_zone):
    rows = list(symbol.matrix)  # 1 = dark module
    n = len(rows)
    raw = bytes(0 if dark else 255 for row in rows for dark in row)
    img = Image.frombytes("L", (n, n), raw)
    if quiet_zone:
        framed = Image.new("L", (n + 2 * quiet_zone,) * 2, 255)
        framed.paste(img, (quiet_zone, quiet_zone))
        img = framed
    if module_px != 1:
        img = img.resize((img.width * module_px,) * 2, Image.Resampling.NEAREST)
    return img


def make_qr(data, *, micro=False, error="L", module_px=2, quiet_zone=2):
    """Render data as a QR code with a fixed module size in dots."""
    if module_px < 1:
        raise QrError("Module size must be at least 1 dot")
    if quiet_zone < 0:
        raise QrError("Quiet zone cannot be negative")
    symbol = _symbol(data, micro, error)
    modules = symbol.symbol_size(border=0)[0]
    return QrCode(
        image=_render(symbol, module_px, quiet_zone),
        designator=symbol.designator,
        micro=symbol.is_micro,
        modules=modules,
        module_px=module_px,
        quiet_zone=quiet_zone,
    )


def fit_qr(data, max_px, *, micro=False, error="L", quiet_zone=2, min_module_px=2, max_module_px=None):
    """Render data with the largest whole module size whose code fits in max_px dots.

    Raises QrTooLarge when even min_module_px does not fit.
    """
    symbol = _symbol(data, micro, error)
    modules = symbol.symbol_size(border=0)[0]
    total = modules + 2 * quiet_zone
    module_px = max_px // total
    if max_module_px is not None:
        module_px = min(module_px, max_module_px)
    if module_px < max(min_module_px, 1):
        need = side_px(modules, max(min_module_px, 1), quiet_zone)
        raise QrTooLarge(
            f"{symbol.designator} code is {modules}x{modules} modules: needs {need} dots "
            f"at {max(min_module_px, 1)} dots/module, only {max_px} available. "
            f"Shorten the data, use a wider label or try Micro QR."
        )
    return QrCode(
        image=_render(symbol, module_px, quiet_zone),
        designator=symbol.designator,
        micro=symbol.is_micro,
        modules=modules,
        module_px=module_px,
        quiet_zone=quiet_zone,
    )


def compose_label(qr_image, label_w, label_h, align="center", margin_x=0):
    """Place an image (a QR code, or a code with its caption) on a white landscape label.

    The image is centred vertically; align is 'left', 'center' or 'right'. With left/right the side
    margin matches the top/bottom one when there is room, but never goes below margin_x (the
    unprintable edge) nor pushes the image off the label.
    """
    if qr_image.width > label_w - 2 * margin_x or qr_image.height > label_h:
        raise QrTooLarge(f"Content {qr_image.width}x{qr_image.height}px does not fit a {label_w}x{label_h}px label")
    label = Image.new("L", (label_w, label_h), 255)
    y = (label_h - qr_image.height) // 2
    lo, hi = margin_x, label_w - qr_image.width - margin_x
    if align == "left":
        x = min(max(y, lo), hi)
    elif align == "right":
        x = min(max(label_w - qr_image.width - y, lo), hi)
    elif align == "center":
        x = (label_w - qr_image.width) // 2
    else:
        raise QrError(f"Unknown alignment {align!r}")
    label.paste(qr_image, (x, y))
    return label
