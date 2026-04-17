# TripCut — AI 自动剪辑短视频

> 上传多段产品素材 → AI 识别内容 + 生成脚本 + 口播 + 字幕 + BGM → 2 分钟输出完整短视频

[![Cost](https://img.shields.io/badge/cost-¥0.06%2Fvideo-brightgreen)](.)
[![Speed](https://img.shields.io/badge/speed-2min%20for%2010%20clips-blue)](.)
[![License](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

## 特性

- 🎬 **全自动**：上传素材 → 成片，中间可编辑脚本
- 🗣️ **AI 口播**：Edge TTS 生成自然语音，TTS 驱动视频时长
- 📝 **智能字幕**：自动烧录，滑入动效，CTA 特效
- 🎵 **AI 选曲**：DeepSeek 根据内容匹配 BGM + 智能 ducking
- 🔍 **产品识别**：豆包 Vision 看截图识别产品（10/10 准确率）
- ✍️ **连贯文案**：DeepSeek 写口语化口播（去 AI 感）
- 💰 **极低成本**：¥0.06/次（豆包 + DeepSeek + 免费 TTS）
- 🏠 **本地运行**：数据不上传云端

## 快速开始

### 1. 安装依赖

```bash
# 系统依赖
brew install ffmpeg  # macOS
# apt install ffmpeg  # Ubuntu

# Python 依赖
cd scripts/tripcut-backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

### 2. 配置 API Keys

```bash
cp .env.example .env
```

需要两个 key：
- **豆包 API Key**：https://console.volcengine.com/ark → 创建 Doubao-1.5-vision-pro endpoint
- **DeepSeek API Key**：https://platform.deepseek.com

### 3. 启动后端

```bash
source venv/bin/activate
export $(cat .env | xargs)
python -m uvicorn app.main:app --port 8000
```

### 4. 生成视频

**CLI 方式：**
```bash
python scripts/generate.py \
  --videos video1.mp4 video2.mp4 video3.mp4 \
  --description "家居好物分享：粉色哑铃、充电宝、Kindle" \
  --output my_video.mp4
```

**API 方式：**
```bash
# 创建项目
PID=$(curl -s -X POST http://localhost:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{"style":"cinematic","target_duration":50}' | jq -r '.project_id')

# 上传素材
curl -X POST "http://localhost:8000/api/projects/$PID/clips" -F "file=@video1.mp4"
curl -X POST "http://localhost:8000/api/projects/$PID/clips" -F "file=@video2.mp4"

# AI 分析生成脚本
curl -X POST "http://localhost:8000/api/projects/$PID/analyze" \
  -H "Content-Type: application/json" \
  -d '{"description":"好物分享"}'

# 生成视频（用返回的脚本，可编辑后再提交）
curl -X POST "http://localhost:8000/api/projects/$PID/generate" \
  -H "Content-Type: application/json" \
  -d '{"clips":[...]}'

# 下载
curl -o output.mp4 "http://localhost:8000/api/projects/$PID/download"
```

## 架构

```
素材视频
  ↓
豆包 Vision 识别产品（16s）
  ↓
DeepSeek 写口播脚本（23s）
  ↓
用户确认/编辑脚本
  ↓
Edge TTS 生成口播 → 按口播时长裁剪视频
  ↓
Pillow 烧字幕（按段独立烧录）
  ↓
FFmpeg 拼接 → BGM 混音（AI 选曲 + ducking）
  ↓
输出成片（~45s 生成）
```

## 模型分工

| 任务 | 模型 | 成本 | 速度 |
|------|------|------|------|
| 产品识别 | 豆包 Vision | ¥0.055 | 16s |
| 脚本写作 | DeepSeek | ¥0.006 | 23s |
| 口播 | Edge TTS | 免费 | 10s |
| BGM 选曲 | DeepSeek | ~¥0.001 | 2s |
| 视频渲染 | FFmpeg | 免费 | 10s |
| **总计** | | **¥0.06** | **~45s** |

## 开发经历

这个项目在一个周末（2 天）从零做到可用产品。完整开发记录见 [BUILD_LOG.md](BUILD_LOG.md)。

## 作为 OpenClaw Skill 使用

将此目录放到 `~/.openclaw/skills/tripcut/`，然后对 OpenClaw 说：

> "帮我把这几段视频剪成一个好物分享短视频"

## License

MIT
