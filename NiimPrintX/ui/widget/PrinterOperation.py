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
                return True, None
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"
            finally:
                self.printer = None
                self.config.printer_connected = False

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

    async def heartbeat(self):
        """(ok, data); None when skipped because another operation is running."""
        if self.lock.locked():
            return None
        async with self.lock:
            if not self.printer:
                return False, {}
            try:
                return True, await self.printer.heartbeat()
            except Exception:
                await self._drop()
                return False, {}
