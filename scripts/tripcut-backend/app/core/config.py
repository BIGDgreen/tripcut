import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
BGM_DIR = BASE_DIR / "bgm"

UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
BGM_DIR.mkdir(exist_ok=True)

# FFmpeg
FFMPEG_PATH = os.getenv("FFMPEG_PATH", "ffmpeg")
FFPROBE_PATH = os.getenv("FFPROBE_PATH", "ffprobe")

# OpenAI
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Processing
MAX_UPLOAD_SIZE_MB = 2048  # 2GB per file
MAX_TOTAL_UPLOAD_MB = 20480  # 20GB total
FRAME_SAMPLE_INTERVAL = 2  # seconds between sampled frames
CLIP_SAMPLE_FRAMES = 5  # frames per clip for CLIP analysis

# Styles are defined in app/core/styles.py
from app.core.styles import STYLES
