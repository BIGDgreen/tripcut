"""
Script Writer: Generate a complete video script BEFORE editing.
The script drives the video arrangement, not the other way around.

Flow: 
  1. AI sees all clips → understands what products are available
  2. AI writes a complete script (narration + scene descriptions)
  3. Video editor arranges clips to match the script
"""

import json
import os
from dataclasses import dataclass, field


@dataclass
class ScriptScene:
    """One scene in the script."""
    scene_number: int
    narration: str           # What to say (口播+字幕)
    visual_description: str  # What should be on screen
    clip_hint: str           # Which clip(s) to use (e.g. "IMG_3490 哑铃正面")
    duration_hint: float     # Suggested duration in seconds
    mood: str = ""           # "energetic", "calm", "funny"


@dataclass
class VideoScript:
    """Complete video script."""
    title: str
    hook: str                # Opening line
    scenes: list[ScriptScene] = field(default_factory=list)
    closing: str = ""
    total_duration: float = 0.0
    tone: str = ""           # Overall tone
    bgm_mood: str = ""


def generate_script(
    content_analyses: list,
    user_prompt: str = "",
    target_duration: int = 50,
    global_overview: str = "",
) -> VideoScript:
    """
    AI writes a complete video script based on available clips.
    This happens BEFORE any video editing.
    """
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        return _basic_script(content_analyses, target_duration)

    import anthropic
    client = anthropic.Anthropic(api_key=api_key)

    # Build clip inventory for AI — one line per clip with index
    clip_inventory = []
    for i, c in enumerate(content_analyses):
        clip_inventory.append(
            f"素材{i} ({c.filename}): {c.main_subject} — {c.duration:.1f}秒"
        )

    product_list = list(set(c.main_subject for c in content_analyses if c.main_subject))

    # Extract 1 keyframe per clip for script writer to see
    import base64, subprocess, tempfile
    clip_frames = []
    for c in content_analyses:
        try:
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                subprocess.run([
                    "ffmpeg", "-y", "-ss", "1", "-i", c.path,
                    "-vframes", "1", "-q:v", "5", "-s", "240x135", tmp.name,
                ], capture_output=True, text=True)
                with open(tmp.name, "rb") as f:
                    clip_frames.append(base64.b64encode(f.read()).decode())
                os.unlink(tmp.name)
        except:
            clip_frames.append("")

    prompt = f"""你是一个短视频编导，负责写脚本。

【任务】根据现有素材，写一个完整的视频脚本。脚本写好后，剪辑师会按照你的脚本去编排视频。

{f'【用户需求】{user_prompt}' if user_prompt else ''}

{f'【全局概览】{global_overview}' if global_overview else ''}

【可用素材清单】
{chr(10).join(clip_inventory)}

【目标时长】{target_duration}秒

【核心要求：口播必须是一段连贯的文案】

你要写的不是10句独立的短句，而是一段完整的、像跟朋友聊天一样的口播文案，只不过按画面切换拆成了多句。

❌ 错误示例（每句独立，没有连接）：
"粉色哑铃，颜值超在线"
"牛油果抱枕，超软超萌"
"蓝牙音箱，音质超棒"

✅ 正确示例（像真人在说话，不像 AI）：
"姐妹们！好物清单来了啊"  ← 短 hook，有语气词
"这个粉色哑铃也太好看了吧，一到五公斤随便调"  ← "也太...了吧" 口语感
"然后这个抱枕，我跟你说，摸起来巨软"  ← "我跟你说" 像在聊天
"追剧的时候抱着它，啊那种幸福感"  ← 感叹+省略，很自然
"还有这个音箱，我没想到音质居然这么好"  ← "没想到...居然" 惊喜感
"冲就完了，链接评论区见"  ← 简短有力

❌ AI 感太重的文案（避免！）：
"这款产品颜值超高" ← 像广告文案，不像人话
"幸福感直接拉满" ← 用太多次就变 AI 味了
"XX真的绝了" ← 抖音2023年的套话，现在听着假
"让我的生活更美好" ← 太空洞

关键技巧（降低 AI 感）：
- 加语气词："啊""吧""嘛""呢""哈哈"（每2-3句加一个，不要每句都加）
- 用不完整的句子："就那种...你懂的""怎么说呢"
- 有自己的小癖好："我跟你说""你们猜怎么着""不是我说"
- 用具体感受代替形容词：不说"超好用"，说"用了一个月了根本停不下来"
- 偶尔自嘲/吐槽："买的时候还犹豫了，现在后悔没早买"

【具体要求】
1. **先构思一段完整的文案**（像小红书口播一样），然后再拆成每段的 narration
2. **为每一段素材都写一句口播** — 有多少段素材就写多少个 scene，一个都不能漏
3. **主动编排最佳播放顺序** — 不要按素材编号顺序！思考怎样排列能让观众从头看到尾不划走
4. **句与句之间要有过渡**："首先/然后/再来看/还有/对了/最后"
5. 相同产品的多段素材写不同侧重（外观/功能/使用感受），第二段可以是补充说明
6. **口播字数必须匹配素材时长**（这是最重要的规则之一！）：
   - 语速约每秒 4 个字
   - 每句口播的字数 ≤ 对应素材时长 × 3.5（留余量）
   - 例：素材时长 3 秒 → 口播最多 10 个字；5 秒 → 最多 17 个字
   - 如果素材很短（<3秒），口播就写短一点，6-8 个字足够
   - 绝对不要给短素材写长文案！宁可少说也不要超时
7. **开头第一句必须点明主题**，但要短！≤12个字。比如"姐妹们！居家好物来了"，不要写长句
8. 结尾有行动号召（点赞收藏/评论区见）
9. clip_hint 规则：每个 scene 写"素材X"（如"素材5"），一个 scene 对应一个素材
10. **不要用开场卡/标题卡！** 抖音爆款视频开头 = 直接上最吸引人的产品画面 + 短 hook 口播。第一帧就要有产品，不要模糊背景+大段文字
11. 所有产品必须覆盖：{', '.join(product_list)}

返回 JSON：
{{
    "title": "视频标题",
    "tone": "整体基调",
    "bgm_mood": "建议BGM风格",
    "hook": "开头第一句话",
    "scenes": [
        {{
            "scene_number": 1,
            "narration": "口播文案（同时是字幕，字数≤素材时长×3.5）",
            "visual_description": "画面应该展示什么",
            "clip_hint": "建议用素材X（产品名）",
            "duration_hint": 3.0,
            "mood": "energetic"
        }}
    ],
    "closing": "结尾语",
    "total_duration": {target_duration}
}}"""

    # Step 1: 豆包 vision identifies what's in each clip
    # Step 2: DeepSeek writes the script (better Chinese copywriting)
    ark_key = os.getenv("ARK_API_KEY", "")
    ark_model = os.getenv("ARK_MODEL", "")
    deepseek_key = os.getenv("DEEPSEEK_API_KEY", "")

    # --- Step 1: Doubao vision → identify products ---
    if ark_key and ark_model and any(clip_frames):
        from openai import OpenAI
        ark_client = OpenAI(api_key=ark_key, base_url="https://ark.cn-beijing.volces.com/api/v3")

        vision_parts = [{"type": "text", "text": f"""看这些截图，告诉我每个素材里的产品是什么。
用户说内容包括：{user_prompt}

返回 JSON：
{{"clips": [{{"index": 0, "product": "具体产品名", "description": "简短描述画面内容"}}]}}
"""}]
        for i, frame_b64 in enumerate(clip_frames):
            if frame_b64:
                vision_parts.append({"type": "text", "text": f"素材{i}："})
                vision_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{frame_b64}"},
                })

        try:
            vision_resp = ark_client.chat.completions.create(
                model=ark_model,
                messages=[
                    {"role": "system", "content": "你是产品识别专家。只返回 JSON。"},
                    {"role": "user", "content": vision_parts},
                ],
                temperature=0.3,
            )
            vision_text = vision_resp.choices[0].message.content
            vision_result = _parse_json(vision_text)
            
            # Handle case where Doubao returns a list instead of {"clips": [...]}
            if isinstance(vision_result, list):
                vision_result = {"clips": vision_result}
            
            # Update clip inventory with vision results
            if vision_result.get("clips"):
                clip_inventory = []
                for vc in vision_result["clips"]:
                    idx = vc["index"]
                    product = vc.get("product", "未知")
                    desc = vc.get("description", "")
                    dur = content_analyses[idx].duration if idx < len(content_analyses) else 0
                    clip_inventory.append(f"素材{idx}: {product} — {desc} ({dur:.1f}秒)")
                
                # Rebuild prompt with accurate product info
                prompt = prompt.replace(
                    chr(10).join(f"素材{i} ({c.filename}): {c.main_subject} — {c.duration:.1f}秒" for i, c in enumerate(content_analyses)),
                    chr(10).join(clip_inventory),
                )
                print(f"  [Vision] 豆包识别完成: {len(vision_result['clips'])} 段")
                for vc in vision_result["clips"]:
                    print(f"    素材{vc['index']}: {vc.get('product','')} — {vc.get('description','')}")
        except Exception as e:
            print(f"  [Vision] 豆包识别失败: {e}")

    # --- Step 2: DeepSeek writes the script (best Chinese copywriting) ---
    if deepseek_key:
        from openai import OpenAI
        ds_client = OpenAI(api_key=deepseek_key, base_url="https://api.deepseek.com")
        
        response = ds_client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "你是一个 25 岁的小红书博主，说话自然随意，像在跟闺蜜视频聊天。你会用语气词（啊、吧、嘛），会自嘲，会用不完整的句子。绝对不要写得像广告文案或AI生成的。只返回 JSON，不要其他文字。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            response_format={"type": "json_object"},
        )
        response_text = response.choices[0].message.content
        print(f"  [Script] DeepSeek 写脚本完成")

    elif ark_key and ark_model:
        # Fallback: Doubao writes script too
        from openai import OpenAI
        ark_client = OpenAI(api_key=ark_key, base_url="https://ark.cn-beijing.volces.com/api/v3")
        response = ark_client.chat.completions.create(
            model=ark_model,
            messages=[
                {"role": "system", "content": "你是一个专业的短视频编导。只返回 JSON，不要其他文字。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
        )
        response_text = response.choices[0].message.content
        print(f"  [Script] Using Doubao fallback")

    else:
        # Fallback to Claude with multimodal
        content_blocks = [{"type": "text", "text": prompt}]
        for i, frame_b64 in enumerate(clip_frames):
            if frame_b64:
                content_blocks.append({"type": "text", "text": f"\n素材{i} 截图："})
                content_blocks.append({
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": frame_b64},
                })

        resp = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            messages=[{"role": "user", "content": content_blocks}],
        )
        response_text = resp.content[0].text

    result = _parse_json(response_text)

    scenes = []
    for s in result.get("scenes", []):
        scenes.append(ScriptScene(
            scene_number=s.get("scene_number", 0),
            narration=s.get("narration", ""),
            visual_description=s.get("visual_description", ""),
            clip_hint=s.get("clip_hint", ""),
            duration_hint=float(s.get("duration_hint", 3.0)),
            mood=s.get("mood", ""),
        ))

    script = VideoScript(
        title=result.get("title", ""),
        hook=result.get("hook", ""),
        scenes=scenes,
        closing=result.get("closing", ""),
        total_duration=sum(s.duration_hint for s in scenes),
        tone=result.get("tone", ""),
        bgm_mood=result.get("bgm_mood", ""),
    )

    return script


def print_script(script: VideoScript):
    """Pretty print the script."""
    print(f"\n{'='*50}")
    print(f"📝 VIDEO SCRIPT: {script.title}")
    print(f"   Tone: {script.tone} | BGM: {script.bgm_mood}")
    print(f"   Total: {script.total_duration:.0f}s | {len(script.scenes)} scenes")
    print(f"{'='*50}")
    for s in script.scenes:
        print(f"  Scene {s.scene_number} ({s.duration_hint:.0f}s) [{s.mood}]")
        print(f"    🎙️ \"{s.narration}\"")
        print(f"    📹 {s.visual_description}")
        print(f"    🎯 {s.clip_hint}")
    print(f"  Closing: \"{script.closing}\"")
    print(f"{'='*50}\n")


def _basic_script(content_analyses, target_duration):
    """Fallback without AI."""
    scenes = []
    for i, c in enumerate(content_analyses):
        scenes.append(ScriptScene(
            scene_number=i+1,
            narration=c.main_subject,
            visual_description=c.main_subject,
            clip_hint=f"素材{i}",
            duration_hint=min(c.duration, 4.0),
        ))
    return VideoScript(title="好物分享", scenes=scenes, total_duration=target_duration)


def _parse_json(text):
    import re
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except:
            pass
    return {}
