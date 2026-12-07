"""bleak >= 1.0 API: advertisement data comes from discover(return_adv=True), connect() returns None."""
import asyncio
from types import SimpleNamespace

import pytest

from NiimPrintX.nimmy import bluetooth
from NiimPrintX.nimmy.exception import BLEException


def dev(address, name):
    return SimpleNamespace(address=address, name=name)  # BLEDevice has no .metadata in bleak 1.x


def adv(uuids=(), rssi=-60, local_name=None):
    return SimpleNamespace(service_uuids=list(uuids), rssi=rssi, local_name=local_name)


def fake_discover(monkeypatch, entries):
    async def discover(timeout=5.0, return_adv=False):
        assert return_adv, "advertisement data is needed for service UUIDs"
        return {d.address: (d, a) for d, a in entries}
    monkeypatch.setattr(bluetooth.BleakScanner, "discover", discover)


def test_finds_printer_by_name_prefix(monkeypatch):
    fake_discover(monkeypatch, [
        (dev("A8:80", "TY"), adv(["0000a201-0000-1000-8000-00805f9b34fb"], rssi=-40)),
        (dev("11:07", "D110-G711042851"), adv(rssi=-50)),
    ])
    assert asyncio.run(bluetooth.find_device("d110")).address == "11:07"


def test_prefers_entry_without_service_uuids(monkeypatch):
    fake_discover(monkeypatch, [
        (dev("AA", "D110-X"), adv(["1234"], rssi=-30)),
        (dev("BB", "D110-X"), adv(rssi=-70)),
    ])
    assert asyncio.run(bluetooth.find_device("D110")).address == "BB"


def test_uses_local_name_when_device_name_missing(monkeypatch):
    fake_discover(monkeypatch, [(dev("CC", None), adv(local_name="B21-123"))])
    assert asyncio.run(bluetooth.find_device("b21")).address == "CC"


def test_not_found_raises(monkeypatch):
    fake_discover(monkeypatch, [(dev("A8:80", "TY"), adv())])
    with pytest.raises(BLEException, match="Failed to find device d110"):
        asyncio.run(bluetooth.find_device("d110"))


class FakeClient:
    def __init__(self, address):
        self.is_connected = False
        self.connect_calls = 0

    async def connect(self):
        self.connect_calls += 1
        self.is_connected = True
        return None  # bleak >= 1.0


def test_transport_connect_reports_success(monkeypatch):
    monkeypatch.setattr(bluetooth, "BleakClient", FakeClient)
    transport = bluetooth.BLETransport()
    assert asyncio.run(transport.connect("11:07")) is True
    # already connected: still True, and no second connect
    assert asyncio.run(transport.connect("11:07")) is True
    assert transport.client.connect_calls == 1


def test_exact_model_beats_longer_model_with_same_prefix(monkeypatch):
    fake_discover(monkeypatch, [
        (dev("NEAR", "D110-1234"), adv(rssi=-30)),
        (dev("FAR", "D11-5678"), adv(rssi=-80)),
    ])
    assert asyncio.run(bluetooth.find_device("d11")).address == "FAR"
    assert asyncio.run(bluetooth.find_device("d110")).address == "NEAR"


def test_prefix_match_when_no_exact_model(monkeypatch):
    fake_discover(monkeypatch, [(dev("X", "D11_H123"), adv())])
    assert asyncio.run(bluetooth.find_device("d11_h")).address == "X"


def test_other_model_alone_is_not_picked(monkeypatch):
    # only a D110 nearby: asking for a D11 must not print on it (different DPI and geometry)
    fake_discover(monkeypatch, [(dev("NEAR", "D110-1234"), adv(rssi=-30))])
    with pytest.raises(BLEException):
        asyncio.run(bluetooth.find_device("d11"))
    fake_discover(monkeypatch, [(dev("B", "B18-1"), adv())])
    with pytest.raises(BLEException):
        asyncio.run(bluetooth.find_device("b1"))


def test_model_variant_is_found(monkeypatch):
    # e.g. a D110_M advertising as "D110_M-XXXX" is still a D110 for this app
    fake_discover(monkeypatch, [(dev("M", "D110_M-1234"), adv())])
    assert asyncio.run(bluetooth.find_device("d110")).address == "M"


def test_exact_model_preferred_over_variant(monkeypatch):
    fake_discover(monkeypatch, [
        (dev("VARIANT", "D110_M-1"), adv(rssi=-30)),
        (dev("EXACT", "D110-2"), adv(rssi=-80)),
    ])
    assert asyncio.run(bluetooth.find_device("d110")).address == "EXACT"


def test_known_model_is_not_a_variant(monkeypatch):
    # d11_h is a model of its own (300 dpi): never chosen for a D11
    fake_discover(monkeypatch, [(dev("H", "D11_H-1"), adv()), (dev("H2", "D11_H123"), adv())])
    with pytest.raises(BLEException):
        asyncio.run(bluetooth.find_device("d11"))
    assert asyncio.run(bluetooth.find_device("d11_h")).address in ("H", "H2")
