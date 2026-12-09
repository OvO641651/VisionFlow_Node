# -*- coding: utf-8 -*-
"""图像归一化（处理类算子）—— **三档一个节点**（批次7 目标1-M5，与海康 VisionMaster 对齐）。

三档（VM 文档）：
  · 直方图均衡化：用累计概率做灰度映射 `S_k = Σ_{j<=k} n_j / n`，直方图被拉开；
  · 直方图归一化：按「左端比例 / 右端比例」定出 LeftPos / RightPos，再
    `scale = (MaxPos-MinPos)/(RightPos-LeftPos)`、`offset = MaxPos - RightPos*scale`，
    `Dst = Src*scale + offset`（把直方图映射到指定灰度区间）；
  · 均值标准差归一化：`scale = SetStd/SrcStd`、`offset = SetMean - scale*SrcMean`，`Dst = Src*scale + offset`。

★ 用户拍板（2026.12.10）：**输入必须是灰度图**（2D 或三通道同值）；输入是彩色（通道不等）时
  **不执行**、节点标红、日志写「输入不是灰度图：请先接一个「灰度」节点」。**不做自动转灰度**。
★ 输出：灰度内容（三通道同值）—— 引擎约定处理类输出必须 3 通道，显示 / 下游都按此消费。
★ ROI：统计与变换都**只在 ROI 内**做，ROI 外逐像素保持原样（"所见即所算"）。
"""
import cv2
import numpy as np

from core.ParamRules import clamp_float, clamp_int, read_float, read_int

TYPE_EQUALIZE = "直方图均衡化"
TYPE_HIST = "直方图归一化"
TYPE_MEANSTD = "均值标准差归一化"
NORMALIZE_TYPES = [TYPE_EQUALIZE, TYPE_HIST, TYPE_MEANSTD]

GRAY_ERROR = "输入不是灰度图：请先接一个「灰度」节点（已跳过）"


def _is_gray(img):
    """是不是"灰度图"：2D / 单通道，或三通道且三个通道完全相同（经「灰度」节点后的形态）。"""
    if img is None:
        return False
    if img.ndim == 2:
        return True
    if img.ndim == 3 and img.shape[2] == 1:
        return True
    if img.ndim == 3 and img.shape[2] == 3:
        return bool(np.array_equal(img[:, :, 0], img[:, :, 1])
                    and np.array_equal(img[:, :, 0], img[:, :, 2]))
    return False


def _to_gray(img):
    """取灰度平面（2D）。"""
    if img.ndim == 3 and img.shape[2] == 1:
        return img[:, :, 0]
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def hist_normalize_gray(region, left, right, lo, hi):
    """直方图归一化：返回 (out_gray, scale, offset, left_pos, right_pos)；非法参数抛 ValueError。"""
    hist = np.bincount(region.ravel(), minlength=256).astype(np.float64)
    total = float(hist.sum())
    if total <= 0:
        raise ValueError("ROI 内没有像素")
    cdf = np.cumsum(hist) / total
    left = float(max(0.0, min(1.0, left)))
    right = float(max(0.0, min(1.0, right)))
    if left + right >= 1.0:
        raise ValueError("左端比例 + 右端比例必须 < 1")
    left_pos = 0 if left <= 0 else int(np.searchsorted(cdf, left))
    right_pos = 255 if right <= 0 else int(np.searchsorted(cdf, 1.0 - right))
    if right_pos <= left_pos:
        raise ValueError("左右端像素级重叠，无法归一化（改成更小的比例）")
    scale = (float(hi) - float(lo)) / float(right_pos - left_pos)
    offset = float(hi) - right_pos * scale
    out = np.clip(region.astype(np.float64) * scale + offset, 0, 255).astype(np.uint8)
    return out, scale, offset, left_pos, right_pos


def meanstd_normalize_gray(region, set_mean, set_std):
    """均值标准差归一化：返回 (out_gray, scale, offset)；纯色图抛 ValueError。"""
    f = region.astype(np.float64)
    m = float(f.mean())
    s = float(f.std())
    if s <= 1e-6:
        raise ValueError("输入是纯色图，标准差为 0，无法归一化")
    scale = float(set_std) / s
    offset = float(set_mean) - scale * m
    out = np.clip(f * scale + offset, 0, 255).astype(np.uint8)
    return out, scale, offset


def normalize(img, roi, params):
    """执行三档之一；返回 (out_img, note_text)。非法输入 / 参数抛 ValueError（由调用方转成红行）。"""
    nm_type = params.get("nm_type", TYPE_EQUALIZE)
    if nm_type not in NORMALIZE_TYPES:
        nm_type = TYPE_EQUALIZE
    x, y, w, h = roi
    if w <= 0 or h <= 0:
        raise ValueError("ROI 内没有像素")
    gray = _to_gray(img)
    region = gray[y:y + h, x:x + w]
    if region.size <= 0:
        raise ValueError("ROI 内没有像素")

    if nm_type == TYPE_EQUALIZE:
        region_out = cv2.equalizeHist(np.ascontiguousarray(region))
        note = "图像归一化：直方图均衡化"
    elif nm_type == TYPE_HIST:
        left = float(params.get("nm_left", 0.01))
        right = float(params.get("nm_right", 0.01))
        lo = int(params.get("nm_min", 0))
        hi = int(params.get("nm_max", 255))
        if lo >= hi:
            raise ValueError("灰度最小值必须小于最大值")
        region_out, scale, offset, lp, rp = hist_normalize_gray(region, left, right, lo, hi)
        note = "图像归一化：直方图归一化 scale={0:.3f} offset={1:.1f}".format(scale, offset)
    else:
        set_mean = float(params.get("nm_set_mean", 128))
        set_std = float(params.get("nm_set_std", 50))
        if set_std <= 0:
            raise ValueError("目标标准差必须 > 0")
        region_out, scale, offset = meanstd_normalize_gray(region, set_mean, set_std)
        note = "图像归一化：均值标准差 目标 {0:.1f}/{1:.1f}".format(set_mean, set_std)

    if img.ndim == 2:
        out = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.ndim == 3 and img.shape[2] == 1:
        out = cv2.cvtColor(img[:, :, 0], cv2.COLOR_GRAY2BGR)
    else:
        out = img.copy()
    out[y:y + h, x:x + w] = cv2.cvtColor(region_out, cv2.COLOR_GRAY2BGR)
    return out, note


def _run_normalize(detector, img, roi, params):
    """引擎入口：彩色输入 / 非法参数 ⇒ 红行；正常 ⇒ 返回结果 + 一行说明。"""
    if not _is_gray(img):
        return img, [{"__note__": GRAY_ERROR, "__error__": True}]
    try:
        out, note = normalize(img, roi, dict(params or {}))
    except ValueError as exc:
        return img, [{"__note__": "图像归一化：" + str(exc), "__error__": True}]
    return out, [{"__note__": note}]


def format_normalize(results):
    """执行日志：有 note / 报错就照实写，否则一句"执行成功"。"""
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "图像归一化失败")
    return "执行成功（图像已归一化，下游可见）"


def validate_normalize(params):
    """参数夹紧（范围与窗口同一张规则表）；非法组合留到执行时标红。"""
    fixed, notes = dict(params), []
    nm_type = fixed.get("nm_type", TYPE_EQUALIZE)
    if nm_type not in NORMALIZE_TYPES:
        fixed["nm_type"] = TYPE_EQUALIZE
        notes.append("归一化类型不认识（{0}），已改用「直方图均衡化」".format(nm_type))
    fixed["nm_left"] = clamp_float(
        read_float(fixed, "nm_left", 0.01, "左端比例", notes), 0.0, 0.5, "左端比例", notes)
    fixed["nm_right"] = clamp_float(
        read_float(fixed, "nm_right", 0.01, "右端比例", notes), 0.0, 0.5, "右端比例", notes)
    fixed["nm_min"] = clamp_int(
        read_int(fixed, "nm_min", 0, "灰度最小值", notes), 0, 255, "灰度最小值", notes)
    fixed["nm_max"] = clamp_int(
        read_int(fixed, "nm_max", 255, "灰度最大值", notes), 0, 255, "灰度最大值", notes)
    fixed["nm_set_mean"] = clamp_float(
        read_float(fixed, "nm_set_mean", 128.0, "目标均值", notes), 0.0, 255.0, "目标均值", notes)
    fixed["nm_set_std"] = clamp_float(
        read_float(fixed, "nm_set_std", 50.0, "目标标准差", notes), 1.0, 128.0, "目标标准差", notes)
    return fixed, notes, []


NORMALIZE_SPECS = [
    {
        "name": "图像归一化",
        "kind": "process",
        # ★ 支持 ROI：统计与变换都只在 ROI 内做，框外原样保留
        "ui": {"roi": "draw"},
        "run": _run_normalize,
        "format_result": format_normalize,
        "validate": validate_normalize,
        "param_specs": [
            ("nm_type", "归一化类型", "combo",
             {"options": NORMALIZE_TYPES, "default": TYPE_EQUALIZE}),
            ("nm_left", "左端比例", "float",
             {"min": 0.0, "max": 0.5, "step": 0.01, "decimals": 2, "default": 0.01,
              "visible_when": ("nm_type", [TYPE_HIST])}),
            ("nm_right", "右端比例", "float",
             {"min": 0.0, "max": 0.5, "step": 0.01, "decimals": 2, "default": 0.01,
              "visible_when": ("nm_type", [TYPE_HIST])}),
            ("nm_min", "灰度最小值", "int",
             {"min": 0, "max": 255, "default": 0,
              "visible_when": ("nm_type", [TYPE_HIST])}),
            ("nm_max", "灰度最大值", "int",
             {"min": 0, "max": 255, "default": 255,
              "visible_when": ("nm_type", [TYPE_HIST])}),
            ("nm_set_mean", "目标均值", "float",
             {"min": 0.0, "max": 255.0, "step": 1.0, "decimals": 1, "default": 128.0,
              "visible_when": ("nm_type", [TYPE_MEANSTD])}),
            ("nm_set_std", "目标标准差", "float",
             {"min": 1.0, "max": 128.0, "step": 1.0, "decimals": 1, "default": 50.0,
              "visible_when": ("nm_type", [TYPE_MEANSTD])}),
        ],
    },
]
