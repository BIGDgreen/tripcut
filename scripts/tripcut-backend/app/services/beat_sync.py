"""
Beat Sync: Extract BGM beats and sync clip cuts to beat points.
Also determines which clips should be sped up/slowed down.
"""

import subprocess
import tempfile
import os
import numpy as np

from app.core.config import FFMPEG_PATH


def extract_beats(bgm_path: str) -> dict:
    """
    Extract beat information from BGM.
    Returns:
        {
            "beats": [0.5, 1.0, 1.5, ...],  # beat timestamps in seconds
            "tempo": 120.0,                    # BPM
            "beat_interval": 0.5,              # seconds between beats
            "downbeats": [0.5, 2.5, ...],      # strong beats (bar starts)
            "duration": 180.0,
        }
    """
    import librosa

    # Convert to wav for librosa
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = tmp.name

    cmd = [
        FFMPEG_PATH, "-y", "-i", bgm_path,
        "-ac", "1", "-ar", "22050", "-f", "wav", tmp_wav,
    ]
    subprocess.run(cmd, capture_output=True, text=True)

    try:
        y, sr = librosa.load(tmp_wav, sr=22050)
        duration = librosa.get_duration(y=y, sr=sr)

        # Get tempo and beats
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        beat_times = librosa.frames_to_time(beat_frames, sr=sr)

        # Handle tempo being array or scalar
        tempo_val = float(np.atleast_1d(tempo)[0]) if hasattr(tempo, '__len__') else float(tempo)

        # Get downbeats (strong beats, typically every 4 beats)
        downbeats = beat_times[::4].tolist() if len(beat_times) >= 4 else beat_times.tolist()

        beat_interval = 60.0 / tempo_val if tempo_val > 0 else 0.5

        print(f"  [Beats] Tempo: {tempo_val:.0f} BPM, {len(beat_times)} beats, interval: {beat_interval:.2f}s")

        return {
            "beats": beat_times.tolist(),
            "tempo": tempo_val,
            "beat_interval": beat_interval,
            "downbeats": downbeats,
            "duration": duration,
        }
    finally:
        os.unlink(tmp_wav)


def snap_cuts_to_beats(
    segments: list[dict],
    beats: list[float],
    tolerance: float = 0.3,
) -> list[dict]:
    """
    Adjust segment start/end times to align with beat points.
    Each cut should land on or near a beat.
    """
    if not beats or not segments:
        return segments

    beat_arr = np.array(beats)
    adjusted = []
    current_time = 0.0

    for seg in segments:
        duration = seg["end"] - seg["start"]

        # Find the nearest beat to where this segment should end
        target_end_time = current_time + duration
        nearest_beat_idx = np.argmin(np.abs(beat_arr - target_end_time))
        nearest_beat = beat_arr[nearest_beat_idx]

        # Snap if close enough
        if abs(nearest_beat - target_end_time) < tolerance:
            # Adjust segment duration to hit the beat
            new_duration = nearest_beat - current_time
            if new_duration > 0.5:  # Don't make clips too short
                seg = dict(seg)
                seg["end"] = seg["start"] + new_duration
                seg["beat_synced"] = True

        adjusted.append(seg)
        current_time += (seg["end"] - seg["start"])

    synced_count = sum(1 for s in adjusted if s.get("beat_synced"))
    print(f"  [Beats] Synced {synced_count}/{len(adjusted)} cuts to beats")

    return adjusted


def determine_speed_changes(
    segments: list[dict],
    clip_analyses: list,
    beat_interval: float = 0.5,
) -> list[dict]:
    """
    Determine which segments should be sped up or slowed down.
    
    Rules:
    - Static/boring content (low motion, long duration) → speed up 1.5-2x
    - Action/interesting moments → normal speed or slight slow-mo (0.8x)
    - Walking/traveling scenes → slight speed up (1.2-1.5x)
    - Landscape panning → normal or slight slow-mo
    - Very short clips already → don't speed up
    """
    result = []

    for seg in segments:
        seg = dict(seg)
        idx = seg["clip_index"]

        if idx >= len(clip_analyses):
            seg["speed"] = 1.0
            seg["speed_reason"] = "no analysis"
            result.append(seg)
            continue

        analysis = clip_analyses[idx]
        duration = seg["end"] - seg["start"]
        motion = analysis.avg_motion
        sharpness = analysis.avg_sharpness

        # Determine speed
        if duration <= 2.0:
            # Already short, don't touch
            speed = 1.0
            reason = "already_short"
        elif motion < 5:
            # Very static — speed up
            speed = 1.8
            reason = "static_scene"
        elif motion < 10:
            # Low motion (e.g. slow pan) — slight speed up
            speed = 1.3
            reason = "slow_pan"
        elif motion > 40:
            # Fast action — slight slow-mo for dramatic effect
            speed = 0.8
            reason = "action_slowmo"
        elif duration > 8:
            # Long clip — speed up to keep rhythm
            speed = 1.3
            reason = "long_clip"
        else:
            speed = 1.0
            reason = "normal"

        seg["speed"] = speed
        seg["speed_reason"] = reason

        # Adjust end time based on speed (effective duration changes)
        effective_duration = duration / speed
        seg["effective_duration"] = effective_duration

        result.append(seg)

    # Log speed decisions
    for seg in result:
        if seg["speed"] != 1.0:
            print(f"  [Speed] Clip {seg['clip_index']}: {seg['speed']}x ({seg['speed_reason']})")

    return result


def build_speed_filter(speed: float) -> str:
    """Build FFmpeg filter for speed change."""
    if speed == 1.0:
        return ""

    # Video: setpts for speed change
    # Audio: atempo for speed change (atempo only supports 0.5-2.0)
    video_filter = f"setpts={1.0/speed:.4f}*PTS"

    if 0.5 <= speed <= 2.0:
        audio_filter = f"atempo={speed:.4f}"
    elif speed > 2.0:
        # Chain multiple atempo filters
        audio_filter = f"atempo=2.0,atempo={speed/2.0:.4f}"
    else:
        audio_filter = f"atempo={speed:.4f}"

    return video_filter, audio_filter
