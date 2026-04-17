"""
Audio analysis: detect speech/voice segments and ambient sound levels.
Used to dynamically adjust BGM volume — lower BGM when someone is talking,
raise BGM when it's just ambient/silent.
"""

import subprocess
import json
import tempfile
import os
from pathlib import Path
from dataclasses import dataclass

from app.core.config import FFMPEG_PATH


@dataclass
class AudioSegment:
    """A segment of audio with its characteristics."""
    start: float
    end: float
    has_voice: bool
    volume_db: float  # average volume in dB


@dataclass
class AudioProfile:
    """Full audio analysis of a video clip."""
    duration: float
    segments: list[AudioSegment]
    has_any_voice: bool
    avg_volume_db: float
    silent_ratio: float  # percentage of clip that's silent


def analyze_audio(video_path: str, segment_duration: float = 1.0) -> AudioProfile:
    """
    Analyze audio track of a video.
    Detects per-second volume levels and voice activity.
    """
    duration = _get_duration(video_path)
    if duration <= 0:
        return AudioProfile(
            duration=0, segments=[], has_any_voice=False,
            avg_volume_db=-60, silent_ratio=1.0
        )

    # Extract volume levels per segment using FFmpeg
    segments = _detect_volume_segments(video_path, duration, segment_duration)

    # Detect voice using frequency analysis
    voice_segments = _detect_voice_activity(video_path, duration, segment_duration)

    # Merge voice detection into segments
    for seg in segments:
        seg.has_voice = any(
            vs_start <= seg.start < vs_end
            for vs_start, vs_end in voice_segments
        )

    has_any_voice = any(s.has_voice for s in segments)
    avg_vol = sum(s.volume_db for s in segments) / len(segments) if segments else -60
    silent_count = sum(1 for s in segments if s.volume_db < -40)
    silent_ratio = silent_count / len(segments) if segments else 1.0

    return AudioProfile(
        duration=duration,
        segments=segments,
        has_any_voice=has_any_voice,
        avg_volume_db=avg_vol,
        silent_ratio=silent_ratio,
    )


def _get_duration(video_path: str) -> float:
    cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
           "-of", "csv=p=0", video_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except (ValueError, AttributeError):
        return 0.0


def _detect_volume_segments(
    video_path: str, duration: float, seg_dur: float = 1.0
) -> list[AudioSegment]:
    """Measure volume level for each segment of the audio."""
    segments = []

    for start in range(int(duration)):
        end = min(start + seg_dur, duration)

        # Use FFmpeg to measure volume of this segment
        cmd = [
            FFMPEG_PATH, "-y",
            "-ss", str(start),
            "-i", video_path,
            "-t", str(seg_dur),
            "-af", "volumedetect",
            "-f", "null", "/dev/null",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)

        # Parse mean_volume from stderr
        vol_db = -60.0
        for line in result.stderr.split("\n"):
            if "mean_volume" in line:
                try:
                    vol_db = float(line.split("mean_volume:")[1].split("dB")[0].strip())
                except (IndexError, ValueError):
                    pass

        segments.append(AudioSegment(
            start=float(start),
            end=float(end),
            has_voice=False,  # filled later
            volume_db=vol_db,
        ))

    return segments


def _detect_voice_activity(
    video_path: str, duration: float, seg_dur: float = 1.0
) -> list[tuple[float, float]]:
    """
    Simple voice activity detection based on audio frequency content.
    Voice typically has energy in 85-3000 Hz range with specific patterns.
    Uses bandpass filter + volume detection.
    """
    voice_segments = []

    for start in range(int(duration)):
        # Extract voice-band audio and measure volume
        cmd = [
            FFMPEG_PATH, "-y",
            "-ss", str(start),
            "-i", video_path,
            "-t", str(seg_dur),
            "-af", "highpass=f=85,lowpass=f=3000,volumedetect",
            "-f", "null", "/dev/null",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)

        # Also get full-band volume for comparison
        cmd_full = [
            FFMPEG_PATH, "-y",
            "-ss", str(start),
            "-i", video_path,
            "-t", str(seg_dur),
            "-af", "volumedetect",
            "-f", "null", "/dev/null",
        ]
        result_full = subprocess.run(cmd_full, capture_output=True, text=True)

        voice_vol = _extract_volume(result.stderr)
        full_vol = _extract_volume(result_full.stderr)

        # Heuristic: if voice-band volume is close to full volume
        # and above a threshold, likely has speech
        if voice_vol > -35 and (full_vol - voice_vol) < 10:
            voice_segments.append((float(start), float(start + seg_dur)))

    # Merge adjacent voice segments
    return _merge_segments(voice_segments)


def _extract_volume(stderr: str) -> float:
    """Extract mean_volume from FFmpeg stderr."""
    for line in stderr.split("\n"):
        if "mean_volume" in line:
            try:
                return float(line.split("mean_volume:")[1].split("dB")[0].strip())
            except (IndexError, ValueError):
                pass
    return -60.0


def _merge_segments(segments: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping or adjacent time segments."""
    if not segments:
        return []

    sorted_segs = sorted(segments)
    merged = [sorted_segs[0]]

    for start, end in sorted_segs[1:]:
        if start <= merged[-1][1] + 0.5:  # allow 0.5s gap
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    return merged


def generate_volume_envelope(
    audio_profile: AudioProfile,
    original_base_volume: float = 0.15,
    original_voice_volume: float = 0.6,
    bgm_base_volume: float = 0.85,
    bgm_duck_volume: float = 0.3,
) -> list[dict]:
    """
    Generate a volume envelope for mixing.
    Returns time-stamped volume levels for both original audio and BGM.
    
    When voice detected: original UP, BGM DOWN (ducking)
    When no voice: original LOW, BGM UP
    """
    envelope = []

    for seg in audio_profile.segments:
        if seg.has_voice:
            envelope.append({
                "start": seg.start,
                "end": seg.end,
                "original_volume": original_voice_volume,
                "bgm_volume": bgm_duck_volume,
                "reason": "voice_detected",
            })
        elif seg.volume_db > -25:
            # Interesting ambient sound (not silent, not voice)
            envelope.append({
                "start": seg.start,
                "end": seg.end,
                "original_volume": original_base_volume * 1.5,
                "bgm_volume": bgm_base_volume * 0.7,
                "reason": "ambient_sound",
            })
        else:
            envelope.append({
                "start": seg.start,
                "end": seg.end,
                "original_volume": original_base_volume,
                "bgm_volume": bgm_base_volume,
                "reason": "silent_or_quiet",
            })

    return envelope


def build_ffmpeg_volume_filter(
    envelope: list[dict],
    track: str = "original",  # "original" or "bgm"
) -> str:
    """
    Build an FFmpeg volume filter expression that changes volume over time.
    Uses the 'volume' filter with enable expressions.
    """
    if not envelope:
        default_vol = 0.15 if track == "original" else 0.85
        return f"volume={default_vol}"

    # Build a chain of volume filters with enable conditions
    filters = []
    key = "original_volume" if track == "original" else "bgm_volume"

    for seg in envelope:
        vol = seg[key]
        start = seg["start"]
        end = seg["end"]
        filters.append(
            f"volume=enable='between(t,{start:.1f},{end:.1f})':volume={vol:.2f}"
        )

    # For simplicity in MVP, use weighted average approach
    # (FFmpeg filter chains get complex with many enable conditions)
    # Instead, calculate a simple 2-level volume: voice vs no-voice
    voice_segs = [s for s in envelope if s["reason"] == "voice_detected"]
    has_voice = len(voice_segs) > 0

    if not has_voice:
        default_vol = 0.15 if track == "original" else 0.85
        return f"volume={default_vol}"

    # Build filter with volume ducking
    voice_times = [(s["start"], s["end"]) for s in voice_segs]
    voice_vol = voice_segs[0][key]
    quiet_vol = [s for s in envelope if s["reason"] != "voice_detected"][0][key] if any(
        s["reason"] != "voice_detected" for s in envelope
    ) else voice_vol

    # Use enable expressions for each voice segment
    enable_parts = []
    for start, end in voice_times:
        enable_parts.append(f"between(t,{start:.1f},{end:.1f})")

    voice_enable = "+".join(enable_parts)

    # Two volume filters: one for voice sections, one for non-voice
    return (
        f"volume=volume={voice_vol:.2f}:enable='{voice_enable}',"
        f"volume=volume={quiet_vol:.2f}:enable='not({voice_enable})'"
    )
