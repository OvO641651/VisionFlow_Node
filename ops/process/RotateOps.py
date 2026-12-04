# -*- coding: utf-8 -*-
"""图像旋转（处理类算子，批次7 目标1-M1a）—— 一个节点一个文件。

几何变换家族：算法 + 引擎入口 + 日志文案 + 参数校验 + 声明表 `*_SPECS` 都在本文件里。
公共零件（`to_bgr` / `apply_to_roi`）在 `core/ImageOps.py`；**支持 ROI**：只有 ROI 那一块被变换。
"""
import cv2

from core.ImageOps import apply_local_roi, to_bgr

from core.ParamRules import clamp_int, read_int


# ★ 批次7 目标1-M1a 第 14 次修改（2026.12.4）：`apply_whole()` 已删除 ——
#   从第 3 次修改起旋转/缩放都走 `apply_local_roi()`（就地）或直接 `_do()`（裁出），
#   它成了**全工程零引用**的死代码。保留这段说明避免后来人再抄回来。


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


def rot_size(w, h, angle):
    """算出旋转后不被裁掉的最小画布尺寸（保持原尺寸=False 时用）。"""
    import math
    a = math.radians(angle)
    cos_a, sin_a = abs(math.cos(a)), abs(math.sin(a))
    new_w = int(round(h * sin_a + w * cos_a))
    new_h = int(round(h * cos_a + w * sin_a))
    return max(1, new_w), max(1, new_h)


def rotate(img, roi, params):
    """图像旋转：★ 角度为正 = 逆时针（OpenCV 约定，探针已证实）。

    保持原尺寸 = True ⇒ 输出尺寸与输入相同（超出部分被裁掉）；
    保持原尺寸 = False ⇒ 自动扩大画布，保证内容不丢。
    旋转中心：-1 表示用图像中心，否则用 (cx, cy)。
    """
    angle = float(params.get("rot_angle", 0.0))
    keep = bool(params.get("rot_keep_size", True))
    cx = int(params.get("rot_cx", -1))
    cy = int(params.get("rot_cy", -1))
    border, bvalue = _border_mode(params.get("rot_border", "黑"))

    def _do(patch):
        src = to_bgr(patch)
        h, w = src.shape[:2]
        if 0 <= cx < w and 0 <= cy < h:
            center = (float(cx), float(cy))
        else:
            center = (w / 2.0, h / 2.0)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        if keep:
            size = (w, h)
        else:
            size = rot_size(w, h, angle)
            # 画布变大后要把内容平移到新画布中心
            dx = (size[0] - w) / 2.0
            dy = (size[1] - h) / 2.0
            matrix[0, 2] += dx
            matrix[1, 2] += dy
        return cv2.warpAffine(src, matrix, size, flags=cv2.INTER_LINEAR,
                              borderMode=border, borderValue=bvalue)

    # ★ 旋转可能改尺寸（不保持原尺寸时）⇒ 作用于整图
    # ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：ROI 两种处理方式 ——
    #   就地（默认）：ROI 内旋转、以 ROI 中心为锚点贴回，**输出尺寸 = 原图尺寸**，ROI 外不动；
    #   裁出：输出 = 那块旋转后的结果（「保持原尺寸」按 ROI 尺寸算）。
    x, y, roi_w, roi_h = roi
    src = to_bgr(img)
    in_roi = (roi_w > 0 and roi_h > 0
              and (roi_w < src.shape[1] or roi_h < src.shape[0]))
    if not in_roi:
        return _do(src)
    if params.get("rot_roi_mode", "就地") == "裁出":
        return _do(src[y:y + roi_h, x:x + roi_w])
    # ★ 批次7 目标1-M1a 第 14 次修改（用户 2026.12.4）：ROI 内旋转时，
    #   四角空出来的地方**要变黑**（不是保留旧图）。参数「ROI 背景」= 黑 / 保留原图。
    bg = "keep" if params.get("roi_background", "黑") == "保留原图" else "black"
    return apply_local_roi(src, (x, y, roi_w, roi_h), _do, background=bg)


def _run_rotate(detector, img, roi, params):
    return rotate(img, roi, params), []


def validate_rotate(params):
    """旋转：角度夹进 [-360, 360]，中心夹进 [-1, 4096]"""
    fixed, notes = dict(params), []
    angle = float(fixed.get("rot_angle", 0.0) or 0.0)
    if angle < -360:
        angle = -360.0
        notes.append("角度太小，已改为 -360")
    elif angle > 360:
        angle = 360.0
        notes.append("角度太大，已改为 360")
    fixed["rot_angle"] = angle
    fixed["rot_cx"] = clamp_int(read_int(fixed, "rot_cx", -1, "中心X", notes), -1, 4096, "中心X", notes)
    fixed["rot_cy"] = clamp_int(read_int(fixed, "rot_cy", -1, "中心Y", notes), -1, 4096, "中心Y", notes)
    return fixed, notes, []


ROTATE_SPECS = [
    {
        "name": "图像旋转",
        "run": _run_rotate,
        "ui": {"roi": "full"},
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_rotate,
        "param_specs": [
            ("rot_angle", "角度（正=逆时针）", "float",
             {"min": -360.0, "max": 360.0, "default": 0.0}),
            ("rot_keep_size", "保持原尺寸", "bool", {"default": True}),
            ("rot_cx", "中心X（-1=图心）", "int",
             {"min": -1, "max": 4096, "default": -1,
              "visible_when": ("rot_keep_size", [True])}),
            ("rot_cy", "中心Y（-1=图心）", "int",
             {"min": -1, "max": 4096, "default": -1,
              "visible_when": ("rot_keep_size", [True])}),
            ("rot_border", "边界填充", "combo",
             {"options": ["黑", "白", "边缘复制", "镜像"], "default": "黑"}),
            ("rot_roi_mode", "ROI 处理方式", "combo",
             {"options": ["就地", "裁出"], "default": "就地"}),
            # ★ 批次7 目标1-M1a 第 14 次修改（用户 2026.12.4）：
            #   ROI 内旋转时，四角空出来的地方填什么 —— 默认黑，可选保留原图。
            #   ★ 不加 visible_when（原因同 ZoomOps：它认不到基类的 roi_inherit 单选）。
            ("roi_background", "ROI 背景", "combo",
             {"options": ["黑", "保留原图"], "default": "黑"}),
        ],
    },
]

