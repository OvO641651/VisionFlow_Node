# -*- coding: utf-8 -*-
"""通道运算（处理类算子）—— **一个节点一个文件**，树里归「颜色处理」。

★ 批次7 目标2-M3（2026.12.11，用户拍板）：**同一张图的 B/G/R 通道之间**做运算，
  输出单通道特征图（灰度内容）。**不是**「两路图像之间」的运算 —— 那是「图像运算」；
  也不是「单通道阈值」—— 那是「二值化」。所以本节点的定位是：
  **用颜色通道之间的关系，把"某种颜色的强弱"变成灰度特征**（如 R−G、归一化差）。

五种运算（a / b 为所选通道的 uint8 值转 float32）：
    · 通道相加：a + b（饱和到 255）
    · 通道相减：a - b（负数截 0）
    · 绝对差：|a - b|
    · 通道比值：((a + 1) / (b + 1)) × k（+1 防除零；k 为比值系数）
    · 归一化差：((a - b) / (a + b + ε) + 1) × 127.5（把 -1~1 映射到 0~255）

与其它节点的边界：
    · 「图像运算」= 两路图像之间（逐像素、多输入）；
    · 「二值化」= 阈值分割；
    · 本节点 = 一张图内部通道之间，**输入必须是彩色图**（灰度图没有 B/G/R 可分）。

★ 只处理 ROI 那一块，ROI 以外保持原样；输出 3 通道同值的灰度内容；绝不就地改传入的 img。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, to_bgr
from core.ParamRules import clamp_float, read_float

CMX_OPS = ["通道相加", "通道相减", "绝对差", "通道比值", "归一化差"]
CMX_CHANNELS = ["B", "G", "R"]
_CMX_IDX = {"B": 0, "G": 1, "R": 2}

COLOR_ERROR = ("输入不是彩色图（是灰度图）：通道运算需要彩色输入（灰度图没有 B/G/R 可分）；"
               "灰度图请直接用「灰度」节点（已跳过）")

_HINT_K = ("cmx_op", ["通道比值"])
_HINT_EPS = ("cmx_op", ["归一化差"])


def _is_color_image(img):
    """是不是「彩色图」：2D / 单通道 / 三通道但**逐像素全灰** ⇒ 都不算彩色。"""
    if img is None:
        return False
    if getattr(img, "ndim", 0) == 2:
        return False
    if img.shape[2] == 1:
        return False
    if img.shape[2] >= 3:
        return not (np.array_equal(img[..., 0], img[..., 1])
                    and np.array_equal(img[..., 1], img[..., 2]))
    return False


def _channel(img, name):
    """取某个通道并转 float32（BGR 顺序：B=0、G=1、R=2）。"""
    return img[..., _CMX_IDX.get(name, 2)].astype(np.float32)


def _combine(a, b, op, k, eps):
    """五种运算的唯一实现（判据与执行共用同一口径）。"""
    if op == "通道相减":
        v = a - b
    elif op == "绝对差":
        v = np.abs(a - b)
    elif op == "通道比值":
        v = (a + 1.0) / (b + 1.0) * float(k)
    elif op == "归一化差":
        v = ((a - b) / (a + b + float(eps)) + 1.0) * 127.5
    else:                                   # 通道相加
        v = a + b
    return np.clip(np.rint(v), 0, 255).astype(np.uint8)


def channel_math(img, roi, params):
    """通道运算：ROI 内按所选运算合成单通道；ROI 外原样。

    :return: (新图, [结果 dict])
    """
    params = params or {}
    op = str(params.get("cmx_op", "通道相加") or "通道相加")
    a_name = str(params.get("cmx_a", "R") or "R")
    b_name = str(params.get("cmx_b", "G") or "G")
    k = float(params.get("cmx_k", 1.0) or 1.0)
    eps = float(params.get("cmx_eps", 1.0) or 1.0)

    def _do(patch):
        bgr = to_bgr(patch)
        out = _combine(_channel(bgr, a_name), _channel(bgr, b_name), op, k, eps)
        return cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)

    if not roi or len(roi) != 4:            # 直接调本函数（不经引擎）时给"整图"
        _h, _w = img.shape[:2]
        roi = (0, 0, _w, _h)
    new_img = apply_to_roi(img, roi, _do)
    return new_img, [{"__note__": "通道运算：{0}".format(_op_text(op, a_name, b_name, k)),
                      "运算": op, "通道A": a_name, "通道B": b_name}]


def _op_text(op, a, b, k):
    """日志/结果文案（短）。"""
    if op == "通道相加":
        return "{0} + {1}".format(a, b)
    if op == "通道相减":
        return "{0} − {1}".format(a, b)
    if op == "绝对差":
        return "|{0} − {1}|".format(a, b)
    if op == "通道比值":
        return "比值 {0}/{1} ×{2:g}".format(a, b, k)
    return "归一化差 ({0}−{1})/({0}+{1})".format(a, b)


def _run_channel_math(detector, img, roi, params):
    """引擎入口：灰度输入 ⇒ 不执行 + 红色日志（要求彩色）。"""
    if not _is_color_image(img):
        return img, [{"__note__": COLOR_ERROR, "__error__": True}]
    return channel_math(img, roi, params)


def _format_channel_math(results):
    info = results[0] if results and isinstance(results[0], dict) else {}
    return str(info.get("__note__") or "通道运算")


def validate_channel_math(params):
    """把 k / ε 夹到 0~10（越界就夹，不拦）；返回三元组（协议要求）。"""
    fixed, notes = dict(params), []
    fixed["cmx_k"] = clamp_float(read_float(fixed, "cmx_k", 1.0, "比值系数", notes),
                                 0.0, 10.0, "比值系数", notes)
    fixed["cmx_eps"] = clamp_float(read_float(fixed, "cmx_eps", 1.0, "归一化 ε", notes),
                                   0.0, 10.0, "归一化 ε", notes)
    return fixed, notes, []


CHANNEL_MATH_SPECS = (
    {
        "name": "通道运算",
        "run": _run_channel_math,
        "format_result": _format_channel_math,
        "validate": validate_channel_math,
        "ui": {"roi": "full"},
        "param_specs": [
            ("cmx_op", "运算类型", "combo",
             {"options": CMX_OPS, "default": "通道相加"}),
            ("cmx_a", "通道 A", "combo",
             {"options": CMX_CHANNELS, "default": "R"}),
            ("cmx_b", "通道 B", "combo",
             {"options": CMX_CHANNELS, "default": "G"}),
            ("cmx_k", "比值系数", "float",
             {"min": 0.0, "max": 10.0, "step": 0.1, "decimals": 2, "default": 1.0,
              "visible_when": _HINT_K}),
            ("cmx_eps", "归一化 ε", "float",
             {"min": 0.0, "max": 10.0, "step": 0.1, "decimals": 2, "default": 1.0,
              "visible_when": _HINT_EPS}),
        ],
    },
)
