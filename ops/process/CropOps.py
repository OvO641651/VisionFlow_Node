# -*- coding: utf-8 -*-
"""图像裁剪（处理类算子，批次7 目标1-M1a）—— 一个节点一个文件。

几何变换家族：算法 + 引擎入口 + 日志文案 + 参数校验 + 声明表 `*_SPECS` 都在本文件里。
公共零件（`to_bgr` / `apply_to_roi`）在 `core/ImageOps.py`；**支持 ROI**：只有 ROI 那一块被变换。
"""
import cv2

from core.ImageOps import apply_to_roi, to_bgr

from core.ParamRules import clamp_int, read_int


# ★ 批次7 目标1-M1a 第 14 次修改（2026.12.4）：`apply_whole()` 已删除 ——
#   裁剪本身就直接返回裁出的那块、不经过这个外壳，它成了**全工程零引用**的死代码。
#   保留这段说明避免后来人再抄回来。


def crop_box(width, height, params, notes):
    """算出最终裁剪框：★ 越界自动收紧到图内；完全在图外 ⇒ 返回 None。

    ★ 宽/高填 0 = 到边缘（w=0 ⇒ 原宽-x，h=0 ⇒ 原高-y）。
    收紧（算出来的值 ≠ 用户填的值）⇒ 往 notes 里写一句短说明（进执行日志）。
    """
    try:
        x0 = int(params.get("crop_x", 0) or 0)
        y0 = int(params.get("crop_y", 0) or 0)
        w0 = int(params.get("crop_w", 0) or 0)
        h0 = int(params.get("crop_h", 0) or 0)
    except (TypeError, ValueError):
        notes.append("裁剪参数不是整数，已按整图处理")
        return None
    x = max(0, min(x0, width))
    y = max(0, min(y0, height))
    w = width - x if w0 <= 0 else w0
    h = height - y if h0 <= 0 else h0
    w = max(0, min(w, width - x))
    h = max(0, min(h, height - y))
    if w <= 0 or h <= 0:
        return None
    # ★ 只有"用户真的填超了"才算越界收紧；w0/h0 填 0 本来就表示"到边缘"，不算。
    over = (x != x0) or (y != y0) or (w0 > 0 and w != w0) or (h0 > 0 and h != h0)
    if over:
        notes.append("裁剪区域越界，已收紧为 (%d,%d,%d,%d)" % (x, y, w, h))
    return x, y, w, h


def crop(img, roi, params):
    """图像裁剪：★ 裁剪框 = 参数窗口里「绘制 / 框选」出来的 ROI（批次7 目标1-M1a 第 2 次修改）。

    用户 2026.12.4 定：删掉手填 X/Y/W/H、「继承上游」也已去掉 ⇒ **框了才裁，没框就是整图**。
    ROI 由引擎算好传进来（本节点声明 ui.roi = "draw_sync" ⇒ 窗口里只有「绘制 / 框选」）。
    越界收紧 / 完全在图外报错，都沿用原逻辑。
    """
    notes = []
    src = to_bgr(img)
    ph, pw = src.shape[:2]
    rx, ry, rw, rh = roi
    if rw <= 0 or rh <= 0:
        # ★ 两种"没有有效框"要分开说：
        #   · 起点就落在图外（x/y 已越过图像边界）⇒ 是真的"框到图外了"，必须报错（节点标红）
        #   · 其余（根本没画框）⇒ 不裁剪，整图原样输出
        if rx >= pw or ry >= ph:
            return src.copy(), [{"__error__": True,
                                 "text": "裁剪区域完全在图外（X=%d Y=%d）" % (rx, ry)}]
        return src.copy(), [{"__note__": "未框选裁剪区域，输出整幅图"}]
    box = crop_box(pw, ph, {"crop_x": rx, "crop_y": ry, "crop_w": rw, "crop_h": rh}, notes)
    results = []
    if box is None:
        # 完全在图外：原图原样返回，由引擎按 results 里的 __error__ 标红 + 写原因
        results.append({"__error__": True,
                        "text": "裁剪区域完全在图外（X=%s Y=%s 宽=%s 高=%s）"
                                % (params.get("crop_x", 0), params.get("crop_y", 0),
                                   params.get("crop_w", 0), params.get("crop_h", 0))})
        return src.copy(), results
    cx, cy, cw, ch = box
    if notes:
        results.append({"__note__": notes[-1]})
    # ★ 裁剪会改尺寸 ⇒ 输出就是裁出来的那块（作用于整图）
    return src[cy:cy + ch, cx:cx + cw].copy(), results


def _run_crop(detector, img, roi, params):
    return crop(img, roi, params)


def format_crop(results):
    """日志文案：越界收紧时把收紧后的框写出来（短句）。"""
    for item in results or []:
        if isinstance(item, dict):
            if item.get("__error__"):
                return str(item.get("text", "裁剪失败"))
            if item.get("__note__"):
                return str(item["__note__"])
    return "执行成功（图像已裁剪，下游可见）"


def validate_crop(params):
    """裁剪：裁剪框改由 ROI 决定（见 crop()）⇒ 参数里没有可校验的数值了。"""
    return dict(params), [], []


CROP_SPECS = [
    {
        "name": "图像裁剪",
        "run": _run_crop,
        "format_result": format_crop,
        "validate": validate_crop,
        # ★ 用户 2026.12.4 定：手填 X/Y/W/H 删掉，只留「绘制 / 框选」—— 框完就是裁剪区。
        "ui": {"roi": "draw_sync"},
        "param_specs": [],   # ★ 无可调参数：裁剪框就用「基本参数 → 绘制 / 框选」框出来
    },
]

