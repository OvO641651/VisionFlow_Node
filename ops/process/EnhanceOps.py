# -*- coding: utf-8 -*-
"""图像增强（处理类算子）—— **四档一个节点**（批次7 目标1-M4，与海康 VisionMaster 对齐）。

四档（VM 文档）：
  · 锐化：`d = 像素 - 邻域均值`，按强度放大后加回原图（强度 0 = 不处理）；
  · 对比度：像素围绕均值的波动放大（系数 100 = 不调节，>100 增强，<100 降低）；
  · Gamma：归一化到 0~1 做伽马映射再反归一化（1 = 不调节，<1 暗部提亮，>1 暗部压暗）；
  · 亮度校正：`dst = src * 增益/100 + 补偿`（★ 增益 100 + 补偿 0 = 原样）。

★ 与 VM 的一处**语义差别（有意为之）**：VM 文档写"亮度校正增益默认 0、范围 0~100"，但按它自己
  给的公式 `dst = src*gain + offset`，`gain = 0` 会得到**全黑图**。这里改成**百分比语义**：
  `增益(%) 0~200、默认 100（=原样）`，避免用户一打开就看到黑屏；帮助文本里写明这点。
★ 公共零件 `to_bgr` / `apply_to_roi` / `odd_kernel` 在 `core/ImageOps.py`。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, odd_kernel
from core.ParamRules import clamp_float, clamp_int, force_odd, read_float, read_int

TYPE_SHARPEN = "锐化"
TYPE_CONTRAST = "对比度"
TYPE_GAMMA = "Gamma"
TYPE_BRIGHT = "亮度校正"
ENHANCE_TYPES = [TYPE_SHARPEN, TYPE_CONTRAST, TYPE_GAMMA, TYPE_BRIGHT]


def _do_sharpen(patch, strength, kernel):
    """锐化：差值放大后加回（强度 0 ⇒ 原样返回）。"""
    if strength <= 0:
        return patch
    f = patch.astype(np.float32)
    blur = cv2.blur(f, (kernel, kernel))
    out = f + (f - blur) * (strength / 100.0)
    return np.clip(out, 0, 255).astype(np.uint8)


def _do_contrast(patch, coef):
    """对比度：`(src - 均值) * 系数/100 + 均值`（100 ⇒ 原样）。"""
    f = patch.astype(np.float32)
    mean = float(f.mean())
    out = (f - mean) * (coef / 100.0) + mean
    return np.clip(out, 0, 255).astype(np.uint8)


def _do_gamma(patch, gamma):
    """Gamma：LUT 映射（1.0 ⇒ 原样；<1 提亮暗部；>1 压暗暗部）。"""
    g = max(float(gamma), 0.01)
    x = np.arange(256, dtype=np.float64) / 255.0
    lut = np.clip((x ** g) * 255.0, 0, 255).astype(np.uint8)
    return cv2.LUT(patch, lut)


def _do_bright(patch, gain, offset):
    """亮度校正：线性 `src * 增益/100 + 补偿`（100/0 ⇒ 原样）。"""
    f = patch.astype(np.float32) * (gain / 100.0) + float(offset)
    return np.clip(f, 0, 255).astype(np.uint8)


def enhance(img, roi, params):
    """按「增强类型」分派；四档都只在 ROI 内生效（框外原样保留）。"""
    en_type = params.get("en_type", TYPE_CONTRAST)
    if en_type not in ENHANCE_TYPES:
        en_type = TYPE_CONTRAST

    notes = []
    strength = clamp_int(read_int(params, "en_strength", 100, "锐化强度", notes),
                         0, 100, "锐化强度", notes)
    kernel = odd_kernel(params.get("en_kernel", 3), 1, 51)
    contrast = clamp_int(read_int(params, "en_contrast", 100, "对比度系数", notes),
                         0, 300, "对比度系数", notes)
    gamma = clamp_float(read_float(params, "en_gamma", 1.0, "Gamma", notes),
                        0.01, 4.0, "Gamma", notes)
    gain = clamp_int(read_int(params, "en_gain", 100, "增益", notes),
                     0, 200, "增益", notes)
    offset = clamp_int(read_int(params, "en_offset", 0, "补偿", notes),
                       -255, 255, "补偿", notes)

    def _do(patch):
        if en_type == TYPE_SHARPEN:
            return _do_sharpen(patch, strength, kernel)
        if en_type == TYPE_GAMMA:
            return _do_gamma(patch, gamma)
        if en_type == TYPE_BRIGHT:
            return _do_bright(patch, gain, offset)
        return _do_contrast(patch, contrast)

    return apply_to_roi(img, roi, _do)


def _run_enhance(detector, img, roi, params):
    out = enhance(img, roi, params)
    en_type = params.get("en_type", TYPE_CONTRAST)
    if en_type == TYPE_SHARPEN:
        text = "图像增强：锐化 强度 {0} · 核 {1}".format(
            int(params.get("en_strength", 100) or 0),
            odd_kernel(params.get("en_kernel", 3), 1, 51))
    elif en_type == TYPE_GAMMA:
        text = "图像增强：Gamma {0:g}".format(float(params.get("en_gamma", 1.0) or 0))
    elif en_type == TYPE_BRIGHT:
        text = "图像增强：亮度校正 增益 {0}% · 补偿 {1}".format(
            int(params.get("en_gain", 100) or 0), int(params.get("en_offset", 0) or 0))
    else:
        text = "图像增强：对比度 系数 {0}".format(int(params.get("en_contrast", 100) or 0))
    return out, [{"__note__": text}]


def format_enhance(results):
    """执行日志：有 note / 报错就照实写，否则一句"执行成功"。"""
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "图像增强失败")
    return "执行成功（图像已增强，下游可见）"


def validate_enhance(params):
    """四档参数各自夹进范围；锐化核强制奇数（与窗口侧同一张规则表）。"""
    fixed, notes = dict(params), []
    en_type = fixed.get("en_type", TYPE_CONTRAST)
    if en_type not in ENHANCE_TYPES:
        fixed["en_type"] = TYPE_CONTRAST
        notes.append("增强类型不认识（{0}），已改用「对比度」".format(en_type))
    fixed["en_strength"] = clamp_int(
        read_int(fixed, "en_strength", 100, "锐化强度", notes), 0, 100, "锐化强度", notes)
    fixed["en_kernel"] = force_odd(
        read_int(fixed, "en_kernel", 3, "锐化核大小", notes), 1, 51, "锐化核大小", notes)
    fixed["en_contrast"] = clamp_int(
        read_int(fixed, "en_contrast", 100, "对比度系数", notes), 0, 300, "对比度系数", notes)
    fixed["en_gamma"] = clamp_float(
        read_float(fixed, "en_gamma", 1.0, "Gamma", notes), 0.01, 4.0, "Gamma", notes)
    fixed["en_gain"] = clamp_int(
        read_int(fixed, "en_gain", 100, "增益", notes), 0, 200, "增益", notes)
    fixed["en_offset"] = clamp_int(
        read_int(fixed, "en_offset", 0, "补偿", notes), -255, 255, "补偿", notes)
    return fixed, notes, []


ENHANCE_SPECS = [
    {
        "name": "图像增强",
        "kind": "process",
        # ★ 支持 ROI：四档都是逐像素运算，ROI 内与全图等价、框外原样保留
        "ui": {"roi": "full"},
        "run": _run_enhance,
        "format_result": format_enhance,
        "validate": validate_enhance,
        "param_specs": [
            ("en_type", "增强类型", "combo",
             {"options": ENHANCE_TYPES, "default": TYPE_CONTRAST}),
            ("en_strength", "锐化强度", "int",
             {"min": 0, "max": 100, "default": 100,
              "visible_when": ("en_type", [TYPE_SHARPEN])}),
            ("en_kernel", "锐化核大小", "int",
             {"min": 1, "max": 51, "default": 3, "odd": True,
              "visible_when": ("en_type", [TYPE_SHARPEN])}),
            ("en_contrast", "对比度系数", "int",
             {"min": 0, "max": 300, "default": 100,
              "visible_when": ("en_type", [TYPE_CONTRAST])}),
            ("en_gamma", "Gamma", "float",
             {"min": 0.0, "max": 4.0, "step": 0.1, "decimals": 2, "default": 1.0,
              "visible_when": ("en_type", [TYPE_GAMMA])}),
            ("en_gain", "亮度增益(%)", "int",
             {"min": 0, "max": 200, "default": 100,
              "visible_when": ("en_type", [TYPE_BRIGHT])}),
            ("en_offset", "亮度补偿", "int",
             {"min": -255, "max": 255, "default": 0,
              "visible_when": ("en_type", [TYPE_BRIGHT])}),
        ],
    },
]
