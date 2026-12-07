import os
import sys

import pytest

ui_main = pytest.importorskip("NiimPrintX.ui.__main__")


@pytest.mark.parametrize("system", ["Linux", "Darwin", "Windows"])
def test_bundled_imagemagick_paths_have_no_empty_entry(monkeypatch, system):
    """An empty element ("lib:" when the variable was unset) means the current directory."""
    monkeypatch.setattr(sys, "_MEIPASS", os.path.join(os.sep, "bundle"), raising=False)
    monkeypatch.setattr(ui_main.platform, "system", lambda: system)
    for name in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        monkeypatch.delenv(name, raising=False)
    ui_main.load_libraries()
    for name in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        value = os.environ.get(name)
        if value is not None:
            assert "" not in value.split(os.pathsep), (name, value)
    assert os.environ["MAGICK_HOME"].endswith("imagemagick")


def test_existing_path_is_kept_after_the_bundle(monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", os.path.join(os.sep, "bundle"), raising=False)
    monkeypatch.setattr(ui_main.platform, "system", lambda: "Linux")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/usr/lib")
    ui_main.load_libraries()
    parts = os.environ["LD_LIBRARY_PATH"].split(os.pathsep)
    assert parts[0].endswith("lib") and parts[-1] == "/usr/lib" and "" not in parts
