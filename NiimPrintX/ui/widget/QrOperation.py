from dataclasses import dataclass

from PIL import ImageTk

from NiimPrintX.nimmy.qr import QrError, fit_qr, make_qr

# Below this module size phones rarely read a thermal-printed code.
MIN_RELIABLE_MODULE_PX = 2


@dataclass
class QrBuild:
    code: object        # QrCode, or None when the code cannot be made
    level: str          # "ok", "warn" or "error"
    message: str


def build_qr(params, max_px, dpi):
    """Make the QR code described by params for a printable area of max_px dots.

    params: data, micro, error, quiet_zone, auto (fit to max_px) and module_px (used when not auto).
    Never raises for bad input: problems come back as level "error" with a message.
    """
    try:
        if params["auto"]:
            code = fit_qr(params["data"], max_px, micro=params["micro"], error=params["error"],
                          quiet_zone=params["quiet_zone"], min_module_px=MIN_RELIABLE_MODULE_PX)
        else:
            code = make_qr(params["data"], micro=params["micro"], error=params["error"],
                           module_px=params["module_px"], quiet_zone=params["quiet_zone"])
    except QrError as e:
        return QrBuild(None, "error", str(e))

    mm = code.module_px * 25.4 / dpi
    summary = (f"{code.designator} · {code.modules}×{code.modules} modules · "
               f"{code.module_px} dot/module ({mm:.2f} mm) · {code.size_px} of {max_px} px")
    warnings = []
    if code.size_px > max_px:
        warnings.append("larger than the printable area")
    if code.module_px < MIN_RELIABLE_MODULE_PX:
        warnings.append("1-dot modules are usually unreadable")
    if code.micro:
        warnings.append("Micro QR needs a scanner app, phone cameras skip it")
    if warnings:
        return QrBuild(code, "warn", f"{summary} — " + "; ".join(warnings))
    return QrBuild(code, "ok", f"{summary} ✓")


class QrOperation:
    """QR code items on the canvas: add, select, move, resize in whole modules, delete."""

    def __init__(self, parent, config):
        self.parent = parent    # QrTab
        self.config = config

    # --- geometry -------------------------------------------------------------------------
    def print_area(self):
        x1, y1, x2, y2 = self.config.canvas.coords(self.config.print_area_box)
        return int(x1), int(y1), int(x2), int(y2)

    def max_px(self):
        x1, y1, x2, y2 = self.print_area()
        return min(x2 - x1, y2 - y1)

    def dpi(self):
        return self.config.label_sizes[self.config.device]["print_dpi"]

    def build(self, params):
        return build_qr(params, self.max_px(), self.dpi())

    # --- items ----------------------------------------------------------------------------
    def add_qr_to_canvas(self, params):
        result = self.build(params)
        if result.code is None:
            return result
        x1, y1, x2, y2 = self.print_area()
        size = result.code.size_px
        x = x1 + (x2 - x1 - size) // 2
        y = y1 + (y2 - y1 - size) // 2
        self.create_item(params, result.code, x, y)
        return result

    def create_item(self, params, code, x, y):
        tk_image = ImageTk.PhotoImage(code.image)
        qr_id = self.config.canvas.create_image(int(x), int(y), image=tk_image, anchor="nw")
        self.config.qr_items[qr_id] = {
            "params": dict(params, module_px=code.module_px),
            "code": code,
            "image": tk_image,
            "bbox": None,
            "handle": None,
        }
        self.config.canvas.tag_bind(qr_id, "<Button-1>", lambda e, qid=qr_id: self.select_qr(e, qid))
        self.config.canvas.tag_bind(qr_id, "<Button1-Motion>", lambda e, qid=qr_id: self.move_qr(e, qid))
        return qr_id

    def update_qr(self, qr_id, params):
        result = self.build(params)
        if result.code is None:
            return result
        self._set_code(qr_id, result.code, dict(params, module_px=result.code.module_px))
        return result

    def _set_code(self, qr_id, code, params):
        item = self.config.qr_items[qr_id]
        tk_image = ImageTk.PhotoImage(code.image)
        self.config.canvas.itemconfig(qr_id, image=tk_image)
        item.update(code=code, image=tk_image, params=params)
        if item["bbox"]:
            self.update_bbox_and_handle(qr_id)

    def delete_qr(self):
        qr_id = self.config.current_selected_qr
        if qr_id:
            self.deselect_qr()
            self.config.canvas.delete(qr_id)
            del self.config.qr_items[qr_id]

    # --- selection ------------------------------------------------------------------------
    def select_qr(self, event, qr_id):
        self.deselect_qr()
        self.config.current_selected_qr = qr_id
        item = self.config.qr_items[qr_id]
        x1, y1, x2, y2 = self.config.canvas.bbox(qr_id)
        item["bbox"] = self.config.canvas.create_rectangle(x1, y1, x2, y2, outline="blue", width=2)
        item["handle"] = self.config.canvas.create_oval(x2 - 5, y2 - 5, x2 + 5, y2 + 5, outline="blue", fill="gray")
        item["initial_x"] = event.x
        item["initial_y"] = event.y
        self.config.canvas.tag_bind(item["handle"], "<Button-1>", lambda e: self.start_resize(e, qr_id))
        self.config.canvas.tag_bind(item["handle"], "<Button1-Motion>", lambda e: self.resize_qr(e, qr_id))
        self.parent.on_qr_selected(item["params"])

    def deselect_qr(self):
        qr_id = self.config.current_selected_qr
        if qr_id:
            item = self.config.qr_items.get(qr_id)
            if item and item["bbox"]:
                self.config.canvas.delete(item["bbox"])
                self.config.canvas.delete(item["handle"])
                item["bbox"] = item["handle"] = None
            self.config.current_selected_qr = None
            self.parent.on_qr_deselected()

    def update_bbox_and_handle(self, qr_id):
        item = self.config.qr_items[qr_id]
        x1, y1, x2, y2 = self.config.canvas.bbox(qr_id)
        self.config.canvas.coords(item["bbox"], x1, y1, x2, y2)
        self.config.canvas.coords(item["handle"], x2 - 5, y2 - 5, x2 + 5, y2 + 5)

    # --- move / resize --------------------------------------------------------------------
    def move_qr(self, event, qr_id):
        item = self.config.qr_items[qr_id]
        if "initial_x" not in item:
            return
        dx = event.x - item["initial_x"]
        dy = event.y - item["initial_y"]
        for canvas_id in (qr_id, item["bbox"], item["handle"]):
            if canvas_id:
                self.config.canvas.move(canvas_id, dx, dy)
        item["initial_x"] = event.x
        item["initial_y"] = event.y

    def start_resize(self, event, qr_id):
        item = self.config.qr_items[qr_id]
        item["resize_start"] = (event.x, event.y, item["code"].module_px)

    def resize_qr(self, event, qr_id):
        """Grow or shrink by whole modules: one module step = (modules + 2*quiet) px of drag."""
        item = self.config.qr_items[qr_id]
        if "resize_start" not in item:
            return
        start_x, start_y, start_module = item["resize_start"]
        code = item["code"]
        step = code.modules + 2 * code.quiet_zone
        drag = max(event.x - start_x, event.y - start_y)
        module_px = max(1, start_module + int(drag / step))
        if module_px == code.module_px:
            return
        params = dict(item["params"], auto=False, module_px=module_px)
        result = self.build(params)
        if result.code is None:
            return
        self._set_code(qr_id, result.code, params)
        self.parent.on_qr_selected(params, result)
