import copy
import os
import appdirs
import platform

from NiimPrintX.nimmy.models import LABEL_SIZES


class AppConfig:
    def __init__(self):
        self.os_system = platform.system()
        self.screen_dpi = 72
        self.text_items = {}
        self.image_items = {}
        self.qr_items = {}
        self.current_selected = None
        self.current_selected_image = None
        self.current_selected_qr = None
        self.current_dir = os.path.dirname(os.path.realpath(__file__))
        self.icon_folder = f"{self.current_dir}/icons"
        self.canvas = None
        self.bounding_box = None
        self.device = None
        self.label_sizes = copy.deepcopy(LABEL_SIZES)
        self.current_label_size = None
        self.frames = {}
        self.print_job = False
        self.printer_connected = False
        # Print dialog offsets in mm, kept for the session. -1 mm vertical: printed from the GUI, the
        # top of the label was slightly cut off (D110, 30x15 mm); this moves the content down 1 mm.
        self.print_horizontal_offset_mm = 0.0
        self.print_vertical_offset_mm = -1.0
        self.cache_dir = appdirs.user_cache_dir('NiimPrintX')


