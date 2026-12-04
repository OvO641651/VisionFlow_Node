# -*- coding: utf-8 -*-
"""图像镜像（处理类算子，批次7 目标1-M1a）—— 一个节点一个文件。

几何变换家族：算法 + 引擎入口 + 日志文案 + 参数校验 + 声明表 `*_SPECS` 都在本文件里。
公共零件（`to_bgr` / `apply_to_roi`）在 `core/ImageOps.py`；**支持 ROI**：只有 ROI 那一块被变换。
"""
import cv2

from core.ImageOps import apply_to_roi, to_bgr

from core.ParamRules import clamp_int, read_int


def flip(img, roi, params):
    """图像镜像：水平（左右）/ 垂直（上下）/ 双向（旋转 180°）。"""
    direction = params.get("flip_dir", "水平")
    code = {"水平": 1, "垂直": 0, "双向": -1}.get(direction, 1)

    def _do(patch):
        return cv2.flip(to_bgr(patch), code)

    return apply_to_roi(img, roi, _do)


def _run_flip(detector, img, roi, params):
    return flip(img, roi, params), []


FLIP_SPECS = [
    {
        "name": "图像镜像",
        "run": _run_flip,
        "ui": {"roi": "full"},
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "param_specs": [
            ("flip_dir", "方向", "combo",
             {"options": ["水平", "垂直", "双向"], "default": "水平"}),
        ],
    },
]

