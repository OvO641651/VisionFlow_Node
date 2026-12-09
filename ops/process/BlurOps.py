# -*- coding: utf-8 -*-
"""
滤波（处理类算子）—— **一个节点一个文件**。

2026.10.14（批次5 目标1）：原先处理类 6 个节点都挤在 `ops/process/ProcessOps.py`
一个大类文件里；现在每个节点独占一个文件：算法 + 引擎入口 `_run_*` + 日志文案 +
参数校验 + 声明表 `*_SPECS` 都在本文件里（与 `ops/detect/` 下三个检测节点同构）。
公共零件（`to_bgr` / `apply_to_roi` / `odd_kernel`）在 `core/ImageOps.py`。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, odd_kernel

from core.ParamRules import clamp_float, force_odd, read_float, read_int

# ★ M7（2026.12.10）：旧 3 档在前、新 3 档追加在后（第 100 套钉住顺序）
OLD_TYPES = ["均值", "高斯", "中值"]
NEW_TYPES = ["双边", "非局部均值", "导向滤波"]


def _guided_filter(patch, radius, eps):
    """导向滤波（自实现，boxFilter 版；输入即引导图，BGR 逐通道）。

    `q = mean_a · I + mean_b`，其中 `a = cov_II/(var_I + eps)`、`b = mean_I − a·mean_I`。
    """
    src = patch.astype(np.float32)
    out = np.empty_like(src)
    k = 2 * int(radius) + 1
    for c in range(src.shape[2]):
        I = src[..., c]
        mean = cv2.boxFilter(I, -1, (k, k))
        var = cv2.boxFilter(I * I, -1, (k, k)) - mean * mean
        a = var / (var + float(eps))
        b = mean - a * mean
        mean_a = cv2.boxFilter(a, -1, (k, k))
        mean_b = cv2.boxFilter(b, -1, (k, k))
        out[..., c] = mean_a * I + mean_b
    return np.clip(out, 0, 255).astype(np.uint8)


def blur(img, roi, params):
    """滤波：均值 / 高斯 / 中值（旧 3 档）+ 双边 / 非局部均值 / 导向滤波（M7 新增）"""
    blur_type = params.get("blur_type", "高斯")
    ksize = odd_kernel(params.get("blur_ksize", 3), 1, 31)
    sigma = float(params.get("blur_sigma", 0.0))
    d = max(1, min(31, int(params.get("blur_d", 9))))
    sigma_color = float(params.get("blur_sigma_color", 75.0))
    sigma_space = float(params.get("blur_sigma_space", 75.0))
    h = max(1, min(30, int(params.get("blur_h", 10))))
    template = max(3, min(15, int(params.get("blur_template", 7))))
    search = max(3, min(31, int(params.get("blur_search", 21))))
    radius = max(1, min(50, int(params.get("blur_radius", 8))))
    eps = max(0.001, min(0.1, float(params.get("blur_eps", 0.01))))

    def _do(patch):
        if blur_type == "均值":
            return cv2.blur(patch, (ksize, ksize))
        if blur_type == "中值":
            # 中值滤波要求核奇数且 > 1
            return cv2.medianBlur(patch, max(3, ksize))
        if blur_type == "双边":
            return cv2.bilateralFilter(patch, d, sigma_color, sigma_space)
        if blur_type == "非局部均值":
            if patch.ndim == 2:
                return cv2.fastNlMeansDenoising(patch, None, h, template, search)
            return cv2.fastNlMeansDenoisingColored(patch, None, h, h, template, search)
        if blur_type == "导向滤波":
            return _guided_filter(patch, radius, eps)
        return cv2.GaussianBlur(patch, (ksize, ksize), sigma)

    return apply_to_roi(img, roi, _do)


def _run_blur(detector, img, roi, params):
    return blur(img, roi, params), []


def validate_blur(params):
    """滤波：核大小取 [1,31] 内的奇数、高斯标准差夹进 [0,20]

    （批次4 目标4 的规则；实测 cv2 4.13 下核大小偶数 / 0 会直接抛异常）
    """
    fixed, notes = dict(params), []
    fixed["blur_ksize"] = force_odd(
        read_int(fixed, "blur_ksize", 3, "核大小", notes), 1, 31, "核大小", notes)
    fixed["blur_sigma"] = clamp_float(
        read_float(fixed, "blur_sigma", 0.0, "高斯标准差", notes), 0.0, 20.0, "高斯标准差", notes)
    return fixed, notes, []


# 声明表（kind = KIND_PROCESS）
BLUR_SPECS = [
    {
        "name": "滤波",
        "run": _run_blur,
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_blur,
        "param_specs": [
            ("blur_type", "滤波方式", "combo",
             {"options": ["均值", "高斯", "中值", "双边", "非局部均值", "导向滤波"],
              "default": "高斯"}),
            ("blur_ksize", "核大小", "int",
             {"min": 1, "max": 31, "default": 3, "odd": True,
              "visible_when": ("blur_type", OLD_TYPES)}),
            ("blur_sigma", "高斯标准差", "float",
             {"min": 0.0, "max": 20.0, "step": 0.5, "decimals": 2, "default": 0.0,
              "visible_when": ("blur_type", ["高斯"])}),
            ("blur_d", "邻域直径", "int",
             {"min": 1, "max": 31, "default": 9,
              "visible_when": ("blur_type", ["双边"])}),
            ("blur_sigma_color", "颜色 σ", "float",
             {"min": 1.0, "max": 150.0, "step": 1.0, "decimals": 1, "default": 75.0,
              "visible_when": ("blur_type", ["双边"])}),
            ("blur_sigma_space", "空间 σ", "float",
             {"min": 1.0, "max": 150.0, "step": 1.0, "decimals": 1, "default": 75.0,
              "visible_when": ("blur_type", ["双边"])}),
            ("blur_h", "滤波强度", "int",
             {"min": 1, "max": 30, "default": 10,
              "visible_when": ("blur_type", ["非局部均值"])}),
            ("blur_template", "模板窗", "int",
             {"min": 3, "max": 15, "default": 7, "odd": True,
              "visible_when": ("blur_type", ["非局部均值"])}),
            ("blur_search", "搜索窗", "int",
             {"min": 3, "max": 31, "default": 21, "odd": True,
              "visible_when": ("blur_type", ["非局部均值"])}),
            ("blur_radius", "半径", "int",
             {"min": 1, "max": 50, "default": 8,
              "visible_when": ("blur_type", ["导向滤波"])}),
            ("blur_eps", "正则 ε", "float",
             {"min": 0.001, "max": 0.1, "step": 0.001, "decimals": 3, "default": 0.01,
              "visible_when": ("blur_type", ["导向滤波"])}),
        ],
    },
]
