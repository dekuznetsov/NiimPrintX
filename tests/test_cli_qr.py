import zxingcpp
from click.testing import CliRunner
from PIL import Image

from NiimPrintX.cli import command

URL = "https://example.com/abc"


def run(*args):
    return CliRunner().invoke(command.niimbot_cli, ["qr", *args], obj={})


def test_preview_writes_decodable_label(tmp_path):
    out = tmp_path / "label.png"
    result = run("-m", "d110", "-l", "40x12", "-t", URL, "--preview", str(out))
    assert result.exit_code == 0, result.output
    img = Image.open(out)
    assert img.size == (319, 95)
    assert [r.text for r in zxingcpp.read_barcodes(img)] == [URL]


def test_default_label_for_model(tmp_path):
    out = tmp_path / "label.png"
    result = run("-m", "b18", "-t", URL, "--preview", str(out))
    assert result.exit_code == 0, result.output
    assert Image.open(out).size == (319, 111)  # 40x14 mm


def test_too_long_fails_without_printing(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(command, "_print", lambda *a: called.append(a))
    result = run("-l", "40x12", "-t", "https://github.com/labbots/NiimPrintX/releases/latest")
    assert result.exit_code == 1
    assert "only 64 available" in result.output
    assert not called


def test_model_without_labels_needs_label_option():
    result = run("-m", "b21", "-t", URL, "--preview", "x.png")
    assert result.exit_code != 0
    assert "--label" in result.output


def test_print_sends_rotated_image(monkeypatch):
    sent = {}

    async def fake_print(model, density, image, quantity, vo, ho):
        sent.update(model=model, density=density, size=image.size, quantity=quantity)

    monkeypatch.setattr(command, "_print", fake_print)
    result = run("-m", "d110", "-l", "40x12", "-t", URL, "-d", "5", "-n", "2")
    assert result.exit_code == 0, result.output
    # rotated: label height runs across the printhead; D110 density capped at 3
    assert sent == {"model": "d110", "density": 3, "size": (95, 319), "quantity": 2}
