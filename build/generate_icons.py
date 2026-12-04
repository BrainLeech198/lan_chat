"""Generate PNG and ICO application icons from the canonical SVG artwork."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "site" / "assets" / "lan-chat-icon.svg"
PNG_OUTPUT = ROOT / "assets" / "app-icon.png"
SQUARE_ICON_OUTPUT = ROOT / "assets" / "app-icon-512.png"
ICO_OUTPUT = ROOT / "assets" / "app-icon.ico"
SOURCE_SIZE = 512
OUTPUT_SIZE = 1024
SCALE = 4


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def main() -> None:
    artwork = ET.parse(SOURCE).getroot()
    image = Image.new("RGBA", (SOURCE_SIZE * SCALE, SOURCE_SIZE * SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    for shape in artwork:
        kind = local_name(shape.tag)
        fill = ImageColor.getcolor(shape.attrib["fill"], "RGBA")
        if kind == "rect":
            x = float(shape.attrib.get("x", "0"))
            y = float(shape.attrib.get("y", "0"))
            width = float(shape.attrib["width"])
            height = float(shape.attrib["height"])
            radius = float(shape.attrib.get("rx", "0"))
            draw.rounded_rectangle(
                (x * SCALE, y * SCALE, (x + width) * SCALE, (y + height) * SCALE),
                radius=radius * SCALE,
                fill=fill,
            )
        elif kind == "polygon":
            points = [
                (float(x) * SCALE, float(y) * SCALE)
                for x, y in re.findall(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", shape.attrib["points"])
            ]
            draw.polygon(points, fill=fill)
        else:
            raise ValueError(f"Unsupported logo shape: {kind}")

    image = image.resize((OUTPUT_SIZE, OUTPUT_SIZE), Image.Resampling.LANCZOS)
    PNG_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(PNG_OUTPUT, format="PNG", optimize=True)
    image.resize((512, 512), Image.Resampling.LANCZOS).save(
        SQUARE_ICON_OUTPUT, format="PNG", optimize=True
    )
    image.save(
        ICO_OUTPUT,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(
        f"Generated {PNG_OUTPUT.relative_to(ROOT)}, "
        f"{SQUARE_ICON_OUTPUT.relative_to(ROOT)}, and "
        f"{ICO_OUTPUT.relative_to(ROOT)} from {SOURCE.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
