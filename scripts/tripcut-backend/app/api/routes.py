"""
API routes for TripCut frontend integration.
Thin layer: validates input, delegates to services.
"""

import os
import re
import uuid
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.config import UPLOAD_DIR, OUTPUT_DIR

router = APIRouter(prefix="/api")

# In-memory store (replace with DB later)
projects = {}


# ── Request Models ──

class ProjectCreate(BaseModel):
    style: str = "cinematic"
    target_duration: int = 50
    aspect_ratio: str = "9:16"


class AnalyzeRequest(BaseModel):
    description: str = ""
    clip_labels: list[str] = []


class ScriptUpdate(BaseModel):
    clips: list[dict]


class GenerateRequest(BaseModel):
    clips: list[dict]


# ── Helpers ──

def _load_env():
    """Load .env file into os.environ (setdefault, won't overwrite)."""
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().strip().split("\n"):
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def _get_project(pid: str) -> dict:
    if pid not in projects:
        raise HTTPException(404, "Project not found")
    return projects[pid]


# ── Create Project ──

@router.post("/projects")
def create_project(req: ProjectCreate):
    pid = str(uuid.uuid4())[:8]
    project_dir = UPLOAD_DIR / pid
    project_dir.mkdir(parents=True, exist_ok=True)

    projects[pid] = {
        "id": pid,
        "style": req.style,
        "target_duration": req.target_duration,
        "status": "created",
        "clips": [],
        "script": None,
        "output_url": None,
    }
    return {"project_id": pid, **projects[pid]}


# ── Upload Clips ──

@router.post("/projects/{pid}/clips")
async def upload_clip(pid: str, file: UploadFile = File(...)):
    project = _get_project(pid)
    project_dir = UPLOAD_DIR / pid
    project_dir.mkdir(exist_ok=True)

    idx = len(project["clips"])
    filename = f"{idx:03d}_{file.filename}"
    filepath = project_dir / filename

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    project["clips"].append({
        "index": idx,
        "filename": filename,
        "path": str(filepath),
        "size": len(content),
        "original_name": file.filename,
    })

    return {"index": idx, "filename": filename, "total": len(project["clips"])}


# ── Analyze + Generate Script ──

@router.post("/projects/{pid}/analyze")
def analyze_project(pid: str, req: AnalyzeRequest):
    project = _get_project(pid)
    clips = project["clips"]
    if not clips:
        raise HTTPException(400, "No clips uploaded")

    _load_env()
    project["status"] = "analyzing"

    try:
        from app.services.deep_analyzer import deep_analyze_clip
        from app.services.content_analyzer import ClipContent
        from app.services.script_writer import generate_script

        video_paths = [c["path"] for c in clips]

        # Step 1: Technical analysis (local, fast)
        analyses = [deep_analyze_clip(vp) for vp in video_paths]

        # Step 2: Build content info from tech analysis + user labels
        content_analyses = []
        for i, (vp, a) in enumerate(zip(video_paths, analyses)):
            label = req.clip_labels[i] if req.clip_labels and i < len(req.clip_labels) else f"素材{i}"
            content_analyses.append(ClipContent(
                path=vp,
                filename=Path(vp).name,
                duration=a.duration,
                main_subject=label,
                scene_type="product",
                filming_intent=req.description,
                visual_beauty=5.0,
                emotional_value=5.0,
                storytelling_value=5.0,
                best_start=a.best_segments[0][0] if a.best_segments else 0,
                best_end=a.best_segments[0][1] if a.best_segments else min(a.duration, 5),
            ))

        # Step 3: Generate script (豆包 vision + DeepSeek copywriting)
        overview = "\n".join(
            f"素材{i}: {c.main_subject} ({c.scene_type})" for i, c in enumerate(content_analyses)
        )

        script = generate_script(
            content_analyses=content_analyses,
            user_prompt=req.description + "\n\n" + overview,
            target_duration=project["target_duration"],
            global_overview=overview,
        )

        # Step 4: Build response
        script_data = _build_script_response(script, clips, content_analyses)

        project["script"] = script_data
        project["analyses"] = analyses
        project["status"] = "scripted"

        return {"status": "scripted", "script": script_data, "title": script.title, "tone": script.tone}

    except Exception as e:
        project["status"] = "error"
        raise HTTPException(500, str(e))


def _build_script_response(script, clips, content_analyses) -> list[dict]:
    """Convert VideoScript scenes into frontend-friendly dict list."""
    num_clips = len(clips)
    script_data = []

    for i, scene in enumerate(script.scenes):
        if i >= num_clips + 2:
            break

        # Parse clip index from hint
        clip_idx = -1
        nums = re.findall(r'素材(\d+)', scene.clip_hint)
        if nums:
            parsed_idx = int(nums[0])
            if parsed_idx < num_clips:
                clip_idx = parsed_idx

        is_title_card = clip_idx == -1
        if is_title_card:
            clip_idx = 0  # fallback

        script_data.append({
            "index": i,
            "scene_number": scene.scene_number,
            "narration": scene.narration,
            "visual_description": scene.visual_description,
            "clip_hint": scene.clip_hint,
            "duration_hint": scene.duration_hint,
            "mood": scene.mood,
            "clip_index": clip_idx,
            "is_title_card": is_title_card,
            "filename": clips[clip_idx]["original_name"] if clip_idx < num_clips else "",
            "subject": content_analyses[clip_idx].main_subject if clip_idx < len(content_analyses) else "",
            "selected": True,
        })

    return script_data


# ── Get Script ──

@router.get("/projects/{pid}/script")
def get_script(pid: str):
    project = _get_project(pid)
    return {"script": project.get("script", []), "status": project["status"]}


# ── Update Script ──

@router.put("/projects/{pid}/script")
def update_script(pid: str, req: ScriptUpdate):
    project = _get_project(pid)
    project["script"] = req.clips
    return {"ok": True}


# ── Validate Script ──

@router.post("/projects/{pid}/validate")
def validate_script(pid: str, req: GenerateRequest):
    """Validate script before generation. Warns about text too long for clips."""
    project = _get_project(pid)
    video_paths = [c["path"] for c in project["clips"]]
    
    import subprocess as sp
    
    warnings = []
    for s in req.clips:
        if not s.get("selected", True):
            continue
        
        ci = s.get("clip_index", 0)
        narration = s.get("narration", "")
        is_title = s.get("is_title_card", False)
        
        if not narration:
            continue
        
        # Estimate TTS duration: ~3.5 chars/second for Chinese
        chars = len(narration)
        estimated_tts = chars / 3.5
        
        if is_title:
            continue  # Title cards have no clip length limit
        
        # Get source clip duration
        if ci < len(video_paths):
            dur_r = sp.run(
                ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", video_paths[ci]],
                capture_output=True, text=True,
            )
            try:
                clip_dur = float(dur_r.stdout.strip())
            except:
                clip_dur = 999
            
            # Max narration time = clip duration - 0.5s buffer
            max_tts = clip_dur - 0.5
            
            if estimated_tts > max_tts:
                max_chars = int(max_tts * 3.5)
                warnings.append({
                    "clip_index": ci,
                    "narration": narration,
                    "chars": chars,
                    "max_chars": max_chars,
                    "clip_duration": round(clip_dur, 1),
                    "estimated_tts": round(estimated_tts, 1),
                    "message": f"文案太长（{chars}字），素材只有{clip_dur:.0f}秒，建议缩短到{max_chars}字以内",
                    "severity": "error" if estimated_tts > clip_dur * 1.5 else "warning",
                })
    
    return {
        "valid": len(warnings) == 0,
        "warnings": warnings,
    }


# ── Generate Video ──

@router.post("/projects/{pid}/generate")
def generate_video_endpoint(pid: str, req: Optional[GenerateRequest] = None):
    project = _get_project(pid)
    script_data = req.clips if req else project.get("script", [])
    if not script_data:
        raise HTTPException(400, "No script to generate from")

    _load_env()
    project["status"] = "generating"

    try:
        from app.services.video_generator import generate_video

        video_paths = [c["path"] for c in project["clips"]]
        output_filename = f"{pid}_output.mp4"

        generate_video(
            script_data=script_data,
            video_paths=video_paths,
            output_filename=output_filename,
            description=project.get("style", "cinematic"),
        )

        project["status"] = "done"
        project["output_url"] = f"/api/projects/{pid}/download"
        return {"status": "done", "output_url": project["output_url"]}

    except Exception as e:
        project["status"] = "error"
        raise HTTPException(500, str(e))


# ── Status ──

@router.get("/projects/{pid}/status")
def get_status(pid: str):
    project = _get_project(pid)
    return {"status": project["status"], "output_url": project.get("output_url")}


# ── Download ──

@router.get("/projects/{pid}/download")
def download_video(pid: str):
    output = OUTPUT_DIR / f"{pid}_output.mp4"
    if not output.exists():
        raise HTTPException(404, "Video not ready")
    return FileResponse(str(output), media_type="video/mp4", filename=f"tripcut_{pid}.mp4")


# ── BGM Catalog ──

@router.get("/bgm")
def list_bgm():
    """List available BGM tracks for manual selection."""
    from app.services.bgm_matcher import get_bgm_catalog
    return {"bgm": get_bgm_catalog()}


# ── Delete ──

@router.delete("/projects/{pid}")
def delete_project(pid: str):
    _get_project(pid)
    project_dir = UPLOAD_DIR / pid
    if project_dir.exists():
        shutil.rmtree(project_dir)
    output = OUTPUT_DIR / f"{pid}_output.mp4"
    if output.exists():
        output.unlink()
    del projects[pid]
    return {"ok": True}
