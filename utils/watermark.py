from typing import Tuple
from PIL import Image, ImageDraw, ImageFont

def _load_font(target_px: int) -> ImageFont.ImageFont:
    # Try to load a common TrueType font for better scaling; fallback to default bitmap font
    try:
        return ImageFont.truetype("DejaVuSans.ttf", target_px)
    except Exception:
        try:
            return ImageFont.truetype("arial.ttf", target_px)
        except Exception:
            return ImageFont.load_default()


def _compute_text_position(img_size: Tuple[int, int], text_size: Tuple[int, int], margin: int) -> Tuple[int, int]:
    W, H = img_size
    w, h = text_size
    x = max(margin, W - w - margin)
    y = max(margin, H - h - margin)
    return x, y


def add_watermark_to_image(img: Image.Image, text: str = "AI-generated", margin: int = 16) -> Image.Image:
    base = img.convert("RGBA")
    W, H = base.size

    # Scale font relative to image size
    font_px = max(14, int(min(W, H) * 0.05))
    font = _load_font(font_px)

    # Measure text size
    tmp_draw = ImageDraw.Draw(base)
    text_w, text_h = tmp_draw.textsize(text, font=font)

    # Create an overlay for the watermark
    overlay = Image.new("RGBA", base.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)

    # Semi-transparent white text with black stroke for contrast
    fill = (255, 255, 255, 170)
    stroke_fill = (0, 0, 0, 200)

    # Optional shadow to improve legibility
    shadow_offset = (1, 1)

    x, y = _compute_text_position((W, H), (text_w, text_h), margin)

    # Draw shadow
    draw.text((x + shadow_offset[0], y + shadow_offset[1]), text, font=font, fill=(0, 0, 0, 100))

    # Draw text with stroke
    draw.text((x, y), text, font=font, fill=fill, stroke_width=max(1, font_px // 18), stroke_fill=stroke_fill)

    # Composite overlay
    watermarked = Image.alpha_composite(base, overlay)
    return watermarked.convert("RGB")


def apply_watermark(input_path: str, output_path: str, text: str = "AI-generated", margin: int = 16) -> None:
    with Image.open(input_path) as im:
        out = add_watermark_to_image(im, text=text, margin=margin)
        out.save(output_path, format="PNG")
