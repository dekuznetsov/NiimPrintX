"""Label layouts: a QR code with an optional text caption below or to the right of it.

Text is drawn without anti-aliasing, so like the QR code it is pure black and white and the
printer's 1-bit conversion leaves it untouched. The caption sits outside the code's quiet zone.
"""
from PIL import Image, ImageDraw, ImageFont

from .qr import QrError, QrTooLarge, compose_label, fit_qr, make_qr

CAPTION_POSITIONS = ("below", "right")
DEFAULT_FONTS = ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Helvetica.ttc")
MIN_CAPTION_PX = 8  # smaller text is not legible on a 203 dpi head


def load_font(size_px, font=None):
    """A TrueType font at size_px: the given name or path, else a common sans font, else Pillow's own."""
    names = (font,) if font else DEFAULT_FONTS
    for name in names:
        try:
            return ImageFont.truetype(name, size_px)
        except OSError:
            continue
    if font:
        raise QrError(f"Cannot load font {font!r}")
    return ImageFont.load_default(size=size_px)


def text_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def _text_extent(text, font):
    """(x of the leftmost ink or 0, total width): covers glyphs that overhang their advance box."""
    left, _, right, _ = font.getbbox(text, anchor="la")
    x0 = min(0, left)
    return x0, max(1, max(int(round(font.getlength(text))), right) - x0)


def text_width(text, font):
    return _text_extent(text, font)[1]


def render_text(text, font):
    """Render one line of text as a pure black-and-white 'L' image, full line height."""
    x0, width = _text_extent(text, font)
    img = Image.new("L", (width, text_height(font)), 255)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"  # no anti-aliasing: no grey pixels to dither
    draw.text((-x0, 0), text, font=font, fill=0, anchor="la")
    return img


def fit_text(text, size_px, max_width, font=None, max_height=None):
    """Load the font at size_px, shrinking it until the text fits max_width (and max_height).

    Returns the font.
    """
    if "\n" in text:
        raise QrError("Caption must be a single line")
    if size_px < MIN_CAPTION_PX:
        raise QrError(f"Caption size {size_px}px is too small: text under {MIN_CAPTION_PX}px is not legible")
    size = size_px
    while size >= MIN_CAPTION_PX:
        f = load_font(size, font)
        if text_width(text, f) <= max_width and (max_height is None or text_height(f) <= max_height):
            return f
        size -= 1
    raise QrTooLarge(f"Caption {text!r} does not fit {max_width} dots even at {MIN_CAPTION_PX}px text")


def qr_label(data, label_w, label_h, area_w, area_h, *, caption=None, caption_pos="below",
             caption_px=20, font=None, align="center", micro=False, error="L", quiet_zone=2,
             module_px=None, min_module_px=2):
    """Lay out a QR code (and caption) on a white landscape label.

    The code gets the largest whole module size that leaves room for the caption, unless
    module_px is given. Returns (label_image, qr_code, caption_font_or_None).
    """
    if caption_pos not in CAPTION_POSITIONS:
        raise QrError(f"Caption position must be one of {', '.join(CAPTION_POSITIONS)}, got {caption_pos!r}")
    caption = caption or None
    margin_x = (label_w - area_w) // 2  # unprintable band at each end of the label
    qr_kw = dict(micro=micro, error=error, quiet_zone=quiet_zone)

    def make_code(max_px):
        if module_px:
            code = make_qr(data, module_px=module_px, **qr_kw)
            if code.size_px > max_px:
                raise QrTooLarge(f"QR code is {code.size_px} dots, only {max_px} available"
                                 + (" next to the caption" if caption else ""))
            return code
        return fit_qr(data, max_px, min_module_px=min_module_px, **qr_kw)

    if caption is None:
        code = make_code(min(area_w, area_h))
        return compose_label(code.image, label_w, label_h, align=align, margin_x=margin_x), code, None

    if caption_pos == "below":
        f = fit_text(caption, caption_px, area_w, font)
        room = area_h - text_height(f)
        try:
            code = make_code(min(area_w, room))
        except QrTooLarge as e:
            raise QrTooLarge(f"{e} Not enough height for a caption below: try --caption-pos right "
                             f"or a smaller --caption-size.") from e
        text = render_text(caption, f)
        block = Image.new("L", (max(code.size_px, text.width), code.size_px + text.height), 255)
        block.paste(code.image, ((block.width - code.size_px) // 2, 0))
        block.paste(text, ((block.width - text.width) // 2, code.size_px))
    else:
        # Start with the largest code; if the caption does not fit beside it, give up one module
        # at a time (only when sizing automatically).
        max_px = min(area_w, area_h)
        while True:
            code = make_code(max_px)
            gap = code.module_px  # a little air between the quiet zone and the text
            try:
                f = fit_text(caption, caption_px, area_w - code.size_px - gap, font, max_height=area_h)
                break
            except QrTooLarge:
                if module_px or code.module_px <= max(min_module_px, 1):
                    raise
                max_px = code.size_px - 1
        text = render_text(caption, f)
        block = Image.new("L", (code.size_px + gap + text.width, max(code.size_px, text.height)), 255)
        block.paste(code.image, (0, (block.height - code.size_px) // 2))
        block.paste(text, (code.size_px + gap, (block.height - text.height) // 2))

    return compose_label(block, label_w, label_h, align=align, margin_x=margin_x), code, f
