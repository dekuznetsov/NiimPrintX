import tkinter as tk
from tkinter import ttk
import tkinter.messagebox as messagebox

from NiimPrintX.nimmy.qr import ERROR_LEVELS

from .QrOperation import QrOperation

STATUS_COLORS = {"ok": "dark green", "warn": "dark orange", "error": "red"}


class QrTab:
    def __init__(self, parent, config):
        self.parent = parent
        self.config = config
        self.frame = ttk.Frame(parent)
        self.qr_op = QrOperation(self, config)
        self.create_widgets()

    def create_widgets(self):
        if self.config.os_system == "Darwin":
            default_bg = 'systemWindowBackgroundColor1'
        elif self.config.os_system == "Windows":
            default_bg = 'systemButtonFace'
        else:
            default_bg = "grey85"

        tk.Label(self.frame, text="Data", bg=default_bg).grid(row=0, column=0, sticky='nw')
        text_frame = tk.Frame(self.frame, bg=default_bg)
        text_frame.grid(row=0, column=1, columnspan=4, sticky='w', padx=5)
        self.data_entry = tk.Text(text_frame, highlightbackground=default_bg, height=3, width=50)
        self.data_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = tk.Scrollbar(text_frame, command=self.data_entry.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.data_entry.config(yscrollcommand=scrollbar.set)
        self.data_entry.insert("1.0", "https://example.com")
        self.data_entry.bind("<KeyRelease>", self.refresh_status)

        tk.Label(self.frame, text="Error correction", bg=default_bg).grid(row=1, column=0, sticky='w')
        self.error_var = tk.StringVar(value="L")
        error_dropdown = ttk.Combobox(self.frame, textvariable=self.error_var, values=ERROR_LEVELS,
                                      state="readonly", width=4)
        error_dropdown.grid(row=1, column=1, sticky='w', padx=5)
        error_dropdown.bind("<<ComboboxSelected>>", self.refresh_status)

        self.micro_var = tk.BooleanVar(value=False)
        tk.Checkbutton(self.frame, text="Micro QR", variable=self.micro_var, bg=default_bg,
                       command=self.refresh_status).grid(row=1, column=2, sticky='w', padx=(15, 0))

        tk.Label(self.frame, text="Quiet zone", bg=default_bg).grid(row=2, column=0, sticky='w')
        self.quiet_var = tk.IntVar(value=2)
        quiet_frame = tk.Frame(self.frame, bg=default_bg)
        quiet_frame.grid(row=2, column=1, columnspan=2, sticky='w', padx=5)
        quiet_spin = tk.Spinbox(quiet_frame, from_=0, to=10, textvariable=self.quiet_var, width=4,
                                highlightbackground=default_bg, command=self.refresh_status)
        quiet_spin.pack(side=tk.LEFT)
        quiet_spin.bind("<FocusOut>", self.refresh_status)
        tk.Label(quiet_frame, text="modules", bg=default_bg).pack(side=tk.LEFT, padx=(5, 0))

        tk.Label(self.frame, text="Module size", bg=default_bg).grid(row=3, column=0, sticky='w')
        self.module_var = tk.IntVar(value=2)
        module_frame = tk.Frame(self.frame, bg=default_bg)
        module_frame.grid(row=3, column=1, columnspan=3, sticky='w', padx=5)
        self.module_spin = tk.Spinbox(module_frame, from_=1, to=20, textvariable=self.module_var, width=4,
                                      highlightbackground=default_bg, command=self.refresh_status)
        self.module_spin.pack(side=tk.LEFT)
        self.module_spin.bind("<FocusOut>", self.refresh_status)
        tk.Label(module_frame, text="dots per module", bg=default_bg).pack(side=tk.LEFT, padx=(5, 15))
        self.auto_var = tk.BooleanVar(value=True)
        tk.Checkbutton(module_frame, text="Fit to label", variable=self.auto_var, bg=default_bg,
                       command=self.on_auto_toggle).pack(side=tk.LEFT)

        self.status_label = tk.Label(self.frame, text="", bg=default_bg, anchor="w", justify="left",
                                     wraplength=700)
        self.status_label.grid(row=4, column=1, columnspan=4, sticky='w', padx=5, pady=(5, 0))
        # extra width from the spanning rows goes to the last column, not between the fields
        self.frame.grid_columnconfigure(4, weight=1)

        button_frame = tk.Frame(self.frame)
        self.add_button = tk.Button(button_frame, text="Add", highlightbackground=default_bg,
                                    command=self.add_or_update)
        self.delete_button = tk.Button(button_frame, text="Delete", highlightbackground=default_bg,
                                       command=self.qr_op.delete_qr)
        self.add_button.pack(side=tk.LEFT)
        self.delete_button.pack(side=tk.LEFT)
        button_frame.grid(row=5, column=1, sticky="w", pady=5)

        self.on_auto_toggle()

    # --- form <-> params ------------------------------------------------------------------
    def get_params(self):
        def as_int(var, default):
            try:
                return int(var.get())
            except (tk.TclError, ValueError):
                return default

        return {
            "data": self.data_entry.get("1.0", "end-1c"),
            "micro": self.micro_var.get(),
            "error": self.error_var.get(),
            "quiet_zone": max(0, as_int(self.quiet_var, 2)),
            "auto": self.auto_var.get(),
            "module_px": max(1, as_int(self.module_var, 2)),
        }

    def set_params(self, params):
        self.data_entry.delete("1.0", tk.END)
        self.data_entry.insert("1.0", params["data"])
        self.micro_var.set(params["micro"])
        self.error_var.set(params["error"])
        self.quiet_var.set(params["quiet_zone"])
        self.auto_var.set(params["auto"])
        self.module_var.set(params["module_px"])
        self.module_spin.config(state=tk.DISABLED if params["auto"] else tk.NORMAL)

    def show_status(self, result):
        self.status_label.config(text=result.message, fg=STATUS_COLORS[result.level])

    # --- events ---------------------------------------------------------------------------
    def on_auto_toggle(self):
        self.module_spin.config(state=tk.DISABLED if self.auto_var.get() else tk.NORMAL)
        self.refresh_status()

    def refresh_status(self, event=None):
        if self.config.canvas is None:
            return
        result = self.qr_op.build(self.get_params())
        if result.code is not None and self.auto_var.get():
            self.module_var.set(result.code.module_px)
        self.show_status(result)

    def add_or_update(self):
        params = self.get_params()
        qr_id = self.config.current_selected_qr
        if qr_id:
            result = self.qr_op.update_qr(qr_id, params)
        else:
            result = self.qr_op.add_qr_to_canvas(params)
        self.show_status(result)
        if result.code is None:
            messagebox.showerror("QR code", result.message)

    def on_qr_selected(self, params, result=None):
        self.set_params(params)
        self.add_button.config(text="Update")
        if result:
            self.show_status(result)
        else:
            self.refresh_status()

    def on_qr_deselected(self):
        self.add_button.config(text="Add")

    def get_qr_operation(self):
        return self.qr_op
