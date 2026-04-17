"""
TripCut — AI Travel Vlog Auto Editor
FastAPI application entry point.
"""

import os
import uuid
import glob
import shutil
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import UPLOAD_DIR, OUTPUT_DIR
from app.api.routes import router as api_router

app = FastAPI(
    title="TripCut API",
    description="AI Travel Vlog Auto Editor",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routes
app.include_router(api_router)


@app.get("/")
def root():
    return {
        "name": "TripCut API",
        "version": "0.2.0",
        "status": "running",
    }


@app.get("/api/styles")
def get_styles():
    """List available vlog styles."""
    return {
        key: {"name": config["name"], "id": key}
        for key, config in STYLES.items()
    }


@app.post("/api/projects")
def create_project(req: ProjectRequest):
    """Create a new project."""
    project_id = str(uuid.uuid4())[:8]
    project_dir = UPLOAD_DIR / project_id
    project_dir.mkdir(exist_ok=True)

    projects[project_id] = {
        "id": project_id,
        "style": req.style,
        "target_duration": req.target_duration,
        "aspect_ratio": req.aspect_ratio,
        "status": "uploading",
        "progress": 0,
        "message": "等待上传素材",
        "clips": [],
        "output_url": None,
    }

    return {"project_id": project_id, **projects[project_id]}


@app.post("/api/projects/{project_id}/clips")
async def upload_clip(
    project_id: str,
    file: UploadFile = File(...),
):
    """Upload a video clip to a project."""
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")

    project_dir = UPLOAD_DIR / project_id
    project_dir.mkdir(exist_ok=True)

    # Save file
    filename = f"{len(projects[project_id]['clips']):04d}_{file.filename}"
    file_path = project_dir / filename

    with open(file_path, "wb") as f:
        content = await file.read()
        f.write(content)

    projects[project_id]["clips"].append({
        "filename": filename,
        "path": str(file_path),
        "size": len(content),
    })

    return {
        "filename": filename,
        "size": len(content),
        "total_clips": len(projects[project_id]["clips"]),
    }


@app.get("/api/projects/{project_id}/clips")
def list_clips(project_id: str):
    """List uploaded clips for a project."""
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"clips": projects[project_id]["clips"]}


@app.post("/api/projects/{project_id}/generate")
def generate_vlog(
    project_id: str,
    bgm_path: Optional[str] = Form(None),
):
    """Trigger AI vlog generation."""
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")

    project = projects[project_id]
    clips = project["clips"]

    if not clips:
        raise HTTPException(status_code=400, detail="No clips uploaded")

    video_paths = [c["path"] for c in clips]

    def on_progress(status: ProjectStatus):
        project["status"] = status.status
        project["progress"] = status.progress
        project["message"] = status.message

    try:
        output_filename = f"{project_id}_vlog.mp4"
        output_path = run_pipeline(
            video_paths=video_paths,
            style=project["style"],
            target_duration=project["target_duration"],
            bgm_path=bgm_path,
            output_filename=output_filename,
            on_progress=on_progress,
        )

        project["status"] = "done"
        project["progress"] = 100
        project["output_url"] = f"/api/projects/{project_id}/download"
        project["message"] = "Vlog 生成完成！"

        return {
            "status": "done",
            "output_url": project["output_url"],
        }

    except Exception as e:
        project["status"] = "failed"
        project["message"] = str(e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    """Get project status."""
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")
    return projects[project_id]


@app.get("/api/projects/{project_id}/download")
def download_vlog(project_id: str):
    """Download the generated vlog."""
    output_path = OUTPUT_DIR / f"{project_id}_vlog.mp4"
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Video not ready yet")
    return FileResponse(
        str(output_path),
        media_type="video/mp4",
        filename=f"tripcut_{project_id}.mp4",
    )


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str):
    """Delete a project and its files."""
    if project_id not in projects:
        raise HTTPException(status_code=404, detail="Project not found")

    # Cleanup files
    project_dir = UPLOAD_DIR / project_id
    if project_dir.exists():
        shutil.rmtree(project_dir)

    output_path = OUTPUT_DIR / f"{project_id}_vlog.mp4"
    if output_path.exists():
        output_path.unlink()

    del projects[project_id]
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
