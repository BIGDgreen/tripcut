"""
Story Analyzer: Multimodal AI analyzes ALL clips together to determine:
1. Overall mood/tone of the trip
2. Story arc and narrative structure
3. Which segments fit the story and which are "junk"
4. Recommended clip order and timing
"""

import json
import base64
import subprocess
import tempfile
import os
from pathlib import Path

from app.core.config import FFMPEG_PATH
from app.services.deep_analyzer import ClipDeepAnalysis, print_deep_analysis


def analyze_story(
    analyses: list[ClipDeepAnalysis],
    target_duration: int = 60,
    style: str = "cinematic",
    content_analyses: list = None,
    user_prompt: str = "",
) -> dict:
    """
    Send all clip keyframes + deep analysis data to AI.
    AI determines overall story, mood, and which parts to keep/cut.
    
    Returns:
        {
            "mood": "romantic adventure",
            "story_summary": "...",
            "color_tone": "warm golden",
            "segments": [
                {
                    "clip_index": 0,
                    "start": 5.0,
                    "end": 12.0,
                    "role": "opening",  # opening / buildup / climax / resolution / transition
                    "reason": "Beautiful beach scene, sets the mood",
                    "transition": "cut",
                },
                ...
            ],
            "removed": [
                {"clip_index": 2, "time": "3-7s", "reason": "Shaky and blurry, doesn't match mood"},
                ...
            ],
            "total_duration": 58.0,
        }
    """
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        print("[Story] No API key, using basic analysis")
        return _basic_story(analyses, target_duration)
    
    print("[Story] Analyzing narrative with Claude Sonnet (multimodal)...")
    return _multimodal_story(analyses, target_duration, style, api_key, content_analyses, user_prompt)


def _multimodal_story(
    analyses: list[ClipDeepAnalysis],
    target_duration: int,
    style: str,
    api_key: str = "",
    content_analyses: list = None,
    user_prompt: str = "",
) -> dict:
    """Full multimodal story analysis."""
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    
    content_blocks = []
    
    # Build comprehensive prompt
    prompt = f"""你是一个小红书爆款旅行 Vlog 剪辑师（作品平均 1 万赞）。

## 你的任务
1. 看完所有素材，确定旅行的基调和故事线
2. 按照专业结构编排素材
3. 精确裁剪，去掉所有杂乱/不匹配的部分
4. 决定哪些片段需要变速（加速/慢动作）

## 叙事结构模板（必须遵循）
旅行 Vlog 的黄金结构：
- **开场**（3-5秒）：一个抓眼球的画面，建立期待感
- **出发/到达**：交通、到达目的地的第一眼
- **体验高光**：最精彩的活动/场景
- **美食/细节**：特写、慢节奏、氛围感
- **收尾**：回味感，呼应开头或一个意境画面

## 节奏规则
- 快节奏片段（2-3秒/镜头）：赶路、逛街、动态场景 → 建议加速 1.3-1.5x
- 慢节奏片段（5-10秒/镜头）：日落、风景、安静场景 → 保持原速或 0.8x 慢动作
- 快慢交替 = 高级感
- 开头前 3 秒必须抓眼球

## 变速规则
对每个选中的片段，请判断是否需要变速：
- speed: 1.0 = 原速
- speed: 1.3-1.5 = 加速（走路、移动、重复动作、静态长镜头）
- speed: 0.7-0.8 = 慢动作（美景、情绪高点、特写）

{'【用户说明】' + user_prompt if user_prompt else ''}

我有 {len(analyses)} 段视频素材，要剪成 {target_duration} 秒的视频。
风格：{style}

每段素材的详细质量数据如下（逐秒分析）：
"""
    
    for i, a in enumerate(analyses):
        # Summarize per-second quality
        issues_by_time = []
        for s in a.second_scores:
            if not s.is_usable:
                issues_by_time.append(f"  {s.time:.0f}s: {', '.join(s.issues)}")
        
        prompt += f"""
--- 素材 {i}: {a.filename} ---
时长: {a.duration:.1f}s | 分辨率: {a.width}x{a.height}
平均清晰度: {a.avg_sharpness:.0f} | 亮度: {a.avg_brightness:.0f} | 运动量: {a.avg_motion:.1f}
可用比例: {a.usable_ratio*100:.0f}%
最佳片段: {', '.join(f'{s[0]:.0f}-{s[1]:.0f}s' for s in a.best_segments[:3])}
"""
        if issues_by_time:
            prompt += f"问题时间点:\n" + "\n".join(issues_by_time[:10]) + "\n"
        
        # Add content understanding
        if content_analyses and i < len(content_analyses):
            c = content_analyses[i]
            if c.main_subject:
                prompt += f"【AI 内容理解】\n"
                prompt += f"  主体: {c.main_subject}\n"
                prompt += f"  场景类型: {c.scene_type}\n"
                prompt += f"  拍摄意图: {c.filming_intent}\n"
                prompt += f"  美感: {c.visual_beauty}/10 | 情感: {c.emotional_value}/10 | 叙事价值: {c.storytelling_value}/10\n"
                prompt += f"  最佳时刻: {c.best_start:.0f}-{c.best_end:.0f}s「{c.best_moment}」\n"
                if c.segments:
                    prompt += f"  内容时间线:\n"
                    for seg in c.segments:
                        icon = "✓" if seg.keep else "✗"
                        prompt += f"    {icon} {seg.start:.0f}-{seg.end:.0f}s: {seg.subject} (兴趣度{seg.interest_score}/10) {seg.reason}\n"
    
    content_blocks.append({"type": "text", "text": prompt})
    
    # Add keyframes for each clip (3 frames per clip)
    for i, a in enumerate(analyses):
        content_blocks.append({
            "type": "text",
            "text": f"\n🎬 素材 {i}: {a.filename} 的关键帧："
        })
        
        try:
            keyframes = _extract_keyframes(a.path, count=3)
            for frame_b64 in keyframes:
                content_blocks.append({
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": frame_b64,
                    },
                })
        except Exception as e:
            content_blocks.append({
                "type": "text",
                "text": f"(关键帧提取失败: {e})"
            })
    
    # Final instruction
    content_blocks.append({
        "type": "text",
        "text": f"""
现在请你：

1. 首先描述这次旅行的**整体基调和故事线**
2. 然后为每段素材做精确裁剪决策：
   - 保留哪个时间段（精确到秒）
   - 每段在故事中的角色（opening/buildup/climax/resolution/transition）
   - 去掉的部分及原因
3. 确定片段排列顺序（按叙事逻辑，不一定按拍摄时间）
4. 每个片段之间的转场类型（cut/fade）

总时长目标 {target_duration} 秒（±15%）。

**重要规则**：
1. **每段素材都要用到** — 不要整段跳过任何素材！每段尽量多保留好看的部分
2. **多保留** — 只去掉明确有问题的部分（严重抖动/模糊/对焦中），其他部分都保留
3. **避开问题时间点** — 跳过模糊/抖动/过暗的秒数，但清晰部分要尽量保留
4. **总时长要够** — 目标时长 {target_duration} 秒，这是最低要求！宁可多保留也不要太短。每段素材保留的时长不要低于原始时长的一半
5. **每段都标注 speed** — 走路/移动/重复→加速 1.3x，美景/情绪→慢动作 0.7-0.8x，正常→1.0

返回严格 JSON 格式：
{{
    "mood": "整体情绪（如：浪漫冒险/欢乐度假/宁静治愈）",
    "story_summary": "一句话故事线",
    "color_tone": "推荐色调（warm_film/vibrant/soft_warm）",
    "segments": [
        {{
            "clip_index": 0,
            "filename": "...",
            "start": 5.0,
            "end": 12.0,
            "role": "opening",
            "reason": "为什么选这段",
            "transition": "cut",
            "speed": 1.0
        }}
    ],
    "removed": [
        {{"clip_index": 2, "time": "3-7s", "reason": "抖动严重，不符合基调"}}
    ],
    "total_duration": 58.0
}}
"""
    })
    
    print(f"[Story] Sending {len(content_blocks)} content blocks to Claude...")
    
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        messages=[{"role": "user", "content": content_blocks}],
    )
    
    response_text = response.content[0].text
    print(f"[Story] Response received ({len(response_text)} chars)")
    
    return _parse_json(response_text)


def _basic_story(analyses: list[ClipDeepAnalysis], target_duration: int) -> dict:
    """Basic story analysis without AI."""
    segments = []
    total = 0.0
    
    # Sort by usable_ratio * avg_sharpness
    sorted_clips = sorted(
        enumerate(analyses),
        key=lambda x: x[1].usable_ratio * x[1].avg_sharpness,
        reverse=True,
    )
    
    for idx, clip in sorted_clips:
        if total >= target_duration:
            break
        if clip.usable_ratio < 0.3:
            continue
        
        if clip.best_segments:
            best = clip.best_segments[0]
            start, end = best[0], best[1]
            dur = min(end - start, target_duration - total, 8.0)
        else:
            start, end = 0, min(clip.duration, 5.0)
            dur = end - start
        
        segments.append({
            "clip_index": idx,
            "filename": clip.filename,
            "start": start,
            "end": start + dur,
            "role": "content",
            "reason": f"Score: {clip.avg_sharpness:.0f}, usable: {clip.usable_ratio*100:.0f}%",
            "transition": "cut",
        })
        total += dur
    
    return {
        "mood": "travel",
        "story_summary": "Travel highlights",
        "color_tone": "warm_film",
        "segments": segments,
        "removed": [],
        "total_duration": total,
    }


def _extract_keyframes(video_path: str, count: int = 3) -> list[str]:
    """Extract keyframes as base64."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        duration = _get_duration(video_path)
        interval = max(1, int(duration / (count + 1)))
        
        cmd = [
            FFMPEG_PATH, "-y", "-i", video_path,
            "-vf", f"fps=1/{interval}",
            "-frames:v", str(count),
            "-q:v", "5", "-s", "320x180",
            os.path.join(tmp_dir, "key_%02d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True, text=True)
        
        frames = []
        for f in sorted(Path(tmp_dir).glob("key_*.jpg")):
            with open(f, "rb") as img:
                frames.append(base64.b64encode(img.read()).decode())
        return frames


def _get_duration(path: str) -> float:
    cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except:
        return 10.0


def _parse_json(text: str) -> dict:
    """Extract JSON from response."""
    import re
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1:
        return json.loads(text[start:end + 1])
    raise ValueError(f"Cannot parse JSON: {text[:200]}")
