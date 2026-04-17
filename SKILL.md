---
name: tripcut
description: |
  AI 自动剪辑短视频。上传多段产品素材 → AI 识别内容+生成脚本+口播+字幕+BGM → 输出完整短视频。
  适用场景：电商产品视频、好物分享、开箱测评、旅行 vlog。
  触发词：剪视频、做视频、产品视频、好物分享视频、自动剪辑、TripCut。
---

# TripCut — AI 自动剪辑

上传多段素材视频，2 分钟生成带口播、字幕、BGM 的完整短视频。

## 前置条件

- FFmpeg 已安装（`brew install ffmpeg` 或系统包管理器）
- Python 3.11+
- 豆包 API Key（`ARK_API_KEY`，产品识别用）
- DeepSeek API Key（`DEEPSEEK_API_KEY`，脚本写作用）

## 快速开始

```bash
# 1. 安装依赖
cd scripts/tripcut-backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. 配置 API Keys
cp .env.example .env
# 编辑 .env 填入 ARK_API_KEY 和 DEEPSEEK_API_KEY

# 3. 启动后端
python -m uvicorn app.main:app --port 8000

# 4. 生成视频（CLI 方式）
python scripts/generate.py \
  --videos /path/to/video1.mp4 /path/to/video2.mp4 \
  --description "家居好物分享" \
  --output output.mp4
```

## 核心流程

```
素材视频 → 豆包 Vision 识别产品 → DeepSeek 写口播脚本
→ Edge TTS 生成口播 → TTS 驱动视频时长 → 每段烧字幕
→ 拼接 → BGM 混音（AI 选曲 + ducking）→ 输出成片
```

## 关键设计决策

1. **TTS 驱动时长**：先生成口播 → 按口播时长裁剪视频（不是固定 3 秒）
2. **字幕按段烧录**：每段独立烧字幕再拼接（避免累积时间漂移）
3. **不拉伸视频**：同尺寸 `-c:v copy`，不同尺寸模糊背景填充
4. **模型分工**：豆包看图（快+准）、DeepSeek 写文案（口语化+便宜）、Edge TTS（免费）
5. **口播零重叠**：每段口播必须在对应画面内说完

## 成本

单次生成约 ¥0.06（豆包 ¥0.055 + DeepSeek ¥0.006 + TTS 免费 + FFmpeg 免费）。

## API 文档

### POST /api/projects
创建项目。Body: `{"style": "cinematic", "target_duration": 50}`

### POST /api/projects/{pid}/clips
上传素材。Form: `file=@video.mp4`

### POST /api/projects/{pid}/analyze
AI 分析 + 生成脚本。Body: `{"description": "产品描述"}`
返回脚本供用户确认/编辑。

### POST /api/projects/{pid}/validate
校验脚本文案长度。Body: `{"clips": [...]}`

### POST /api/projects/{pid}/generate
用确认后的脚本生成视频。Body: `{"clips": [...]}`

### GET /api/projects/{pid}/download
下载生成的视频。

## 文件结构

```
scripts/tripcut-backend/
├── app/
│   ├── api/routes.py          — API 路由（薄层，委托 services）
│   ├── core/config.py         — 配置
│   ├── services/
│   │   ├── script_writer.py   — 豆包识别 + DeepSeek 写脚本
│   │   ├── video_generator.py — 生成编排（裁剪→字幕→拼接→BGM→口播）
│   │   ├── subtitle_burner.py — 字幕烧录唯一入口
│   │   ├── text_overlay.py    — Pillow 渲染文字
│   │   ├── text_effects.py    — 文字特效（outline/shadow/glow/pill）
│   │   ├── voiceover.py       — Edge TTS 口播
│   │   ├── bgm_matcher.py     — AI BGM 选曲
│   │   └── renderer.py        — FFmpeg 裁剪/拼接/混音
│   └── main.py
├── bgm/                       — BGM 音乐文件
├── requirements.txt
└── .env.example
```
