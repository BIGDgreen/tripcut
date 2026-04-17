"""
Skill: Product Promo
产品宣传视频 — 展示产品卖点、使用场景、质感细节。
"""

from app.skills.base import BaseSkill, EditingRules


class ProductPromoSkill(BaseSkill):
    name = "product_promo"
    display_name = "产品宣传"
    description = "把产品拍摄素材剪成专业的宣传短视频"

    rules = EditingRules(
        structure=["hook", "overview", "features", "detail", "usage", "cta"],
        structure_description="""
产品宣传视频结构（参考抖音信息流爆款）：
- Hook（1-2秒）：锁定人群+制造悬念。"想在家健身的姐妹看过来" / "居然只花XX就买到了"
- 产品亮相（2-3秒）：产品最好看的角度，让人一眼知道是什么
- 卖点轰炸（每个卖点1-2秒）：快切展示不同角度和功能，每切一次说一个新卖点
- 使用展示（2-3秒）：真人使用/手持展示
- 效果/结果（1-2秒）：用了之后的效果，"秒变XX" / "好用到停不下来"
- CTA（1-2秒）：行动引导 "链接在评论区" / "赶紧冲"
总时长控制在 15-30 秒。
""",
        fast_cut_duration=(1.0, 2.0),   # 参考视频平均 1.2-2.5 秒/切
        slow_cut_duration=(2.5, 4.0),
        default_rhythm="constant_fast",  # 全程快节奏
        primary_transition="cut",
        secondary_transition="cut",      # 产品视频几乎不用 fade
        transition_rules="全部用硬切 cut，干净利落，不要 fade",
        speed_rules="""
- 产品质感特写 → 0.8x 稍微慢（看清细节）
- 其他所有画面 → 1.0x 或 1.2x 加速
- 不要有慢动作，保持节奏感
""",
        original_voice_priority=False,  # 产品视频一般不需要人声
        bgm_volume=0.95,
        voice_volume=0.3,
        auto_text_overlay=True,  # 自动添加说明文字
        bgm_mood=["upbeat", "modern", "tech", "cinematic"],
        bgm_energy="medium-high",
        color_filter="vibrant",  # 高饱和度让产品更好看
    )

    def get_content_prompt(self) -> str:
        return """分析这段产品视频的内容。重点关注：
1. 拍的是什么产品？什么品类？
2. 这段在展示产品的什么方面（全貌/材质/功能/使用场景/包装）
3. 哪几秒产品展示最清晰好看
4. 哪几秒是废片（对焦中/手指遮挡/画面模糊/角度不好）
5. 产品的视觉亮点（颜色/质感/光泽/设计细节）"""

    def get_story_prompt(self, num_clips: int, target_duration: int) -> str:
        return f"""你是一个专业的产品视频剪辑师（作品常上抖音/小红书热门）。
把 {num_clips} 段产品拍摄素材剪成 {target_duration} 秒的产品宣传视频。

关键原则：
- 第 1 秒必须是产品最好看的画面（hook）
- 节奏感要强，快切为主
- 产品永远是主角，人只是配角
- 质感和细节用慢动作
- 不要有废帧（每一帧都要好看）
{self.get_editing_rules_prompt()}"""
