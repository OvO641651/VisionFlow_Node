# -*- coding: utf-8 -*-
"""通道合并（处理类算子）—— 一个节点一个文件，树里归「颜色处理」。

★ 批次7 目标2-M2（2026.12.10，用户拍板）：把 **3 路单通道** 装回 **3 通道 BGR** 图。

语义：
    · 三路按**连线顺序** = 输入1 / 输入2 / 输入3；每路取**第一通道**（单通道直接用；
      三通道同值图取任一通道等价 —— 「颜色空间转换」的输出就是这种）；
    · 三个输入按参数分别放到「第一 / 第二 / 第三位置」，**必须是一个排列**
      （重复占用或漏位置 ⇒ 不执行 + 标红 + 日志）；
    · 三路**尺寸必须一致**（不一致 ⇒ 不执行 + 标红 + 日志）；
    · **来源颜色空间**：BGR / HSV / YUV ——
        - BGR：第一/二/三位置 = **B / G / R**，直接输出（**往返严格 0 差**）；
        - HSV：第一/二/三位置 = **H / S / V**；H 按「0~255 ⇒ 0~179」反算回 OpenCV 尺度，
          组装后 `cvtColor(HSV2BGR)` 输出（**往返有量化差，通常 ≤2**）；
        - YUV：第一/二/三位置 = **Y / U / V**，组装后 `cvtColor(YUV2BGR)` 输出（差 ≤1）。
    · 输出**恒为 3 通道 BGR**（引擎数据层约定），尺寸 = 输入尺寸；**绝不就地改输入**。

★ 与「颜色空间转换」（目标2-M1）配套：M1 取 B/G/R 三次 → 本节点按默认映射合并 ⇒ 原图；
  任意排列都能用**逆排列**再合并一次精确还原（BGR 下）。
"""
import cv2
import numpy as np

SPACES = ["BGR", "HSV", "YUV"]
# ★ v2.2.3：位置标签按来源空间动态显示（不再用「第一/第二/第三位置」）
SPACE_LABELS = {"BGR": ("B", "G", "R"), "HSV": ("H", "S", "V"), "YUV": ("Y", "U", "V")}
# 旧版位置名（只用于把老 .vfproj 的 cm_pos1/2/3 迁移过来）
POSITIONS = ["第一位置", "第二位置", "第三位置"]

COUNT_ERROR = "通道合并 需要 3 路输入，当前只有 {0} 路（已跳过）"
ORDER_ERROR = "三个输入必须分别放到三个不同的通道位置（当前重复或缺失，已跳过）"


def _channel_of(img):
    """取一路输入的通道值：单通道直接用；三通道取第一通道（M1 输出三通道同值）。"""
    arr = np.asarray(img)
    if arr.ndim == 2:
        return arr
    if arr.ndim == 3 and arr.shape[2] >= 1:
        return arr[..., 0]
    return arr


def _size_text(img):
    return "%d×%d" % (img.shape[1], img.shape[0])


def _options_of(space):
    """该来源空间的三个位置标签（BGR→B/G/R 等）。"""
    if space not in SPACE_LABELS:
        space = "BGR"
    return [label + " 通道" for label in SPACE_LABELS[space]]


def _positions_of(space, params):
    """三个输入各自放到哪个位置（0/1/2）；带旧 cm_pos1/2/3 迁移。"""
    options = _options_of(space)
    positions = []
    for index in (1, 2, 3):
        value = str(params.get("cm_pos%d_%s" % (index, space.lower())) or "")
        if value not in options:
            legacy = str(params.get("cm_pos%d" % index) or "")
            if legacy in POSITIONS:
                value = options[POSITIONS.index(legacy)]
            else:
                value = options[index - 1]
        positions.append(options.index(value))
    return positions


def channel_merge(images, params):
    """多输入主体：`run_multi(images, params) -> (out_img, results)`。"""
    images = [im for im in (images or []) if im is not None]
    if len(images) < 3:
        return None, [{"__note__": COUNT_ERROR.format(len(images)), "__error__": True}]

    images = images[:3]

    # ★ v2.2.4：输入重排已由**引擎统一完成**（`input_pickK`，见 resolve_input_picks），
    #   本节点只按顺序装通道 —— 这样四个多输入节点共用同一套"选输入源"逻辑。

    first_hw = images[0].shape[:2]
    for im in images[1:]:
        if im.shape[:2] != first_hw:
            return None, [{"__note__": "三路尺寸不一致：%s 与 %s（可用「图像裁剪 / 缩放」对齐）" % (
                _size_text(images[0]), _size_text(im)), "__error__": True}]

    space_name = str(params.get("cm_space") or "BGR")
    if space_name not in SPACES:
        space_name = "BGR"
    # 映射必须是三个位置的排列（标签随来源空间动态：B/G/R、H/S/V、Y/U/V）
    pos = _positions_of(space_name, params)
    if sorted(pos) != [0, 1, 2]:
        return None, [{"__note__": ORDER_ERROR, "__error__": True}]

    height, width = first_hw
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    for index, position in enumerate(pos):
        canvas[..., position] = _channel_of(images[index])

    space = space_name
    if space == "HSV":
        h = (canvas[..., 0].astype(np.uint16) * 179 + 127) // 255
        canvas = np.dstack([h.astype(np.uint8), canvas[..., 1], canvas[..., 2]])
        out = cv2.cvtColor(canvas, cv2.COLOR_HSV2BGR)
    elif space == "YUV":
        out = cv2.cvtColor(canvas, cv2.COLOR_YUV2BGR)
    else:
        out = canvas

    labels = SPACE_LABELS[space]
    mapping = "，".join("%d→%s" % (i + 1, labels[p]) for i, p in enumerate(pos))
    note = "通道合并：%s（%s）→ %d×%d" % (space, mapping, out.shape[1], out.shape[0])
    return out, [{"__note__": note}]


def _run_single(detector, img, roi, params):
    """单输入兜底（正常不会走到）：原样透传，不假装合并过。"""
    return img, [{"__note__": COUNT_ERROR.format(1), "__error__": True}]


def format_merge(results):
    for item in results or []:
        if isinstance(item, dict) and (item.get("__note__") or item.get("__error__")):
            return str(item.get("__note__") or "通道合并失败")
    return "执行成功（通道已合并，下游可见）"


def validate_merge(params):
    """协议 `(fixed, notes, errors)`；本节点无数值可夹，映射/尺寸在运行时判。"""
    return dict(params), [], []


CHANNEL_MERGE_SPECS = [
    {
        "name": "通道合并",
        "kind": "process",
        "max_inputs": 3,
        "min_inputs": 3,
        "run_multi": channel_merge,
        "run": _run_single,
        "ui": {"roi": "none"},
        "format_result": format_merge,
        "validate": validate_merge,
        "param_specs": [
            ("cm_space", "来源颜色空间", "combo", {"options": SPACES, "default": "BGR"}),
            ("cm_pos1_bgr", "输入1 放到", "combo",
             {"options": ["B 通道", "G 通道", "R 通道"], "default": "B 通道",
              "visible_when": ("cm_space", ["BGR"])}),
            ("cm_pos2_bgr", "输入2 放到", "combo",
             {"options": ["B 通道", "G 通道", "R 通道"], "default": "G 通道",
              "visible_when": ("cm_space", ["BGR"])}),
            ("cm_pos3_bgr", "输入3 放到", "combo",
             {"options": ["B 通道", "G 通道", "R 通道"], "default": "R 通道",
              "visible_when": ("cm_space", ["BGR"])}),
            ("cm_pos1_hsv", "输入1 放到", "combo",
             {"options": ["H 通道", "S 通道", "V 通道"], "default": "H 通道",
              "visible_when": ("cm_space", ["HSV"])}),
            ("cm_pos2_hsv", "输入2 放到", "combo",
             {"options": ["H 通道", "S 通道", "V 通道"], "default": "S 通道",
              "visible_when": ("cm_space", ["HSV"])}),
            ("cm_pos3_hsv", "输入3 放到", "combo",
             {"options": ["H 通道", "S 通道", "V 通道"], "default": "V 通道",
              "visible_when": ("cm_space", ["HSV"])}),
            ("cm_pos1_yuv", "输入1 放到", "combo",
             {"options": ["Y 通道", "U 通道", "V 通道"], "default": "Y 通道",
              "visible_when": ("cm_space", ["YUV"])}),
            ("cm_pos2_yuv", "输入2 放到", "combo",
             {"options": ["Y 通道", "U 通道", "V 通道"], "default": "U 通道",
              "visible_when": ("cm_space", ["YUV"])}),
            ("cm_pos3_yuv", "输入3 放到", "combo",
             {"options": ["Y 通道", "U 通道", "V 通道"], "default": "V 通道",
              "visible_when": ("cm_space", ["YUV"])}),
        ],
    },
]
