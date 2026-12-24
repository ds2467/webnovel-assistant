"""Generate the desktop application icon (ink-wash style) into assets/app.ico."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets"
INK = (38, 37, 32, 255)
PAPER = (239, 237, 231, 255)
SEAL = (176, 58, 46, 255)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\simkai.ttf",
        r"C:\Windows\Fonts\STKAITI.TTF",
        r"C:\Windows\Fonts\msyh.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/arphic/ukai.ttc",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def render(size: int = 1024) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = int(size * 0.055)
    radius = int(size * 0.22)
    draw.rounded_rectangle(
        (margin, margin, size - margin, size - margin), radius=radius, fill=INK
    )
    # Subtle paper-coloured inner border for a seal-like frame.
    inset = int(size * 0.105)
    draw.rounded_rectangle(
        (inset, inset, size - inset, size - inset),
        radius=int(size * 0.17),
        outline=(239, 237, 231, 70),
        width=max(2, size // 128),
    )
    font = _font(int(size * 0.58))
    text = "墨"
    box = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    draw.text(
        ((size - text_w) / 2 - box[0], (size - text_h) / 2 - box[1] - size * 0.015),
        text,
        font=font,
        fill=PAPER,
    )
    # Small vermilion seal in the lower-right corner.
    seal_size = int(size * 0.11)
    seal_x, seal_y = int(size * 0.72), int(size * 0.71)
    draw.rounded_rectangle(
        (seal_x, seal_y, seal_x + seal_size, seal_y + seal_size),
        radius=int(seal_size * 0.22),
        fill=SEAL,
    )
    return image


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    image = render(1024)
    image.save(OUT_DIR / "app.png")
    image.save(
        OUT_DIR / "app.ico",
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print(f"icon written to {OUT_DIR / 'app.ico'}")


if __name__ == "__main__":
    main()