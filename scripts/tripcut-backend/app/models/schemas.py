from pydantic import BaseModel
from typing import Optional


class ClipAnalysis(BaseModel):
    """Analysis result for a single video clip."""
    path: str
    filename: str
    duration: float  # seconds
    resolution: str  # "1920x1080"
    fps: float
    creation_time: Optional[str] = None
    scene_tags: list[str] = []
    highlight_score: float = 0.0
    best_start: float = 0.0
    best_end: float = 0.0
    has_speech: bool = False
    blur_score: float = 0.0
    brightness: float = 0.0
    motion_score: float = 0.0


class ClipSegment(BaseModel):
    """A segment to include in the final video."""
    clip_index: int
    filename: str
    start: float
    end: float
    transition: str = "fade"  # fade / cut / slide / flash


class EditDecision(BaseModel):
    """AI-generated edit plan."""
    segments: list[ClipSegment]
    total_duration: float
    style: str
    reasoning: str = ""


class ProjectRequest(BaseModel):
    """Request to create a new project."""
    style: str = "cinematic"
    target_duration: int = 180  # seconds
    aspect_ratio: str = "16:9"


class ProjectStatus(BaseModel):
    """Project processing status."""
    status: str  # uploading/analyzing/arranging/rendering/done/failed
    progress: float = 0.0  # 0-100
    message: str = ""
    output_url: Optional[str] = None
