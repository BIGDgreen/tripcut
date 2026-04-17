"""
Subtitle Burner: THE SINGLE source of truth for burning subtitles onto video clips.

Design principle: burn subtitles PER CLIP before concat, never on the full video.
This avoids cumulative time drift that causes subtitles to disappear in later segments.
"""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.core.config import FFMPEG_PATH


@dataclass
class SubtitleEntry:
    """One subtitle for a specific segment."""
    seg_index: int       # Which segment (0-based)
    text: str            # The subtitle text (= narration)
    style: str = "large" # "large", "default", "accent"


def burn_subtitles_per_clip(
    trimmed_files: list[str],
    subtitles: list[SubtitleEntry],
    font_size: int = 48,
) -> list[str]:
    """
    Burn subtitles onto individual clips BEFORE concatenation.
    
    This is the ONLY way to add subtitles. Never burn onto the concatenated video.
    
    Args:
        trimmed_files: List of paths to trimmed video segments
        subtitles: List of SubtitleEntry, matched by seg_index
        font_size: Base font size
    
    Returns:
        List of paths (same order), with subtitles burned in where applicable
    """
    from app.services.text_overlay import burn_text_overlays, TextSegment

    result_files = []

    for idx, seg_file in enumerate(trimmed_files):
        # Get this segment's actual duration
        seg_dur = _get_duration(seg_file)

        # Find subtitles for this segment by index
        clip_subs = [s for s in subtitles if s.seg_index == idx]

        if not clip_subs:
            result_files.append(seg_file)
            continue

        # Convert to TextSegment with local timing (0.3s padding on each end)
        local_texts = [
            TextSegment(
                start=0.3,
                end=max(0.6, seg_dur - 0.3),
                text=sub.text,
                style=sub.style,
            )
            for sub in clip_subs
        ]

        # Burn
        burned_file = seg_file + ".burned.mp4"
        burn_text_overlays(seg_file, burned_file, local_texts, font_size)

        if os.path.exists(burned_file) and os.path.getsize(burned_file) > 0:
            os.replace(burned_file, seg_file)  # Replace in-place
            print(f"    ✅ Seg {idx}: \"{clip_subs[0].text}\"")
        else:
            print(f"    ⚠️ Seg {idx}: burn failed, keeping original")

        result_files.append(seg_file)

    return result_files


def _get_duration(path: str) -> float:
    """Get video duration in seconds."""
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True,
    )
    try:
        return float(result.stdout.strip())
    except (ValueError, AttributeError):
        return 3.0
