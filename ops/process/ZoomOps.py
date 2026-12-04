# -*- coding: utf-8 -*-
"""图像缩放（处理类算子，批次7 目标1-M1a）—— 一个节点一个文件。

几何变换家族：算法 + 引擎入口 + 日志文案 + 参数校验 + 声明表 `*_SPECS` 都在本文件里。
公共零件（`to_bgr` / `apply_to_roi`）在 `core/ImageOps.py`；**支持 ROI**：只有 ROI 那一块被变换。
"""
import cv2

from core.ImageOps import apply_local_roi, to_bgr

from core.ParamRules import clamp_int, read_int


# ★ 批次7 目标1-M1a 第 14 次修改（2026.12.4）：`apply_whole()` 已删除 ——
#   从第 3 次修改起缩放/旋转都走 `apply_local_roi()`（就地）或直接 `_do()`（裁出），
#   它成了**全工程零引用**的死代码（`grep apply_whole` 只剩定义本身）。
#   保留这段说明是为了让后来人知道"整图变换"这条路已经不存在了、别再抄回来。


def zoom(img, roi, params):
    """图像缩放：按缩放系数，或按目标宽高（两者都填时以目标尺寸为准）。

    插值：最近邻（快、硬边）/ 线性（默认）/ 立方（更平滑、慢一些）。
    """
    scale = float(params.get("zoom_scale", 1.0))
    if scale <= 0:
        scale = 1.0
    want_w = int(params.get("zoom_w", 0) or 0)
    want_h = int(params.get("zoom_h", 0) or 0)
    interp_name = params.get("zoom_interp", "线性")
    interp = {"最近邻": cv2.INTER_NEAREST,
              "线性": cv2.INTER_LINEAR,
              "立方": cv2.INTER_CUBIC}.get(interp_name, cv2.INTER_LINEAR)

    def _do(patch):
        src = to_bgr(patch)
        h, w = src.shape[:2]
        if want_w > 0 and want_h > 0:
            size = (want_w, want_h)
        elif want_w > 0:
            size = (want_w, max(1, int(round(h * want_w / float(w)))))
        elif want_h > 0:
            size = (max(1, int(round(w * want_h / float(h)))), want_h)
        else:
            size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        return cv2.resize(src, size, interpolation=interp)

    # ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：ROI 两种处理方式 ——
    #   就地（默认）：ROI 内缩放、以 ROI 中心为锚点贴回，**输出尺寸 = 原图尺寸**，
    #                 ROI 外一个像素都不动（用户要的「只对框内缩放，框外保持」）。
    #   裁出：输出 = 那块缩放后的结果（尺寸 = 那块 × 系数），给「只要 ROI 内容」的场景。
    x, y, roi_w, roi_h = roi
    src = to_bgr(img)
    in_roi = (roi_w > 0 and roi_h > 0
              and (roi_w < src.shape[1] or roi_h < src.shape[0]))
    if not in_roi:
        return _do(src)
    if params.get("zoom_roi_mode", "就地") == "裁出":
        return _do(src[y:y + roi_h, x:x + roi_w])
    # ★ 批次7 目标1-M1a 第 14 次修改（用户 2026.12.4）：ROI 内缩小时，
    #   四周空出来的地方**要变黑**（不是保留旧图）。参数「ROI 背景」= 黑 / 保留原图。
    bg = "keep" if params.get("roi_background", "黑") == "保留原图" else "black"
    return apply_local_roi(src, (x, y, roi_w, roi_h), _do, background=bg)


def _run_zoom(detector, img, roi, params):
    return zoom(img, roi, params), []


def validate_zoom(params):
    """缩放：系数夹进 [0.05, 16]，目标宽高夹进 [0, 4096]"""
    fixed, notes = dict(params), []
    scale = float(fixed.get("zoom_scale", 1.0) or 1.0)
    if scale < 0.05:
        scale = 0.05
        notes.append("缩放系数太小，已改为 0.05")
    elif scale > 16:
        scale = 16.0
        notes.append("缩放系数太大，已改为 16")
    fixed["zoom_scale"] = scale
    fixed["zoom_w"] = clamp_int(read_int(fixed, "zoom_w", 0, "目标宽", notes), 0, 4096, "目标宽", notes)
    fixed["zoom_h"] = clamp_int(read_int(fixed, "zoom_h", 0, "目标高", notes), 0, 4096, "目标高", notes)
    return fixed, notes, []


ZOOM_SPECS = [
    {
        "name": "图像缩放",
        "run": _run_zoom,
        "ui": {"roi": "full"},
        "format_result": lambda results: "执行成功（图像已处理，下游可见）",
        "validate": validate_zoom,
        "param_specs": [
            ("zoom_scale", "缩放系数", "float",
             {"min": 0.05, "max": 16.0, "default": 1.0}),
            ("zoom_w", "目标宽（0=按系数）", "int",
             {"min": 0, "max": 4096, "default": 0}),
            ("zoom_h", "目标高（0=按系数）", "int",
             {"min": 0, "max": 4096, "default": 0}),
            ("zoom_interp", "插值方式", "combo",
             {"options": ["最近邻", "线性", "立方"], "default": "线性"}),
            ("zoom_roi_mode", "ROI 处理方式", "combo",
             {"options": ["就地", "裁出"], "default": "就地"}),
            # ★ 批次7 目标1-M1a 第 14 次修改（用户 2026.12.4）：
            #   ROI 内缩小时，空出来的地方填什么 —— 默认黑（用户要的），可选保留原图。
            #   ★ 不加 visible_when：`visible_when` 只认 `param_specs` 里生成的控件，
            #     而「继承/绘制」是基类里的单选（`roi_inherit`）⇒ 写了也不生效（探针证实），
            #     所以这里总是显示，靠 help_text 说明"只在 ROI 启用（绘制）时才有意义"。
            ("roi_background", "ROI 背景", "combo",
             {"options": ["黑", "保留原图"], "default": "黑"}),
        ],
    },
]

