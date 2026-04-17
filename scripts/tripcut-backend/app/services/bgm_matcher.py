"""
BGM Matcher: AI-powered BGM selection based on video content.
Uses DeepSeek to analyze content and match to BGM library.
"""

import os
import subprocess
from pathlib import Path

from app.core.config import BGM_DIR, FFPROBE_PATH


# BGM library catalog
BGM_CATALOG = [
    {
        "id": "carefree",
        "filename": "real_bgm.mp3",
        "title": "Carefree",
        "description": "轻快随意的吉他旋律，适合日常生活、散步、轻松好物分享",
        "mood": ["carefree", "light", "happy", "travel", "日常"],
        "energy": "medium",
        "tempo": "medium",
        "best_for": "旅行vlog、日常分享、轻松好物、散步记录",
    },
    {
        "id": "happy",
        "filename": "happy_adventure.mp3",
        "title": "Happy Boy Theme",
        "description": "欢快跳跃的节奏，适合充满活力的内容",
        "mood": ["happy", "upbeat", "adventure", "fun", "欢乐"],
        "energy": "high",
        "tempo": "fast",
        "best_for": "冒险、游乐场、运动、开箱惊喜、欢乐时刻",
    },
    {
        "id": "cinematic",
        "filename": "cinematic_wonder.mp3",
        "title": "Eternal Hope",
        "description": "电影感的弦乐和钢琴，有层次感和情感起伏",
        "mood": ["cinematic", "emotional", "wonder", "epic", "感动"],
        "energy": "medium-high",
        "tempo": "medium",
        "best_for": "壮观风景、感人时刻、品牌故事、高端产品展示",
    },
    {
        "id": "peaceful",
        "filename": "peaceful_garden.mp3",
        "title": "Garden Music",
        "description": "安静柔和的钢琴曲，适合治愈系内容",
        "mood": ["peaceful", "calm", "gentle", "healing", "治愈"],
        "energy": "low",
        "tempo": "slow",
        "best_for": "治愈系、宠物、慢生活、睡前好物、瑜伽、冥想",
    },
]


def match_bgm(
    description: str,
    narrations: list[str] = None,
    style: str = "cinematic",
    use_ai: bool = True,
) -> str:
    """
    Select BGM using AI analysis of video content.
    Falls back to keyword matching if AI unavailable.
    """
    if use_ai:
        result = _ai_match(description, narrations or [])
        if result:
            return result
    
    return _keyword_match(description, style)


def _ai_match(description: str, narrations: list[str]) -> str:
    """Use DeepSeek to pick the best BGM."""
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    if not api_key:
        return ""
    
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
        
        # Build BGM options
        bgm_options = []
        available = []
        for bgm in BGM_CATALOG:
            path = str(BGM_DIR / bgm["filename"])
            if os.path.exists(path):
                available.append((bgm, path))
                bgm_options.append(
                    f"- {bgm['id']}: {bgm['title']} — {bgm['description']}。适合：{bgm['best_for']}"
                )
        
        if not available:
            return ""
        
        narr_text = "\n".join(f"  {i+1}. {n}" for i, n in enumerate(narrations)) if narrations else "无"
        
        prompt = f"""根据视频内容选择最合适的背景音乐。

视频描述：{description}
口播文案：
{narr_text}

可选 BGM：
{chr(10).join(bgm_options)}

只返回 BGM 的 id（如 carefree/happy/cinematic/peaceful），不要其他文字。
选择标准：BGM 风格要和视频内容、情绪、节奏匹配。好物分享通常选轻快的，治愈系选安静的。"""

        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=20,
        )
        
        choice = response.choices[0].message.content.strip().lower()
        
        # Find matching BGM
        for bgm, path in available:
            if bgm["id"] in choice:
                print(f"  [BGM] AI selected: {bgm['title']} ({bgm['id']})")
                return path
        
        # Fallback: first available
        print(f"  [BGM] AI returned '{choice}', not matched. Using first available.")
        return available[0][1]
        
    except Exception as e:
        print(f"  [BGM] AI match failed: {e}")
        return ""


def _keyword_match(description: str, style: str) -> str:
    """Fallback: keyword-based matching."""
    context = f"{description} {style}".lower()
    
    scores = []
    for bgm in BGM_CATALOG:
        path = str(BGM_DIR / bgm["filename"])
        if not os.path.exists(path):
            continue
        
        score = 0
        for m in bgm["mood"]:
            if m in context:
                score += 3
        
        if "治愈" in context or "可爱" in context or "宠物" in context:
            if bgm["energy"] == "low":
                score += 5
        elif "好物" in context or "分享" in context or "日常" in context:
            if bgm["energy"] == "medium":
                score += 5
        elif "运动" in context or "欢乐" in context:
            if bgm["energy"] == "high":
                score += 5
        
        scores.append((bgm, path, score))
    
    if not scores:
        return ""
    
    scores.sort(key=lambda x: x[2], reverse=True)
    best = scores[0]
    print(f"  [BGM] Keyword selected: {best[0]['title']} (score: {best[2]})")
    return best[1]


def get_bgm_catalog() -> list[dict]:
    """Return available BGM catalog."""
    available = []
    for bgm in BGM_CATALOG:
        path = str(BGM_DIR / bgm["filename"])
        if os.path.exists(path):
            dur = _get_duration(path)
            available.append({**bgm, "path": path, "duration": dur})
    return available


def _get_duration(path: str) -> float:
    cmd = [FFPROBE_PATH, "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except:
        return 0.0
