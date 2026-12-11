# -*- coding: utf-8 -*-
"""
颜色处理算子（树里归**"颜色处理"**分组，2026.10.14 新建的树干）：**颜色提取**。

为什么单独一个文件：用户定的"**一个节点一个文件**"（批次5 再按大标题分文件夹）。

语义（**处理类** `KIND_PROCESS`，和灰度 / 二值化一样）：
    · **命中颜色的像素保留原色，未命中的像素变黑**（用户原话："运行后则提取出阈值颜色的画面。
      不在阈值中的画面变成黑色。"）；
    · 只处理 **ROI 那一块**，ROI 以外保持原样（"所见即所算"，与其他处理类同一条口径）；
    · 输出必须是 3 通道 BGR；**绝不就地改传进来的 img**（处理类铁律）。

★ 2026.12.11 批次7 目标2-M4 **扩档**（版号 `v2.4.1`；默认档 = 扩档前行为，老工程零回归）：
    ① **多区间**：1~3 个颜色区间，命中**任一**即保留（并集）；
    ② **每区间独立模型**：HSV / RGB / HSI / YUV 可混用；
    ③ **反选**：保留区间外的像素、区间内变黑；
    ④ **面积过滤**：连通域面积 < 最小面积 / > 最大面积的块整块置黑；
    ⑤ **输出模式**：保留原色（默认）/ 输出掩码（命中=255、其余=0）。

颜色空间与尺度：
    · **HSV**：OpenCV 的 H 是 **0~179**（不是 0~360），S / V 是 0~255；
    · **RGB**：R / G / B 各 0~255；OpenCV 读进来是 BGR，先 `BGR2RGB` 再比较；
    · **HSI**（自实现）：H、S、I **各 0~255**（H = 度数×255/360，与「颜色空间转换」的尺度一致）；
    · **YUV**：`BGR2YUV`，Y / U / V 各 0~255。

参数键（向后兼容）：
    · **区间1** 沿用老键：`color_model` + `hsv_*` / `rgb_*`，另加 `hsi_*` / `yuv_*`（模型切换用）；
    · **区间2/3** 用通用分量键：`color_model_2/3` + `rng2_c1_low … rng2_c3_high`
      （c1/c2/c3 的含义随模型变：HSV=H,S,V · RGB=R,G,B · HSI=H,S,I · YUV=Y,U,V）；
    · 老 .vfproj 只有区间1 的老键 ⇒ `range_count` 缺省 = 1，逐像素行为与扩档前一致。

参数校验（批次4 目标4 的规则表）：每个**启用区间**按模型夹取 + "下限 > 上限自动互换"；
面积过滤的 min/max 夹 ≥0，两者都 >0 时保证 min ≤ max。
"""

from core import log_texts as T
import cv2
import numpy as np

# 复用处理类的通用外壳（copy 出新图 → 只在 ROI 上做变换 → 回填 → 保证 3 通道）：
# 这样"ROI 只处理一块、绝不改传入对象"这条契约只有一份实现，不会两处跑偏。
from core.ImageOps import apply_to_roi
from core.ParamRules import clamp_int, read_int

SPACES = ("HSV", "RGB", "HSI", "YUV")
# 每个空间三个分量的名字（区间1 的键名 = `<空间前缀>_<分量>_low/high`，沿用老命名）
SPACE_COMPS = {"HSV": ("h", "s", "v"), "RGB": ("r", "g", "b"),
               "HSI": ("h", "s", "i"), "YUV": ("y", "u", "v")}
SPACE_PREFIX = {"HSV": "hsv", "RGB": "rgb", "HSI": "hsi", "YUV": "yuv"}
SPACE_LABELS = {"HSV": ("H", "S", "V"), "RGB": ("R", "G", "B"),
                "HSI": ("H", "S", "I"), "YUV": ("Y", "U", "V")}
# 每个模型三个分量的上限（HSV 的 H 是 OpenCV 的 0~179；其余都 0~255）
SPACE_TOP = {"HSV": (179, 255, 255), "RGB": (255, 255, 255),
             "HSI": (255, 255, 255), "YUV": (255, 255, 255)}
# 各模型默认阈值（区间1 = 扩档前的老默认值，必须逐字一致）
SPACE_DEFAULTS = {
    "HSV": ((0, 70, 50), (10, 255, 255)),
    "RGB": ((150, 0, 0), (255, 100, 100)),
    "HSI": ((0, 70, 50), (8, 255, 255)),
    "YUV": ((0, 128, 200), (255, 255, 255)),
}


def _to_u8(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def _hsi_planes(bgr):
    """HSI（OpenCV 没有 ⇒ 自实现，与 ColorSpaceOps 同一套公式）：H/S/I 各 0~255。"""
    b = bgr[..., 0].astype(np.float64)
    g = bgr[..., 1].astype(np.float64)
    r = bgr[..., 2].astype(np.float64)
    total = r + g + b
    mn = np.minimum(np.minimum(b, g), r)
    mx = np.maximum(np.maximum(b, g), r)
    delta = mx - mn

    i_ = total / 3.0
    s_ = np.where(total > 0, 1.0 - 3.0 * mn / np.where(total > 0, total, 1.0), 0.0)

    safe_delta = np.where(delta > 0, delta, 1.0)
    h_r = np.mod(60.0 * (g - b) / safe_delta, 360.0)
    h_g = 60.0 * (b - r) / safe_delta + 120.0
    h_b = 60.0 * (r - g) / safe_delta + 240.0
    h_ = np.where(delta <= 0, 0.0, np.where(mx == r, h_r, np.where(mx == g, h_g, h_b)))
    return _to_u8(h_ * 255.0 / 360.0), _to_u8(s_ * 255.0), _to_u8(i_)


def _space_planes(patch, model):
    """把 BGR 图转成某个颜色空间的三个分量图（uint8，shape 同输入）。"""
    if model == "RGB":
        rgb = cv2.cvtColor(patch, cv2.COLOR_BGR2RGB)
        return rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if model == "HSV":
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        return hsv[..., 0], hsv[..., 1], hsv[..., 2]
    if model == "HSI":
        return _hsi_planes(patch)
    yuv = cv2.cvtColor(patch, cv2.COLOR_BGR2YUV)
    return yuv[..., 0], yuv[..., 1], yuv[..., 2]


def _range_model(params, k):
    if k == 1:
        return str(params.get("color_model", "HSV") or "HSV")
    return str(params.get("color_model_{0}".format(k), "HSV") or "HSV")


def _range_keys(k, model):
    """某个区间的 6 个阈值键：c1_lo, c1_hi, c2_lo, c2_hi, c3_lo, c3_hi。"""
    if k == 1:
        prefix = SPACE_PREFIX[model]
        comps = SPACE_COMPS[model]
        return ("{0}_{1}_low".format(prefix, comps[0]), "{0}_{1}_high".format(prefix, comps[0]),
                "{0}_{1}_low".format(prefix, comps[1]), "{0}_{1}_high".format(prefix, comps[1]),
                "{0}_{1}_low".format(prefix, comps[2]), "{0}_{1}_high".format(prefix, comps[2]))
    return ("rng{0}_c1_low".format(k), "rng{0}_c1_high".format(k),
            "rng{0}_c2_low".format(k), "rng{0}_c2_high".format(k),
            "rng{0}_c3_low".format(k), "rng{0}_c3_high".format(k))


def _limits_for(model, params):
    """区间1 的 (下限, 上限) 三元组（沿用老函数名：代码说明书 §颜色提取 引用它）。"""
    return _range_limits(params, 1)


def _range_limits(params, k):
    """取某个区间的 (lo, hi) 三元组（缺失键用该模型默认值）。"""
    model = _range_model(params, k)
    d_lo, d_hi = SPACE_DEFAULTS[model]
    keys = _range_keys(k, model)
    lo = (int(params.get(keys[0], d_lo[0])), int(params.get(keys[2], d_lo[1])),
          int(params.get(keys[4], d_lo[2])))
    hi = (int(params.get(keys[1], d_hi[0])), int(params.get(keys[3], d_hi[1])),
          int(params.get(keys[5], d_hi[2])))
    return lo, hi


def _range_count(params):
    raw = str(params.get("range_count", "1") or "1").strip()
    try:
        return max(1, min(3, int(raw)))
    except Exception:
        return 1


def _active_ranges(params):
    """启用的区间列表：[(k, model, lo, hi), …]。"""
    out = []
    for k in range(1, _range_count(params) + 1):
        model = _range_model(params, k)
        if model not in SPACES:
            model = "HSV"
        lo, hi = _range_limits(params, k)
        out.append((k, model, lo, hi))
    return out


def _is_on(params, key):
    value = params.get(key, False)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _area_filter(mask, min_area, max_area):
    """按连通域面积过滤掩码（8 连通）：< min_area 或 > max_area 的块整块清零。"""
    if min_area <= 0 and max_area <= 0:
        return mask
    if mask.size == 0:
        return mask
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(n, dtype=bool)
    for i in range(1, n):                    # 0 = 背景
        area = int(stats[i, cv2.CC_STAT_AREA])
        if min_area > 0 and area < min_area:
            continue
        if max_area > 0 and area > max_area:
            continue
        keep[i] = True
    out = np.zeros_like(mask)
    out[keep[labels]] = 255
    return out


def run_color_extract(detector, img, roi, params):
    """颜色提取（处理类）：ROI 内"命中区间保留原色、其余置黑"（或输出掩码），ROI 外原样。

    :return: (新图, [结果 dict])；结果 dict 里带像素计数，供执行日志写"提取到 N 个像素（x.x%）"
    """
    ranges = _active_ranges(params)
    invert = _is_on(params, "invert")
    min_area = max(0, int(params.get("min_area", 0) or 0))
    max_area = max(0, int(params.get("max_area", 0) or 0))
    output_mask = str(params.get("output_mode", "保留原色") or "保留原色") == "输出掩码"

    used = [0]        # 命中像素数（闭包往外递：_apply_to_roi 只认"返回一张新图"）

    def _do(patch):
        # 上游若是单通道图，先补成 3 通道（换空间需要 3 通道）
        if patch.ndim == 2:
            patch = cv2.cvtColor(patch, cv2.COLOR_GRAY2BGR)
        mask = np.zeros(patch.shape[:2], dtype=np.uint8)
        for _k, model, lo, hi in ranges:
            planes = _space_planes(patch, model)
            part = np.ones(patch.shape[:2], dtype=bool)
            for idx in range(3):
                part &= (planes[idx] >= lo[idx]) & (planes[idx] <= hi[idx])
            mask |= (part.astype(np.uint8) * 255)
        if invert:
            mask = 255 - mask
        mask = _area_filter(mask, min_area, max_area)
        used[0] = int(cv2.countNonZero(mask))
        if output_mask:
            return np.dstack([mask, mask, mask])
        out = np.zeros_like(patch)                 # ★ 未命中 = 黑
        out[mask > 0] = patch[mask > 0]            # ★ 命中 = 原色
        return out

    out = apply_to_roi(img, roi, _do)
    x, y, w, h = roi
    # ★ "模型" 保留旧键（老用例/老日志按它判"用的哪套"）：多区间时报告区间1 的模型
    return out, [{"提取像素": used[0], "总像素": max(0, int(w)) * max(0, int(h)),
                  "模型": ranges[0][1], "区间数": len(ranges)}]


def _format_extract(results):
    """执行日志"结果数据"列的文案（短：这一列会截断）"""
    info = results[0] if results and isinstance(results[0], dict) else {}
    count = int(info.get("提取像素", 0) or 0)
    total = int(info.get("总像素", 0) or 0)
    ratio = (count * 100.0 / total) if total else 0.0
    return T.COLOR_PIXELS.format(n=count, pct=ratio)


def validate_color_extract(params):
    """
    颜色提取的参数校验（扩档后）：
      · 每个**启用区间**的每对阈值夹 0~top（HSV 的 H 是 0~179，其余 0~255）+ "下限 > 上限自动互换"；
      · `min_area` / `max_area` 夹 ≥0；两者都 >0 且 min > max ⇒ 互换（否则永远命中不了，属静默）；
      · `range_count` 归一成 "1"/"2"/"3"。

    为什么下限 > 上限也要管：`inRange` 对 lo > hi 不会报错，而是**整幅图都不命中**（全黑）——
    用户看到的就是"提取出来一片黑"，属于要消灭的那种"静默"；互换之后"参数值 = 实际生效值"。
    """
    fixed, notes = dict(params), []
    count = _range_count(fixed)
    fixed["range_count"] = str(count)

    for k in range(1, count + 1):
        model = _range_model(fixed, k)
        if model not in SPACES:
            model = "HSV"
            fixed["color_model" if k == 1 else "color_model_{0}".format(k)] = model
        tops = SPACE_TOP[model]
        labels = SPACE_LABELS[model]
        keys = _range_keys(k, model)
        d_lo, d_hi = SPACE_DEFAULTS[model]
        tag = "" if k == 1 else "区间{0} ".format(k)
        for idx in range(3):
            low_key, high_key = keys[idx * 2], keys[idx * 2 + 1]
            label = "{0}{1}".format(tag, labels[idx])
            low = clamp_int(read_int(fixed, low_key, d_lo[idx], label + " 下限", notes),
                            0, tops[idx], label + " 下限", notes)
            high = clamp_int(read_int(fixed, high_key, d_hi[idx], label + " 上限", notes),
                             0, tops[idx], label + " 上限", notes)
            if low > high:
                notes.append("{0} 下限/上限已互换（{1}/{2} → {3}/{4}）".format(
                    label, low, high, high, low))
                low, high = high, low
            fixed[low_key], fixed[high_key] = low, high

    min_area = clamp_int(read_int(fixed, "min_area", 0, "最小面积", notes), 0, 99999,
                         "最小面积", notes)
    max_area = clamp_int(read_int(fixed, "max_area", 0, "最大面积", notes), 0, 99999,
                         "最大面积", notes)
    if min_area > 0 and max_area > 0 and min_area > max_area:
        notes.append("最小/最大面积已互换（{0}/{1} → {2}/{3}）".format(
            min_area, max_area, max_area, min_area))
        min_area, max_area = max_area, min_area
    fixed["min_area"], fixed["max_area"] = min_area, max_area
    return fixed, notes, []


# ----------------------------------------------------------------------
# 算子声明表（注册表组装成 NodeSpec，kind 由注册时指定 = KIND_PROCESS）
#
# 阈值一律用 **slider_int**（用户 2026.10.12 要求）：界面上每行 = 参数名 + 进度条 + 微调框。
# `visible_when` 让"选哪个模型 / 开几个区间就只显示哪一套阈值"。
# ----------------------------------------------------------------------
def _hint_range(k):
    """区间 k 的显隐：区间2 在 range_count ∈ {2,3} 时显示，区间3 只在 3 时显示。"""
    if k == 2:
        return ("range_count", ["2", "3"])
    if k == 3:
        return ("range_count", ["3"])
    return None


def _legacy_space_rows(model):
    """区间1 的 6 行阈值（沿用老键名，零回归）。"""
    labels = SPACE_LABELS[model]
    tops = SPACE_TOP[model]
    d_lo, d_hi = SPACE_DEFAULTS[model]
    keys = _range_keys(1, model)
    rows = []
    for idx in range(3):
        for j, suffix in ((0, "下限"), (1, "上限")):
            rows.append((keys[idx * 2 + j], "{0} {1}".format(labels[idx], suffix), "slider_int",
                         {"min": 0, "max": tops[idx],
                          "default": (d_lo, d_hi)[j][idx],
                          "visible_when": ("color_model", [model])}))
    return rows


def _generic_range_rows(k):
    """区间2/3 的 6 行通用分量（c1/c2/c3 的含义随模型变，标签带区间号）。"""
    rows = []
    for idx in range(3):
        for j, suffix in ((0, "下限"), (1, "上限")):
            rows.append(("rng{0}_c{1}_{2}".format(k, idx + 1, "low" if j == 0 else "high"),
                         "区间{0} C{1} {2}".format(k, idx + 1, suffix), "slider_int",
                         {"min": 0, "max": 255, "default": 0 if j == 0 else 255,
                          "visible_when": _hint_range(k)}))
    return rows


_SPECS = [
    ("range_count", "区间数", "combo",
     {"options": ["1", "2", "3"], "default": "1"}),
    ("output_mode", "输出", "combo",
     {"options": ["保留原色", "输出掩码"], "default": "保留原色"}),
    ("invert", "反选", "bool", {"default": False}),
    ("min_area", "最小面积", "int", {"min": 0, "max": 99999, "default": 0}),
    ("max_area", "最大面积", "int", {"min": 0, "max": 99999, "default": 0}),
    ("color_model", "区间1 模型", "combo",
     {"options": list(SPACES), "default": "HSV"}),
]
for _model in SPACES:
    _SPECS.extend(_legacy_space_rows(_model))
for _k in (2, 3):
    _SPECS.append(("color_model_{0}".format(_k), "区间{0} 模型".format(_k), "combo",
                   {"options": list(SPACES), "default": "HSV",
                    "visible_when": _hint_range(_k)}))
    _SPECS.extend(_generic_range_rows(_k))

COLOR_SPECS = (
    {
        "name": "颜色提取",
        "run": run_color_extract,
        "format_result": _format_extract,
        "validate": validate_color_extract,
        "param_specs": _SPECS,
    },
)
