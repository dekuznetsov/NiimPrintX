import asyncio

from NiimPrintX.nimmy.bluetooth import find_device
from NiimPrintX.nimmy.printer import PrinterClient


class PrinterOperation:
    """Printer connection for the GUI. Runs on the asyncio thread and never touches Tk.

    Every method returns (ok, error_message) for the UI to show. A lock keeps BLE operations from
    overlapping: e.g. a heartbeat must not start while a connection is still being set up.
    """

    def __init__(self, config):
        self.config = config
        self.printer = None
        self.lock = asyncio.Lock()
        self._missed_heartbeats = 0

    @property
    def connected(self):
        client = self.printer.transport.client if self.printer else None
        return bool(client and client.is_connected)

    async def _connect(self, model):
        if self.connected:
            return True, None
        printer = None
        try:
            device = await find_device(model)
            printer = PrinterClient(device)
            error = None if await printer.connect() else f"Cannot connect to printer {model}."
        except Exception as e:
            error = f"Cannot connect to printer {model}.\n\n{type(e).__name__}: {e}"
        if error:
            # BLE may be up even though setup failed (e.g. no characteristic found); the printer
            # accepts one central only, so close it or the next attempt cannot connect
            if printer:
                try:
                    await printer.disconnect()
                except Exception:
                    pass
            return False, error
        self.printer = printer  # only once it is really connected
        self.config.printer_connected = True
        return True, None

    async def _drop(self):
        printer, self.printer = self.printer, None
        self.config.printer_connected = False
        if printer:
            try:
                await printer.disconnect()
            except Exception:
                pass

    async def printer_connect(self, model):
        async with self.lock:
            return await self._connect(model)

    async def printer_disconnect(self):
        async with self.lock:
            try:
                if self.printer:
                    await self.printer.disconnect()
                result = True, None
            except Exception as e:
                result = False, f"Cannot disconnect.\n\n{type(e).__name__}: {e}"
            # Keep the printer while its link is still up: dropping the handle would leave the
            # (single-central) printer taken with nothing left to close it.
            if not self.connected:
                self.printer = None
            self.config.printer_connected = self.connected
            return result

    async def print(self, image, density, quantity):
        async with self.lock:
            ok, error = await self._connect(self.config.device)
            if not ok:
                return False, error
            try:
                await self.printer.print_image(image, density, quantity)
                return True, None
            except Exception as e:
                return False, f"Print failed.\n\n{type(e).__name__}: {e}"

    # A printer busy finishing a job can miss a heartbeat; only this many misses in a row drop it.
    HEARTBEAT_MISSES_TO_DROP = 2

    async def heartbeat(self):
        """(ok, data); None when skipped (another operation is running, or a first missed reply)."""
        if self.lock.locked():
            return None
        async with self.lock:
            if not self.printer:
                return False, {}
            try:
                data = await self.printer.heartbeat()
            except Exception:
                self._missed_heartbeats += 1
                if self.connected and self._missed_heartbeats < self.HEARTBEAT_MISSES_TO_DROP:
                    return None
                await self._drop()
                return False, {}
            self._missed_heartbeats = 0
            return True, data
