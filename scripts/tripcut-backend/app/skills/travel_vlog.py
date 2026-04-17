"""
Skill: Travel Vlog
把旅行碎片剪成有叙事感的 Vlog。
"""

from app.skills.base import BaseSkill, EditingRules


class TravelVlogSkill(BaseSkill):
    name = "travel_vlog"
    display_name = "旅行 Vlog"
    description = "把旅行中拍的碎片视频自动剪成有故事线的 Vlog"

    rules = EditingRules(
        structure=["opening", "departure", "arrival", "highlights", "food_culture", "resolution"],
        structure_description="""
旅行 Vlog 的黄金结构（小红书爆款模板）：
- 开场（3-5秒）：一个抓眼球的画面，建立期待感。最美的一帧、日落、全景。
- 出发/到达：交通、路上的风景、到达目的地的第一眼
- 体验高光：最精彩的活动/景点/场景
- 美食/文化细节：特写、慢节奏、氛围感
- 收尾：回味感的画面，呼应开头或意境收束
""",
        fast_cut_duration=(2.0, 3.0),
        slow_cut_duration=(5.0, 10.0),
        default_rhythm="alternating",
        primary_transition="cut",
        secondary_transition="fade",
        transition_rules="相同场景用 cut 硬切保持节奏，不同场景/章节切换用 fade",
        speed_rules="""
- 走路/赶路/交通 → 1.3-1.5x 加速
- 壮美风景/日落 → 0.7-0.8x 慢动作
- 美食特写 → 0.8x 慢动作
- 长镜头静态 → 1.3x 加速
- 人物互动/表情 → 1.0x 原速
""",
        original_voice_priority=False,
        bgm_volume=0.9,
        voice_volume=0.6,
        bgm_mood=["travel", "carefree", "cinematic", "healing"],
        bgm_energy="medium",
        color_filter="warm_film",
    )

    def get_content_prompt(self) -> str:
        return """分析这段旅行视频的内容。重点关注：
1. 主体是什么（风景/人/建筑/食物/交通）
2. 拍摄者想记录什么场景
3. 哪几秒是最美/最有意义的瞬间
4. 哪几秒是废片（对焦中/手在晃/放下手机/内容重复）"""

    def get_story_prompt(self, num_clips: int, target_duration: int) -> str:
        return f"""你是小红书爆款旅行 Vlog 剪辑师。
把 {num_clips} 段旅行素材剪成 {target_duration} 秒的 Vlog。
{self.get_editing_rules_prompt()}"""
