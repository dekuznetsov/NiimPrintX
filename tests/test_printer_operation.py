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
