"""
Vlog styles based on reference video analysis + editing best practices.
"""

STYLES = {
    "cinematic": {
        "name": "电影感",
        "output_ratio": "9:16",        # 竖屏输出
        "letterbox": True,              # 横屏素材 letterbox 在竖屏内
        "transition": "cut",            # 硬切为主
        "transition_duration": 0.0,
        "clip_duration_range": (4, 10), # 慢节奏
        "original_volume": 0.05,        # 几乎不保留原声
        "bgm_volume": 0.95,
        "color_filter": "warm_film",    # 暖色胶片感
        "pacing": "fast_start",         # 开头快切→中间放慢
        "fast_cuts": 3,                 # 前 3 个片段用短切（1-2秒）
        "fast_cut_duration": (1, 3),
    },
    "rhythmic": {
        "name": "节奏感",
        "output_ratio": "9:16",
        "letterbox": False,
        "transition": "cut",
        "transition_duration": 0.0,
        "clip_duration_range": (1, 3),  # 2-3秒黄金节奏
        "original_volume": 0.05,
        "bgm_volume": 0.95,
        "color_filter": "vibrant",      # 高饱和高对比
        "pacing": "constant_fast",      # 全程快节奏
        "fast_cuts": 0,
        "fast_cut_duration": (1, 3),
    },
    "diary": {
        "name": "日记感",
        "output_ratio": "9:16",
        "letterbox": False,
        "transition": "cut",
        "transition_duration": 0.0,
        "clip_duration_range": (3, 8),
        "original_volume": 0.3,         # 保留一些环境音
        "bgm_volume": 0.7,
        "color_filter": "soft_warm",    # 柔和暖色
        "pacing": "relaxed",
        "fast_cuts": 0,
        "fast_cut_duration": (2, 4),
    },
    "chill": {
        "name": "治愈系",
        "output_ratio": "9:16",
        "letterbox": True,              # letterbox 增加电影感
        "transition": "fade",
        "transition_duration": 1.0,
        "clip_duration_range": (5, 12),
        "original_volume": 0.2,
        "bgm_volume": 0.8,
        "color_filter": "warm_film",
        "pacing": "slow",
        "fast_cuts": 0,
        "fast_cut_duration": (4, 8),
    },
}

# Color filter LUT definitions (FFmpeg eq/colorbalance filters)
COLOR_FILTERS = {
    "warm_film": (
        "eq=saturation=0.85:contrast=1.05:brightness=0.03,"
        "colorbalance=rs=0.08:gs=0.02:bs=-0.05:rm=0.05:gm=0.02:bm=-0.03,"
        "curves=m='0/0 0.25/0.28 0.5/0.55 0.75/0.78 1/1'"
    ),
    "vibrant": (
        "eq=saturation=1.3:contrast=1.15:brightness=0.02,"
        "unsharp=5:5:0.5"
    ),
    "soft_warm": (
        "eq=saturation=0.9:contrast=1.0:brightness=0.05,"
        "colorbalance=rs=0.05:gs=0.02:bs=-0.03"
    ),
    "none": "",
}
