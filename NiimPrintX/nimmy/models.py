"""Printer models and label geometry shared by the CLI and the GUI."""

# Label sizes (mm, width x height) offered per device, plus default density and print resolution.
LABEL_SIZES = {
    "d110": {
        "size": {
            "30mm x 15mm": (30, 15),
            "40mm x 12mm": (40, 12),
            "50mm x 14mm": (50, 14),
            "75mm x 12mm": (75, 12),
            "109mm x 12.5mm": (109, 12.5),
        },
        "density": 3,
        "print_dpi": 203
    },
    "d11": {
        "size": {
            "30mm x 14mm": (30, 14),
            "40mm x 12mm": (40, 12),
            "50mm x 14mm": (50, 14),
            "75mm x 12mm": (75, 12),
            "109mm x 12.5mm": (109, 12.5),
        },
        "density": 3,
        "print_dpi": 203

    },
    "d11_h": {
        "size": {
            "30mm x 14mm": (30, 14),
            "40mm x 12mm": (40, 12),
            "50mm x 14mm": (50, 14),
            "75mm x 12mm": (75, 12),
            "109mm x 12.5mm": (109, 12.5),
        },
        "density": 3,
        "print_dpi": 300
    },
    "d101": {
        "size": {
            "30mm x 14mm": (30, 14),
            "40mm x 12mm": (40, 12),
            "50mm x 14mm": (50, 14),
            "75mm x 12mm": (75, 12),
            "109mm x 12.5mm": (109, 12.5),
        },
        "density": 3,
        "print_dpi": 203

    },
    "b18": {
        "size": {
            "40mm x 14mm": (40, 14),
            "50mm x 14mm": (50, 14),
            "120mm x 14mm": (120, 14),
        },
        "density": 3,
        "print_dpi": 203

    }
}

# Printhead width in dots: the widest image the printer accepts.
PRINTHEAD_PX = {
    "b1": 384,
    "b18": 384,
    "b21": 384,
    "d11": 240,
    "d11_h": 240,
    "d101": 240,
    "d110": 240,
}

# Models limited to density 3 (the CLI clamps higher values).
MAX_DENSITY_3 = ("b18", "d11", "d11_h", "d110")

# Unprintable margins the GUI marks on the canvas (mm).
MARGIN_WIDTH_MM = 2
MARGIN_HEIGHT_MM = 4


def model_dpi(model):
    """Print resolution of a model; 203 dpi when the model has no label table."""
    return LABEL_SIZES.get(model, {}).get("print_dpi", 203)


def mm_to_px(mm, dpi):
    return int(mm / 25.4 * dpi)


def parse_label_size(text):
    """Parse '40x12', '40 x 12' or '40mm x 12mm' into (width_mm, height_mm)."""
    cleaned = text.lower().replace("mm", "").replace(" ", "")
    parts = cleaned.split("x")
    if len(parts) != 2:
        raise ValueError(f"Label size must look like 40x12, got {text!r}")
    width, height = (float(p) for p in parts)
    if width <= 0 or height <= 0:
        raise ValueError(f"Label size must be positive, got {text!r}")
    return width, height


def label_geometry(model, width_mm, height_mm):
    """Label and printable area in dots, the same way the GUI canvas computes them.

    Returns (label_w, label_h, area_w, area_h).
    """
    dpi = model_dpi(model)
    label_w = mm_to_px(width_mm, dpi)
    label_h = mm_to_px(height_mm, dpi)
    area_w = label_w - mm_to_px(MARGIN_WIDTH_MM, dpi)
    area_h = label_h - mm_to_px(MARGIN_HEIGHT_MM, dpi)
    return label_w, label_h, area_w, area_h
