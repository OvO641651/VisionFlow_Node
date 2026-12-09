# -*- coding: utf-8 -*-
"""
二值化（处理类算子）—— **一个节点一个文件**。

2026.10.14（批次5 目标1）：原先处理类 6 个节点都挤在 `ops/process/ProcessOps.py`
一个大类文件里；现在每个节点独占一个文件：算法 + 引擎入口 `_run_*` + 日志文案 +
参数校验 + 声明表 `*_SPECS` 都在本文件里（与 `ops/detect/` 下三个检测节点同构）。
公共零件（`to_bgr` / `apply_to_roi` / `odd_kernel`）在 `core/ImageOps.py`。

★ 批次7 目标1-M6（2026.12.10，用户拍板）：按 VisionMaster「图像二值化」把
  **阈值方式从 3 档扩到 7 档** —— 原有「固定阈值 / Otsu / 自适应」**一个字没动**，
  只追加：
    · 硬阈值（区间）：low ≤ gray ≤ high ⇒ 前景；**low > high ⇒ 区间外为前景**（VM 反转语义）
    · 均值二值化：diff = gray − boxFilter；按「比较类型 + 阈值偏移量」判定
    · 高斯二值化：diff = gray − GaussianBlur；同上
    · Sauvola：th = m·(1 + k·(std/r − 1))；亮背景 gray>th、暗背景 gray<th ⇒ 前景
  ★ 旧「自适应」= `adaptiveThreshold(MEAN_C)`，与 VM「均值二值化」（原图−均值 的差值判定）
    语义不同，故**保留不改名**，帮助文本里已写明区别。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, to_bgr

from core.ParamRules import (clamp_float, clamp_int, force_odd, read_float,
                             read_int)

BINARY_MODES = ["固定阈值", "Otsu", "自适应", "硬阈值（区间）", "均值", "高斯", "Sauvola"]

# 比较类型 → 判定函数（diff 与 offset 比）
_CMP = {
    "大于等于": lambda diff, off: diff >= off,
    "小于等于": lambda diff, off: diff <= off,
    "等于": lambda diff, off: diff == off,
    "不等于": lambda diff, off: diff != off,
}


def _int_param(params, key, default, low, high, label):
    """读一个 int 参数并夹进 [low, high]（不弹窗、不抛异常）。"""
    notes = []
    value = clamp_int(read_int(params, key, default, label, notes), low, high, label, notes)
    return int(value)


def _float_param(params, key, default, low, high, label):
    notes = []
    value = clamp_float(read_float(params, key, default, label, notes), low, high, label, notes)
    return float(value)


def _odd_param(params, key, default, low, high, label):
    notes = []
    value = force_odd(read_int(params, key, default, label, notes), low, high, label, notes)
    return int(value)


def threshold(img, roi, params):
    """二值化：7 档（固定 / Otsu / 自适应 / 区间 / 均值 / 高斯 / Sauvola）。

    ★ 先转灰度再算，结果补回 3 通道（与改动前一致）。
    """
    mode = params.get("thresh_mode", "固定阈值")
    thresh = _int_param(params, "thresh_value", 127, 0, 255, "阈值")
    maxval = _int_param(params, "thresh_maxval", 255, 0, 255, "最大值")
    invert = params.get("thresh_type", "二值") == "反二值"

    def _finish(mask, gray):
        """把 bool 掩码 → 前景值 maxval / 背景 0；反二值则交换。"""
        if invert:
            mask = ~mask
        return np.where(mask, maxval, 0).astype(np.uint8)

    def _do(patch):
        gray = cv2.cvtColor(to_bgr(patch), cv2.COLOR_BGR2GRAY)
        flag = (cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY)

        if mode == "Otsu":
            # Otsu 自己算阈值，传进去的 thresh 会被忽略
            _used, out = cv2.threshold(gray, 0, maxval, flag | cv2.THRESH_OTSU)
            return out

        if mode == "自适应":
            # 自适应阈值：blockSize 必须是 > 1 的奇数（沿旧硬编码值，零回归）
            return cv2.adaptiveThreshold(gray, maxval, cv2.ADAPTIVE_THRESH_MEAN_C,
                                         flag, 11, 2)

        if mode == "硬阈值（区间）":
            low = _int_param(params, "thresh_low", 80, 0, 255, "低阈值")
            high = _int_param(params, "thresh_high", 180, 0, 255, "高阈值")
            g = gray.astype(np.int32)
            # ★ VM：low < high ⇒ 区间内为前景；low > high ⇒ 区间外为前景
            mask = ((g >= low) & (g <= high)) if low < high else ((g < low) & (g > high))
            return _finish(mask, gray)

        if mode in ("均值", "高斯"):
            box_w = _odd_param(params, "thresh_box_w", 15, 1, 51, "核宽度")
            box_h = _odd_param(params, "thresh_box_h", 15, 1, 51, "核高度")
            if mode == "均值":
                bg = cv2.boxFilter(gray, -1, (box_w, box_h))
            else:
                gk = _odd_param(params, "thresh_gauss_k", 3, 1, 51, "高斯核尺寸")
                sigma = _float_param(params, "thresh_gauss_sigma", 0.0, 0.0, 30.0, "高斯标准差")
                bg = cv2.GaussianBlur(gray, (gk, gk), sigma)
            offset = _int_param(params, "thresh_offset", 0, -255, 255, "阈值偏移量")
            diff = gray.astype(np.int32) - bg.astype(np.int32)
            cmp_name = params.get("thresh_cmp", "大于等于")
            mask = _CMP.get(cmp_name, _CMP["大于等于"])(diff, offset)
            return _finish(mask, gray)

        if mode == "Sauvola":
            k = _float_param(params, "thresh_k", 0.5, 0.0, 10.0, "校正系数")
            r = _float_param(params, "thresh_r", 128.0, 1.0, 128.0, "动态范围")
            box_w = _odd_param(params, "thresh_box_w", 15, 1, 51, "核宽度")
            box_h = _odd_param(params, "thresh_box_h", 15, 1, 51, "核高度")
            gf = gray.astype(np.float32)
            m = cv2.boxFilter(gf, -1, (box_w, box_h))
            m2 = cv2.boxFilter(gf * gf, -1, (box_w, box_h))
            std = np.sqrt(np.maximum(m2 - m * m, 0.0))
            th = m * (1.0 + k * (std / r - 1.0))
            if params.get("thresh_split", "亮背景") == "亮背景":
                mask = gf > th
            else:
                mask = gf < th
            return _finish(mask, gray)

        # 固定阈值（默认档，零回归）
        _used, out = cv2.threshold(gray, thresh, maxval, flag)
        return out

    return apply_to_roi(img, roi, _do)


def _run_threshold(detector, img, roi, params):
    """引擎入口：★ 硬性非法的参数在这里**不执行**并给出红色日志（`__error__`）。"""
    mode = params.get("thresh_mode", "固定阈值")
    if mode == "硬阈值（区间）":
        low = _int_param(params, "thresh_low", 80, 0, 255, "低阈值")
        high = _int_param(params, "thresh_high", 180, 0, 255, "高阈值")
        if low == high:
            return img, [{"__note__": "低阈值不能等于高阈值（区间为空），已跳过本节点",
                          "__error__": True}]
    if mode == "Sauvola":
        # ★ 先看**原始值**再夹紧：r<=0 是硬性非法（夹紧会把它变成 1，错误就被吞掉了）
        r_raw = read_float(params, "thresh_r", 128.0, "动态范围", [])
        if r_raw <= 0:
            return img, [{"__note__": "动态范围必须大于 0，已跳过本节点", "__error__": True}]
    return threshold(img, roi, params), []


def validate_threshold(params):
    """二值化：数值参数夹紧 / 核奇数化（越界时 OpenCV 会静默饱和或 assert，用户看不出来）。"""
    fixed, notes = dict(params), []
    fixed["thresh_value"] = clamp_int(
        read_int(fixed, "thresh_value", 127, "阈值", notes), 0, 255, "阈值", notes)
    fixed["thresh_maxval"] = clamp_int(
        read_int(fixed, "thresh_maxval", 255, "最大值", notes), 0, 255, "最大值", notes)
    fixed["thresh_low"] = clamp_int(
        read_int(fixed, "thresh_low", 80, "低阈值", notes), 0, 255, "低阈值", notes)
    fixed["thresh_high"] = clamp_int(
        read_int(fixed, "thresh_high", 180, "高阈值", notes), 0, 255, "高阈值", notes)
    fixed["thresh_box_w"] = force_odd(
        read_int(fixed, "thresh_box_w", 15, "核宽度", notes), 1, 51, "核宽度", notes)
    fixed["thresh_box_h"] = force_odd(
        read_int(fixed, "thresh_box_h", 15, "核高度", notes), 1, 51, "核高度", notes)
    fixed["thresh_offset"] = clamp_int(
        read_int(fixed, "thresh_offset", 0, "阈值偏移量", notes), -255, 255, "阈值偏移量", notes)
    fixed["thresh_gauss_k"] = force_odd(
        read_int(fixed, "thresh_gauss_k", 3, "高斯核尺寸", notes), 1, 51, "高斯核尺寸", notes)
    fixed["thresh_gauss_sigma"] = clamp_float(
        read_float(fixed, "thresh_gauss_sigma", 0.0, "高斯标准差", notes), 0.0, 30.0,
        "高斯标准差", notes)
    fixed["thresh_k"] = clamp_float(
        read_float(fixed, "thresh_k", 0.5, "校正系数", notes), 0.0, 10.0, "校正系数", notes)
    fixed["thresh_r"] = clamp_int(
        read_int(fixed, "thresh_r", 128, "动态范围", notes), 1, 128, "动态范围", notes)
    return fixed, notes, []


# 声明表（kind = KIND_PROCESS）
THRESHOLD_SPECS = [
    {
        "name": "二值化",
        "run": _run_threshold,
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_threshold,
        "param_specs": [
            ("thresh_mode", "阈值方式", "combo",
             {"options": BINARY_MODES, "default": "固定阈值"}),
            ("thresh_value", "阈值", "int",
             {"min": 0, "max": 255, "default": 127,
              "visible_when": ("thresh_mode", ["固定阈值"])}),
            ("thresh_maxval", "最大值", "int", {"min": 0, "max": 255, "default": 255}),
            ("thresh_type", "类型", "combo",
             {"options": ["二值", "反二值"], "default": "二值"}),
            ("thresh_low", "低阈值", "int",
             {"min": 0, "max": 255, "default": 80,
              "visible_when": ("thresh_mode", ["硬阈值（区间）"])}),
            ("thresh_high", "高阈值", "int",
             {"min": 0, "max": 255, "default": 180,
              "visible_when": ("thresh_mode", ["硬阈值（区间）"])}),
            ("thresh_box_w", "核宽度", "int",
             {"min": 1, "max": 51, "step": 2, "default": 15,
              "visible_when": ("thresh_mode", ["均值", "Sauvola"])}),
            ("thresh_box_h", "核高度", "int",
             {"min": 1, "max": 51, "step": 2, "default": 15,
              "visible_when": ("thresh_mode", ["均值", "Sauvola"])}),
            ("thresh_cmp", "比较类型", "combo",
             {"options": ["大于等于", "小于等于", "等于", "不等于"], "default": "大于等于",
              "visible_when": ("thresh_mode", ["均值", "高斯"])}),
            ("thresh_offset", "阈值偏移量", "int",
             {"min": -255, "max": 255, "default": 0,
              "visible_when": ("thresh_mode", ["均值", "高斯"])}),
            ("thresh_gauss_k", "高斯核尺寸", "int",
             {"min": 1, "max": 51, "step": 2, "default": 3,
              "visible_when": ("thresh_mode", ["高斯"])}),
            ("thresh_gauss_sigma", "高斯标准差", "float",
             {"min": 0, "max": 30, "step": 0.1, "default": 0,
              "visible_when": ("thresh_mode", ["高斯"])}),
            ("thresh_k", "校正系数", "float",
             {"min": 0, "max": 10, "step": 0.1, "default": 0.5,
              "visible_when": ("thresh_mode", ["Sauvola"])}),
            ("thresh_r", "动态范围", "int",
             {"min": 1, "max": 128, "default": 128,
              "visible_when": ("thresh_mode", ["Sauvola"])}),
            ("thresh_split", "分割类型", "combo",
             {"options": ["亮背景", "暗背景"], "default": "亮背景",
              "visible_when": ("thresh_mode", ["Sauvola"])}),
        ],
    },
]
