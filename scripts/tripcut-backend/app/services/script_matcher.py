"""
Script Matcher: Match script scenes to actual video clips.
Instead of AI deciding arrangement, the script decides and we find matching clips.
"""

from app.services.script_writer import VideoScript, ScriptScene
from app.services.deep_analyzer import ClipDeepAnalysis
from app.services.content_analyzer import ClipContent


def match_script_to_clips(
    script: VideoScript,
    analyses: list[ClipDeepAnalysis],
    content_analyses: list[ClipContent],
) -> list[dict]:
    """
    For each script scene, find the best matching clip.
    Returns segments_data in script order.
    """
    segments = []
    used_clips = set()

    for scene in script.scenes:
        # Find best matching clip for this scene
        best_idx = _find_best_clip(scene, analyses, content_analyses, used_clips)

        if best_idx is not None:
            a = analyses[best_idx]
            c = content_analyses[best_idx] if best_idx < len(content_analyses) else None

            # Use the clip's best segment
            best_start = c.best_start if c else 0
            best_end = c.best_end if c else min(a.duration, scene.duration_hint)

            # Ensure duration matches script hint
            available = best_end - best_start
            if available > scene.duration_hint:
                best_end = best_start + scene.duration_hint
            elif available < scene.duration_hint * 0.5:
                # Clip too short, expand to full duration
                best_start = 0
                best_end = min(a.duration, scene.duration_hint)

            segments.append({
                "clip_index": best_idx,
                "filename": a.filename,
                "start": round(best_start, 1),
                "end": round(best_end, 1),
                "transition": "cut",
                "role": scene.mood or "content",
                "reason": f"Script scene {scene.scene_number}: {scene.narration[:20]}",
            })

            used_clips.add(best_idx)
        else:
            print(f"  ⚠️ No matching clip for: \"{scene.narration[:30]}\"")

    return segments


def _find_best_clip(
    scene: ScriptScene,
    analyses: list[ClipDeepAnalysis],
    content_analyses: list[ClipContent],
    used_clips: set,
) -> int | None:
    """Find the best clip index for a script scene."""
    hint = scene.clip_hint.lower()
    visual = scene.visual_description.lower()
    narration = scene.narration.lower()

    best_score = -1
    best_idx = None

    for i, (a, c) in enumerate(zip(analyses, content_analyses)):
        if i in used_clips:
            continue

        score = 0
        subject = (c.main_subject or "").lower()
        intent = (c.filming_intent or "").lower()

        # Match by clip hint (strongest signal — "素材5" directly maps to index 5)
        import re
        clip_nums = re.findall(r'素材(\d+)', hint)
        if str(i) in clip_nums:
            score += 20  # Very strong match
        elif a.filename[:8].lower() in hint:
            score += 10

        # Match by product keywords in narration vs content
        keywords = _extract_keywords(narration + " " + visual)
        for kw in keywords:
            if kw in subject or kw in intent:
                score += 3

        # Match by scene type
        if scene.mood == "tech" and c.scene_type in ("activity", "product"):
            score += 1
        if scene.mood == "cute" and ("狗" in subject or "抱枕" in subject):
            score += 2
        if scene.mood == "calm" and ("kindle" in subject.lower() or "阅读" in subject):
            score += 2

        # Prefer higher quality clips
        score += a.usable_ratio * 2

        if score > best_score:
            best_score = score
            best_idx = i

    return best_idx


def _extract_keywords(text: str) -> list[str]:
    """Extract product keywords from text."""
    keywords = []
    product_words = [
        "哑铃", "粉色", "配重", "健身",
        "充电宝", "充电",
        "大疆", "pocket", "相机", "口袋",
        "kindle", "阅读", "电子书",
        "switch", "保护壳", "外壳", "游戏",
        "唇膏", "口红",
        "牛油果", "抱枕", "毛绒",
        "音箱", "蓝牙",
        "小狗", "狗", "宠物",
        "博主", "出镜", "介绍",
    ]
    for w in product_words:
        if w in text:
            keywords.append(w)
    return keywords
