"""
Step 3: Video rendering.
Trim clips, apply color grading, add transitions, mix audio with BGM, export.
"""

import subprocess
import os
from pathlib import Path

from app.core.config import FFMPEG_PATH, OUTPUT_DIR
from app.core.styles import STYLES, COLOR_FILTERS
from app.models.schemas import ClipAnalysis, EditDecision


def render_video(
    edit_decision: EditDecision,
    analyses: list[ClipAnalysis],
    bgm_path: str | None = None,
    output_filename: str = "output.mp4",
    resolution: str | None = None,
    fps: int = 30,
    **kwargs,
) -> str:
    """Render the final video based on the edit decision."""

    style_config = STYLES.get(edit_decision.style, STYLES["cinematic"])
    output_path = str(OUTPUT_DIR / output_filename)
    temp_dir = OUTPUT_DIR / "temp"
    temp_dir.mkdir(exist_ok=True)

    # Determine output resolution: follow the majority of source clips
    if resolution is None:
        # Get most common resolution from source clips
        from collections import Counter
        resolutions = []
        for seg in edit_decision.segments:
            clip = analyses[seg.clip_index]
            resolutions.append(clip.resolution)
        if resolutions:
            most_common = Counter(resolutions).most_common(1)[0][0]
            resolution = most_common.replace("x", "x")  # e.g. "1280x720"
        else:
            resolution = "1280x720"

    # Disable color filter — it can cause subtle distortion on some players
    color_filter = ""

    # Step 1: Trim, normalize, and color grade each segment
    trimmed_files = []
    for i, seg in enumerate(edit_decision.segments):
        clip = analyses[seg.clip_index]
        temp_file = str(temp_dir / f"seg_{i:04d}.mp4")

        # Get speed for this segment (if set by beat_sync)
        speed = getattr(seg, 'speed', 1.0) if hasattr(seg, 'speed') else 1.0
        # Check if speed was set in the segment data
        for sd in getattr(edit_decision, '_speed_data', []):
            if sd.get('clip_index') == seg.clip_index:
                speed = sd.get('speed', 1.0)
                break

        _trim_and_grade(
            input_path=clip.path,
            output_path=temp_file,
            start=seg.start,
            end=seg.end,
            resolution=resolution,
            fps=fps,
            color_filter=color_filter,
            letterbox=style_config.get("letterbox", False),
            speed=speed,
        )
        trimmed_files.append(temp_file)

    if not trimmed_files:
        raise RuntimeError("No segments to render")

    # Step 2: Concatenate (all cut — no crossfade per reference style)
    # NOTE: Subtitles should be burned per-clip BEFORE calling render_video().
    # Use subtitle_burner.burn_subtitles_per_clip() in video_generator.py.
    concat_path = _concat_filter(trimmed_files, temp_dir)

    # Step 3: Mix audio with BGM
    if bgm_path and os.path.exists(bgm_path):
        _mix_audio(
            video_path=concat_path,
            bgm_path=bgm_path,
            output_path=output_path,
            original_volume=style_config["original_volume"],
            bgm_volume=style_config["bgm_volume"],
        )
    else:
        _copy_file(concat_path, output_path)

    # Cleanup temp files
    for f in trimmed_files:
        _safe_remove(f)
    _safe_remove(concat_path)

    return output_path


def _trim_and_grade(
    input_path: str,
    output_path: str,
    start: float,
    end: float,
    resolution: str = "1080x1920",
    fps: int = 30,
    color_filter: str = "",
    letterbox: bool = False,
    speed: float = 1.0,
):
    """Trim clip, fit to target resolution with blur fill, apply color grading."""
    target_w, target_h = [int(x) for x in resolution.split("x")]
    duration = end - start

    # Get source dimensions
    probe_cmd = [
        "ffprobe", "-v", "quiet", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", input_path,
    ]
    probe_result = subprocess.run(probe_cmd, capture_output=True, text=True)
    try:
        src_w, src_h = [int(x) for x in probe_result.stdout.strip().split(",")]
    except (ValueError, AttributeError):
        src_w, src_h = target_w, target_h

    # Calculate scaled size preserving aspect ratio
    src_ratio = src_w / src_h
    target_ratio = target_w / target_h

    if src_ratio > target_ratio:
        new_w = target_w
        new_h = int(target_w / src_ratio)
    else:
        new_h = target_h
        new_w = int(target_h * src_ratio)
    new_w = new_w - (new_w % 2)
    new_h = new_h - (new_h % 2)

    pad_x = (target_w - new_w) // 2
    pad_y = (target_h - new_h) // 2
    needs_padding = (new_w != target_w or new_h != target_h)

    # If source matches target (or very close), no scaling at all
    if abs(src_w - target_w) <= 2 and abs(src_h - target_h) <= 2:
        vf = "null"  # passthrough, keep original exactly
    elif not needs_padding:
        vf = f"scale={new_w}:{new_h},setsar=1"
    else:
        # Different aspect ratio: blurred background fill
        vf = (
            f"split[main][bg];"
            f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},boxblur=25:5[bgblur];"
            f"[main]scale={new_w}:{new_h}[fg];"
            f"[bgblur][fg]overlay={pad_x}:{pad_y},setsar=1"
        )

    # Add color grading (skip if passthrough to preserve original)
    if color_filter and vf != "null":
        vf += f",{color_filter}"
    
    # Ensure setsar if not already set
    if "setsar" not in vf and vf != "null":
        vf += ",setsar=1"

    # Add speed change to video filter
    if speed != 1.0:
        speed_vf = f"setpts={1.0/speed:.4f}*PTS"
        if vf == "null":
            vf = speed_vf
        else:
            vf += f",{speed_vf}"

    # Build audio filter for speed change
    af = None
    if speed != 1.0:
        if 0.5 <= speed <= 2.0:
            af = f"atempo={speed:.4f}"
        elif speed > 2.0:
            af = f"atempo=2.0,atempo={speed/2.0:.4f}"
        else:
            af = f"atempo={max(0.5, speed):.4f}"

    cmd = [
        FFMPEG_PATH, "-y",
        "-ss", str(start),
        "-i", input_path,
        "-t", str(duration),
    ]

    # If no video filter and no speed change, copy stream directly (no re-encode = no distortion)
    if vf == "null" and speed == 1.0:
        cmd.extend([
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "128k",
            "-ar", "44100",
            "-ac", "2",
            "-movflags", "+faststart",
            output_path,
        ])
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg copy failed: {result.stderr[:500]}")
        return

    if vf != "null":
        cmd.extend(["-vf", vf])

    if af:
        cmd.extend(["-af", af])

    cmd.extend([
        "-r", str(fps),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        "-ac", "2",
        "-movflags", "+faststart",
        output_path,
    ])

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg trim failed: {result.stderr[:500]}")


def _concat_filter(files: list[str], temp_dir: Path) -> str:
    """Concatenate using concat demuxer (stream copy, no re-encode = no distortion)."""
    output = str(temp_dir / "concat_output.mp4")
    list_file = str(temp_dir / "concat_list.txt")

    with open(list_file, "w") as f:
        for file in files:
            f.write(f"file '{file}'\n")

    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", list_file,
        "-c", "copy",
        "-movflags", "+faststart",
        output,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concat failed: {result.stderr[:500]}")

    return output


def _mix_audio(
    video_path: str,
    bgm_path: str,
    output_path: str,
    original_volume: float = 0.05,
    bgm_volume: float = 0.95,
):
    """Smart audio mixing with voice detection ducking."""
    from app.services.audio_analyzer import analyze_audio, generate_volume_envelope

    # Check if video has audio
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-select_streams", "a",
         "-show_entries", "stream=codec_name", "-of", "csv=p=0", video_path],
        capture_output=True, text=True,
    )
    has_audio = bool(probe.stdout.strip())

    if not has_audio:
        cmd = [
            FFMPEG_PATH, "-y", "-i", video_path, "-i", bgm_path,
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", output_path,
        ]
        subprocess.run(cmd, capture_output=True, text=True)
        return

    # Analyze for voice
    print("  [Audio] Analyzing voice activity...")
    audio_profile = analyze_audio(video_path)

    if audio_profile.has_any_voice:
        voice_segs = [s for s in audio_profile.segments if s.has_voice]
        print(f"  [Audio] Voice in {len(voice_segs)}/{len(audio_profile.segments)} segments, ducking BGM")

        envelope = generate_volume_envelope(audio_profile)
        voice_times = [(s["start"], s["end"]) for s in envelope if s["reason"] == "voice_detected"]

        if voice_times:
            enable_parts = [f"between(t,{s:.1f},{e:.1f})" for s, e in voice_times]
            voice_enable = "+".join(enable_parts)
            filter_complex = (
                f"[0:a]volume=0.6:enable='{voice_enable}',"
                f"volume={original_volume}:enable='not({voice_enable})'[a0];"
                f"[1:a]volume=0.25:enable='{voice_enable}',"
                f"volume={bgm_volume}:enable='not({voice_enable})'[a1];"
                f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=3[aout]"
            )
        else:
            filter_complex = (
                f"[0:a]volume={original_volume}[a0];"
                f"[1:a]volume={bgm_volume}[a1];"
                f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=3[aout]"
            )
    else:
        print(f"  [Audio] No voice, pure BGM mode")
        filter_complex = (
            f"[0:a]volume={original_volume}[a0];"
            f"[1:a]volume={bgm_volume}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=3[aout]"
        )

    cmd = [
        FFMPEG_PATH, "-y", "-i", video_path, "-i", bgm_path,
        "-filter_complex", filter_complex,
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", output_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  [Audio] Smart mix failed, simple fallback")
        cmd_simple = [
            FFMPEG_PATH, "-y", "-i", video_path, "-i", bgm_path,
            "-filter_complex",
            f"[0:a]volume={original_volume}[a0];"
            f"[1:a]volume={bgm_volume}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", output_path,
        ]
        result2 = subprocess.run(cmd_simple, capture_output=True, text=True)
        if result2.returncode != 0:
            _copy_file(video_path, output_path)


def _copy_file(src: str, dst: str):
    cmd = [FFMPEG_PATH, "-y", "-i", src, "-c", "copy", dst]
    subprocess.run(cmd, capture_output=True, text=True)


def _safe_remove(path: str):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
