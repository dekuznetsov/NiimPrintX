"""PrinterClient without a printer: line encoding, command timeouts, bounded print waits."""
import asyncio
from types import SimpleNamespace

import pytest
from PIL import Image

from NiimPrintX.nimmy.exception import PrinterException
from NiimPrintX.nimmy.printer import PrinterClient


def burned(packets):
    return sum(bin(int.from_bytes(p.data[6:], "big")).count("1") for p in packets)


@pytest.mark.parametrize("ho,vo", [(4, 0), (0, 3), (5, 2)])
def test_positive_offsets_pad_with_white(ho, vo):
    """fill=1 used to burn a black bar for every positive offset."""
    white = Image.new("L", (16, 4), 255)
    packets = list(PrinterClient._encode_image(None, white, vertical_offset=vo, horizontal_offset=ho))
    assert burned(packets) == 0
    assert len(packets) == 4 + vo


def test_offsets_keep_the_image():
    img = Image.new("L", (16, 4), 255)
    img.putpixel((0, 0), 0)  # one black dot, top left
    plain = burned(PrinterClient._encode_image(None, img))
    shifted = list(PrinterClient._encode_image(None, img, vertical_offset=2, horizontal_offset=3))
    assert plain == burned(shifted) == 1
    assert burned(shifted[:2]) == 0 and burned(shifted[2:3]) == 1


def test_negative_vertical_offset_crops_top_rows():
    img = Image.new("L", (16, 4), 255)
    img.putpixel((0, 0), 0)
    packets = list(PrinterClient._encode_image(None, img, vertical_offset=-1))
    assert len(packets) == 3 and burned(packets) == 0


class Transport:
    """Connected; answers each command with reply(), or never when reply is None."""

    def __init__(self, reply=None):
        self.client = SimpleNamespace(is_connected=True)
        self.reply = reply
        self.notifying = 0
        self.handler = None

    async def start_notification(self, uuid, handler):
        self.notifying += 1
        self.handler = handler

    async def stop_notification(self, uuid):
        self.notifying -= 1

    async def write(self, data, uuid):
        if self.reply:
            asyncio.get_running_loop().call_soon(self.handler, None, self.reply())

    async def disconnect(self):
        pass


def client(transport):
    p = PrinterClient(SimpleNamespace(address="x", name="D110"))
    p.transport = transport
    p.char_uuid = "c"
    return p


def test_timeout_raises_and_stops_notifications():
    """It used to return None (callers then failed on .data) and leave notifications on."""
    p = client(Transport())
    with pytest.raises(PrinterException, match="No response from the printer to GET_INFO"):
        asyncio.run(p.send_command(0x40, b"\x08", timeout=0.1))
    assert p.transport.notifying == 0


def test_reply_is_returned_and_notifications_stopped():
    reply = b"\x55\x55\x48\x01\x07\x4e\xaa\xaa"  # type 0x48, data 07
    p = client(Transport(reply=lambda: reply))
    packet = asyncio.run(p.send_command(0x40, b"\x08", timeout=1))
    assert packet.type == 0x48 and packet.data == b"\x07"
    assert p.transport.notifying == 0


def stub_print_steps(p, pages):
    async def ok(*a, **k):
        return True

    for name in ("set_label_density", "set_label_type", "start_print", "start_page_print", "set_dimension",
                 "set_quantity", "end_page_print", "end_print", "write_raw"):
        setattr(p, name, ok)

    async def status():
        return {"page": pages, "progress1": 0, "progress2": 0}

    p.get_print_status = status


def test_print_that_never_finishes_times_out(monkeypatch):
    """A printer stuck at page 0 (e.g. out of labels) used to keep print_image waiting forever."""
    p = client(Transport())
    monkeypatch.setattr(p, "PRINT_TIMEOUT_S", 0.3)
    monkeypatch.setattr(p, "PRINT_TIMEOUT_PER_COPY_S", 0)
    stub_print_steps(p, pages=0)
    with pytest.raises(PrinterException, match="0 of 1 printed"):
        asyncio.run(asyncio.wait_for(p.print_image(Image.new("L", (8, 2), 255)), 5))


def test_print_finishes_when_page_count_reached_or_passed():
    for pages in (2, 3):
        p = client(Transport())
        stub_print_steps(p, pages=pages)
        asyncio.run(asyncio.wait_for(p.print_image(Image.new("L", (8, 2), 255), quantity=2), 5))
