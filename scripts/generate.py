#!/usr/bin/env python3
"""
TripCut CLI — Generate a product promo video from multiple clips.

Usage:
  python generate.py --videos v1.mp4 v2.mp4 v3.mp4 --description "好物分享" --output out.mp4
"""

import argparse
import json
import os
import sys
import time
import requests

API_BASE = os.getenv("TRIPCUT_API", "http://localhost:8000")


def main():
    parser = argparse.ArgumentParser(description="TripCut: AI 自动剪辑")
    parser.add_argument("--videos", nargs="+", required=True, help="素材视频文件路径")
    parser.add_argument("--description", default="产品好物分享", help="内容描述")
    parser.add_argument("--output", default="output.mp4", help="输出文件路径")
    parser.add_argument("--duration", type=int, default=50, help="目标时长（秒）")
    parser.add_argument("--api", default=API_BASE, help="后端 API 地址")
    args = parser.parse_args()

    api = args.api
    start = time.time()

    # 1. Create project
    print("📁 Creating project...")
    res = requests.post(f"{api}/api/projects", json={
        "style": "cinematic",
        "target_duration": args.duration,
    })
    pid = res.json()["project_id"]

    # 2. Upload clips
    print(f"📤 Uploading {len(args.videos)} clips...")
    for f in args.videos:
        if not os.path.exists(f):
            print(f"  ❌ File not found: {f}")
            sys.exit(1)
        with open(f, "rb") as fh:
            requests.post(f"{api}/api/projects/{pid}/clips", files={"file": fh})
        print(f"  ✅ {os.path.basename(f)}")

    # 3. Analyze
    print("🧠 AI analyzing + generating script...")
    res = requests.post(f"{api}/api/projects/{pid}/analyze", json={
        "description": args.description,
    }, timeout=300)
    data = res.json()
    script = data.get("script", [])
    print(f"  Title: {data.get('title')}")
    for s in script:
        print(f"  [{s['clip_index']}] {s['narration']}")

    # 4. Generate
    print("🎬 Generating video...")
    clips = [{"clip_index": s["clip_index"], "narration": s["narration"], "selected": True} for s in script]
    res = requests.post(f"{api}/api/projects/{pid}/generate", json={"clips": clips}, timeout=600)

    # 5. Download
    print("📥 Downloading...")
    res = requests.get(f"{api}/api/projects/{pid}/download")
    with open(args.output, "wb") as f:
        f.write(res.content)

    elapsed = time.time() - start
    size_mb = os.path.getsize(args.output) / 1024 / 1024
    print(f"\n✅ Done! {args.output} ({size_mb:.1f}MB, {elapsed:.0f}s)")


if __name__ == "__main__":
    main()
