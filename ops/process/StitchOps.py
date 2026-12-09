# -*- coding: utf-8 -*-
"""图像拼接（处理类算子，批次7 目标1-M3 第 1 次修改）。

★ 只做**硬拼接**（VM「图片拼接」的硬拼接一档）：多路图像按"方向 + 数目"首尾相接；
   不做模型拼接（标定板 / H1H2⁻¹ / 模型导入导出）、不做单来源逐次喂图
   （首图清空 / 自动清空 / 自动填充 / ROI 列表）—— 这两块用户 2026.12.9 明确本批不做。

★ 多输入契约（M2 已就绪）：`min_inputs=2` / `max_inputs=8` / `run_multi(images, params)`；
   `images` 按**连线顺序**给出；"拼接数目"是**参数**（0 = 自动 = 按实际路数），
   与 `max_inputs`（能力上限，超了拒绝连线）是两件事。

★ 像素语义（与 VM 硬拼接对齐）：
    · 每路先按 `st_crop_x` / `st_crop_y` 从**左右 / 上下各裁掉该百分比**，裁完必须一致；
    · 按方向首尾相接，相邻两张**重叠 `st_overlap` 像素**（X=左右重叠、Y=上下重叠）；
    · 重叠区按融合模式合成：均值 / 最大值 / 最小值 / 接尾（接尾 = 保留已拼的那张，新图只补未拼区域）。
"""
import cv2
import numpy as np

from core.ImageOps import to_bgr
from core.ParamRules import clamp_int, read_int

DIR_X = "X（左右）"
DIR_Y = "Y（上下）"
DIRS = [DIR_X, DIR_Y]

BLEND_MEAN = "均值"
BLEND_MAX = "最大值"
BLEND_MIN = "最小值"
BLEND_KEEP = "接尾"
BLENDS = [BLEND_MEAN, BLEND_MAX, BLEND_MIN, BLEND_KEEP]

MAX_INPUTS = 8        # 输入点最多接 8 路（能力上限）
MIN_INPUTS = 2        # 少于 2 路不执行（节点红 + 日志）
MAX_OVERLAP = 4096
MAX_CROP = 50


def _size_text(img):
    height, width = img.shape[:2]
    return "%d×%d" % (width, height)


def _blend(a, b, mode):
    """两张图的重叠区合成（都裁剪到同一区域，返回 uint8）。"""
    if mode == BLEND_MAX:
        return np.maximum(a, b)
    if mode == BLEND_MIN:
        return np.minimum(a, b)
    if mode == BLEND_KEEP:
        return a
    # 均值：先转 int32 再除，避免 uint8 累加溢出
    return ((a.astype(np.int32) + b.astype(np.int32)) // 2).astype(np.uint8)


def _crop_sides(img, crop_x, crop_y):
    """按百分比从左右 / 上下各裁掉一点（VM「裁剪 X/Y 方向」的口径）。"""
    height, width = img.shape[:2]
    cut_x = int(round(width * crop_x / 100.0))
    cut_y = int(round(height * crop_y / 100.0))
    x0, y0 = cut_x, cut_y
    x1, y1 = width - cut_x, height - cut_y
    if x1 <= x0 or y1 <= y0:
        return None
    return img[y0:y1, x0:x1]


def _stitch_x(images, overlap, blend):
    height = images[0].shape[0]
    width = images[0].shape[1]
    count = len(images)
    total_w = count * width - (count - 1) * overlap
    canvas = np.zeros((height, total_w, 3), dtype=np.uint8)
    x0 = 0
    for index, img in enumerate(images):
        if index == 0 or overlap <= 0:
            canvas[:, x0:x0 + width] = img
        else:
            head = img[:, :overlap]
            merged = _blend(canvas[:, x0:x0 + overlap], head, blend)
            canvas[:, x0:x0 + overlap] = merged
            canvas[:, x0 + overlap:x0 + width] = img[:, overlap:]
        x0 += width - overlap
    return canvas


def _stitch_y(images, overlap, blend):
    height = images[0].shape[0]
    width = images[0].shape[1]
    count = len(images)
    total_h = count * height - (count - 1) * overlap
    canvas = np.zeros((total_h, width, 3), dtype=np.uint8)
    y0 = 0
    for index, img in enumerate(images):
        if index == 0 or overlap <= 0:
            canvas[y0:y0 + height, :] = img
        else:
            head = img[:overlap, :]
            merged = _blend(canvas[y0:y0 + overlap, :], head, blend)
            canvas[y0:y0 + overlap, :] = merged
            canvas[y0 + overlap:y0 + height, :] = img[overlap:, :]
        y0 += height - overlap
    return canvas


def image_stitch(images, params):
    """多输入主体：`run_multi(images, params) -> (out_img, results)`。"""
    images = [to_bgr(im) for im in (images or []) if im is not None]
    if len(images) < MIN_INPUTS:
        return None, [{"__note__": "图像拼接 需要 ≥%d 路输入，当前只有 %d 路" % (
            MIN_INPUTS, len(images)), "__error__": True}]

    want = clamp_int(read_int(params, "st_count", 0, "拼接数目", []), 0, MAX_INPUTS, "拼接数目", [])
    used = len(images) if want == 0 else min(want, MAX_INPUTS)
    if want > 0 and len(images) < want:
        return None, [{"__note__": "图像拼接 需要 %d 路输入，当前只有 %d 路" % (
            want, len(images)), "__error__": True}]
    images = images[:used]

    crop_x = clamp_int(read_int(params, "st_crop_x", 0, "左右裁剪", []), 0, MAX_CROP, "左右裁剪", [])
    crop_y = clamp_int(read_int(params, "st_crop_y", 0, "上下裁剪", []), 0, MAX_CROP, "上下裁剪", [])
    cropped = []
    for img in images:
        fixed = _crop_sides(img, crop_x, crop_y)
        if fixed is None:
            return None, [{"__note__": "裁剪比例过大：%s 裁完没有像素了" % _size_text(img),
                           "__error__": True}]
        cropped.append(fixed)
    first_hw = cropped[0].shape[:2]
    for img in cropped[1:]:
        if img.shape[:2] != first_hw:
            return None, [{"__note__": "各路尺寸不一致：%s 与 %s（可用「图像裁剪 / 缩放」对齐）" % (
                _size_text(cropped[0]), _size_text(img)), "__error__": True}]

    direction = str(params.get("st_dir") or DIR_X)
    blend = str(params.get("st_blend") or BLEND_MEAN)
    overlap = clamp_int(read_int(params, "st_overlap", 0, "重叠像素", []), 0, MAX_OVERLAP, "重叠像素", [])
    short_side = first_hw[1] if direction == DIR_X else first_hw[0]
    if overlap >= short_side:
        return None, [{"__note__": "重叠像素 %d ≥ 单图边长 %d，请调小" % (overlap, short_side),
                       "__error__": True}]

    out = _stitch_y(cropped, overlap, blend) if direction == DIR_Y else _stitch_x(cropped, overlap, blend)
    out_h, out_w = out.shape[:2]
    return out, [{"__note__": "拼接完成：%d 路 → %d×%d" % (len(cropped), out_w, out_h)}]


def _run_single(detector, img, roi, params):
    """单输入兜底（正常不会走到）：原样透传，不假装拼过。"""
    return img, [{"__note__": "图像拼接 需要 ≥2 路输入，当前只有 1 路（已跳过）", "__error__": True}]


def format_stitch(results):
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "图像拼接失败")
    return "执行成功（图像已拼接，下游可见）"


def validate_stitch(params):
    fixed, notes = dict(params), []
    for key, label, low, high, default in (
            ("st_count", "拼接数目", 0, MAX_INPUTS, 0),
            ("st_overlap", "重叠像素", 0, MAX_OVERLAP, 0),
            ("st_crop_x", "左右裁剪", 0, MAX_CROP, 0),
            ("st_crop_y", "上下裁剪", 0, MAX_CROP, 0)):
        fixed[key] = clamp_int(read_int(fixed, key, default, label, notes), low, high, label, notes)
    return fixed, notes, []


STITCH_SPECS = [
    {
        "name": "图像拼接",
        "kind": "process",
        "max_inputs": MAX_INPUTS,
        "min_inputs": MIN_INPUTS,
        "run_multi": image_stitch,
        "run": _run_single,
        "ui": {"roi": "none"},
        "format_result": format_stitch,
        "validate": validate_stitch,
        "param_specs": [
            ("st_dir", "拼接方向", "combo", {"options": DIRS, "default": DIR_X}),
            ("st_count", "拼接数目", "int",
             {"min": 0, "max": MAX_INPUTS, "default": 0}),
            ("st_overlap", "重叠像素", "int", {"min": 0, "max": MAX_OVERLAP, "default": 0}),
            ("st_blend", "融合模式", "combo", {"options": BLENDS, "default": BLEND_MEAN}),
            ("st_crop_x", "左右裁剪(%)", "int", {"min": 0, "max": MAX_CROP, "default": 0}),
            ("st_crop_y", "上下裁剪(%)", "int", {"min": 0, "max": MAX_CROP, "default": 0}),
        ],
    },
]
