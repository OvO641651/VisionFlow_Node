# -*- coding: utf-8 -*-
"""图像叠加（处理类算子，批次7 目标1-M3 第 1 次修改）。

★ 语义：把**输入2（叠加图）**按偏移贴到**输入1（底图）**上，输出尺寸 = 底图尺寸。
    · 普通：`out = 底图·(1-α) + 叠加图·α`（逐通道，四舍五入到 uint8）；
    · 取更亮 / 取更暗：贴入区内 `max / min(底图, 叠加图)`；
    · 叠加图与底图**尺寸不同也可以**（越界部分自然裁掉）。
★ 不做几何配准（那是「图像拼接」的事），也不做掩码混合（本批不做）。

★ 多输入契约：`max_inputs = min_inputs = 2` ⇒ 恰好两路（输入1 底图、输入2 叠加图，
   按连线顺序）；输入1 定输出尺寸。
"""
import cv2
import numpy as np

from core.ImageOps import to_bgr
from core.ParamRules import clamp_float, clamp_int, read_float, read_int

MODE_NORMAL = "普通"
MODE_LIGHT = "取更亮"
MODE_DARK = "取更暗"
MODES = [MODE_NORMAL, MODE_LIGHT, MODE_DARK]

MAX_INPUTS = 2
MIN_INPUTS = 2
OFFSET_LIMIT = 4096


def _size_text(img):
    height, width = img.shape[:2]
    return "%d×%d" % (width, height)


def image_blend(images, params):
    """多输入主体：`run_multi(images, params) -> (out_img, results)`。"""
    images = [to_bgr(im) for im in (images or []) if im is not None]
    if len(images) < MIN_INPUTS:
        return None, [{"__note__": "图像叠加 需要 2 路输入，当前只有 %d 路" % len(images),
                       "__error__": True}]
    base = images[0]
    over = images[1]
    out = base.copy()
    height, width = base.shape[:2]
    over_h, over_w = over.shape[:2]

    dx = clamp_int(read_int(params, "bl_dx", 0, "偏移X", []), -OFFSET_LIMIT, OFFSET_LIMIT, "偏移X", [])
    dy = clamp_int(read_int(params, "bl_dy", 0, "偏移Y", []), -OFFSET_LIMIT, OFFSET_LIMIT, "偏移Y", [])
    alpha = clamp_float(read_float(params, "bl_alpha", 0.5, "透明度", []), 0.0, 1.0, "透明度", [])
    mode = str(params.get("bl_mode") or MODE_NORMAL)

    x0, y0 = max(0, dx), max(0, dy)
    x1, y1 = min(width, dx + over_w), min(height, dy + over_h)
    if x1 <= x0 or y1 <= y0:
        return out, [{"__note__": "叠加图没有落到画布内（偏移 %d, %d），输出=底图" % (dx, dy)}]

    over_region = over[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    base_region = out[y0:y1, x0:x1]
    if mode == MODE_LIGHT:
        out[y0:y1, x0:x1] = np.maximum(base_region, over_region)
    elif mode == MODE_DARK:
        out[y0:y1, x0:x1] = np.minimum(base_region, over_region)
    else:
        out[y0:y1, x0:x1] = cv2.addWeighted(base_region, 1.0 - alpha, over_region, alpha, 0.0)
    return out, [{"__note__": "叠加完成：%d×%d" % (width, height)}]


def _run_single(detector, img, roi, params):
    """单输入兜底（正常不会走到）：原样透传，不假装叠过。"""
    return img, [{"__note__": "图像叠加 需要 2 路输入，当前只有 1 路（已跳过）", "__error__": True}]


def format_blend(results):
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "图像叠加失败")
    return "执行成功（图像已叠加，下游可见）"


def validate_blend(params):
    fixed, notes = dict(params), []
    fixed["bl_alpha"] = clamp_float(
        read_float(fixed, "bl_alpha", 0.5, "透明度", notes), 0.0, 1.0, "透明度", notes)
    fixed["bl_dx"] = clamp_int(read_int(fixed, "bl_dx", 0, "偏移X", notes),
                               -OFFSET_LIMIT, OFFSET_LIMIT, "偏移X", notes)
    fixed["bl_dy"] = clamp_int(read_int(fixed, "bl_dy", 0, "偏移Y", notes),
                               -OFFSET_LIMIT, OFFSET_LIMIT, "偏移Y", notes)
    return fixed, notes, []


BLEND_SPECS = [
    {
        "name": "图像叠加",
        "kind": "process",
        "max_inputs": MAX_INPUTS,
        "min_inputs": MIN_INPUTS,
        "run_multi": image_blend,
        "run": _run_single,
        "ui": {"roi": "none"},
        "format_result": format_blend,
        "validate": validate_blend,
        "param_specs": [
            ("bl_mode", "混合方式", "combo", {"options": MODES, "default": MODE_NORMAL}),
            ("bl_alpha", "透明度", "float",
             {"min": 0.0, "max": 1.0, "default": 0.5, "decimals": 2,
              "visible_when": ("bl_mode", [MODE_NORMAL])}),
            ("bl_dx", "偏移X", "int", {"min": -OFFSET_LIMIT, "max": OFFSET_LIMIT, "default": 0}),
            ("bl_dy", "偏移Y", "int", {"min": -OFFSET_LIMIT, "max": OFFSET_LIMIT, "default": 0}),
        ],
    },
]
