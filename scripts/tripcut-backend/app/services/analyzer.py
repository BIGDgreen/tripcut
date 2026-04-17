"""
Step 1: Analyze each video clip.
Uses FFmpeg + Pillow (no OpenCV dependency).
"""

import json
import subprocess
import tempfile
import os
from pathlib import Path

import numpy as np
from PIL import Image

from app.core.config import FFPROBE_PATH, FFMPEG_PATH, FRAME_SAMPLE_INTERVAL
from app.models.schemas import ClipAnalysis


def get_metadata(video_path: str) -> dict:
    """Extract video metadata using ffprobe."""
    cmd = [
        FFPROBE_PATH, "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        video_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr}")
    return json.loads(result.stdout)


def extract_frames(video_path: str, interval: float = 2.0) -> list[np.ndarray]:
    """Extract frames at given interval using FFmpeg."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", video_path,
            "-vf", f"fps=1/{interval}",
            "-q:v", "2",
            os.path.join(tmp_dir, "frame_%04d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True, text=True)

        frames = []
        for f in sorted(Path(tmp_dir).glob("frame_*.jpg")):
            img = Image.open(f).convert("RGB")
            frames.append(np.array(img))

        return frames


def calculate_blur_score(frame: np.ndarray) -> float:
    """Estimate sharpness using variance of pixel differences (Laplacian approximation)."""
    gray = np.mean(frame, axis=2).astype(np.float64)
    # Simple Laplacian: sum of second derivatives
    laplacian = (
        gray[:-2, 1:-1] + gray[2:, 1:-1] +
        gray[1:-1, :-2] + gray[1:-1, 2:] -
        4 * gray[1:-1, 1:-1]
    )
    return float(np.var(laplacian))


def calculate_brightness(frame: np.ndarray) -> float:
    """Average brightness (0-255)."""
    gray = np.mean(frame, axis=2)
    return float(np.mean(gray))


def calculate_motion_score(frames: list[np.ndarray]) -> float:
    """Estimate motion between consecutive frames."""
    if len(frames) < 2:
        return 0.0

    scores = []
    for i in range(1, len(frames)):
        prev = np.mean(frames[i - 1], axis=2).astype(np.float64)
        curr = np.mean(frames[i], axis=2).astype(np.float64)
        # Resize if shapes differ
        if prev.shape != curr.shape:
            continue
        diff = np.abs(prev - curr)
        scores.append(float(np.mean(diff)))

    return float(np.mean(scores)) if scores else 0.0


def find_best_segment(
    video_path: str,
    duration: float,
    min_len: float = 3.0,
    max_len: float = 10.0,
) -> tuple[float, float]:
    """Find the best segment in a clip based on per-second quality."""
    # Extract 1 frame per second
    frames = extract_frames(video_path, interval=1.0)

    if not frames:
        return 0.0, min(min_len, duration)

    # Score each second
    scores = []
    for frame in frames:
        blur = calculate_blur_score(frame)
        bright = calculate_brightness(frame)
        bright_penalty = 1.0 if 40 < bright < 220 else 0.3
        scores.append(blur * bright_penalty)

    # Find best contiguous window
    window = int(min(max_len, max(min_len, duration * 0.3)))
    window = min(window, len(scores))

    best_score = -1
    best_start = 0

    for start in range(max(1, len(scores) - window + 1)):
        window_score = sum(scores[start: start + window])
        if window_score > best_score:
            best_score = window_score
            best_start = start

    best_end = min(best_start + window, duration)
    return float(best_start), float(best_end)


def analyze_clip(video_path: str) -> ClipAnalysis:
    """Full analysis of a single video clip."""
    path = Path(video_path)

    # 1. Metadata
    meta = get_metadata(video_path)
    video_stream = next(
        (s for s in meta.get("streams", []) if s["codec_type"] == "video"), {}
    )
    fmt = meta.get("format", {})

    duration = float(fmt.get("duration", 0))
    width = int(video_stream.get("width", 0))
    height = int(video_stream.get("height", 0))
    fps_str = video_stream.get("r_frame_rate", "30/1")
    try:
        num, den = fps_str.split("/")
        fps = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    creation_time = fmt.get("tags", {}).get("creation_time")

    # 2. Extract sample frames
    frames = extract_frames(video_path, interval=FRAME_SAMPLE_INTERVAL)

    # 3. Quality metrics
    blur_scores = [calculate_blur_score(f) for f in frames] if frames else [0]
    brightness_vals = [calculate_brightness(f) for f in frames] if frames else [128]
    motion = calculate_motion_score(frames)

    avg_blur = float(np.mean(blur_scores))
    avg_brightness = float(np.mean(brightness_vals))

    # 4. Scene classification (rule-based)
    scene_tags = _classify_scene(avg_brightness, motion, duration)

    # 5. Find best segment
    best_start, best_end = find_best_segment(video_path, duration)

    # 6. Highlight score
    highlight_score = _calculate_highlight_score(
        avg_blur, avg_brightness, motion, duration
    )

    return ClipAnalysis(
        path=video_path,
        filename=path.name,
        duration=duration,
        resolution=f"{width}x{height}",
        fps=fps,
        creation_time=creation_time,
        scene_tags=scene_tags,
        highlight_score=highlight_score,
        best_start=best_start,
        best_end=best_end,
        has_speech=False,
        blur_score=avg_blur,
        brightness=avg_brightness,
        motion_score=motion,
    )


def _classify_scene(brightness: float, motion: float, duration: float) -> list[str]:
    """Rule-based scene classification (placeholder for CLIP)."""
    tags = []
    if brightness > 150:
        tags.append("outdoor")
    elif brightness < 60:
        tags.append("night")
    else:
        tags.append("indoor")

    if motion > 20:
        tags.append("action")
    elif motion < 3:
        tags.append("static")
    else:
        tags.append("moderate")

    if duration > 30:
        tags.append("long")
    elif duration < 5:
        tags.append("short")

    return tags


def _calculate_highlight_score(
    blur: float, brightness: float, motion: float, duration: float
) -> float:
    """Calculate a 0-100 highlight score."""
    score = 0.0
    score += min(blur / 500, 1.0) * 30
    if 60 < brightness < 200:
        score += 25
    elif 40 < brightness < 220:
        score += 15
    else:
        score += 5
    if 5 < motion < 25:
        score += 25
    elif motion < 5:
        score += 10
    else:
        score += 15
    if 3 < duration < 30:
        score += 20
    elif duration <= 3:
        score += 10
    else:
        score += 15
    return min(score, 100.0)
