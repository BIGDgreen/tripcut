"""
Base Skill: defines the interface all video editing skills must implement.
"""

from dataclasses import dataclass, field


@dataclass
class EditingRules:
    """Rules specific to a video type."""
    # Narrative structure
    structure: list[str] = field(default_factory=list)  # e.g. ["opening", "buildup", "climax", "resolution"]
    structure_description: str = ""

    # Pacing
    fast_cut_duration: tuple[float, float] = (1.5, 3.0)   # seconds
    slow_cut_duration: tuple[float, float] = (4.0, 8.0)
    default_rhythm: str = "alternating"  # "fast", "slow", "alternating", "build_up"

    # Transitions
    primary_transition: str = "cut"
    secondary_transition: str = "fade"
    transition_rules: str = ""  # when to use which

    # Speed
    speed_rules: str = ""  # when to speed up/slow down

    # Audio
    original_voice_priority: bool = False  # True = keep voice over BGM
    bgm_volume: float = 0.9
    voice_volume: float = 0.6

    # BGM preference
    bgm_mood: list[str] = field(default_factory=list)
    bgm_energy: str = "medium"

    # Color
    color_filter: str = "warm_film"

    # Text overlay
    auto_text_overlay: bool = False  # Auto-generate text captions for silent videos


class BaseSkill:
    """Base class for all video editing skills."""

    name: str = "base"
    display_name: str = "通用"
    description: str = "通用视频剪辑"
    rules: EditingRules = EditingRules()

    def get_content_prompt(self) -> str:
        """Prompt for content analyzer — what to look for in each clip."""
        return "分析这段视频的内容、主体和拍摄意图。"

    def get_story_prompt(self, num_clips: int, target_duration: int) -> str:
        """Prompt for story analyzer — how to arrange clips."""
        return f"把 {num_clips} 段视频编排成 {target_duration} 秒的视频。"

    def get_editing_rules_prompt(self) -> str:
        """Return editing rules as prompt text for AI."""
        r = self.rules
        return f"""
## 叙事结构
{r.structure_description}
结构：{' → '.join(r.structure)}

## 节奏规则
- 快切：{r.fast_cut_duration[0]}-{r.fast_cut_duration[1]}秒/镜头
- 慢切：{r.slow_cut_duration[0]}-{r.slow_cut_duration[1]}秒/镜头
- 节奏模式：{r.default_rhythm}

## 转场规则
- 主要转场：{r.primary_transition}
- {r.transition_rules}

## 变速规则
{r.speed_rules}

## 音频
- BGM 音量：{r.bgm_volume}
- 人声优先：{'是' if r.original_voice_priority else '否'}
"""
