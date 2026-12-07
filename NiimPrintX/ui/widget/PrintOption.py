import asyncio
import io
import os
import queue
import tkinter as tk
from tkinter import ttk
from tkinter import filedialog
from tkinter import messagebox
from PIL import Image, ImageTk
import PIL
import cairo
import tempfile

from .PrinterOperation import PrinterOperation

from devtools import debug


class PrintOption:
    def __init__(self, root, parent, config):
        self.root = root
        self.parent = parent
        self.config = config
        self.frame = ttk.Frame(parent)
        self.state = "disconnected"
        self._ui_queue = queue.Queue()
        self.create_widgets()
        self.print_op = PrinterOperation(self.config)
        self.root.after(50, self._drain_ui_queue)
        self.check_heartbeat()

    # --- connection state -------------------------------------------------------------------
    # One state drives the button's label, its action and the status bar, so they cannot disagree.
    STATES = {
        #                 button label        button     status text        colour
        "disconnected": ("Connect",           tk.NORMAL,   "Not Connected",   "red"),
        "connecting":   ("Connecting…",       tk.DISABLED, "Connecting…",     "dark orange"),
        "connected":    ("Disconnect",        tk.NORMAL,   "Connected",       "green"),
        "disconnecting": ("Disconnecting…",   tk.DISABLED, "Disconnecting…",  "dark orange"),
        "printing":     ("Disconnect",        tk.DISABLED, "Printing…",       "dark orange"),
    }

    def _set_state(self, state):
        label, button_state, text, color = self.STATES[state]
        self.state = state
        self.config.printer_connected = state in ("connected", "printing")
        self.connect_button.config(text=label, state=button_state)
        self.root.status_bar.set_status(text, color)

    def _in_ui(self, fn, *args):
        """Run fn on the Tk thread. Safe to call from the asyncio thread."""
        self._ui_queue.put((fn, args))

    def _drain_ui_queue(self):
        while True:
            try:
                fn, args = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args)
            except Exception as e:
                print(f"UI callback failed: {type(e).__name__}: {e}")
        self.root.after(50, self._drain_ui_queue)

    def _run(self, coro, on_done):
        """Run coro on the asyncio loop, then on_done(result) on the Tk thread."""
        def done(future):
            try:
                result = future.result()
            except Exception as e:
                result = (False, f"{type(e).__name__}: {e}")
            self._in_ui(on_done, result)
        asyncio.run_coroutine_threadsafe(coro, self.root.async_loop).add_done_callback(done)

    def check_heartbeat(self):
        asyncio.run_coroutine_threadsafe(self.schedule_heartbeat(), self.root.async_loop)

    async def schedule_heartbeat(self):
        while True:
            try:
                if not self.config.print_job:
                    result = await self.print_op.heartbeat()
                    if result is not None:
                        self._in_ui(self._on_heartbeat, result[0])
            except Exception as e:  # never let the loop die
                print(f"Heartbeat failed: {type(e).__name__}: {e}")
            await asyncio.sleep(5)

    def _on_heartbeat(self, alive):
        if self.state in ("connecting", "disconnecting", "printing"):
            return  # that operation sets the state when it finishes
        self._set_state("connected" if alive else "disconnected")

    def create_widgets(self):
        print_button = tk.Button(self.parent, text="Print", command=self.display_print)
        print_button.pack(side=tk.RIGHT, padx=10)
        save_image_button = tk.Button(self.parent, text="Save Image", command=self.save_image)
        save_image_button.pack(side=tk.RIGHT, padx=10)
        self.connect_button = tk.Button(self.parent, text="Connect", command=self.printer_connect, width=14)
        self.connect_button.pack(side=tk.RIGHT, padx=10)

    def printer_connect(self):
        """Connect button: what it does follows the state it shows."""
        if self.state == "disconnected":
            self._set_state("connecting")
            self._run(self.print_op.printer_connect(self.config.device), self._on_connect_done)
        elif self.state == "connected":
            self._set_state("disconnecting")
            self._run(self.print_op.printer_disconnect(), self._on_disconnect_done)

    def _on_connect_done(self, result):
        ok, error = result
        if self.state != "printing":  # a print started meanwhile sets the state when it ends
            self._set_state("connected" if ok else "disconnected")
        if error:
            messagebox.showerror("Error", error)

    def _on_disconnect_done(self, result):
        ok, error = result
        if self.state != "printing":
            # a failed disconnect may leave the link up: show what is true, so it can be retried
            self._set_state("connected" if self.print_op.connected else "disconnected")
        if error:
            messagebox.showerror("Error", error)

    def display_print(self):
        # Export to PNG and display it in a pop-up window
        if self.config.os_system == "Windows":
            # Windows-specific logic using tempfile.mkstemp()
            fd, tmp_file_path = tempfile.mkstemp(suffix=".png")
            try:
                self.export_to_png(tmp_file_path)  # Save to file
                self.display_image_in_popup(tmp_file_path)  # Display in pop-up window
            finally:
                os.close(fd)  # Close the file descriptor
                os.remove(tmp_file_path)  # Remove the temporary file
        else:
            with tempfile.NamedTemporaryFile(suffix=".png") as tmp_file:
                self.export_to_png(tmp_file.name)  # Save to file
                self.display_image_in_popup(tmp_file.name)

    def save_image(self):
        options = {
            'defaultextension': '.png',
            'filetypes': [('PNG files', '*.png')],
            'initialfile': 'niimprintx.png',  # Specify an initial file name
            'title': 'Save as PNG'
        }
        # Open the save as dialog and get the selected file name
        file_path = filedialog.asksaveasfilename(**options)
        if file_path:
            self.export_to_png(file_path)
            self.display_image_in_popup(file_path)

    def mm_to_pixels(self, mm):
        inches = mm / 25.4
        # round, not int: int() truncated 1 mm at 203 dpi (7.99 dots) to 7
        return round(inches * self.config.label_sizes[self.config.device]["print_dpi"])

    def export_to_png(self, output_filename=None, horizontal_offset=0.0, vertical_offset=0.0):
        width = self.config.canvas.winfo_reqwidth()
        height = self.config.canvas.winfo_reqheight()

        horizontal_offset_pixels = self.mm_to_pixels(horizontal_offset)
        vertical_offset_pixels = self.mm_to_pixels(vertical_offset)

        x1, y1, x2, y2 = self.config.canvas.bbox(self.config.bounding_box)

        x1 += horizontal_offset_pixels
        y1 += vertical_offset_pixels
        x2 += horizontal_offset_pixels
        y2 += vertical_offset_pixels

        bbox_width = x2 - x1
        bbox_height = y2 - y1

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(1, 1, 1)  # White background
        ctx.paint()

        # Draw items bottom to top in the canvas stacking order, so the label prints the way it looks
        # (it used to paint all images, then all QR codes, then all text).
        for item_id in self.config.canvas.find_all():
            if item_id in self.config.qr_items:
                # the exact PIL image, at whole-pixel positions: every module stays whole printer dots
                pil_image = self.config.qr_items[item_id]["code"].image.convert("RGBA")
            elif item_id in self.config.image_items:
                pil_image = ImageTk.getimage(self.config.image_items[item_id]["image"])
            elif item_id in self.config.text_items:
                pil_image = ImageTk.getimage(self.config.text_items[item_id]["font_image"])
            else:
                continue  # label outline, selection boxes, handles
            x, y = self.config.canvas.coords(item_id)
            with io.BytesIO() as buffer:
                pil_image.save(buffer, format="PNG")
                buffer.seek(0)
                img_surface = cairo.ImageSurface.create_from_png(buffer)
            ctx.set_source_surface(img_surface, round(x), round(y))
            ctx.paint()

        # Create a cropped surface to save
        cropped_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(bbox_width), int(bbox_height))
        cropped_ctx = cairo.Context(cropped_surface)
        cropped_ctx.set_source_surface(surface, -x1, -y1)
        cropped_ctx.paint()
        if output_filename:
            cropped_surface.write_to_png(output_filename)
        else:
            image_bytes = cropped_surface.get_data()
            img = Image.frombuffer("RGBA", (int(bbox_width), int(bbox_height)), image_bytes, "raw", "BGRA", 0, 1)

            return img

    def display_image_in_popup(self, filename):
        # Create a new Toplevel window
        popup = tk.Toplevel(self.root)
        popup.title("Preview Image")

        # Load the PNG image with PIL and convert to ImageTk
        self.print_image = Image.open(filename)
        img_tk = ImageTk.PhotoImage(self.print_image)

        # Create a Label to display the image
        self.image_label = tk.Label(popup, image=img_tk)
        self.image_label.image = img_tk  # Keep a reference to avoid garbage collection
        self.image_label.grid(row=0, column=0, columnspan=4, padx=10, pady=10)

        option_frame = tk.Frame(popup)
        option_frame.grid(row=1, column=0, columnspan=4, padx=20, pady=10, sticky="ew")

        self.print_density = tk.IntVar()
        self.print_density.set(3)
        tk.Label(option_frame, text="Density").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        density_slider = tk.Spinbox(option_frame,
                                    from_=1,
                                    to=self.config.label_sizes[self.config.device]['density'],
                                    textvariable=self.print_density,
                                    width=4
                                    )
        density_slider.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        tk.Label(option_frame, text="Copies").grid(row=0, column=2, padx=20, pady=5, sticky="e")
        self.print_copy = tk.IntVar()
        self.print_copy.set(1)
        print_copy_dropdown = tk.Spinbox(option_frame, from_=1, to=100,
                                         textvariable=self.print_copy,
                                         width=4
                                         )
        print_copy_dropdown.grid(row=0, column=3, padx=5, pady=5, sticky="w")

        offset_frame = tk.Frame(popup)
        offset_frame.grid(row=2, column=0, columnspan=4, padx=20, pady=10, sticky="ew")

        self.horizontal_offset = tk.DoubleVar()
        self.horizontal_offset.set(self.config.print_horizontal_offset_mm)
        tk.Label(offset_frame, text="Horizontal\nOffset").grid(row=0, column=0, padx=2, pady=5, sticky="e")
        horizontal_offset_dropdown = tk.Spinbox(offset_frame,
                                                from_=-5,
                                                to=5,
                                                textvariable=self.horizontal_offset,
                                                increment=0.5, format="%.1f",
                                                width=4,
                                                command=self.update_image_offset
                                                )
        horizontal_offset_dropdown.grid(row=0, column=1, padx=2, pady=5, sticky="w")
        horizontal_offset_dropdown.bind("<FocusOut>", lambda event: self.update_image_offset())

        tk.Label(offset_frame, text="Vertical\nOffset").grid(row=0, column=2, padx=10, pady=5, sticky="e")
        self.vertical_offset = tk.DoubleVar()
        self.vertical_offset.set(self.config.print_vertical_offset_mm)
        vertical_offset_dropdown = tk.Spinbox(offset_frame, from_=-5, to=5,
                                              textvariable=self.vertical_offset,
                                              increment=0.5, format="%.1f",
                                              width=4,
                                              command=self.update_image_offset
                                              )
        vertical_offset_dropdown.grid(row=0, column=3, padx=2, pady=5, sticky="w")
        vertical_offset_dropdown.bind("<FocusOut>", lambda event: self.update_image_offset())

        button_frame = tk.Frame(popup)
        button_frame.grid(row=3, column=0, columnspan=4, padx=20, pady=10, sticky="ew")

        self.print_button = tk.Button(button_frame, text="Print",
                                      command=lambda: self.print_label(self.print_image,
                                                                       self.print_density.get(),
                                                                       self.print_copy.get()))
        self.print_button.grid(row=0, column=0, padx=5, pady=10, sticky="ew")

        close_button = tk.Button(button_frame, text="Close", command=popup.destroy)
        close_button.grid(row=0, column=1, padx=5, pady=10, sticky="ew")

        # Ensure the buttons are evenly spaced
        button_frame.grid_columnconfigure(0, weight=1)
        button_frame.grid_columnconfigure(1, weight=1)

        # Ensure the frames are evenly spaced
        option_frame.grid_columnconfigure(1, weight=1)
        option_frame.grid_columnconfigure(3, weight=1)
        offset_frame.grid_columnconfigure(1, weight=1)
        offset_frame.grid_columnconfigure(3, weight=1)

        # the preview and the print use the offsets from the start, not only once one is changed
        self.update_image_offset()

    def update_image_offset(self):
        try:
            horizontal_offset = self.horizontal_offset.get()
            vertical_offset = self.vertical_offset.get()
        except tk.TclError:
            return  # half-typed value in a spinbox; keep the last valid preview
        self.config.print_horizontal_offset_mm = horizontal_offset
        self.config.print_vertical_offset_mm = vertical_offset
        debug(horizontal_offset, vertical_offset)
        self.print_image = self.export_to_png(output_filename=None,
                                              horizontal_offset=horizontal_offset,
                                              vertical_offset=vertical_offset)
        img_tk = ImageTk.PhotoImage(self.print_image)
        self.image_label.config(image=img_tk)
        self.image_label.image = img_tk
        self.print_button.config(command=lambda: self.print_label(self.print_image, self.print_density.get(), self.print_copy.get()))


    def print_label(self, image, density, quantity):
        self.print_button.config(state=tk.DISABLED)
        self.config.print_job = True
        self._set_state("printing")

        image = image.rotate(-int(90), PIL.Image.NEAREST, expand=True)
        self._run(self.print_op.print(image, density, quantity), self._print_handler)

    def _print_handler(self, result):
        ok, error = result
        self.config.print_job = False  # also after a failure, or the heartbeat would stay paused
        self._set_state("connected" if self.print_op.connected else "disconnected")
        if self.print_button.winfo_exists():  # the preview window may have been closed meanwhile
            self.print_button.config(state=tk.NORMAL)
        if error:
            messagebox.showerror("Error", error)
