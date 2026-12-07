import asyncio

from NiimPrintX.nimmy.exception import PrinterException
from NiimPrintX.ui.AppConfig import AppConfig
from NiimPrintX.ui.widget import PrinterOperation as op_module


class HalfConnectingPrinter:
    """BLE connects, then setup fails (as when no characteristic is found)."""
    instances = []

    def __init__(self, device):
        self.disconnected = False
        HalfConnectingPrinter.instances.append(self)

    async def connect(self):
        raise PrinterException("Cannot find bluetooth characteristics.")

    async def disconnect(self):
        self.disconnected = True


class RefusingPrinter(HalfConnectingPrinter):
    async def connect(self):
        return False


def run_connect(monkeypatch, printer_cls):
    async def found(model):
        return object()

    HalfConnectingPrinter.instances.clear()
    monkeypatch.setattr(op_module, "find_device", found)
    monkeypatch.setattr(op_module, "PrinterClient", printer_cls)
    op = op_module.PrinterOperation(AppConfig())
    return op, asyncio.run(op.printer_connect("d110"))


def test_failed_setup_closes_the_link(monkeypatch):
    op, (ok, error) = run_connect(monkeypatch, HalfConnectingPrinter)
    assert not ok and "characteristics" in error
    assert HalfConnectingPrinter.instances[0].disconnected  # else the printer stays taken
    assert op.printer is None and not op.config.printer_connected


def test_refused_connect_closes_the_link(monkeypatch):
    op, (ok, error) = run_connect(monkeypatch, RefusingPrinter)
    assert not ok and error == "Cannot connect to printer d110."
    assert HalfConnectingPrinter.instances[0].disconnected


class LinkedPrinter:
    """A connected printer whose heartbeat / disconnect results the test controls."""

    def __init__(self, heartbeat_fails=False, disconnect_fails=False):
        from types import SimpleNamespace
        self.transport = SimpleNamespace(client=SimpleNamespace(is_connected=True))
        self.heartbeat_fails = heartbeat_fails
        self.disconnect_fails = disconnect_fails

    async def heartbeat(self):
        if self.heartbeat_fails:
            raise PrinterException("No response from the printer to HEARTBEAT")
        return {"power_level": 3}

    async def disconnect(self):
        if self.disconnect_fails:
            raise RuntimeError("BLE stack busy")
        self.transport.client.is_connected = False


def operation_with(printer):
    op = op_module.PrinterOperation(AppConfig())
    op.printer = printer
    op.config.printer_connected = True
    return op


def test_failed_disconnect_keeps_the_handle():
    op = operation_with(LinkedPrinter(disconnect_fails=True))
    ok, error = asyncio.run(op.printer_disconnect())
    assert not ok and "BLE stack busy" in error
    assert op.printer is not None and op.connected  # can still be closed by another click


def test_one_missed_heartbeat_does_not_drop_the_printer():
    printer = LinkedPrinter(heartbeat_fails=True)
    op = operation_with(printer)
    assert asyncio.run(op.heartbeat()) is None          # first miss: skipped
    assert op.printer is printer
    assert asyncio.run(op.heartbeat()) == (False, {})   # second in a row: dropped
    assert op.printer is None and not printer.transport.client.is_connected


def test_successful_heartbeat_resets_the_miss_count():
    printer = LinkedPrinter(heartbeat_fails=True)
    op = operation_with(printer)
    assert asyncio.run(op.heartbeat()) is None
    printer.heartbeat_fails = False
    assert asyncio.run(op.heartbeat()) == (True, {"power_level": 3})
    printer.heartbeat_fails = True
    assert asyncio.run(op.heartbeat()) is None          # counts from zero again
