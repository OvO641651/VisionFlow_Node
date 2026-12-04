# -*- coding: utf-8 -*-
"""图像平移（处理类算子，批次7 目标1-M1a）—— 一个节点一个文件。

几何变换家族：算法 + 引擎入口 + 日志文案 + 参数校验 + 声明表 `*_SPECS` 都在本文件里。
公共零件（`to_bgr` / `apply_to_roi`）在 `core/ImageOps.py`；**支持 ROI**：只有 ROI 那一块被变换。
"""
import cv2

from core.ImageOps import apply_to_roi, to_bgr

from core.ParamRules import clamp_int, read_int


# 边界填充：黑 / 白 / 边缘复制 / 镜像（旋转、平移共用）
_BORDER_MODES = {
    "黑": cv2.BORDER_CONSTANT,
    "白": cv2.BORDER_CONSTANT,
    "边缘复制": cv2.BORDER_REPLICATE,
    "镜像": cv2.BORDER_REFLECT,
}


def _border_mode(name):
    """边界填充名 → (cv2 模式, 填充值)。

    ★ 填充值必须给**三通道元组**：3 通道图传单值 255 只会填到 B 通道（变成纯蓝），
      探针实测踩过这个坑（2026.12.3）。
    """
    value = (255, 255, 255) if name == "白" else (0, 0, 0)
    return _BORDER_MODES.get(name, cv2.BORDER_CONSTANT), value


def translate(img, roi, params):
    """图像平移：dx 为正向右、dy 为正向下；移出的部分用边界填充补。"""
    dx = int(params.get("shift_dx", 0))
    dy = int(params.get("shift_dy", 0))
    border, bvalue = _border_mode(params.get("shift_border", "黑"))
    matrix = None

    def _do(patch):
        src = to_bgr(patch)
        h, w = src.shape[:2]
        m = cv2.getRotationMatrix2D((0.0, 0.0), 0.0, 1.0)  # 只是要一个 2x3 矩阵
        m[0, 0], m[0, 1], m[0, 2] = 1.0, 0.0, float(dx)
        m[1, 0], m[1, 1], m[1, 2] = 0.0, 1.0, float(dy)
        return cv2.warpAffine(src, m, (w, h), flags=cv2.INTER_LINEAR,
                              borderMode=border, borderValue=bvalue)

    return apply_to_roi(img, roi, _do)


def _run_translate(detector, img, roi, params):
    return translate(img, roi, params), []


def validate_translate(params):
    """平移：dx / dy 夹进 [-4096, 4096]"""
    fixed, notes = dict(params), []
    fixed["shift_dx"] = clamp_int(read_int(fixed, "shift_dx", 0, "水平位移", notes), -4096, 4096, "水平位移", notes)
    fixed["shift_dy"] = clamp_int(read_int(fixed, "shift_dy", 0, "垂直位移", notes), -4096, 4096, "垂直位移", notes)
    return fixed, notes, []


TRANSLATE_SPECS = [
    {
        "name": "图像平移",
        "run": _run_translate,
        "ui": {"roi": "full"},
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_translate,
        "param_specs": [
            ("shift_dx", "水平位移（正=右）", "int",
             {"min": -4096, "max": 4096, "default": 0}),
            ("shift_dy", "垂直位移（正=下）", "int",
             {"min": -4096, "max": 4096, "default": 0}),
            ("shift_border", "边界填充", "combo",
             {"options": ["黑", "白", "边缘复制", "镜像"], "default": "黑"}),
        ],
    },
]

