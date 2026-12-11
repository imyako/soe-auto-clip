#!/usr/bin/env python3
"""Build the small animated workflow visual used in SOE's GitHub README."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "assets" / "soe-workflow-animation.gif"
W, H, FRAME_COUNT = 768, 264, 8
BG = (7, 9, 18)
WHITE = (239, 242, 255)
MUTED = (157, 164, 190)
PURPLE = (164, 109, 255)
CARD_X = [28, 215, 402, 589]
CARD_W, CARD_Y, CARD_H = 151, 82, 120
STAGES = [
    ("DISCOVER", "Public sources"),
    ("RUST CORE", "Index · probe · score"),
    ("AI EDIT", "Whisper · captions"),
    ("EXPORT", "Review · publish"),
]


def get_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def centered(draw: ImageDraw.ImageDraw, x: float, y: int, text: str,
             font: ImageFont.ImageFont, fill: tuple[int, int, int]) -> None:
    box = draw.textbbox((0, 0), text, font=font)
    draw.text((int(x - (box[2] - box[0]) / 2), y), text, font=font, fill=fill)


def draw_stage_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, stage: int,
                    color: tuple[int, int, int]) -> None:
    if stage == 0:
        draw.ellipse((cx - 18, cy - 18, cx + 10, cy + 10), outline=color, width=3)
        draw.line((cx + 7, cy + 7, cx + 22, cy + 22), fill=color, width=4)
    elif stage == 1:
        draw.rounded_rectangle((cx - 18, cy - 18, cx + 18, cy + 18), radius=6, outline=color, width=3)
        for offset in (-11, 0, 11):
            draw.line((cx - 25, cy + offset, cx - 18, cy + offset), fill=color, width=2)
            draw.line((cx + 18, cy + offset, cx + 25, cy + offset), fill=color, width=2)
            draw.line((cx + offset, cy - 25, cx + offset, cy - 18), fill=color, width=2)
            draw.line((cx + offset, cy + 18, cx + offset, cy + 25), fill=color, width=2)
        draw.polygon([(cx - 5, cy - 9), (cx + 8, cy), (cx - 5, cy + 9)], fill=color)
    elif stage == 2:
        draw.rounded_rectangle((cx - 23, cy - 17, cx + 23, cy + 17), radius=6, outline=color, width=3)
        for index, height in enumerate((7, 14, 9, 20, 10, 15, 7)):
            x = cx - 15 + index * 5
            draw.line((x, cy - height // 2, x, cy + height // 2), fill=color, width=2)
    else:
        draw.rounded_rectangle((cx - 19, cy - 18, cx + 19, cy + 21), radius=5, outline=color, width=3)
        draw.line((cx, cy + 13, cx, cy - 7), fill=color, width=3)
        draw.line((cx - 8, cy + 1, cx, cy - 8, cx + 8, cy + 1), fill=color, width=3)


def build(output: Path) -> None:
    frames: list[Image.Image] = []
    title_font, subtitle_font = get_font(16, True), get_font(9)
    card_title_font, card_sub_font = get_font(11, True), get_font(8)
    footer_font = get_font(9, True)

    for frame_number in range(FRAME_COUNT):
        progress = frame_number / (FRAME_COUNT - 1)
        canvas = Image.new("RGBA", (W, H), BG + (255,))
        ambient = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ambient_draw = ImageDraw.Draw(ambient)
        ambient_draw.ellipse((170, -110, 610, 330), fill=(72, 36, 130, 45))
        ambient = ambient.filter(ImageFilter.GaussianBlur(60))
        canvas = Image.alpha_composite(canvas, ambient)
        draw = ImageDraw.Draw(canvas)

        centered(draw, W / 2, 18, "FROM SOURCE TO FINISHED SHORT", title_font, WHITE)
        centered(draw, W / 2, 43, "SOE  /  STREAM OPTIMIZATION ENGINE", subtitle_font, MUTED)

        line_y = 143
        draw.line((CARD_X[0] + CARD_W, line_y, CARD_X[3], line_y), fill=(60, 53, 85), width=3)
        moving_x = int(CARD_X[0] + CARD_W + progress * (CARD_X[3] - CARD_X[0] - CARD_W))
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.ellipse((moving_x - 10, line_y - 10, moving_x + 10, line_y + 10), fill=(181, 120, 255, 220))
        glow = glow.filter(ImageFilter.GaussianBlur(9))
        canvas = Image.alpha_composite(canvas, glow)
        draw = ImageDraw.Draw(canvas)

        active_stage = min(3, int(progress * 4))
        for index, x in enumerate(CARD_X):
            active = index == active_stage
            edge = (170, 118, 255) if active else (57, 59, 84)
            fill = (18, 16, 31) if active else (13, 16, 27)
            draw.rounded_rectangle((x, CARD_Y, x + CARD_W, CARD_Y + CARD_H),
                                   radius=13, fill=fill, outline=edge, width=2)
            color = PURPLE if active else (125, 126, 158)
            draw_stage_icon(draw, x + CARD_W // 2, CARD_Y + 34, index, color)
            centered(draw, x + CARD_W / 2, CARD_Y + 67, STAGES[index][0], card_title_font,
                     WHITE if active else (204, 207, 224))
            centered(draw, x + CARD_W / 2, CARD_Y + 88, STAGES[index][1], card_sub_font, MUTED)
            draw.ellipse((x + CARD_W // 2 - 3, CARD_Y + 105, x + CARD_W // 2 + 3, CARD_Y + 111),
                         fill=PURPLE if active else (63, 65, 87))
            if index < 3:
                ax = x + CARD_W + 17
                draw.line((ax - 7, line_y, ax + 2, line_y), fill=(128, 104, 172), width=2)
                draw.line((ax - 2, line_y - 4, ax + 2, line_y), fill=(128, 104, 172), width=2)
                draw.line((ax - 2, line_y + 4, ax + 2, line_y), fill=(128, 104, 172), width=2)

        centered(draw, W / 2, 227, "RUST-FIRST CORE  ·  LOCAL AI  ·  CREATOR-CONTROLLED PUBLISHING",
                 footer_font, (180, 168, 213))
        draw.rounded_rectangle((96, 253, 672, 256), radius=2, fill=(46, 41, 66))
        draw.rounded_rectangle((96, 253, max(99, 96 + int(576 * progress)), 256),
                               radius=2, fill=(153, 104, 247))
        frames.append(canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=112))

    selected = [frames[index].convert("RGB").resize((640, 220), Image.Resampling.LANCZOS)
                for index in (0, 2, 5, 7)]
    compact = [frame.quantize(colors=48, method=Image.Quantize.MEDIANCUT) for frame in selected]
    output.parent.mkdir(parents=True, exist_ok=True)
    compact[0].save(output, save_all=True, append_images=compact[1:], duration=230,
                    loop=0, optimize=True, disposal=2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    build(args.output)
    print(f"Wrote workflow animation: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
