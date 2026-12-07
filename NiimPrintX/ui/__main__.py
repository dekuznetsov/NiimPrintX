import os
import sys
import platform


def _prepend_path(name, entry):
    """Put entry first in a path-list variable without leaving an empty element: an empty element
    (e.g. "lib:" when the variable was unset) means the current directory, letting a library
    planted there be loaded."""
    old = os.environ.get(name)
    os.environ[name] = entry + (os.pathsep + old if old else '')


def load_libraries():
    """Point Wand at the ImageMagick bundled in a PyInstaller build.

    This must run before Wand is imported, and must change os.environ itself: it used to fill a
    copy of the environment that nothing read, after the app (and so Wand) had been imported.
    """
    if hasattr(sys, '_MEIPASS'):
        base_path = getattr(sys, '_MEIPASS', os.path.abspath("."))
        magick_path = os.path.join(base_path, 'imagemagick')
        os.environ['MAGICK_HOME'] = magick_path

        if platform.system() == "Linux" or platform.system() == "Darwin":
            _prepend_path('PATH', os.path.join(magick_path, 'bin'))
            _prepend_path('LD_LIBRARY_PATH', os.path.join(magick_path, 'lib'))
            os.environ['MAGICK_CONFIGURE_PATH'] = os.path.join(magick_path, 'etc', 'ImageMagick-7')
            _prepend_path('DYLD_LIBRARY_PATH', magick_path)
        elif platform.system() == "Windows":
            _prepend_path('PATH', magick_path)


load_libraries()

from NiimPrintX.ui.main import LabelPrinterApp  # noqa: E402  (after load_libraries: imports Wand)
from NiimPrintX.ui.SplashScreen import SplashScreen  # noqa: E402


def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    if hasattr(sys, '_MEIPASS'):
        base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    else:
        base_path = os.path.realpath(".")

    return os.path.realpath(os.path.join(base_path, relative_path))


if __name__ == "__main__":
    try:
        app = LabelPrinterApp()
        image_path = resource_path('NiimPrintX/ui/assets/Niimprintx.png')
        splash = SplashScreen(image_path, app)  # Create the splash screen

        # Hide the main window initially
        # app.withdraw()
        app.load_resources()  # Start loading resources, then show the main window
        app.after(5000, splash.destroy)  # Automatically destroy the splash screen after 5 seconds
        app.after(5000, app.deiconify)
        app.mainloop()
    except Exception as e:
        print(f"Error {e}")
        raise e
