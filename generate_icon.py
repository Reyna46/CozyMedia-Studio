"""Generate crisp warm cozy icon (ICO + PNG) for CozyMedia Studio."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter


def build_icon(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    pad = 48
    radius = 230
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    top_rgb = (44, 32, 25)
    bot_rgb = (21, 15, 12)
    for y in range(pad, size - pad):
        t = (y - pad) / max(1, (size - 2 * pad))
        r = int(top_rgb[0] * (1 - t) + bot_rgb[0] * t)
        g = int(top_rgb[1] * (1 - t) + bot_rgb[1] * t)
        b = int(top_rgb[2] * (1 - t) + bot_rgb[2] * t)
        gdraw.line([(pad, y), (size - pad, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, size - pad, size - pad], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Warm honey-terracotta & sage ambient glow
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse([70, 60, 640, 620], fill=(227, 139, 84, 85))
    glow_draw.ellipse([420, 430, 960, 960], fill=(138, 196, 146, 75))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=115))
    img = Image.alpha_composite(img, Image.composite(glow, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask))

    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [pad + 5, pad + 5, size - pad - 5, size - pad - 5],
        radius=radius - 3,
        outline=(227, 139, 84, 110),
        width=9,
    )

    # Top-left warm terracotta video card
    draw.rounded_rectangle([175, 205, 525, 445], radius=50, fill=(56, 35, 24, 240), outline=(227, 139, 84, 255), width=14)
    for sx in (220, 275, 330, 385, 440):
        draw.rounded_rectangle([sx, 238, sx + 28, 262], radius=7, fill=(236, 192, 114, 220))
    draw.polygon([(318, 298), (318, 404), (406, 351)], fill=(244, 178, 132, 255))

    # Bottom-right soft sage clean-shield / video card
    draw.rounded_rectangle([499, 579, 849, 819], radius=50, fill=(28, 45, 33, 240), outline=(138, 196, 146, 255), width=14)
    for sx in (544, 599, 654, 709, 764):
        draw.rounded_rectangle([sx, 760, sx + 28, 784], radius=7, fill=(138, 196, 146, 210))
    # Sparkle / clean star inside sage card
    cx, cy = 674, 672
    draw.polygon(
        [(cx, cy - 64), (cx + 19, cy - 19), (cx + 64, cy), (cx + 19, cy + 19),
         (cx, cy + 64), (cx - 19, cy + 19), (cx - 64, cy), (cx - 19, cy - 19)],
        fill=(158, 214, 165, 255),
    )

    # Top-right curved warm amber arrow
    draw.line([(568, 326), (725, 326), (725, 514)], fill=(236, 192, 114, 255), width=36, joint="curve")
    draw.polygon([(665, 464), (785, 464), (725, 550)], fill=(236, 192, 114, 255))

    # Bottom-left curved sage arrow
    draw.line([(456, 698), (299, 698), (299, 510)], fill=(138, 196, 146, 255), width=36, joint="curve")
    draw.polygon([(239, 560), (359, 560), (299, 474)], fill=(138, 196, 146, 255))

    png_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    png_256.save(out_dir / "mkvmp4.png", format="PNG")
    img.save(
        out_dir / "mkvmp4.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Saved cozy icon to {out_dir}")


if __name__ == "__main__":
    build_icon(Path(__file__).resolve().parent / "assets")
