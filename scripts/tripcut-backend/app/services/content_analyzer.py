"""
Content Analyzer: Multimodal AI analyzes each clip's visual content.
Understands WHAT is being filmed, WHY the person filmed it, and which moments matter.
"""

import json
import base64
import subprocess
import tempfile
import os
from pathlib import Path
from dataclasses import dataclass, field

from app.core.config import FFMPEG_PATH

ANTHROPIC_API_KEY = lambda: os.getenv("ANTHROPIC_API_KEY", "")


@dataclass
class ContentSegment:
    """A meaningful segment within a clip."""
    start: float
    end: float
    subject: str          # "sunset sky", "couple walking", "dog running"
    intent: str           # "capture beauty", "record moment", "show scale"
    interest_score: float # 0-10, how visually interesting
    keep: bool = True
    reason: str = ""


@dataclass
class ClipContent:
    """Content-level understanding of a video clip."""
    path: str
    filename: str
    duration: float
    
    # What's in the video
    main_subject: str = ""           # "sunset over grassland"
    secondary_subjects: list[str] = field(default_factory=list)
    scene_type: str = ""             # "landscape", "people", "food", "transport", "architecture"
    filming_intent: str = ""         # "capture the beauty of sunset", "record couple's moment"
    
    # Emotional/aesthetic quality
    visual_beauty: float = 0.0       # 0-10, how beautiful the shot is
    emotional_value: float = 0.0     # 0-10, how emotionally impactful
    storytelling_value: float = 0.0  # 0-10, how useful for telling a story
    
    # Best moments (content-based, not just technical quality)
    segments: list[ContentSegment] = field(default_factory=list)
    best_moment: str = ""            # Description of the best moment
    best_start: float = 0.0
    best_end: float = 0.0


def analyze_clip_content(video_path: str, user_hint: str = "") -> ClipContent:
    """Use multimodal AI to understand clip content."""
    path = Path(video_path)
    duration = _get_duration(video_path)
    
    api_key = ANTHROPIC_API_KEY()
    if not api_key:
        return _basic_content(video_path, duration)
    
    # Extract just 2 frames per clip (fast, saves API tokens)
    frame_interval = max(1, int(duration / 3))
    keyframes = _extract_frames(video_path, interval=frame_interval, max_frames=2)
    
    if not keyframes:
        return _basic_content(video_path, duration)
    
    return _ai_analyze_content(video_path, path.name, duration, keyframes, api_key, user_hint)


def _ai_analyze_content(
    video_path: str,
    filename: str,
    duration: float,
    keyframes: list[tuple[float, str]],
    api_key: str,
    user_hint: str = "",
) -> ClipContent:
    """Send frames to Claude for content understanding."""
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    
    content_blocks = []
    
    hint_text = f"\n\n【用户说明】{user_hint}\n请根据这个信息理解视频内容。" if user_hint else ""
    
    content_blocks.append({
        "type": "text",
        "text": f"""分析这段视频（{filename}，{duration:.1f}秒）的内容。{hint_text}

我会给你这段视频每隔几秒的截图。请你像一个理解摄影意图的人一样分析：

1. **主体是什么** — 这段视频在拍什么？（风景/人/建筑/食物/动物...）
2. **拍摄意图** — 拍摄者想记录什么？为什么觉得这个值得拍？
3. **每个时间点的内容** — 告诉我每张截图对应的时间点在拍什么
4. **最有价值的部分** — 哪几秒最好看/最有意义？不是看清晰度，而是看内容本身的价值
5. **应该去掉的部分** — 哪几秒是无意义的（手在晃、在对焦、还没开始拍、已经拍完了在放下手机）

以下是截图（按时间顺序）："""
    })
    
    for ts, frame_b64 in keyframes:
        content_blocks.append({
            "type": "text",
            "text": f"⏱️ {ts:.0f}秒处："
        })
        content_blocks.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": frame_b64,
            },
        })
    
    content_blocks.append({
        "type": "text",
        "text": f"""
请返回 JSON：
{{
    "main_subject": "主体描述",
    "secondary_subjects": ["次要元素1", "次要元素2"],
    "scene_type": "landscape/people/food/transport/architecture/activity/animal",
    "filming_intent": "拍摄者想记录什么",
    "visual_beauty": 8.5,
    "emotional_value": 7.0,
    "storytelling_value": 6.0,
    "best_moment": "最美的瞬间描述",
    "best_start": 3.0,
    "best_end": 8.0,
    "segments": [
        {{"start": 0, "end": 2, "subject": "在对焦", "intent": "准备", "interest_score": 2, "keep": false, "reason": "对焦阶段"}},
        {{"start": 2, "end": 8, "subject": "夕阳余晖", "intent": "记录日落美景", "interest_score": 9, "keep": true, "reason": "最美的光线"}},
        {{"start": 8, "end": 10, "subject": "放下手机", "intent": "结束拍摄", "interest_score": 1, "keep": false, "reason": "拍摄结束动作"}}
    ]
}}"""
    })
    
    # Use Haiku for content analysis (fast + cheap), Sonnet for creative tasks
    # Try Gemini Flash first (fast + free), fallback to Claude
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        try:
            from google import genai
            g_client = genai.Client(api_key=gemini_key)
            
            # Build Gemini content with images
            parts = [{"text": content_blocks[0]["text"]}]
            for block in content_blocks[1:]:
                if block["type"] == "text":
                    parts.append({"text": block["text"]})
                elif block["type"] == "image":
                    import base64 as b64mod
                    parts.append({
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": block["source"]["data"],
                        }
                    })
            
            g_response = g_client.models.generate_content(
                model="gemini-2.0-flash",
                contents=[{"role": "user", "parts": parts}],
            )
            response_text = g_response.text
            result = _parse_json(response_text)

            segments = [ContentSegment(**s) for s in result.get("segments", [])]
            return ClipContent(
                path=video_path, filename=Path(video_path).name, duration=duration,
                main_subject=result.get("main_subject", "unknown"),
                secondary_subjects=result.get("secondary_subjects", []),
                scene_type=result.get("scene_type", "unknown"),
                filming_intent=result.get("filming_intent", ""),
                visual_beauty=float(result.get("visual_beauty", 5)),
                emotional_value=float(result.get("emotional_value", 5)),
                storytelling_value=float(result.get("storytelling_value", 5)),
                segments=segments,
                best_moment=result.get("best_moment", ""),
                best_start=float(result.get("best_start", 0)),
                best_end=float(result.get("best_end", duration)),
            )
        except Exception as e:
            print(f"  Gemini failed, falling back to Claude: {e}")
    
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2048,
        messages=[{"role": "user", "content": content_blocks}],
    )
    
    result = _parse_json(response.content[0].text)
    
    segments = [ContentSegment(**s) for s in result.get("segments", [])]
    
    # Find best keepable segment
    best_start = result.get("best_start", 0)
    best_end = result.get("best_end", duration)
    
    return ClipContent(
        path=video_path,
        filename=Path(video_path).name,
        duration=duration,
        main_subject=result.get("main_subject", "unknown"),
        secondary_subjects=result.get("secondary_subjects", []),
        scene_type=result.get("scene_type", "unknown"),
        filming_intent=result.get("filming_intent", ""),
        visual_beauty=float(result.get("visual_beauty", 5)),
        emotional_value=float(result.get("emotional_value", 5)),
        storytelling_value=float(result.get("storytelling_value", 5)),
        segments=segments,
        best_moment=result.get("best_moment", ""),
        best_start=best_start,
        best_end=best_end,
    )


def _basic_content(video_path: str, duration: float) -> ClipContent:
    """Fallback without AI."""
    return ClipContent(
        path=video_path,
        filename=Path(video_path).name,
        duration=duration,
        main_subject="unknown",
        scene_type="unknown",
        visual_beauty=5.0,
        emotional_value=5.0,
        storytelling_value=5.0,
        best_start=0,
        best_end=min(duration, 5),
    )


def _extract_frames(video_path: str, interval: int = 2, max_frames: int = 8) -> list[tuple[float, str]]:
    """Extract frames as (timestamp, base64) pairs."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            FFMPEG_PATH, "-y", "-i", video_path,
            "-vf", f"fps=1/{interval}",
            "-frames:v", str(max_frames),
            "-q:v", "5", "-s", "480x270",
            os.path.join(tmp_dir, "f_%04d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True, text=True)
        
        frames = []
        for i, f in enumerate(sorted(Path(tmp_dir).glob("f_*.jpg"))):
            ts = i * interval
            with open(f, "rb") as img:
                b64 = base64.b64encode(img.read()).decode()
            frames.append((float(ts), b64))
        
        return frames


def _get_duration(path: str) -> float:
    cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except:
        return 10.0


def _parse_json(text: str) -> dict:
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
    return {}


def print_content_analysis(content: ClipContent):
    """Pretty print content analysis."""
    print(f"\n  🎬 {content.filename} ({content.duration:.1f}s)")
    print(f"     主体: {content.main_subject}")
    print(f"     场景: {content.scene_type} | 意图: {content.filming_intent}")
    print(f"     美感: {content.visual_beauty:.0f}/10 | 情感: {content.emotional_value:.0f}/10 | 叙事: {content.storytelling_value:.0f}/10")
    print(f"     最佳: {content.best_start:.0f}-{content.best_end:.0f}s「{content.best_moment}」")
    if content.segments:
        for seg in content.segments:
            icon = "✅" if seg.keep else "❌"
            print(f"     {icon} {seg.start:.0f}-{seg.end:.0f}s: {seg.subject} ({seg.interest_score:.0f}/10) {seg.reason}")
