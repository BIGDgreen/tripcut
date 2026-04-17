"""
Video Generator: Orchestrates the full generation pipeline.

Extracted from routes.py to keep API layer thin. Single source of truth for:
  1. Trim clips
  2. Burn subtitles (per-clip, via subtitle_burner)
  3. Concat
  4. BGM
  5. Voiceover
"""

import os
import shutil
import tempfile
from pathlib import Path

from app.core.config import OUTPUT_DIR, FFMPEG_PATH
from app.services.renderer import _trim_and_grade, _concat_filter, _mix_audio, _safe_remove
from app.services.subtitle_burner import SubtitleEntry, burn_subtitles_per_clip
from app.services.title_card import generate_title_card
from app.services.bgm_matcher import match_bgm
from app.services.voiceover import generate_voice_segments, mix_voiceover


def generate_video(
    script_data: list[dict],
    video_paths: list[str],
    output_filename: str,
    description: str = "",
) -> str:
    """
    Generate final video from confirmed script.
    
    TTS-driven flow:
      1. Generate TTS for all narrations → get actual durations
      2. Trim each clip to TTS duration + buffer (not fixed 3s)
      3. Burn subtitles per-clip
      4. Concat → BGM → Mix voiceover
    """
    output_path = str(OUTPUT_DIR / output_filename)
    temp_dir = OUTPUT_DIR / "temp"
    temp_dir.mkdir(exist_ok=True)

    # --- Step 0: Filter selected & deduplicate ---
    selected = _filter_selected(script_data)
    print(f"  [Gen] {len(selected)} segments selected")

    # --- Step 1: Generate TTS first → get real durations ---
    tts_dir = str(temp_dir / "tts")
    os.makedirs(tts_dir, exist_ok=True)
    tts_results = _generate_all_tts(selected, tts_dir)

    # --- Step 2: Trim clips to TTS duration + buffer ---
    trimmed, subtitles, vo_script = _trim_clips_tts_driven(selected, video_paths, temp_dir, tts_results)

    # --- Step 3: Burn subtitles per-clip ---
    if subtitles:
        print(f"  [Sub] Burning {len(subtitles)} subtitles per-clip...")
        trimmed = burn_subtitles_per_clip(trimmed, subtitles)

    # --- Step 4: Concat ---
    concat_path = _concat_filter(trimmed, temp_dir)

    # --- Step 5: BGM (AI-matched) ---
    narrations = [s.get("narration", "") for s in selected if s.get("narration")]
    bgm_path = match_bgm(description or "好物分享", narrations, "cinematic")
    if bgm_path:
        _mix_audio(concat_path, bgm_path, output_path, 0.05, 0.95)
    else:
        shutil.copy2(concat_path, output_path)

    # --- Step 6: Voiceover (precise timing from actual trimmed files) ---
    if vo_script:
        _add_voiceover(output_path, vo_script, trimmed)

    # --- Cleanup ---
    for f in trimmed:
        _safe_remove(f)
    _safe_remove(concat_path)

    return output_path


def _generate_all_tts(selected: list[dict], tts_dir: str) -> dict:
    """Generate TTS for all narrations upfront. Returns {seg_index: {path, duration}}."""
    import asyncio
    from app.services.voiceover import _tts_generate

    results = {}
    for i, s in enumerate(selected):
        narration = s.get("narration", "")
        if not narration:
            continue
        
        audio_path = os.path.join(tts_dir, f"tts_{i:02d}.mp3")
        try:
            actual_dur = asyncio.run(_tts_generate(narration, "female_warm", audio_path))
            if actual_dur > 0:
                results[i] = {"path": audio_path, "duration": actual_dur}
                print(f"    🗣️ Seg {i}: TTS {actual_dur:.1f}s \"{narration[:20]}...\"")
        except Exception as e:
            print(f"    ⚠️ Seg {i} TTS failed: {e}")

    return results


def _trim_clips_tts_driven(
    selected: list[dict],
    video_paths: list[str],
    temp_dir: Path,
    tts_results: dict,
) -> tuple[list[str], list[SubtitleEntry], list[dict]]:
    """Trim each clip. Duration = TTS duration + 1.2s buffer (not fixed 3s)."""
    trimmed = []
    subtitles = []
    vo_script = []

    BUFFER = 1.2  # seconds of breathing room after narration

    for i, s in enumerate(selected):
        clip_idx = s.get("clip_index", i)
        narration = s.get("narration", "")
        temp_file = str(temp_dir / f"seg_{i:04d}.mp4")

        is_title = s.get("is_title_card", False) or clip_idx >= len(video_paths)

        # Determine duration: TTS-driven or fallback to hint
        if i in tts_results:
            tts_dur = tts_results[i]["duration"]
            target_dur = tts_dur + BUFFER  # TTS + breathing room
        else:
            target_dur = float(s.get("duration_hint", 3.0))
        
        if is_title:
            # Title card: no max cap — opening narration can be long
            target_dur = max(target_dur, 3.0)
            card_dur = target_dur
            bg_video = video_paths[0] if video_paths else ""
            generate_title_card(
                text=narration or "好物分享",
                output_path=temp_file,
                duration=card_dur,
                background_video=bg_video,
            )
        else:
            # Clamp non-title clips: min 2s, max 8s
            target_dur = max(2.0, min(target_dur, 8.0))
            _trim_and_grade(
                video_paths[clip_idx], temp_file,
                start=0.0, end=target_dur,
                resolution="720x1280", fps=30,
                color_filter="", speed=1.0,
            )

        trimmed.append(temp_file)

        if narration and not is_title:
            # Style: CTA for last segment, large for first, default for rest
            if i == len(selected) - 1 and any(w in narration for w in ['冲', '赶紧', '链接', '收藏']):
                style = "cta"
            elif i <= 1:
                style = "large"
            else:
                style = "default"
            subtitles.append(SubtitleEntry(seg_index=i, text=narration, style=style))

        if narration and i in tts_results:
            vo_script.append({
                "index": i,
                "text": narration,
                "voice": "female_warm",
                "tts_path": tts_results[i]["path"],
                "tts_duration": tts_results[i]["duration"],
            })

    return trimmed, subtitles, vo_script


def _filter_selected(script_data: list[dict]) -> list[dict]:
    """Filter selected items, deduplicate clips (title cards exempt)."""
    selected = []
    used_clips = set()

    for s in script_data:
        if not s.get("selected", True):
            continue
        if s.get("is_title_card"):
            selected.append(s)
        else:
            ci = s.get("clip_index", -1)
            if ci not in used_clips:
                selected.append(s)
                used_clips.add(ci)

    return selected



def _add_voiceover(output_path: str, vo_script: list[dict], trimmed_files: list[str]):
    """Add voiceover to the output video. Uses actual file durations for precise sync."""
    try:
        import subprocess as sp
        
        # Get ACTUAL duration of each trimmed clip (not the hint)
        vo_segments = []
        for tf in trimmed_files:
            dur_r = sp.run(
                ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", tf],
                capture_output=True, text=True,
            )
            actual_dur = float(dur_r.stdout.strip()) if dur_r.stdout.strip() else 3.0
            vo_segments.append({"start": 0, "end": actual_dur, "clip_index": 0})

        with tempfile.TemporaryDirectory() as vo_tmp:
            voice_segs = generate_voice_segments(vo_script, vo_segments, vo_tmp)
            if voice_segs:
                vo_out = output_path + ".vo.mp4"
                mix_voiceover(output_path, voice_segs, vo_out)
                shutil.move(vo_out, output_path)
                print(f"  [Voice] Added {len(voice_segs)} voiceover segments ✅")
    except Exception as e:
        print(f"  [Voice] Failed: {e}")
        import traceback
        traceback.print_exc()
