# -*- coding: utf-8 -*-
"""图像运算（处理类算子，批次7 目标1-M2）—— **多输入节点的第一个消费者**。

★ 本节点既是功能、也是「多输入端口机制」的**验收案例**：
    · `max_inputs = 2`  ⇒ 输入点允许接两条线（`main.py::_add_edge_to_page` 按它放行）；
    · `min_inputs = 2`  ⇒ 只接 1 路时**不执行 + 节点红 + 日志说明**（引擎统一报）；
    · `run_multi(images, params)` ⇒ 两路图像直接到手，
      **20 个老算子的 `run(detector, img, roi, params)` 签名一个字都没改**。

★ 与海康 VisionMaster「图像运算」对齐（用户 2026.12.5 给的官方参数表）：
    · 运算类型 9 种 + 「加权混合」（权重 k1 / k2 + 补偿 C）；
    · 两路图像**必须同分辨率**（VM 原文：图片大小不一致会导致模块运行失败）⇒ 这里明确报错；
    · **只支持全图运算**（VM 原文）⇒ `ui["roi"] = "none"`，本节点不做 ROI。

★ 饱和语义（VM 表 3）：加法超过 255 取 255、减法小于 0 取 0 —— 用 `cv2.add` / `cv2.subtract`
  这类**自带饱和**的函数，**不要**用 numpy 的 `+` / `-`（uint8 会回绕：255+1 = 0）。
"""
import cv2
import numpy as np

from core.ImageOps import to_bgr
from core.ParamRules import clamp_float, clamp_int, read_float, read_int

OP_ADD = "图像加"
OP_SUB = "图像减"
OP_ABS = "图像绝对差"
OP_MAX = "两者最大值"
OP_MIN = "两者最小值"
OP_MEAN = "两者均值"
OP_AND = "图像与"
OP_OR = "图像或"
OP_XOR = "图像异或"
OP_BLEND = "加权混合"

MATH_OPS = [OP_ADD, OP_SUB, OP_ABS, OP_MAX, OP_MIN, OP_MEAN, OP_AND, OP_OR, OP_XOR, OP_BLEND]

MAX_INPUTS = 2        # 输入点最多接 2 路
MIN_INPUTS = 2        # 少于 2 路不执行（节点红 + 日志）


def _size_text(img):
    height, width = img.shape[:2]
    return "%d×%d" % (width, height)


def image_math(images, params):
    """多输入主体：`run_multi(images, params) -> (out_img, results)`。

    :param images: 按连接顺序的两路图像（引擎已保证每路都是上游这一轮的输出）
    """
    if len(images) < MIN_INPUTS:
        return None, [{"__note__": "图像运算 需要 ≥%d 路输入，当前只有 %d 路" % (
            MIN_INPUTS, len(images)), "__error__": True}]
    a = to_bgr(images[0])
    b = to_bgr(images[1])
    if a.shape[:2] != b.shape[:2]:
        return None, [{"__note__": "两路输入尺寸不一致：%s 与 %s（可先用「图像裁剪 / 缩放」对齐）" % (
            _size_text(a), _size_text(b)), "__error__": True}]

    op = str(params.get("math_op") or OP_ADD)
    if op == OP_ADD:
        out = cv2.add(a, b)
    elif op == OP_SUB:
        out = cv2.subtract(a, b)
    elif op == OP_ABS:
        out = cv2.absdiff(a, b)
    elif op == OP_MAX:
        out = np.maximum(a, b)
    elif op == OP_MIN:
        out = np.minimum(a, b)
    elif op == OP_MEAN:
        out = cv2.addWeighted(a, 0.5, b, 0.5, 0.0)
    elif op == OP_AND:
        out = np.bitwise_and(a, b)
    elif op == OP_OR:
        out = np.bitwise_or(a, b)
    elif op == OP_XOR:
        out = np.bitwise_xor(a, b)
    elif op == OP_BLEND:
        k1 = float(params.get("k1", 1.0))
        k2 = float(params.get("k2", 1.0))
        c = float(params.get("c", 0))
        out = cv2.addWeighted(a, k1, b, k2, c)
    else:
        # 方案文件被手改坏了：按"图像加"兜底，别让流程断掉
        out = cv2.add(a, b)
    return out, []


def _run_single(detector, img, roi, params):
    """单输入兜底（正常不会走到）：原样透传，不假装算过。"""
    return img, [{"__note__": "图像运算 需要 ≥2 路输入，当前只有 1 路（已跳过）", "__error__": True}]


def format_math(results):
    """执行日志：有 note / 报错就照实写，否则一句"执行成功"。"""
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "图像运算失败")
    return "执行成功（图像已处理，下游可见）"


def validate_math(params):
    """权重夹进 [0, 10]、补偿夹进 [-255, 255]（与 VM 的"图像权重 / 图像补偿"对应）"""
    fixed, notes = dict(params), []
    fixed["k1"] = clamp_float(read_float(fixed, "k1", 1.0, "图像权重1", notes), 0.0, 10.0, "图像权重1", notes)
    fixed["k2"] = clamp_float(read_float(fixed, "k2", 1.0, "图像权重2", notes), 0.0, 10.0, "图像权重2", notes)
    fixed["c"] = clamp_int(read_int(fixed, "c", 0, "图像补偿", notes), -255, 255, "图像补偿", notes)
    return fixed, notes, []


IMAGE_MATH_SPECS = [
    {
        "name": "图像运算",
        "kind": "process",
        # ★ 多输入机制的三件套声明
        "max_inputs": MAX_INPUTS,
        "min_inputs": MIN_INPUTS,
        "run_multi": image_math,
        "run": _run_single,
        # ★ VM 明确"仅支持全图运算" ⇒ 不用 ROI（参数窗口里整块 ROI 区不显示）
        # ★ M2 第 2 次修改（用户 2026.12.5 定）：参数行直接建到**基本参数页**的
        #   「图像运算」组里（组标题由 GenericProcessDialog 改）⇒ 只剩 1 个页签，
        #   不再有「运行参数」页。
        "ui": {"roi": "none", "params_group": "math"},
        "format_result": format_math,
        "validate": validate_math,
        "param_specs": [
            ("math_op", "运算类型", "combo",
             {"options": MATH_OPS, "default": OP_ADD}),
            ("k1", "图像权重1", "float",
             {"min": 0.0, "max": 10.0, "default": 1.0, "decimals": 2,
              "visible_when": ("math_op", [OP_BLEND])}),
            ("k2", "图像权重2", "float",
             {"min": 0.0, "max": 10.0, "default": 1.0, "decimals": 2,
              "visible_when": ("math_op", [OP_BLEND])}),
            ("c", "图像补偿", "int",
             {"min": -255, "max": 255, "default": 0,
              "visible_when": ("math_op", [OP_BLEND])}),
        ],
    },
]
