# TripCut — AI Auto-Edit Short Videos

> Upload raw product clips → AI generates script + voiceover + subtitles + BGM → Full video in 2 minutes

[中文文档](README_CN.md)

[![Cost](https://img.shields.io/badge/cost-$0.008%2Fvideo-brightgreen)](.)
[![Speed](https://img.shields.io/badge/speed-2min%20for%2010%20clips-blue)](.)
[![License](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

## What It Does

TripCut takes multiple raw product video clips and automatically produces a polished short video ready for TikTok/Douyin/Instagram, complete with:

- 🗣️ **AI voiceover** — natural Chinese TTS, duration-driven editing
- 📝 **Subtitles** — auto-burned with slide-in animation and CTA effects
- 🎵 **BGM** — AI-selected music with smart ducking during voiceover
- 🔍 **Product recognition** — Doubao Vision identifies what's in each clip
- ✍️ **Script writing** — DeepSeek generates natural, conversational copy

## Cost Breakdown

| Component | Model | Cost per video |
|-----------|-------|---------------|
| Product recognition | Doubao Vision | $0.0076 |
| Script writing | DeepSeek | $0.0008 |
| Voiceover | Edge TTS | Free |
| BGM selection | DeepSeek | ~$0.0001 |
| Video rendering | FFmpeg | Free |
| **Total** | | **~$0.008** |

Compare: Claude Sonnet for the same task costs ~$0.26/video (32x more expensive).

## Quick Start

### Prerequisites

- FFmpeg installed (`brew install ffmpeg` or system package manager)
- Python 3.11+
- [Doubao API Key](https://console.volcengine.com/ark) (vision model)
- [DeepSeek API Key](https://platform.deepseek.com) (script writing)

### Installation

```bash
cd scripts/tripcut-backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

### Configuration

```bash
cp .env.example .env
# Edit .env with your API keys
```

### Run

**Start the backend:**
```bash
source venv/bin/activate
export $(cat .env | xargs)
python -m uvicorn app.main:app --port 8000
```

**Generate via CLI:**
```bash
python scripts/generate.py \
  --videos clip1.mp4 clip2.mp4 clip3.mp4 \
  --description "Home goods haul: pink dumbbells, power bank, Kindle" \
  --output output.mp4
```

**Generate via API:**
```bash
# Create project
PID=$(curl -s -X POST http://localhost:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{"style":"cinematic","target_duration":50}' | jq -r '.project_id')

# Upload clips
for f in clip*.mp4; do
  curl -X POST "http://localhost:8000/api/projects/$PID/clips" -F "file=@$f"
done

# AI analyze + generate script
curl -X POST "http://localhost:8000/api/projects/$PID/analyze" \
  -H "Content-Type: application/json" \
  -d '{"description":"Product showcase video"}'

# Generate (with confirmed/edited script)
curl -X POST "http://localhost:8000/api/projects/$PID/generate" \
  -H "Content-Type: application/json" -d '{"clips":[...]}'

# Download
curl -o output.mp4 "http://localhost:8000/api/projects/$PID/download"
```

## Architecture

```
Raw video clips
    ↓
Doubao Vision — identify products in each clip (16s)
    ↓
DeepSeek — write voiceover script (23s)
    ↓
User confirms / edits script
    ↓
Edge TTS — generate voiceover → clip duration = TTS duration + buffer
    ↓
Pillow — burn subtitles per-clip (slide-in animation)
    ↓
FFmpeg — concatenate → mix BGM (AI-selected, with ducking)
    ↓
Final video (~45s total generation time)
```

## Key Design Decisions

1. **TTS-driven duration** — Generate voiceover first, then trim each clip to match. No awkward speedups or cutoffs.
2. **Per-clip subtitle burning** — Subtitles are burned onto each segment before concatenation. This avoids cumulative time drift that causes subtitles to disappear in later segments.
3. **No video stretching** — Same resolution: stream copy. Different resolution: blurred background fill.
4. **Model specialization** — Doubao for vision (fast + accurate), DeepSeek for copywriting (natural Chinese), Edge TTS for voice (free).
5. **Zero overlap** — Each voiceover segment must finish within its corresponding clip boundary.

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/projects` | POST | Create project |
| `/api/projects/{pid}/clips` | POST | Upload clip (multipart) |
| `/api/projects/{pid}/analyze` | POST | AI analyze + generate script |
| `/api/projects/{pid}/validate` | POST | Validate script text lengths |
| `/api/projects/{pid}/script` | GET/PUT | Get or update script |
| `/api/projects/{pid}/generate` | POST | Generate final video |
| `/api/projects/{pid}/download` | GET | Download video |
| `/api/projects/{pid}/status` | GET | Check status |
| `/api/bgm` | GET | List available BGM tracks |

## Project Structure

```
scripts/tripcut-backend/
├── app/
│   ├── api/routes.py            — API routes (thin layer)
│   ├── services/
│   │   ├── script_writer.py     — Doubao vision + DeepSeek copywriting
│   │   ├── video_generator.py   — Orchestrator (trim → subtitle → concat → BGM → voiceover)
│   │   ├── subtitle_burner.py   — Single entry point for subtitle burning
│   │   ├── text_overlay.py      — Pillow text rendering
│   │   ├── text_effects.py      — Text effects (outline/shadow/glow/neon/pill)
│   │   ├── voiceover.py         — Edge TTS generation
│   │   ├── bgm_matcher.py       — AI BGM selection
│   │   └── renderer.py          — FFmpeg trim/concat/mix
│   └── main.py
├── bgm/                         — BGM music files (download separately)
├── requirements.txt
└── .env.example
```

## Build Story

This project was built in a single weekend (2 days). Full development log: [BUILD_LOG.md](BUILD_LOG.md)

- **Day 1**: First working video with voiceover, subtitles, and BGM
- **Day 2**: Model selection (31x cost reduction), code refactoring, 13 quality improvements

## Using as an OpenClaw Skill

Place this directory at `~/.openclaw/skills/tripcut/` and tell OpenClaw:

> "Help me edit these video clips into a product showcase"

## License

MIT
