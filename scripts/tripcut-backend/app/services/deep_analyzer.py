"""
Deep Analysis: Per-second quality scoring + junk detection.
Identifies shaky, blurry, chaotic, poorly-lit segments to remove.
"""

import subprocess
import tempfile
import os
from pathlib import Path
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from app.core.config import FFMPEG_PATH, FFPROBE_PATH


@dataclass
class SecondScore:
    """Quality score for a single second of video."""
    time: float
    sharpness: float = 0.0      # Higher = sharper
    brightness: float = 0.0     # 0-255
    motion: float = 0.0         # Movement amount
    stability: float = 0.0      # Low = shaky
    is_usable: bool = True      # False = should be cut
    issues: list[str] = field(default_factory=list)


@dataclass 
class ClipDeepAnalysis:
    """Deep per-second analysis of a video clip."""
    path: str
    filename: str
    duration: float
    width: int
    height: int
    creation_time: str | None
    
    # Per-second scores
    second_scores: list[SecondScore] = field(default_factory=list)
    
    # Aggregated
    avg_sharpness: float = 0.0
    avg_brightness: float = 0.0
    avg_motion: float = 0.0
    usable_ratio: float = 1.0   # Percentage of seconds that are usable
    
    # Best segments (contiguous usable sections)
    best_segments: list[tuple[float, float, float]] = field(default_factory=list)  # (start, end, avg_score)
    
    # Content description (filled by multimodal AI)
    scene_description: str = ""
    mood: str = ""
    content_tags: list[str] = field(default_factory=list)


def deep_analyze_clip(video_path: str) -> ClipDeepAnalysis:
    """Analyze every second of a video clip for quality and content."""
    path = Path(video_path)
    
    # Get metadata
    meta = _get_metadata(video_path)
    duration = meta["duration"]
    width = meta["width"]
    height = meta["height"]
    creation_time = meta.get("creation_time")
    
    # Extract 1 frame per second
    frames = _extract_frames_per_second(video_path, duration)
    
    # Score each second
    second_scores = []
    prev_frame = None
    
    for i, frame in enumerate(frames):
        t = float(i)
        score = SecondScore(time=t)
        
        # Sharpness (Laplacian variance)
        score.sharpness = _calc_sharpness(frame)
        
        # Brightness
        score.brightness = _calc_brightness(frame)
        
        # Motion & stability
        if prev_frame is not None and prev_frame.shape == frame.shape:
            score.motion, score.stability = _calc_motion_stability(prev_frame, frame)
        else:
            score.motion = 0.0
            score.stability = 100.0
        
        # Detect issues
        score.issues = []
        
        if score.sharpness < 50:
            score.issues.append("blurry")
        
        if score.brightness < 25:
            score.issues.append("too_dark")
        elif score.brightness > 240:
            score.issues.append("overexposed")
        
        if score.stability < 20:
            score.issues.append("shaky")
        
        if score.motion > 60:
            score.issues.append("chaotic_motion")
        
        # Mark as unusable if has critical issues
        score.is_usable = len(score.issues) == 0
        
        second_scores.append(score)
        prev_frame = frame
    
    # Calculate aggregated stats
    usable_count = sum(1 for s in second_scores if s.is_usable)
    
    analysis = ClipDeepAnalysis(
        path=video_path,
        filename=path.name,
        duration=duration,
        width=width,
        height=height,
        creation_time=creation_time,
        second_scores=second_scores,
        avg_sharpness=float(np.mean([s.sharpness for s in second_scores])) if second_scores else 0,
        avg_brightness=float(np.mean([s.brightness for s in second_scores])) if second_scores else 128,
        avg_motion=float(np.mean([s.motion for s in second_scores])) if second_scores else 0,
        usable_ratio=usable_count / len(second_scores) if second_scores else 0,
    )
    
    # Find best contiguous usable segments
    analysis.best_segments = _find_best_segments(second_scores)
    
    return analysis


def _get_metadata(video_path: str) -> dict:
    """Extract basic metadata."""
    cmd = [
        FFPROBE_PATH, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", video_path,
    ]
    import json
    result = subprocess.run(cmd, capture_output=True, text=True)
    data = json.loads(result.stdout)
    
    video_stream = next(
        (s for s in data.get("streams", []) if s["codec_type"] == "video"), {}
    )
    fmt = data.get("format", {})
    
    return {
        "duration": float(fmt.get("duration", 0)),
        "width": int(video_stream.get("width", 0)),
        "height": int(video_stream.get("height", 0)),
        "creation_time": fmt.get("tags", {}).get("creation_time"),
    }


def _extract_frames_per_second(video_path: str, duration: float) -> list[np.ndarray]:
    """Extract one frame per second."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            FFMPEG_PATH, "-y", "-i", video_path,
            "-vf", "fps=1", "-q:v", "3", "-s", "480x270",  # Low res for speed
            os.path.join(tmp_dir, "f_%04d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True, text=True)
        
        frames = []
        for f in sorted(Path(tmp_dir).glob("f_*.jpg")):
            img = Image.open(f).convert("RGB")
            frames.append(np.array(img))
        return frames


def _calc_sharpness(frame: np.ndarray) -> float:
    """Laplacian variance — higher is sharper."""
    gray = np.mean(frame, axis=2).astype(np.float64)
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    lap = (
        gray[:-2, 1:-1] + gray[2:, 1:-1] +
        gray[1:-1, :-2] + gray[1:-1, 2:] -
        4 * gray[1:-1, 1:-1]
    )
    return float(np.var(lap))


def _calc_brightness(frame: np.ndarray) -> float:
    """Average brightness."""
    return float(np.mean(frame))


def _calc_motion_stability(prev: np.ndarray, curr: np.ndarray) -> tuple[float, float]:
    """
    Calculate motion amount and stability.
    Returns (motion, stability).
    Motion: average pixel difference (0-255 scale).
    Stability: inverse of high-frequency motion (lower = shakier).
    """
    prev_gray = np.mean(prev, axis=2).astype(np.float64)
    curr_gray = np.mean(curr, axis=2).astype(np.float64)
    
    # Overall motion
    diff = np.abs(prev_gray - curr_gray)
    motion = float(np.mean(diff))
    
    # Stability: check if motion is uniform (panning) vs erratic (shaking)
    # Divide into blocks and check variance of motion across blocks
    h, w = diff.shape
    block_h, block_w = max(1, h // 4), max(1, w // 4)
    block_means = []
    for i in range(4):
        for j in range(4):
            block = diff[i*block_h:(i+1)*block_h, j*block_w:(j+1)*block_w]
            if block.size > 0:
                block_means.append(float(np.mean(block)))
    
    # Low variance = stable panning; high variance = shaking
    if block_means:
        stability = 100.0 - min(100.0, float(np.std(block_means)) * 5)
    else:
        stability = 100.0
    
    return motion, stability


def _find_best_segments(
    scores: list[SecondScore],
    min_duration: float = 2.0,
) -> list[tuple[float, float, float]]:
    """
    Find contiguous usable segments, sorted by average quality.
    Returns list of (start, end, avg_score).
    """
    if not scores:
        return []
    
    segments = []
    seg_start = None
    
    for s in scores:
        if s.is_usable:
            if seg_start is None:
                seg_start = s.time
        else:
            if seg_start is not None:
                seg_end = s.time
                if seg_end - seg_start >= min_duration:
                    # Calculate average quality for this segment
                    seg_scores = [
                        sc for sc in scores
                        if seg_start <= sc.time < seg_end and sc.is_usable
                    ]
                    avg = float(np.mean([sc.sharpness for sc in seg_scores])) if seg_scores else 0
                    segments.append((seg_start, seg_end, avg))
                seg_start = None
    
    # Handle segment that goes to the end
    if seg_start is not None:
        seg_end = scores[-1].time + 1.0
        if seg_end - seg_start >= min_duration:
            seg_scores = [
                sc for sc in scores
                if seg_start <= sc.time < seg_end and sc.is_usable
            ]
            avg = float(np.mean([sc.sharpness for sc in seg_scores])) if seg_scores else 0
            segments.append((seg_start, seg_end, avg))
    
    # If no segments found (all usable or all unusable), return full clip
    if not segments and scores:
        total_avg = float(np.mean([s.sharpness for s in scores]))
        segments.append((0.0, scores[-1].time + 1.0, total_avg))
    
    # Sort by quality
    segments.sort(key=lambda x: x[2], reverse=True)
    return segments


def print_deep_analysis(analysis: ClipDeepAnalysis):
    """Pretty print deep analysis results."""
    print(f"\n  📹 {analysis.filename}")
    print(f"     Duration: {analysis.duration:.1f}s | {analysis.width}x{analysis.height}")
    print(f"     Sharpness: {analysis.avg_sharpness:.0f} | Brightness: {analysis.avg_brightness:.0f} | Motion: {analysis.avg_motion:.1f}")
    print(f"     Usable: {analysis.usable_ratio*100:.0f}%")
    
    # Show issues per second
    issues_summary = {}
    for s in analysis.second_scores:
        for issue in s.issues:
            issues_summary[issue] = issues_summary.get(issue, 0) + 1
    
    if issues_summary:
        print(f"     Issues: {issues_summary}")
    
    if analysis.best_segments:
        best = analysis.best_segments[0]
        print(f"     Best segment: {best[0]:.0f}-{best[1]:.0f}s (score: {best[2]:.0f})")
