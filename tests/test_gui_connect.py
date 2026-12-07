"""Connect button: its label, its action and the status bar always follow one state."""
import asyncio
import threading
import time

import pytest
from PIL import Image

from NiimPrintX.ui.widget import PrintOption as print_option_module


class FakePrinterOperation:
    """Stands in for PrinterOperation; each call waits until the test releases it."""

    def __init__(self, config):
        self.config = config
        self.connected = False
        self.calls = []
        self.results = {}
        self.gates = {}

    def gate(self, name):
        self.gates[name] = asyncio.Event()
        return self.gates[name]

    async def _call(self, name):
        self.calls.append(name)
        if name in self.gates:
            await self.gates[name].wait()
        return self.results.get(name, (True, None))

    async def printer_connect(self, model):
        result = await self._call("connect")
        self.connected = result[0]
        return result

    async def printer_disconnect(self):
        result = await self._call("disconnect")
        self.connected = False
        return result

    async def print(self, image, density, quantity):
        result = await self._call("print")
        self.connected = True
        return result

    async def heartbeat(self):
        return self.connected, {}


class FakePopupButton:
    def __init__(self):
        self.state = None

    def config(self, **kw):
        self.state = kw.get("state", self.state)

    def winfo_exists(self):
        return True


@pytest.fixture
def ui(shared_app, monkeypatch):
    po = shared_app.print_option
    fake = FakePrinterOperation(shared_app.app_config)
    monkeypatch.setattr(po, "print_op", fake)
    errors = []
    monkeypatch.setattr(print_option_module.messagebox, "showerror", lambda title, msg: errors.append(msg))
    po._set_state("disconnected")
    shared_app.app_config.print_job = False
    yield shared_app, po, fake, errors
    po._set_state("disconnected")
    shared_app.app_config.print_job = False


def pump(app, until, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if until():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached")


def release(app, fake, name):
    app.async_loop.call_soon_threadsafe(fake.gates[name].set)


def view(app, po):
    return po.connect_button["text"], str(po.connect_button["state"]), app.status_bar.status_label["text"]


def test_connect_shows_progress_then_connected(ui):
    app, po, fake, errors = ui
    fake.gate("connect")
    po.connect_button.invoke()
    assert view(app, po) == ("Connecting…", "disabled", "Connecting…")
    release(app, fake, "connect")
    pump(app, lambda: po.state == "connected")
    assert view(app, po) == ("Disconnect", "normal", "Connected")
    assert app.app_config.printer_connected and not errors


def test_failed_connect_returns_to_connect_and_shows_error(ui):
    app, po, fake, errors = ui
    fake.results["connect"] = (False, "Cannot connect to printer d110.")
    po.connect_button.invoke()
    pump(app, lambda: po.state == "disconnected" and errors)
    assert view(app, po) == ("Connect", "normal", "Not Connected")
    assert errors == ["Cannot connect to printer d110."]


def test_disconnect_button_disconnects(ui):
    app, po, fake, errors = ui
    po._set_state("connected")
    fake.connected = True
    po.connect_button.invoke()
    pump(app, lambda: po.state == "disconnected")
    assert fake.calls == ["disconnect"]
    assert view(app, po) == ("Connect", "normal", "Not Connected")


def test_button_ignores_clicks_while_busy(ui):
    app, po, fake, errors = ui
    fake.gate("connect")
    po.connect_button.invoke()
    po.printer_connect()  # even if the click got through, it must not start a second operation
    release(app, fake, "connect")
    pump(app, lambda: po.state == "connected")
    assert fake.calls == ["connect"]


def test_print_without_connect_ends_connected(ui):
    """The old bug: after printing, the button said "Connect" and clicking it disconnected."""
    app, po, fake, errors = ui
    po.print_button = FakePopupButton()
    fake.gate("print")
    po.print_label(Image.new("L", (240, 95), 255), 3, 1)
    assert view(app, po) == ("Disconnect", "disabled", "Printing…")
    release(app, fake, "print")
    pump(app, lambda: po.state == "connected")
    assert view(app, po) == ("Disconnect", "normal", "Connected")
    assert po.print_button.state == "normal" and not app.app_config.print_job


def test_failed_print_resumes_heartbeat(ui):
    app, po, fake, errors = ui
    po.print_button = FakePopupButton()
    fake.results["print"] = (False, "Print failed.")
    po.print_label(Image.new("L", (240, 95), 255), 3, 1)
    pump(app, lambda: errors)
    assert errors == ["Print failed."]
    assert not app.app_config.print_job  # stayed True before, which paused the heartbeat forever


def test_heartbeat_does_not_override_an_operation_in_progress(ui):
    app, po, fake, errors = ui
    po._set_state("connecting")
    po._on_heartbeat(False)
    assert po.state == "connecting"
    po._set_state("disconnected")
    po._on_heartbeat(True)  # e.g. connected by a print: the button must offer Disconnect
    assert view(app, po) == ("Disconnect", "normal", "Connected")


def test_results_reach_tk_on_the_main_thread(ui):
    app, po, fake, errors = ui
    threads = []
    original = po._set_state
    po._set_state = lambda state: (threads.append(threading.current_thread()), original(state))
    try:
        po.connect_button.invoke()
        pump(app, lambda: po.state == "connected")
    finally:
        del po._set_state
    assert threads and all(t is threading.main_thread() for t in threads)


def test_connect_finishing_during_print_leaves_print_in_charge(ui):
    app, po, fake, errors = ui
    fake.gate("connect")
    po.connect_button.invoke()
    po.print_button = FakePopupButton()
    fake.gate("print")
    po.print_label(Image.new("L", (240, 95), 255), 3, 1)
    release(app, fake, "connect")
    pump(app, lambda: fake.connected)       # connect has finished...
    for _ in range(10):                      # ...and its result has reached the UI
        app.update()
        time.sleep(0.02)
    assert view(app, po) == ("Disconnect", "disabled", "Printing…")
    release(app, fake, "print")
    pump(app, lambda: po.state == "connected")
    assert view(app, po) == ("Disconnect", "normal", "Connected")
