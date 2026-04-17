"""
Skill Registry: register and retrieve video editing skills.
"""

from app.skills.base import BaseSkill
from app.skills.travel_vlog import TravelVlogSkill
from app.skills.product_promo import ProductPromoSkill


# All registered skills
SKILLS: dict[str, BaseSkill] = {
    "travel_vlog": TravelVlogSkill(),
    "product_promo": ProductPromoSkill(),
}


def get_skill(name: str) -> BaseSkill:
    """Get a skill by name."""
    if name in SKILLS:
        return SKILLS[name]
    # Default
    return SKILLS.get("travel_vlog", BaseSkill())


def list_skills() -> list[dict]:
    """List all available skills."""
    return [
        {
            "name": s.name,
            "display_name": s.display_name,
            "description": s.description,
        }
        for s in SKILLS.values()
    ]


def auto_detect_skill(content_descriptions: list[str]) -> str:
    """
    Auto-detect which skill to use based on content analysis results.
    Returns skill name.
    """
    text = " ".join(content_descriptions).lower()

    # Product keywords
    product_keywords = ["产品", "包装", "开箱", "商品", "品牌", "logo", "按钮", "屏幕",
                        "product", "package", "unbox", "device", "gadget", "tech"]
    product_score = sum(1 for k in product_keywords if k in text)

    # Travel keywords
    travel_keywords = ["风景", "旅行", "海滩", "山", "城市", "建筑", "街道", "美食",
                       "sunset", "beach", "mountain", "city", "landscape", "temple",
                       "自拍", "合影", "天空", "湖", "河"]
    travel_score = sum(1 for k in travel_keywords if k in text)

    if product_score > travel_score:
        return "product_promo"
    return "travel_vlog"
