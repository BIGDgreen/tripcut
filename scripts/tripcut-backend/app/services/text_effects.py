"""
Text Effects: Professional text rendering for video subtitles and title cards.
Pure Pillow implementation — no external dependencies.
"""

from PIL import Image, ImageDraw, ImageFont, ImageFilter
import os


def draw_text_with_effect(
    img: Image.Image,
    text: str,
    position: tuple[int, int],  # (x, y) center position
    font: ImageFont.FreeTypeFont,
    effect: str = "shadow",     # "shadow", "glow", "outline", "gradient", "neon"
    color: tuple = (255, 255, 255),
    **kwargs,
) -> Image.Image:
    """Draw text with a visual effect onto an image."""
    
    effects = {
        "shadow": _draw_shadow_text,
        "glow": _draw_glow_text,
        "outline": _draw_outline_text,
        "neon": _draw_neon_text,
        "pill": _draw_pill_text,
        "outline_shadow": _draw_outline_shadow_text,
        "gradient_pill": _draw_gradient_pill_text,
    }
    
    fn = effects.get(effect, _draw_shadow_text)
    return fn(img, text, position, font, color, **kwargs)


def _draw_shadow_text(img, text, pos, font, color, **kw):
    """Clean text with soft drop shadow."""
    draw = ImageDraw.Draw(img)
    x, y = pos
    shadow_offset = kw.get("shadow_offset", 3)
    shadow_color = kw.get("shadow_color", (0, 0, 0, 120))
    
    # Soft shadow: draw blurred text behind
    shadow_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text((x + shadow_offset, y + shadow_offset), text, font=font, fill=shadow_color, anchor="mm")
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=4))
    
    img = Image.alpha_composite(img.convert("RGBA"), shadow_layer)
    draw = ImageDraw.Draw(img)
    draw.text(pos, text, font=font, fill=color, anchor="mm")
    return img


def _draw_glow_text(img, text, pos, font, color, **kw):
    """Text with colored glow behind it."""
    glow_color = kw.get("glow_color", (16, 185, 129, 100))
    glow_radius = kw.get("glow_radius", 12)
    
    # Glow layer
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.text(pos, text, font=font, fill=glow_color, anchor="mm")
    glow = glow.filter(ImageFilter.GaussianBlur(radius=glow_radius))
    
    # Composite: glow + original + sharp text
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    draw = ImageDraw.Draw(img)
    draw.text(pos, text, font=font, fill=color, anchor="mm")
    return img


def _draw_outline_text(img, text, pos, font, color, **kw):
    """Text with thick outline/stroke."""
    outline_color = kw.get("outline_color", (0, 0, 0, 255))
    outline_width = kw.get("outline_width", 3)
    
    draw = ImageDraw.Draw(img)
    x, y = pos
    
    # Draw outline
    for dx in range(-outline_width, outline_width + 1):
        for dy in range(-outline_width, outline_width + 1):
            if dx == 0 and dy == 0:
                continue
            draw.text((x + dx, y + dy), text, font=font, fill=outline_color, anchor="mm")
    
    # Draw text
    draw.text(pos, text, font=font, fill=color, anchor="mm")
    return img


def _draw_neon_text(img, text, pos, font, color, **kw):
    """Neon glow effect — multiple layers of glow with bright core."""
    neon_color = kw.get("neon_color", color)
    
    # Multiple glow layers at decreasing opacity
    for radius, alpha in [(20, 40), (12, 70), (6, 120)]:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        glow_col = (*neon_color[:3], alpha) if len(neon_color) == 3 else (*neon_color[:3], alpha)
        gd.text(pos, text, font=font, fill=glow_col, anchor="mm")
        glow = glow.filter(ImageFilter.GaussianBlur(radius=radius))
        img = Image.alpha_composite(img.convert("RGBA"), glow)
    
    # Bright core
    draw = ImageDraw.Draw(img)
    draw.text(pos, text, font=font, fill=(255, 255, 255, 255), anchor="mm")
    return img


def _draw_pill_text(img, text, pos, font, color, **kw):
    """Text inside a rounded pill/badge."""
    pill_color = kw.get("pill_color", (0, 0, 0, 130))
    pill_padding = kw.get("pill_padding", (30, 15))
    
    draw = ImageDraw.Draw(img)
    x, y = pos
    
    # Get text size
    bbox = draw.textbbox(pos, text, font=font, anchor="mm")
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    # Draw pill
    pill_rect = [
        x - tw // 2 - pill_padding[0],
        y - th // 2 - pill_padding[1],
        x + tw // 2 + pill_padding[0],
        y + th // 2 + pill_padding[1],
    ]
    
    # Draw on separate layer for alpha
    pill_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill_layer)
    pd.rounded_rectangle(pill_rect, radius=th, fill=pill_color)
    
    img = Image.alpha_composite(img.convert("RGBA"), pill_layer)
    draw = ImageDraw.Draw(img)
    draw.text(pos, text, font=font, fill=color, anchor="mm")
    return img


def _draw_outline_shadow_text(img, text, pos, font, color, **kw):
    """Outline + soft shadow — 抖音最常见的字幕风格."""
    outline_color = kw.get("outline_color", (0, 0, 0, 255))
    outline_width = kw.get("outline_width", 3)
    shadow_offset = kw.get("shadow_offset", 4)

    # Shadow layer
    shadow_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sx, sy = pos[0] + shadow_offset, pos[1] + shadow_offset
    sd.text((sx, sy), text, font=font, fill=(0, 0, 0, 140), anchor="mm")
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=5))
    img = Image.alpha_composite(img.convert("RGBA"), shadow_layer)

    # Outline
    draw = ImageDraw.Draw(img)
    x, y = pos
    for dx in range(-outline_width, outline_width + 1):
        for dy in range(-outline_width, outline_width + 1):
            if dx == 0 and dy == 0:
                continue
            draw.text((x + dx, y + dy), text, font=font, fill=outline_color, anchor="mm")
    draw.text(pos, text, font=font, fill=color, anchor="mm")
    return img


def _draw_gradient_pill_text(img, text, pos, font, color, **kw):
    """Text inside gradient pill — 适合强调关键词/CTA."""
    pill_color_start = kw.get("pill_color_start", (16, 185, 129, 200))  # teal
    pill_color_end = kw.get("pill_color_end", (6, 148, 162, 200))
    pill_padding = kw.get("pill_padding", (30, 15))

    draw = ImageDraw.Draw(img)
    x, y = pos
    bbox = draw.textbbox(pos, text, font=font, anchor="mm")
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pill_rect = [
        x - tw // 2 - pill_padding[0],
        y - th // 2 - pill_padding[1],
        x + tw // 2 + pill_padding[0],
        y + th // 2 + pill_padding[1],
    ]
    w = int(pill_rect[2] - pill_rect[0])
    h = int(pill_rect[3] - pill_rect[1])

    # Gradient pill
    pill_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    for col in range(w):
        ratio = col / max(w - 1, 1)
        r = int(pill_color_start[0] * (1 - ratio) + pill_color_end[0] * ratio)
        g = int(pill_color_start[1] * (1 - ratio) + pill_color_end[1] * ratio)
        b = int(pill_color_start[2] * (1 - ratio) + pill_color_end[2] * ratio)
        a = int(pill_color_start[3] * (1 - ratio) + pill_color_end[3] * ratio)
        pd = ImageDraw.Draw(pill_layer)
        pd.line([(int(pill_rect[0]) + col, int(pill_rect[1])),
                 (int(pill_rect[0]) + col, int(pill_rect[3]))],
                fill=(r, g, b, a))

    # Round corners by masking
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(pill_rect, radius=th, fill=255)
    pill_layer.putalpha(ImageDraw.Draw(pill_layer)._image.split()[-1])
    # Simple approach: just use rounded_rectangle directly
    pill_layer2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd2 = ImageDraw.Draw(pill_layer2)
    avg_r = (pill_color_start[0] + pill_color_end[0]) // 2
    avg_g = (pill_color_start[1] + pill_color_end[1]) // 2
    avg_b = (pill_color_start[2] + pill_color_end[2]) // 2
    pd2.rounded_rectangle(pill_rect, radius=th, fill=(avg_r, avg_g, avg_b, 190))

    img = Image.alpha_composite(img.convert("RGBA"), pill_layer2)
    draw = ImageDraw.Draw(img)
    draw.text(pos, text, font=font, fill=(255, 255, 255, 255), anchor="mm")
    return img


# --- Style presets for different subtitle moods ---
SUBTITLE_STYLES = {
    "default": {"effect": "outline_shadow", "outline_width": 3, "shadow_offset": 4},
    "energetic": {"effect": "glow", "glow_color": (255, 200, 0, 100), "glow_radius": 10},
    "calm": {"effect": "shadow", "shadow_offset": 3},
    "cta": {"effect": "gradient_pill"},
    "accent": {"effect": "neon", "neon_color": (16, 185, 129)},
    "large": {"effect": "outline_shadow", "outline_width": 4, "shadow_offset": 5},
}


def get_font(size: int = 48):
    """Get a Chinese font."""
    for c in [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except:
                continue
    return ImageFont.load_default()


# Quick test
if __name__ == "__main__":
    effects = ["shadow", "glow", "outline", "neon", "pill"]
    font = get_font(48)
    
    for effect in effects:
        img = Image.new("RGBA", (720, 200), (30, 30, 40, 255))
        img = draw_text_with_effect(
            img, f"测试 {effect} 效果", (360, 100), font,
            effect=effect, color=(255, 255, 255),
            glow_color=(16, 185, 129),
            neon_color=(16, 185, 129),
        )
        img.save(f"/tmp/effect_{effect}.png")
        print(f"Saved /tmp/effect_{effect}.png")
