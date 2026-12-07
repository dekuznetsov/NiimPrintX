import asyncio
import click
from PIL import Image
from NiimPrintX.nimmy.bluetooth import find_device
from NiimPrintX.nimmy.printer import PrinterClient, InfoEnum
from NiimPrintX.nimmy.logger_config import setup_logger, get_logger, logger_enable
from NiimPrintX.nimmy.helper import print_info, print_error, print_success
from NiimPrintX.nimmy import models
from NiimPrintX.nimmy.qr import ERROR_LEVELS, QrError
from NiimPrintX.nimmy.label import CAPTION_POSITIONS, qr_label

from devtools import debug

setup_logger()
logger = get_logger()


@click.group(context_settings={"help_option_names": ['-h', '--help']})
@click.option(
    "-v",
    "--verbose",
    count=True,
    default=0,
    help="Enable verbose logging",
)
@click.pass_context
def niimbot_cli(ctx, verbose):
    ctx.ensure_object(dict)
    ctx.obj['VERBOSE'] = verbose
    setup_logger()
    logger_enable(verbose)


@niimbot_cli.command("print")
@click.option(
    "-m",
    "--model",
    type=click.Choice(["b1", "b18", "b21", "d11", "d11_h", "d110"], False),
    default="d110",
    show_default=True,
    help="Niimbot printer model",
)
@click.option(
    "-d",
    "--density",
    type=click.IntRange(1, 5),
    default=3,
    show_default=True,
    help="Print density",
)
@click.option(
    "-n",
    "--quantity",
    default=1,
    show_default=True,
    help="Print quantity",
)
@click.option(
    "--vo",
    "vertical_offset",
    default=0,
    show_default=True,
    help="Vertical offset in pixels",
)
@click.option(
    "--ho",
    "horizontal_offset",
    default=0,
    show_default=True,
    help="Horizontal offset in pixels",
)
@click.option(
    "-r",
    "--rotate",
    type=click.Choice(["0", "90", "180", "270"]),
    default="0",
    show_default=True,
    help="Image rotation (clockwise)",
)
@click.option(
    "-i",
    "--image",
    type=click.Path(exists=True),
    required=True,
    help="Image path",
)
def print_command(model, density, rotate, image, quantity, vertical_offset, horizontal_offset):
    logger.info(f"Niimbot Printing Start")

    if model in ("b1", "b18", "b21"):
        max_width_px = 384
    if model in ("d11", "d11_h", "d110"):
        max_width_px = 240

    if model in ("b18", "d11", "d11_h", "d110") and density > 3:
        density = 3
    try:
        image = Image.open(image)

        if rotate != "0":
            # PIL library rotates counterclockwise, so we need to multiply by -1
            image = image.rotate(-int(rotate), expand=True)
        assert image.width <= max_width_px, f"Image width too big for {model.upper()}"
        ok = asyncio.run(_print(model, density, image, quantity, vertical_offset, horizontal_offset))
    except Exception as e:
        logger.info(f"{e}")
        print_error(str(e))  # the log handlers are off without -v
        ok = False
    if not ok:
        raise SystemExit(1)


async def _print(model, density, image, quantity, vertical_offset, horizontal_offset):
    """Print and disconnect; True on success."""
    printer = None
    try:
        print_info("Starting print job")
        device = await find_device(model)
        printer = PrinterClient(device)
        if await printer.connect():
            print(f"Connected to {device.name}")
        await printer.print_image(image, density=density, quantity=quantity, vertical_offset=vertical_offset,
                                  horizontal_offset=horizontal_offset)
        print_success("Print job completed")
        await printer.disconnect()
        return True
    except Exception as e:
        logger.debug(f"{e}")
        print_error(f"Print failed: {e}")
        if printer:
            try:
                await printer.disconnect()
            except Exception as cleanup_error:
                logger.debug(f"Disconnect after failure: {cleanup_error}")
        return False


@niimbot_cli.command("info")
@click.option(
    "-m",
    "--model",
    type=click.Choice(["b1", "b18", "b21", "d11", "d11_h", "d110"], False),
    default="d110",
    show_default=True,
    help="Niimbot printer model",
)
def info_command(model):
    logger.info("Niimbot Information")
    print_info("Niimbot Information")
    asyncio.run(_info(model))


async def _info(model):
    try:
        device = await find_device(model)
        printer = PrinterClient(device)
        await printer.connect()
        device_serial = await printer.get_info(InfoEnum.DEVICESERIAL)
        software_version = await printer.get_info(InfoEnum.SOFTVERSION)
        hardware_version = await printer.get_info(InfoEnum.HARDVERSION)
        print(f"Device Serial : {device_serial}")
        print(f"Software Version : {software_version}")
        print(f"Hardware Version : {hardware_version}")
        await printer.disconnect()
    except Exception as e:
        logger.debug(f"{e}")
        print_error(e)
        # await printer.disconnect()


@niimbot_cli.command("qr")
@click.option(
    "-m",
    "--model",
    type=click.Choice(["b1", "b18", "b21", "d11", "d11_h", "d110"], False),
    default="d110",
    show_default=True,
    help="Niimbot printer model",
)
@click.option(
    "-l",
    "--label",
    "label_size",
    default=None,
    help="Label size in mm, WIDTHxHEIGHT (e.g. 40x12). Default: first size known for the model.",
)
@click.option("-t", "--text", "data", required=True, help="Data to encode (text or URL)")
@click.option("--micro", is_flag=True, help="Micro QR: smaller, but phone cameras usually cannot read it")
@click.option(
    "--ecc",
    type=click.Choice(ERROR_LEVELS, False),
    default="L",
    show_default=True,
    help="Minimum error correction level (raised automatically when it costs no space)",
)
@click.option("--module", "module_px", type=click.IntRange(1, 50), default=None,
              help="Module size in printer dots. Default: the largest that fits.")
@click.option("--min-module", "min_module_px", type=click.IntRange(1, 50), default=2, show_default=True,
              help="Smallest module size accepted when sizing automatically")
@click.option("--quiet", "quiet_zone", type=click.IntRange(0, 10), default=2, show_default=True,
              help="Quiet zone (white border) in modules")
@click.option("--align", type=click.Choice(["left", "center", "right"]), default="center", show_default=True,
              help="Horizontal position of the code on the label")
@click.option("-c", "--caption", default=None, help="Text printed with the code (one line)")
@click.option("--caption-pos", type=click.Choice(CAPTION_POSITIONS), default="below", show_default=True,
              help="Caption below the code, or to its right (for narrow labels)")
@click.option("--caption-size", type=click.FloatRange(1, 20), default=2.5, show_default=True,
              help="Caption font size in mm; shrunk automatically if the text is too wide")
@click.option("--font", default=None, help="TrueType font name or path for the caption (default: Arial or DejaVu Sans)")
@click.option("-d", "--density", type=click.IntRange(1, 5), default=3, show_default=True, help="Print density")
@click.option("-n", "--quantity", type=click.IntRange(1, 1000), default=1, show_default=True, help="Print quantity")
@click.option("--preview", type=click.Path(dir_okay=False, writable=True), default=None,
              help="Save the label as PNG to this path and do not print")
def qr_command(model, label_size, data, micro, ecc, module_px, min_module_px, quiet_zone, align, caption,
               caption_pos, caption_size, font, density, quantity, preview):
    """Print a QR code sized to the label, optionally with a caption."""
    try:
        if label_size:
            width_mm, height_mm = models.parse_label_size(label_size)
        elif model in models.LABEL_SIZES:
            width_mm, height_mm = next(iter(models.LABEL_SIZES[model]["size"].values()))
        else:
            raise click.UsageError(f"No default label size for {model.upper()}, pass --label WIDTHxHEIGHT")

        dpi = models.model_dpi(model)
        label_w, label_h, area_w, area_h = models.label_geometry(model, width_mm, height_mm)
        label, code, caption_font = qr_label(
            data, label_w, label_h, area_w, area_h,
            caption=caption, caption_pos=caption_pos, caption_px=models.mm_to_px(caption_size, dpi),
            font=font, align=align, micro=micro, error=ecc, quiet_zone=quiet_zone,
            module_px=module_px, min_module_px=min_module_px,
        )
    except (QrError, ValueError) as e:
        print_error(str(e))
        raise SystemExit(1)

    print_info(
        f"QR {code.designator}: {code.modules}x{code.modules} modules, {code.module_px} dots/module "
        f"({code.module_px * 25.4 / dpi:.2f} mm), {code.size_px} dots, on a "
        f"{width_mm:g}x{height_mm:g} mm label ({area_w}x{area_h} printable)"
    )
    if caption_font:
        print_info(f"Caption {caption_pos}: {caption_font.size}px ({caption_font.size * 25.4 / dpi:.1f} mm)")

    if preview:
        label.save(preview)
        print_success(f"Preview saved to {preview}")
        return

    # Same orientation as the GUI: the label's height runs across the printhead.
    image = label.rotate(-90, Image.NEAREST, expand=True)
    if image.width > models.PRINTHEAD_PX[model]:
        print_error(f"Label is {image.width} dots across, {model.upper()} prints at most "
                    f"{models.PRINTHEAD_PX[model]}")
        raise SystemExit(1)
    if model in models.MAX_DENSITY_3 and density > 3:
        density = 3
    if not asyncio.run(_print(model, density, image, quantity, 0, 0)):
        raise SystemExit(1)


cli = click.CommandCollection(sources=[niimbot_cli])
if __name__ == "__main__":
    niimbot_cli(obj={})
