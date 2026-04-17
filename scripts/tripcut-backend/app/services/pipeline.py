"""
Main pipeline V2: deep_analyze → story_analyze → render.
"""

import time
from pathlib import Path
from typing import Callable

from app.models.schemas import ClipSegment, EditDecision, ProjectStatus
from app.services.deep_analyzer import deep_analyze_clip, ClipDeepAnalysis, print_deep_analysis
from app.services.story_analyzer import analyze_story
from app.services.renderer import render_video
from app.core.styles import STYLES, COLOR_FILTERS


def run_pipeline(
    video_paths: list[str],
    style: str = "cinematic",
    target_duration: int = 60,
    bgm_path: str | None = None,
    output_filename: str = "vlog_output.mp4",
    skill_name: str | None = None,
    user_prompt: str = "",  # User's description: "这是一个支持修改配重的女士哑铃"
    on_progress: Callable[[ProjectStatus], None] | None = None,
) -> str:
    """Run full pipeline: deep analyze → content understand → story arrange → render."""

    def report(status: str, progress: float, message: str):
        if on_progress:
            on_progress(ProjectStatus(
                status=status, progress=progress, message=message
            ))
        print(f"[{progress:.0f}%] {status}: {message}")

    total_clips = len(video_paths)
    report("analyzing", 0, f"开始深度分析 {total_clips} 个视频片段...")

    # ── Step 1a: Deep technical analysis ──
    analyses: list[ClipDeepAnalysis] = []
    for i, path in enumerate(video_paths):
        try:
            report(
                "analyzing",
                (i / total_clips) * 20,
                f"技术分析中 ({i+1}/{total_clips}): {Path(path).name}",
            )
            analysis = deep_analyze_clip(path)
            analyses.append(analysis)
            print_deep_analysis(analysis)
        except Exception as e:
            print(f"  ⚠️ Failed to analyze {path}: {e}")
            continue

    if not analyses:
        raise RuntimeError("No clips could be analyzed")

    # ── Step 1b: Content understanding (multimodal AI) ──
    from app.services.content_analyzer import analyze_clip_content, print_content_analysis, ClipContent
    
    report("analyzing", 25, "AI 内容理解中...")
    content_analyses: list[ClipContent] = []
    for i, a in enumerate(analyses):
        try:
            report(
                "analyzing",
                25 + (i / len(analyses)) * 15,
                f"理解内容 ({i+1}/{len(analyses)}): {Path(a.path).name}",
            )
            content = analyze_clip_content(a.path, user_hint=user_prompt)
            content_analyses.append(content)
            print_content_analysis(content)
        except Exception as e:
            print(f"  ⚠️ Content analysis failed for {a.path}: {e}")
            content_analyses.append(ClipContent(
                path=a.path, filename=a.filename, duration=a.duration,
                best_start=0, best_end=min(a.duration, 5),
            ))

    report("analyzing", 40, f"分析完成，{len(analyses)} 个有效片段")

    # ── Step 1c: Global overview — AI sees all clips together before editing ──
    global_overview = ""
    if content_analyses:
        print(f"\n{'='*50}")
        print("Global Overview — AI 整体理解所有素材：")
        all_subjects = [c.main_subject for c in content_analyses if c.main_subject]
        all_scenes = [c.scene_type for c in content_analyses if c.scene_type]
        print(f"  素材数量: {len(content_analyses)}")
        print(f"  识别到的主体: {all_subjects}")
        print(f"  场景类型: {list(set(all_scenes))}")

        # Build a global overview string for downstream use
        global_overview = "【全局概览】\n"
        for i, c in enumerate(content_analyses):
            global_overview += f"  素材{i}: {c.main_subject} ({c.scene_type}) — {c.filming_intent}\n"
        global_overview += f"\n用户说明: {user_prompt}\n"

        print(global_overview)
        print(f"{'='*50}\n")

    # ── Auto-detect or load skill ──
    from app.skills.registry import get_skill, auto_detect_skill
    if not skill_name:
        descriptions = [c.main_subject + " " + c.filming_intent for c in content_analyses]
        skill_name = auto_detect_skill(descriptions)
        print(f"\n  🎯 Auto-detected skill: {skill_name}")
    skill = get_skill(skill_name)
    print(f"  📋 Using skill: {skill.display_name} — {skill.description}")

    # Summary
    print(f"\n{'='*50}")
    print(f"Deep Analysis Summary:")
    print(f"  Total clips: {len(analyses)}")
    print(f"  Avg usable ratio: {sum(a.usable_ratio for a in analyses)/len(analyses)*100:.0f}%")
    junk_clips = [a for a in analyses if a.usable_ratio < 0.3]
    if junk_clips:
        print(f"  ⚠️ Low quality clips: {', '.join(a.filename for a in junk_clips)}")
    print(f"{'='*50}\n")

    # ── Step 2: Script first! AI writes the video script before editing ──
    from app.services.script_writer import generate_script, print_script
    
    enriched_prompt = user_prompt
    if global_overview:
        enriched_prompt = f"{user_prompt}\n\n{global_overview}"

    report("arranging", 42, "AI 正在写视频脚本...")
    script = generate_script(
        content_analyses=content_analyses,
        user_prompt=enriched_prompt,
        target_duration=target_duration,
        global_overview=global_overview,
    )
    print_script(script)

    # ── Step 2b: Match script to clips (deterministic, no extra AI call) ──
    report("arranging", 50, "按脚本匹配视频片段...")

    from app.services.script_matcher import match_script_to_clips
    segments_data = match_script_to_clips(script, analyses, content_analyses)

    mood = script.tone or "好物分享"
    summary = script.title
    color_tone = "none"
    removed = []

    print(f"\n{'='*50}")
    print(f"Story Analysis:")
    print(f"  Mood: {mood}")
    print(f"  Story: {summary}")
    print(f"  Color tone: {color_tone}")
    print(f"  Segments to use: {len(segments_data)}")
    print(f"  Removed parts: {len(removed)}")
    for r in removed:
        print(f"    ❌ Clip {r.get('clip_index', '?')}: {r.get('time', '?')} — {r.get('reason', '?')}")
    print(f"{'='*50}\n")

    report("arranging", 60, f"故事分析完成：{mood} | {len(segments_data)} 个精选片段")

    # Convert story segments to EditDecision
    segments = []
    for seg in segments_data:
        segments.append(ClipSegment(
            clip_index=seg["clip_index"],
            filename=seg.get("filename", ""),
            start=float(seg["start"]),
            end=float(seg["end"]),
            transition=seg.get("transition", "cut"),
        ))

    total_dur = sum(s.end - s.start for s in segments)

    # ── Step 2a: Smart BGM selection ──
    if not bgm_path or bgm_path == "auto":
        from app.services.bgm_matcher import match_bgm
        report("arranging", 58, "智能匹配 BGM...")
        bgm_path = match_bgm(mood, summary, style)
        if bgm_path:
            print(f"  [BGM] Auto-selected: {Path(bgm_path).name}")
        else:
            print(f"  [BGM] No matching BGM found")

    # ── Step 2b: Beat sync + speed detection ──
    beat_data = None
    if bgm_path:
        try:
            from app.services.beat_sync import extract_beats, snap_cuts_to_beats, determine_speed_changes
            
            report("arranging", 62, "分析 BGM 节拍...")
            beat_data = extract_beats(bgm_path)
            
            # Snap cuts to beats
            segments_data = snap_cuts_to_beats(segments_data, beat_data["beats"])
            
            # Use AI-decided speeds if present, otherwise auto-detect
            has_ai_speed = any(seg.get("speed") and seg["speed"] != 1.0 for seg in segments_data)
            if not has_ai_speed:
                segments_data = determine_speed_changes(segments_data, analyses, beat_data["beat_interval"])
            
            # Rebuild segments
            segments = []
            for seg in segments_data:
                segments.append(ClipSegment(
                    clip_index=seg["clip_index"],
                    filename=seg.get("filename", ""),
                    start=float(seg["start"]),
                    end=float(seg["end"]),
                    transition=seg.get("transition", "cut"),
                ))
            total_dur = sum(s.end - s.start for s in segments)
        except Exception as e:
            print(f"  ⚠️ Beat sync failed: {e}, continuing without it")

    edit_decision = EditDecision(
        segments=segments,
        total_duration=total_dur,
        style=style,
        reasoning=f"{mood}: {summary}",
    )
    # Attach speed data for renderer
    edit_decision._speed_data = segments_data

    # Print edit plan
    print(f"\nEdit Plan ({total_dur:.1f}s):")
    for seg in segments:
        role = ""
        for sd in segments_data:
            if sd["clip_index"] == seg.clip_index:
                role = sd.get("role", "")
                break
        print(f"  [{seg.clip_index}] {seg.filename}: {seg.start:.1f}-{seg.end:.1f}s → {seg.transition} [{role}]")

    # ── Step 3: Render with appropriate color grading ──
    report("rendering", 65, "开始渲染视频...")

    # Override color filter if story analysis suggests a different one
    style_config = STYLES.get(style, STYLES["cinematic"])

    # ── Step 2c: Generate TTS first, then adjust video durations to match ──
    from app.services.text_overlay import TextSegment
    text_segments = []
    voiceover_script = []

    if script and script.scenes:
        import tempfile
        import asyncio
        from app.services.voiceover import _tts_generate

        report("rendering", 64, "生成口播音频，按口播时长调整视频...")

        tts_tmp = tempfile.mkdtemp()
        tts_durations = {}

        # Generate all TTS first to know actual durations
        for i, scene in enumerate(script.scenes):
            if scene.narration:
                audio_path = f"{tts_tmp}/tts_{i:02d}.mp3"
                try:
                    dur = asyncio.run(_tts_generate(scene.narration, "female_warm", audio_path))
                    tts_durations[i] = {"duration": dur, "path": audio_path, "text": scene.narration}
                    print(f"    🎙️ Scene {i}: \"{scene.narration}\" → {dur:.1f}s")
                except Exception as e:
                    print(f"    ⚠️ TTS failed for scene {i}: {e}")

        # Adjust segment durations to match TTS
        print(f"\n  [Timing] Adjusting video segments to match TTS durations...")
        for i, seg in enumerate(segments_data):
            if i in tts_durations:
                tts_dur = tts_durations[i]["duration"]
                clip_idx = seg["clip_index"]
                clip_dur = analyses[clip_idx].duration if clip_idx < len(analyses) else 10

                # Video = TTS + 1.2s buffer (breathing room for transition)
                needed_dur = tts_dur + 1.2
                current_dur = seg["end"] - seg["start"]

                if current_dur < needed_dur:
                    available = clip_dur - seg["start"]
                    new_end = seg["start"] + min(needed_dur, available)
                    seg["end"] = round(new_end, 1)
                    print(f"    📐 Segment {i}: extended to {seg['end']-seg['start']:.1f}s (TTS {tts_dur:.1f}s + 1.2s buffer)")
                elif current_dur > needed_dur + 3:
                    seg["end"] = round(seg["start"] + needed_dur, 1)
                    print(f"    ✂️ Segment {i}: trimmed to {seg['end']-seg['start']:.1f}s")

        # Build text segments and voiceover script
        cumulative_time = 0.0
        for i, seg in enumerate(segments_data):
            dur = seg["end"] - seg["start"]

            if i in tts_durations:
                text_segments.append(TextSegment(
                    start=cumulative_time + 0.3,
                    end=cumulative_time + dur - 0.3,
                    text=tts_durations[i]["text"],
                    position="bottom",
                    style="large",
                ))
                voiceover_script.append({
                    "index": i,
                    "text": tts_durations[i]["text"],
                    "voice": "female_warm",
                    "_tts_path": tts_durations[i]["path"],
                    "_tts_duration": tts_durations[i]["duration"],
                })

            cumulative_time += dur

        print(f"  [Script] {len(text_segments)} lines, video adjusted to fit TTS")

    start_time = time.time()
    
    # Convert deep analyses to the format renderer expects
    from app.models.schemas import ClipAnalysis
    clip_analyses = []
    for a in analyses:
        clip_analyses.append(ClipAnalysis(
            path=a.path,
            filename=a.filename,
            duration=a.duration,
            resolution=f"{a.width}x{a.height}",
            fps=30.0,
            creation_time=a.creation_time,
            highlight_score=a.avg_sharpness * a.usable_ratio,
            best_start=a.best_segments[0][0] if a.best_segments else 0,
            best_end=a.best_segments[0][1] if a.best_segments else a.duration,
        ))

    output_path = render_video(
        edit_decision=edit_decision,
        analyses=clip_analyses,
        bgm_path=bgm_path,
        output_filename=output_filename,
        text_segments=text_segments,
    )

    # ── Step 4: Voiceover (for product promo) ──
    if skill.rules.auto_text_overlay and user_prompt:
        try:
            from app.services.voiceover import generate_voice_segments, mix_voiceover
            import tempfile

            # Use pre-generated voiceover script from unified text generation
            script = voiceover_script if voiceover_script else []
            
            if script and any(s.get("text") for s in script):
                report("rendering", 90, "生成口播语音...")
                with tempfile.TemporaryDirectory() as vo_tmp:
                    print("  [Voice] Generating TTS...")
                    voice_segs = generate_voice_segments(script, segments_data, vo_tmp)

                    if voice_segs:
                        vo_output = output_path.replace(".mp4", "_vo.mp4")
                        print(f"  [Voice] Mixing {len(voice_segs)} voiceover segments...")
                        mix_voiceover(output_path, voice_segs, vo_output)

                        # Replace output
                        import shutil
                        shutil.move(vo_output, output_path)
                        print(f"  [Voice] Voiceover added ✅")
        except Exception as e:
            print(f"  ⚠️ Voiceover failed: {e}")
    render_time = time.time() - start_time

    report("done", 100, f"完成！渲染耗时 {render_time:.1f} 秒。输出：{output_path}")

    return output_path


# ── CLI entry point ──
if __name__ == "__main__":
    import sys
    import glob
    import os

    if len(sys.argv) < 2:
        print("Usage: python -m app.services.pipeline <video_dir_or_files> [style] [duration]")
        sys.exit(1)

    input_path = sys.argv[1]
    style = sys.argv[2] if len(sys.argv) > 2 else "cinematic"
    duration = int(sys.argv[3]) if len(sys.argv) > 3 else 60

    if os.path.isdir(input_path):
        video_extensions = ("*.mp4", "*.mov", "*.mkv", "*.avi", "*.MP4", "*.MOV")
        video_paths = []
        for ext in video_extensions:
            video_paths.extend(glob.glob(os.path.join(input_path, ext)))
        video_paths.sort()
    else:
        video_paths = [input_path]

    print(f"Found {len(video_paths)} video files")
    output = run_pipeline(video_paths=video_paths, style=style, target_duration=duration)
    print(f"\n✅ Output: {output}")
