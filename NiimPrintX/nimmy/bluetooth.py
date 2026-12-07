import asyncio
from bleak import BleakClient, BleakScanner

from .exception import BLEException
from .logger_config import get_logger
from .models import PRINTHEAD_PX

logger = get_logger()


async def find_device(device_name_prefix=None, timeout=5.0):
    """Find a printer whose BLE name starts with the model name (e.g. "D110-...").

    The printer advertises no service UUIDs; entries with the same name that do advertise some are
    only used when nothing better is found. (bleak 1.x moved UUIDs from BLEDevice.metadata to the
    advertisement data.)
    """
    prefix = device_name_prefix.lower()
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    matches = []
    for device, adv in found.values():
        name = (device.name or adv.local_name or "").lower()
        exact = _model_match(name, prefix)
        if exact is not None:
            matches.append((device, adv, exact))
    if not matches:
        raise BLEException(f"Failed to find device {device_name_prefix}: is the printer on and in range?")
    matches.sort(key=lambda m: (not m[2], len(m[1].service_uuids) != 0, -(m[1].rssi or -999)))
    device, adv, _ = matches[0]
    logger.debug(f"Found {device.name or adv.local_name} at {device.address} (rssi {adv.rssi})")
    return device


def _model_match(name, prefix):
    """True for an exact model, False for a variant of it, None for no match.

    Names are "<MODEL>-<serial>". The model must match exactly, so "d11" never picks a D110 and
    "b1" never a B18. A "<MODEL>_<variant>" (e.g. "d110_m") counts as a variant, unless it is a
    model of its own (d11_h is not a D11). A name without "-" is matched by prefix.
    """
    if not name:
        return None
    if "-" not in name:
        if not name.startswith(prefix):
            return None
        # "d110xxxx" is not a D11, nor "d11_h123": a longer known model owns that name
        longer = [m for m in PRINTHEAD_PX if m != prefix and m.startswith(prefix) and name.startswith(m)]
        return None if longer else True
    token = name.split("-")[0]
    if token == prefix:
        return True
    if token.startswith(prefix + "_") and token not in PRINTHEAD_PX:
        return False
    return None


async def scan_devices(device_name=None):
    print("Scanning for devices...")
    devices = await BleakScanner.discover()
    for device in devices:
        if device_name:
            if device.name and device_name.lower() in device.name.lower():
                print(f"Found device: {device.name} at {device.address}")
                return device
        else:
            print(f"Found device: {device.name} at {device.address}")
    return None


class BLETransport:
    def __init__(self, address=None):
        self.address = address
        self.client = None

    async def __aenter__(self):
        # Automatically connect if address is provided during initialization
        if self.address:
            self.client = BleakClient(self.address)
            await self.client.connect()  # bleak >= 1.0 returns None and raises on failure
            if self.client.is_connected:
                logger.info(f"Connected to {self.address}")
                return self
            else:
                raise BLEException(f"Failed to connect to the BLE device at {self.address}")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.client:
            await self.client.disconnect()
            logger.info("Disconnected.")

    async def connect(self, address):
        """Connect if needed; True when the client is connected afterwards."""
        if self.client is None:
            self.client = BleakClient(address)
        if not self.client.is_connected:
            await self.client.connect()  # bleak >= 1.0 returns None and raises on failure
        return self.client.is_connected

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()

    async def write(self, data, char_uuid):
        if self.client and self.client.is_connected:
            await self.client.write_gatt_char(char_uuid, data)
        else:
            raise BLEException("BLE client is not connected.")

    async def start_notification(self, char_uuid, handler):
        if self.client and self.client.is_connected:
            await self.client.start_notify(char_uuid, handler)
        else:
            raise BLEException("BLE client is not connected.")

    async def stop_notification(self, char_uuid):
        if self.client and self.client.is_connected:
            await self.client.stop_notify(char_uuid)
        else:
            raise BLEException("BLE client is not connected.")
