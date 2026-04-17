"""
Step 2: AI-powered clip arrangement.
Supports multimodal (send keyframes to vision model) and text-only modes.
"""

import json
import base64
import subprocess
import tempfile
import os
from pathlib import Path

from app.core.config import OPENAI_API_KEY, STYLES, FFMPEG_PATH
from app.models.schemas import ClipAnalysis, ClipSegment, EditDecision

# Check for Anthropic key
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")


def extract_keyframes(video_path: str, count: int = 3) -> list[str]:
    """Extract keyframes as base64 JPEG strings."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", video_path,
            "-vf", f"fps=1/{max(1, int(_get_duration(video_path) / (count + 1)))}",
            "-frames:v", str(count),
            "-q:v", "5",
            "-s", "320x180",  # small thumbnails to save tokens
            os.path.join(tmp_dir, "key_%02d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True, text=True)

        frames_b64 = []
        for f in sorted(Path(tmp_dir).glob("key_*.jpg")):
            with open(f, "rb") as img:
                frames_b64.append(base64.b64encode(img.read()).decode())

        return frames_b64


def _get_duration(video_path: str) -> float:
    """Get video duration."""
    cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
           "-of", "csv=p=0", video_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except (ValueError, AttributeError):
        return 10.0


def arrange_clips(
    analyses: list[ClipAnalysis],
    style: str,
    target_duration: int,
    bgm_beats: list[float] | None = None,
) -> EditDecision:
    """Arrange clips using the best available model."""

    if ANTHROPIC_API_KEY:
        print("[Arranger] Using Claude Sonnet (multimodal) 🧠🖼️")
        return _claude_multimodal_arrange(analyses, style, target_duration, bgm_beats)
    elif OPENAI_API_KEY:
        print("[Arranger] Using GPT-4o (text-only)")
        return _gpt_arrange(analyses, style, target_duration, bgm_beats)
    else:
        print("[Arranger] Using rule-based fallback (no API key)")
        return _simple_arrange(analyses, style, target_duration)


def _build_prompt(analyses: list[ClipAnalysis], style: str,
                  target_duration: int, bgm_beats: list[float] | None) -> str:
    """Build the arrangement prompt."""
    style_config = STYLES.get(style, STYLES["cinematic"])
    min_clip, max_clip = style_config["clip_duration_range"]

    clip_summaries = []
    for i, a in enumerate(analyses):
        clip_summaries.append({
            "index": i,
            "filename": a.filename,
            "duration": round(a.duration, 1),
            "highlight_score": round(a.highlight_score, 1),
            "best_start": round(a.best_start, 1),
            "best_end": round(a.best_end, 1),
            "scene_tags": a.scene_tags,
            "creation_time": a.creation_time,
            "has_speech": a.has_speech,
            "resolution": a.resolution,
        })

    return f"""你是一个专业的旅行 Vlog 剪辑师，擅长把零散素材剪成有叙事感的视频。

我有 {len(analyses)} 段旅行视频素材，要剪成一个 {target_duration} 秒的 Vlog。

风格：{style_config['name']}（{style}）
- 每个片段建议时长：{min_clip}-{max_clip} 秒
- 转场风格偏好：{style_config['transition']}

素材元数据：
{json.dumps(clip_summaries, ensure_ascii=False, indent=2)}

{f'BGM 节拍点（前20个）：{bgm_beats[:20]}' if bgm_beats else ''}

我还附上了每段视频的关键帧截图，请你根据画面内容做出更好的编排决策。

请综合考虑：
1. **叙事逻辑**：旅行 Vlog 通常是 开场/建立场景 → 主体内容 → 收尾。如果能从画面判断场景类型就按叙事逻辑排。
2. **场景多样性**：不要连续放两个相似画面的片段。
3. **画面质量**：优先选择 highlight_score 高的、画面清晰好看的片段。
4. **节奏感**：{style} 风格要求的节奏（电影感=慢节奏长镜头，节奏感=快切短片段）。
5. **转场选择**：相似场景之间用 cut，不同场景之间用 fade，高潮点可以用 flash。
6. **时长控制**：总时长要接近 {target_duration} 秒（允许 ±15%）。

以严格 JSON 格式返回，不要任何其他文字：
{{
  "segments": [
    {{"clip_index": 0, "filename": "...", "start": 0.0, "end": 5.0, "transition": "fade"}},
    ...
  ],
  "total_duration": {target_duration},
  "reasoning": "简要说明你的编排思路（中文）"
}}"""


def _claude_multimodal_arrange(
    analyses: list[ClipAnalysis],
    style: str,
    target_duration: int,
    bgm_beats: list[float] | None = None,
) -> EditDecision:
    """Use Claude Sonnet with keyframe images for multimodal arrangement."""
    import anthropic

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    # Build content blocks: text prompt + keyframe images for each clip
    content_blocks = []

    # Add text prompt
    prompt_text = _build_prompt(analyses, style, target_duration, bgm_beats)
    content_blocks.append({"type": "text", "text": prompt_text})

    # Add keyframes for each clip
    for i, a in enumerate(analyses):
        content_blocks.append({
            "type": "text",
            "text": f"\n--- 素材 {i}: {a.filename} (score={a.highlight_score:.0f}, {a.duration:.1f}s) ---"
        })

        try:
            keyframes = extract_keyframes(a.path, count=3)
            for j, frame_b64 in enumerate(keyframes):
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

    print(f"[Arranger] Sending {len(content_blocks)} content blocks to Claude...")

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2048,
        messages=[{
            "role": "user",
            "content": content_blocks,
        }],
    )

    # Parse response
    response_text = response.content[0].text
    print(f"[Arranger] Claude response: {response_text[:200]}...")

    # Extract JSON from response
    result = _parse_json_response(response_text)

    segments = [ClipSegment(**s) for s in result["segments"]]
    total = sum(s.end - s.start for s in segments)

    return EditDecision(
        segments=segments,
        total_duration=total,
        style=style,
        reasoning=result.get("reasoning", "Claude multimodal arrangement"),
    )


def _gpt_arrange(
    analyses: list[ClipAnalysis],
    style: str,
    target_duration: int,
    bgm_beats: list[float] | None = None,
) -> EditDecision:
    """Call GPT for text-only arrangement."""
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_API_KEY)

    prompt = _build_prompt(analyses, style, target_duration, bgm_beats)

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "你是专业视频剪辑师。只返回 JSON。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.7,
        response_format={"type": "json_object"},
    )

    result = json.loads(response.choices[0].message.content)
    segments = [ClipSegment(**s) for s in result["segments"]]
    total = sum(s.end - s.start for s in segments)

    return EditDecision(
        segments=segments,
        total_duration=total,
        style=style,
        reasoning=result.get("reasoning", ""),
    )


def _simple_arrange(
    analyses: list[ClipAnalysis],
    style: str,
    target_duration: int,
) -> EditDecision:
    """Fallback: rule-based arrangement without any LLM."""
    style_config = STYLES.get(style, STYLES["cinematic"])
    min_clip, max_clip = style_config["clip_duration_range"]
    transition = style_config["transition"]

    sorted_clips = sorted(
        enumerate(analyses), key=lambda x: x[1].highlight_score, reverse=True
    )

    segments = []
    total = 0.0

    for idx, clip in sorted_clips:
        if total >= target_duration:
            break

        available = clip.best_end - clip.best_start
        seg_duration = min(max_clip, max(min_clip, available))
        seg_duration = min(seg_duration, target_duration - total)

        if seg_duration < min_clip:
            continue

        start = clip.best_start
        end = start + seg_duration

        segments.append(ClipSegment(
            clip_index=idx,
            filename=clip.filename,
            start=round(start, 2),
            end=round(end, 2),
            transition=transition,
        ))
        total += seg_duration

    def sort_key(s: ClipSegment) -> str:
        ct = analyses[s.clip_index].creation_time
        return ct or ""

    segments.sort(key=sort_key)

    return EditDecision(
        segments=segments,
        total_duration=round(total, 2),
        style=style,
        reasoning="Rule-based arrangement (no API key). Sorted by highlight score.",
    )


def _parse_json_response(text: str) -> dict:
    """Extract JSON from a response that might contain extra text."""
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try to find JSON block in markdown
    import re
    match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if match:
        return json.loads(match.group(1))

    # Try to find first { ... } block
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1:
        return json.loads(text[start:end + 1])

    raise ValueError(f"Cannot parse JSON from response: {text[:200]}")
