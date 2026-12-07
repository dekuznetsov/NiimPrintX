"""GUI regressions from the full code review."""
import pickle
import threading
import tkinter as tk
from types import SimpleNamespace

import pytest
import zxingcpp
from PIL import Image

from NiimPrintX.nimmy import models
from NiimPrintX.ui.widget import FileMenu as file_menu_module
from NiimPrintX.ui.widget.TabbedIconGrid import TabbedIconGrid

from conftest import REAL_LOAD_ICONS

URL = "https://example.com/abc"
EXPLOITED = []


def mark_exploited(*args):
    EXPLOITED.append(args)


class Payload:
    def __reduce__(self):
        return (mark_exploited, ("ran",))


@pytest.fixture
def app(shared_app):
    shared_app.canvas_selector.label_size_option.current(0)
    shared_app.canvas_selector.update_canvas_size()
    return shared_app


def click(x=0, y=0):
    return SimpleNamespace(x=x, y=y)


def decode(img):
    return [r.text for r in zxingcpp.read_barcodes(img.convert("L"))]


def test_crafted_niim_file_does_not_run_code(app, tmp_path, monkeypatch):
    path = tmp_path / "evil.niim"
    path.write_bytes(pickle.dumps({"device": "d110", "current_label_size": "30mm x 15mm",
                                   "text": {}, "image": {}, "x": Payload()}))
    errors = []
    monkeypatch.setattr(file_menu_module.filedialog, "askopenfilename", lambda **kw: str(path))
    monkeypatch.setattr(file_menu_module.messagebox, "showerror", lambda title, msg: errors.append(msg))
    app.file_menu.load_from_file()
    assert EXPLOITED == []
    assert errors and "not a NiimPrintX label file" in errors[0]


def test_export_follows_canvas_stacking_order(app, tmp_path):
    cfg = app.app_config
    app.qr_tab.set_params({"data": URL, "micro": False, "error": "L", "quiet_zone": 2, "auto": True,
                           "module_px": 2})
    app.qr_tab.add_or_update()
    qr_id = next(iter(cfg.qr_items))

    # an opaque white image laid over the whole label
    white = tmp_path / "white.png"
    Image.new("RGB", (50, 50), "white").save(white)
    app.icon_tab.get_image_operation().load_image(str(white))
    img_id = next(iter(cfg.image_items))
    x1, y1, _, _ = cfg.canvas.coords(cfg.bounding_box)
    cfg.canvas.coords(img_id, x1, y1)

    assert decode(app.print_option.export_to_png()) == []      # covered, as on screen
    cfg.canvas.tag_raise(qr_id)
    assert decode(app.print_option.export_to_png()) == [URL]   # on top, as on screen


def test_gui_print_area_matches_cli_geometry(app):
    cfg = app.app_config
    selector = app.canvas_selector
    for index, (name, size) in enumerate(cfg.label_sizes[cfg.device]["size"].items()):
        selector.label_size_option.current(index)
        selector.update_canvas_size()
        label_w, label_h, area_w, area_h = models.label_geometry(cfg.device, *size)
        x1, y1, x2, y2 = cfg.canvas.coords(cfg.print_area_box)
        assert (x2 - x1, y2 - y1) == (area_w, area_h), name
        lx1, ly1, lx2, ly2 = cfg.canvas.coords(cfg.bounding_box)
        assert (lx2 - lx1, ly2 - ly1) == (label_w, label_h), name
        assert app.qr_tab.qr_op.max_px() == min(area_w, area_h), name


def test_text_resize_renders_the_new_size(app):
    cfg = app.app_config
    app.text_tab.content_entry.delete("1.0", tk.END)
    app.text_tab.content_entry.insert("1.0", "Size")
    app.text_tab.text_op.add_text_to_canvas()
    text_id = next(iter(cfg.text_items))
    text_op = app.text_tab.text_op
    text_op.select_text(click(), text_id)
    start = cfg.text_items[text_id]["font_props"]["size"]

    text_op.start_resize(click(0, 0), text_id)
    text_op.resize_text(click(0, 100), text_id)
    props = cfg.text_items[text_id]["font_props"]
    assert props["size"] == start + 10
    expected = text_op.create_text_image(props, "Size")
    shown = cfg.text_items[text_id]["font_image"]
    assert (shown.width(), shown.height()) == (expected.width(), expected.height())
    text_op.delete_text()


def test_icons_are_read_off_thread_without_touching_tk(tmp_path):
    folder = tmp_path / "animals"
    (folder / "50x50").mkdir(parents=True)
    for name in ("cat.png", "dog.png"):
        Image.new("RGBA", (50, 50), "black").save(folder / "50x50" / name)

    grid = SimpleNamespace(_loaded=__import__("queue").Queue())
    errors = []

    def work():
        try:
            REAL_LOAD_ICONS(grid, "frame", str(folder), "animals")
        except Exception as e:  # touching Tk off the main thread raises here
            errors.append(e)

    t = threading.Thread(target=work)
    t.start()
    t.join(5)
    assert not errors
    frame, sub, images = grid._loaded.get_nowait()
    assert sub == "animals" and sorted(n for n, _ in images) == ["cat.png", "dog.png"]
    assert all(isinstance(img, Image.Image) for _, img in images)


def test_icon_grid_is_built_on_the_tk_thread(app, tmp_path):
    icons = tmp_path / "icons" / "misc"
    icons.mkdir(parents=True)
    grid = TabbedIconGrid(app, str(tmp_path / "icons"))
    frame = tk.Frame(grid)
    grid._loaded.put((frame, "misc", [("a.png", Image.new("RGBA", (50, 50), "black")),
                                      ("b.png", Image.new("RGBA", (50, 50), "black"))]))
    grid._poll_loaded()
    assert len(frame.winfo_children()) == 2
    grid.destroy()


def first_ink_row(img):
    px = img.convert("L").load()
    return next(y for y in range(img.height) if any(px[x, y] < 128 for x in range(img.width)))


def test_print_dialog_moves_content_down_1mm_by_default(app):
    cfg = app.app_config
    po = app.print_option
    app.qr_tab.set_params({"data": URL, "micro": False, "error": "L", "quiet_zone": 2, "auto": True,
                           "module_px": 2})
    app.qr_tab.add_or_update()
    unshifted = first_ink_row(po.export_to_png())
    before = set(app.winfo_children())
    try:
        po.display_print()
        assert po.vertical_offset.get() == -1.0 and po.horizontal_offset.get() == 0.0
        assert first_ink_row(po.print_image) == unshifted + 8   # 1 mm at 203 dpi, already in the first preview

        po.vertical_offset.set(-0.5)                            # a change is kept for the next print
        po.update_image_offset()
        assert first_ink_row(po.print_image) == unshifted + 4
        assert cfg.print_vertical_offset_mm == -0.5
    finally:
        cfg.print_vertical_offset_mm = -1.0
        for w in set(app.winfo_children()) - before:
            w.destroy()
        app.qr_tab.qr_op.delete_qr()
