"""Generate the application icon without external assets."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
S = 1024


def gradient(size: int, c1: tuple[int, int, int], c2: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x * 0.42 + y * 0.58) / max(1, size - 1)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return img


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    bg = gradient(S, (30, 24, 53), (9, 8, 15)).convert("RGBA")
    canvas.paste(bg, (0, 0), rounded_mask(S, 230))

    # A soft accent glow in the lower-right.
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((420, 420, 1120, 1120), fill=(255, 158, 203, 38))
    glow = glow.filter(__import__("PIL.ImageFilter", fromlist=["GaussianBlur"]).GaussianBlur(130))
    canvas.alpha_composite(glow)

    accent = gradient(S, (201, 176, 255), (255, 158, 203)).convert("RGBA")

    # Crescent: a gradient circle with an offset transparent bite.
    big = Image.new("L", (S, S), 0)
    bd = ImageDraw.Draw(big)
    bd.ellipse((252, 210, 792, 750), fill=255)
    bite = Image.new("L", (S, S), 0)
    bd = ImageDraw.Draw(bite)
    bd.ellipse((380, 170, 930, 720), fill=255)
    crescent_mask = Image.new("L", (S, S), 0)
    crescent_mask.paste(big, (0, 0))
    crescent_mask = Image.composite(
        crescent_mask, Image.new("L", (S, S), 0), Image.eval(bite, lambda v: 255 - v)
    )
    moon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    moon.paste(accent, (0, 0), crescent_mask)
    canvas.alpha_composite(moon)

    # Sound bars on the right, fading upward.
    bars = [
        (706, 530, 736, 650, 205),
        (762, 465, 792, 715, 235),
        (818, 400, 848, 780, 255),
    ]
    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for x1, y1, x2, y2, alpha in bars:
        od.rounded_rectangle((x1, y1, x2, y2), radius=(x2 - x1) // 2, fill=(245, 238, 255, alpha))
    canvas.alpha_composite(overlay)

    # Tiny sparkle.
    sd = ImageDraw.Draw(canvas)
    sd.ellipse((300, 710, 330, 740), fill=(255, 158, 203, 220))

    master = canvas.resize((512, 512), Image.Resampling.LANCZOS)
    master.save(ASSETS / "icon.png")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master.save(ASSETS / "icon.ico", sizes=sizes)
    print("wrote", ASSETS / "icon.ico")


if __name__ == "__main__":
    main()
