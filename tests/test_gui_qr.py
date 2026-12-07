import tkinter as tk
from types import SimpleNamespace

import pytest
import zxingcpp

from NiimPrintX.ui.widget.QrOperation import build_qr

URL = "https://example.com/abc"
LONG_URL = "https://github.com/labbots/NiimPrintX/releases/latest"


def params(**kw):
    p = {"data": URL, "micro": False, "error": "L", "quiet_zone": 2, "auto": True, "module_px": 2}
    p.update(kw)
    return p


def decode(img):
    return [r.text for r in zxingcpp.read_barcodes(img.convert("L"))]


# --- build_qr: no window needed ---------------------------------------------------------------

def test_build_auto_ok():
    result = build_qr(params(), 64, 203)
    assert result.level == "ok"
    assert result.code.module_px == 2
    assert "58 of 64 px" in result.message


def test_build_auto_too_large():
    result = build_qr(params(data=LONG_URL), 64, 203)
    assert result.level == "error" and result.code is None
    assert "only 64 available" in result.message


def test_build_manual_bigger_than_area_warns():
    result = build_qr(params(auto=False, module_px=4), 64, 203)
    assert result.level == "warn" and result.code.size_px == 116
    assert "printable area" in result.message


def test_build_one_dot_modules_warn():
    result = build_qr(params(auto=False, module_px=1), 64, 203)
    assert result.level == "warn" and "unreadable" in result.message


def test_build_micro_warns_about_phones():
    result = build_qr(params(data="A1", micro=True), 64, 203)
    assert result.level == "warn" and "Micro QR" in result.message


def test_build_bad_input_is_error_not_exception():
    assert build_qr(params(data=""), 64, 203).level == "error"
    assert build_qr(params(micro=True, error="H"), 64, 203).level == "error"


# --- the real app -----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shared_app():
    # One Tk interpreter per module: creating many in one process intermittently fails on Windows
    # ("Can't find a usable init.tcl").
    from NiimPrintX.ui.main import LabelPrinterApp
    from NiimPrintX.ui.widget.TabbedIconGrid import TabbedIconGrid
    with pytest.MonkeyPatch.context() as mp:
        # The icon grid fills itself from a thread that needs a running mainloop; tests do not run one.
        mp.setattr(TabbedIconGrid, "load_icons", lambda *a: None)
        try:
            application = LabelPrinterApp()
        except tk.TclError as e:
            if "display" in str(e).lower():
                pytest.skip(f"no display: {e}")
            raise
        application.load_resources()
        application.update()
        yield application
        application.async_loop.call_soon_threadsafe(application.async_loop.stop)
        application.destroy()


@pytest.fixture
def app(shared_app):
    # fresh, empty label for every test
    shared_app.canvas_selector.label_size_option.current(0)
    shared_app.canvas_selector.update_canvas_size()
    shared_app.qr_tab.set_params(params(data=URL))
    return shared_app


def click(x=0, y=0):
    return SimpleNamespace(x=x, y=y)


def test_add_qr_exports_decodable_label(app):
    cfg = app.app_config
    tab = app.qr_tab
    tab.data_entry.delete("1.0", tk.END)
    tab.data_entry.insert("1.0", URL)
    tab.add_or_update()

    assert len(cfg.qr_items) == 1
    exported = app.print_option.export_to_png()
    assert decode(exported) == [URL]
    # pixel-exact: the label is pure black and white
    assert set(exported.convert("L").getdata()) <= {0, 255}


def test_select_update_resize_delete(app):
    cfg = app.app_config
    tab = app.qr_tab
    tab.add_or_update()
    qr_id = next(iter(cfg.qr_items))

    tab.qr_op.select_qr(click(), qr_id)
    assert cfg.current_selected_qr == qr_id
    assert tab.add_button["text"] == "Update"

    tab.data_entry.delete("1.0", tk.END)
    tab.data_entry.insert("1.0", "hello")
    tab.add_or_update()
    assert cfg.qr_items[qr_id]["params"]["data"] == "hello"
    assert len(cfg.qr_items) == 1

    # drag the handle by one module step: module size grows by exactly 1 dot
    code = cfg.qr_items[qr_id]["code"]
    step = code.modules + 2 * code.quiet_zone
    tab.qr_op.start_resize(click(100, 100), qr_id)
    tab.qr_op.resize_qr(click(100 + step, 100 + step), qr_id)
    new = cfg.qr_items[qr_id]
    assert new["code"].module_px == code.module_px + 1
    assert new["params"]["auto"] is False

    tab.qr_op.delete_qr()
    assert cfg.qr_items == {} and cfg.current_selected_qr is None
    assert tab.add_button["text"] == "Add"


def test_changing_label_size_clears_items(app):
    cfg = app.app_config
    app.qr_tab.add_or_update()
    app.qr_tab.qr_op.select_qr(click(), next(iter(cfg.qr_items)))
    selector = app.canvas_selector
    selector.label_size_option.current(1)
    selector.update_canvas_size()
    assert cfg.qr_items == {} and cfg.current_selected_qr is None
    assert app.qr_tab.add_button["text"] == "Add"


def test_save_and_load_niim(app, tmp_path, monkeypatch):
    from NiimPrintX.ui.widget import FileMenu as file_menu_module
    cfg = app.app_config
    tab = app.qr_tab
    tab.data_entry.delete("1.0", tk.END)
    tab.data_entry.insert("1.0", URL)
    tab.add_or_update()
    qr_id = next(iter(cfg.qr_items))
    cfg.canvas.move(qr_id, 7, 3)
    coords = cfg.canvas.coords(qr_id)
    module_px = cfg.qr_items[qr_id]["code"].module_px

    path = tmp_path / "label.niim"
    monkeypatch.setattr(file_menu_module.filedialog, "asksaveasfilename", lambda **kw: str(path))
    monkeypatch.setattr(file_menu_module.filedialog, "askopenfilename", lambda **kw: str(path))
    app.file_menu.save_to_file()
    assert path.exists()

    app.file_menu.load_from_file()
    assert len(cfg.qr_items) == 1
    loaded_id, item = next(iter(cfg.qr_items.items()))
    assert cfg.canvas.coords(loaded_id) == coords
    assert item["code"].module_px == module_px
    assert item["params"]["data"] == URL
    assert decode(app.print_option.export_to_png()) == [URL]
