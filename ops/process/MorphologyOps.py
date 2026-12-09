# -*- coding: utf-8 -*-
"""
形态学（处理类算子）—— **一个节点一个文件**。

2026.10.14（批次5 目标1）：原先处理类 6 个节点都挤在 `ops/process/ProcessOps.py`
一个大类文件里；现在每个节点独占一个文件：算法 + 引擎入口 `_run_*` + 日志文案 +
参数校验 + 声明表 `*_SPECS` 都在本文件里（与 `ops/detect/` 下三个检测节点同构）。
公共零件（`to_bgr` / `apply_to_roi` / `odd_kernel`）在 `core/ImageOps.py`。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, odd_kernel, to_bgr

from core.ParamRules import clamp_int, force_odd, read_int

# ★ M7（2026.12.10）：旧 7 档在前、新 4 档追加在后 —— 下拉顺序被第 100 套判据钉住
KERNEL_OPS = ["腐蚀", "膨胀", "开运算", "闭运算", "梯度", "顶帽", "黑帽", "开-闭", "闭-开"]
NEW_OPS = ["骨架", "开-闭", "闭-开", "击中击不中"]
# 不需要「核形状 / 核大小 / 迭代次数」的档（窗口里隐藏这三个参数）
NO_KERNEL_OPS = ["骨架", "击中击不中"]


def _hitmiss_kernel():
    """击中击不中的 3×3 十字核：中心 = 前景、四邻 = 背景、四角 = 不关心。

    ★ 实测（OpenCV 4.13）：`MORPH_HITMISS` 的核必须是 **uint8**，且 **1 = 要命中前景、
      255 = 要命中背景**、0 = 不关心；用 int8 的 −1 会被当成"不关心"（实测全黑）。
    """
    kernel = np.zeros((3, 3), np.uint8)
    kernel[1, 1] = 1
    kernel[0, 1] = kernel[2, 1] = kernel[1, 0] = kernel[1, 2] = 255
    return kernel


def _zhang_suen(binary):
    """Zhang-Suen 细化（OpenCV core 没有 ximgproc.thinning ⇒ 自实现）。

    :param binary: 0/1 的 uint8 二值图（1 = 前景）
    :return: 细化后的 0/1 图（单像素宽骨架）
    """
    img = (binary > 0).astype(np.uint8)
    while True:
        changed = False
        for step in (0, 1):
            p = np.pad(img, 1, mode="constant")
            p2, p3, p4 = p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:]
            p5, p6, p7 = p[2:, 2:], p[2:, 1:-1], p[2:, :-2]
            p8, p9 = p[1:-1, :-2], p[:-2, :-2]
            n = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            s = (((p2 == 0) & (p3 == 1)).astype(np.uint8)
                 + ((p3 == 0) & (p4 == 1)).astype(np.uint8)
                 + ((p4 == 0) & (p5 == 1)).astype(np.uint8)
                 + ((p5 == 0) & (p6 == 1)).astype(np.uint8)
                 + ((p6 == 0) & (p7 == 1)).astype(np.uint8)
                 + ((p7 == 0) & (p8 == 1)).astype(np.uint8)
                 + ((p8 == 0) & (p9 == 1)).astype(np.uint8)
                 + ((p9 == 0) & (p2 == 1)).astype(np.uint8))
            if step == 0:
                cond = ((img == 1) & (n >= 2) & (n <= 6) & (s == 1)
                        & ((p2 * p4 * p6) == 0) & ((p4 * p6 * p8) == 0))
            else:
                cond = ((img == 1) & (n >= 2) & (n <= 6) & (s == 1)
                        & ((p2 * p4 * p8) == 0) & ((p2 * p6 * p8) == 0))
            if cond.any():
                img = img.copy()
                img[cond] = 0
                changed = True
        if not changed:
            return img


def morphology(img, roi, params):
    """形态学：腐蚀 / 膨胀 / 开运算 / 闭运算 / 梯度 / 顶帽 / 黑帽

    OpenCV 里这七个是同一个 API（cv2.morphologyEx）的不同模式，参数完全一样
    （核形状 + 核大小 + 迭代次数），只有 op 不同，所以共用一个节点、一张参数表。
    """
    op_name = params.get("morph_op", "腐蚀")
    shape_name = params.get("morph_shape", "矩形")
    ksize = odd_kernel(params.get("morph_ksize", 3), 1, 31)
    iterations = max(1, min(10, int(params.get("morph_iterations", 1))))
    shape = {"矩形": cv2.MORPH_RECT,
             "椭圆": cv2.MORPH_ELLIPSE,
             "十字": cv2.MORPH_CROSS}.get(shape_name, cv2.MORPH_RECT)
    op = {"腐蚀": cv2.MORPH_ERODE,
          "膨胀": cv2.MORPH_DILATE,
          "开运算": cv2.MORPH_OPEN,
          "闭运算": cv2.MORPH_CLOSE,
          "梯度": cv2.MORPH_GRADIENT,       # 膨胀 - 腐蚀，勾出轮廓
          "顶帽": cv2.MORPH_TOPHAT,         # 原图 - 开运算，挑出比周围亮的细节
          "黑帽": cv2.MORPH_BLACKHAT}.get(op_name, cv2.MORPH_ERODE)  # 闭运算 - 原图

    def _do(patch):
        kernel = cv2.getStructuringElement(shape, (ksize, ksize))
        bgr = to_bgr(patch)
        if op_name == "骨架":
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            skel = (_zhang_suen((gray > 0).astype(np.uint8)) * 255).astype(np.uint8)
            return cv2.cvtColor(skel, cv2.COLOR_GRAY2BGR)
        if op_name == "击中击不中":
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            binary = np.where(gray > 0, 255, 0).astype(np.uint8)
            hit = cv2.morphologyEx(binary, cv2.MORPH_HITMISS, _hitmiss_kernel())
            return cv2.cvtColor(hit, cv2.COLOR_GRAY2BGR)
        if op_name == "开-闭":
            tmp = cv2.morphologyEx(bgr, cv2.MORPH_OPEN, kernel, iterations=iterations)
            return cv2.morphologyEx(tmp, cv2.MORPH_CLOSE, kernel, iterations=iterations)
        if op_name == "闭-开":
            tmp = cv2.morphologyEx(bgr, cv2.MORPH_CLOSE, kernel, iterations=iterations)
            return cv2.morphologyEx(tmp, cv2.MORPH_OPEN, kernel, iterations=iterations)
        return cv2.morphologyEx(bgr, op, kernel, iterations=iterations)

    return apply_to_roi(img, roi, _do)


def _run_morphology(detector, img, roi, params):
    return morphology(img, roi, params), []


def validate_morphology(params):
    """形态学：核大小取 [1,31] 内的奇数、迭代次数夹进 [1,10]"""
    fixed, notes = dict(params), []
    fixed["morph_ksize"] = force_odd(
        read_int(fixed, "morph_ksize", 3, "核大小", notes), 1, 31, "核大小", notes)
    fixed["morph_iterations"] = clamp_int(
        read_int(fixed, "morph_iterations", 1, "迭代次数", notes), 1, 10, "迭代次数", notes)
    return fixed, notes, []


# 声明表（kind = KIND_PROCESS）
MORPHOLOGY_SPECS = [
    {
        "name": "形态学",
        "run": _run_morphology,
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_morphology,
        "param_specs": [
            ("morph_op", "运算", "combo",
             {"options": ["腐蚀", "膨胀", "开运算", "闭运算", "梯度", "顶帽", "黑帽",
                          "骨架", "开-闭", "闭-开", "击中击不中"],
              "default": "腐蚀"}),
            ("morph_shape", "核形状", "combo",
             {"options": ["矩形", "椭圆", "十字"], "default": "矩形",
              "visible_when": ("morph_op", KERNEL_OPS)}),
            ("morph_ksize", "核大小", "int",
             {"min": 1, "max": 31, "default": 3, "odd": True,
              "visible_when": ("morph_op", KERNEL_OPS)}),
            ("morph_iterations", "迭代次数", "int",
             {"min": 1, "max": 10, "default": 1,
              "visible_when": ("morph_op", KERNEL_OPS)}),
        ],
    },
]
