"""Generate Hoolo's reproducible Windows application icon assets."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "frontend" / "assets"
CANVAS_SIZE = 1024


def _orb_layer() -> Image.Image:
    layer = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    pixels = layer.load()
    center_x, center_y = 512, 512
    radius = 280
    for y in range(center_y - radius, center_y + radius + 1):
        for x in range(center_x - radius, center_x + radius + 1):
            dx = (x - center_x) / radius
            dy = (y - center_y) / radius
            distance = (dx * dx + dy * dy) ** 0.5
            if distance > 1:
                continue
            highlight = max(0.0, 1.0 - (((dx + 0.34) ** 2 + (dy + 0.38) ** 2) ** 0.5) / 1.25)
            edge = max(0.0, 1.0 - distance)
            red = int(55 + 126 * highlight + 18 * edge)
            green = int(166 + 66 * highlight + 14 * edge)
            blue = int(164 + 65 * highlight + 20 * edge)
            pixels[x, y] = (red, green, blue, 255)
    return layer


def _draw_letter(image: Image.Image) -> None:
    """The H of the logo, with round ends."""
    draw = ImageDraw.Draw(image)
    white, half = (255, 255, 255, 255), 41
    left, right, top, middle, bottom = 394, 630, 366, 512, 658
    for start, end in (((left, top), (left, bottom)), ((right, top), (right, bottom)), ((left, middle), (right, middle))):
        draw.line((*start, *end), fill=white, width=half * 2)
        for x, y in (start, end):
            draw.ellipse((x - half, y - half, x + half, y + half), fill=white)


def create_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((60, 60, 964, 964), radius=224, fill=(4, 43, 49, 255))
    draw.rounded_rectangle(
        (76, 76, 948, 948),
        radius=208,
        outline=(73, 172, 170, 190),
        width=15,
    )

    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse((192, 192, 832, 832), fill=(79, 215, 207, 118))
    glow = glow.filter(ImageFilter.GaussianBlur(62))
    image.alpha_composite(glow)

    draw = ImageDraw.Draw(image)
    draw.ellipse((150, 150, 874, 874), outline=(86, 188, 184, 84), width=15)
    image.alpha_composite(_orb_layer())
    _draw_letter(image)
    return image


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    icon = create_icon()
    png = icon.resize((512, 512), Image.Resampling.LANCZOS)
    png.save(OUTPUT / "hoolo.png", optimize=True)
    icon.save(
        OUTPUT / "hoolo.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


if __name__ == "__main__":
    main()
