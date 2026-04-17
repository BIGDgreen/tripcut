"""
Title Card: Generate intro/outro with blurred VIDEO playing in background + text overlay.
Not a static image — actual video with heavy blur, darker overlay, and centered text.
"""

import subprocess
import os
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

from app.core.config import FFMPEG_PATH


def generate_title_card(
    text: str,
    output_path: str,
    duration: float = 3.0,
    width: int = 720,
    height: int = 1280,
    fps: int = 30,
    background_video: str = "",
    text_color: tuple = (255, 255, 255),
    font_size: int = 52,
) -> str:
    """
    Generate a title card as a short video clip.
    If background_video provided: blurred video plays in background with text overlay.
    Otherwise: gradient background with text.
    """
    if background_video and os.path.exists(background_video):
        return _create_video_bg_card(text, output_path, duration, width, height, fps,
                                      background_video, text_color, font_size)
    else:
        return _create_static_card(text, output_path, duration, width, height, fps,
                                    text_color, font_size)


def _create_video_bg_card(
    text: str, output_path: str, duration: float,
    width: int, height: int, fps: int,
    bg_video: str, text_color: tuple, font_size: int,
) -> str:
    """Create title card with blurred video background (dynamic, not static)."""

    with tempfile.TemporaryDirectory() as tmp_dir:
        # Step 1: Create blurred + darkened background video
        blurred_path = os.path.join(tmp_dir, "blurred.mp4")

        # FFmpeg: scale to fill, blur, darken, trim to duration
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"boxblur=25:5,"
            f"eq=brightness=-0.15:saturation=1.2,"
            f"setsar=1"
        )

        cmd = [
            FFMPEG_PATH, "-y",
            "-stream_loop", "-1",  # Loop source video if shorter than duration
            "-i", bg_video,
            "-t", str(duration),
            "-vf", vf,
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-an",  # no audio for bg
            blurred_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            # Fallback to static
            return _create_static_card(text, output_path, duration, width, height, fps,
                                        text_color, font_size)

        # Step 2: Create text overlay image (transparent PNG)
        text_png = os.path.join(tmp_dir, "text.png")
        _create_text_overlay(text, text_png, width, height, font_size, text_color)

        # Step 3: Overlay text on blurred video
        cmd2 = [
            FFMPEG_PATH, "-y",
            "-i", blurred_path,
            "-i", text_png,
            "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={duration}",
            "-filter_complex", "[0:v][1:v]overlay=0:0[v]",
            "-map", "[v]",
            "-map", "2:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-t", str(duration),
            "-shortest",
            output_path,
        ]
        result2 = subprocess.run(cmd2, capture_output=True, text=True)

        if result2.returncode != 0:
            return _create_static_card(text, output_path, duration, width, height, fps,
                                        text_color, font_size)

    return output_path


def _create_static_card(
    text: str, output_path: str, duration: float,
    width: int, height: int, fps: int,
    text_color: tuple, font_size: int,
) -> str:
    """Fallback: static gradient card."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        img = Image.new("RGB", (width, height))
        draw = ImageDraw.Draw(img)
        # Gradient
        for y in range(height):
            ratio = y / height
            r = int(16 * (1 - ratio) + 20 * ratio)
            g = int(185 * (1 - ratio) + 184 * ratio)
            b = int(129 * (1 - ratio) + 166 * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Draw text
        font = _get_font(font_size)
        _draw_centered_text(draw, text, font, width, height, font_size, text_color)

        card_path = os.path.join(tmp_dir, "card.jpg")
        img.save(card_path, quality=95)

        cmd = [
            FFMPEG_PATH, "-y",
            "-loop", "1", "-i", card_path,
            "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={duration}",
            "-t", str(duration),
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", output_path,
        ]
        subprocess.run(cmd, capture_output=True, text=True)

    return output_path


def _create_text_overlay(
    text: str, output_path: str,
    width: int, height: int,
    font_size: int, text_color: tuple,
):
    """Create a transparent PNG with centered text."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Semi-transparent dark bar behind text for readability
    font = _get_font(font_size)
    lines = _wrap_text(text, font, int(width * 0.8), draw)
    line_h = font_size + 12
    total_h = len(lines) * line_h
    y_start = (height - total_h) // 2

    # Use text_effects for professional rendering
    from app.services.text_effects import draw_text_with_effect

    # Draw each line with pill effect
    for i, line in enumerate(lines):
        line_y = y_start + i * line_h + line_h // 2
        img = draw_text_with_effect(
            img, line,
            position=(width // 2, line_y),
            font=font,
            effect="pill",
            color=text_color,
            pill_color=(0, 0, 0, 100),
            pill_padding=(35, 12),
        )

    img.save(output_path)


def _draw_centered_text(draw, text, font, width, height, font_size, text_color):
    """Draw centered text on a draw context."""
    lines = _wrap_text(text, font, int(width * 0.8), draw)
    line_h = font_size + 12
    total_h = len(lines) * line_h
    y_start = (height - total_h) // 2

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (width - tw) // 2
        y = y_start + i * line_h
        for dx in [-2, -1, 1, 2]:
            for dy in [-2, -1, 1, 2]:
                draw.text((x + dx, y + dy), line, font=font, fill=(0, 0, 0))
        draw.text((x, y), line, font=font, fill=text_color)


def _get_font(size):
    for c in ["/System/Library/Fonts/STHeiti Medium.ttc",
              "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/System/Library/Fonts/PingFang.ttc"]:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except:
                continue
    return ImageFont.load_default()


def _wrap_text(text, font, max_width, draw):
    bbox = draw.textbbox((0, 0), text, font=font)
    if bbox[2] - bbox[0] <= max_width:
        return [text]
    lines, current = [], ""
    for char in text:
        test = current + char
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] > max_width and current:
            lines.append(current)
            current = char
        else:
            current = test
    if current:
        lines.append(current)
    return lines
