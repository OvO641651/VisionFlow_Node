# -*- coding: utf-8 -*-
"""「点点测量」（测量类）—— 批次7 目标3-M1。

用户 2026.12.11 拍板：
  · 归类：**测量类**（`ops/measure/`、树干「测量」）；虽然随目标3 的 M1 一起落地，
    但**不许**放进 `ops/locate/`；
  · 起点/终点各支持**按点**（订阅上游 geo）与**按坐标**（手填 X/Y）两档；
  · 角度口径对齐 VM：连线与水平线夹角，**顺时针为正**；量程 −90~90 / −180~180。

消费几何：`wants_geo=True` ⇒ 引擎执行前把上游 `geo` 传进来。
"""
import math

import cv2

from core.draw_guard import display_ok, info_dict  # ★ M1 修复：显示层安全守卫
# ★ 2026.12.12 M1 修复第 2 阶段：删掉 `from core.NodeRegistry import KIND_DETECT`
#   —— 它在本文件里零引用（原注释"仅用于文档语义"），却造成**循环导入**：
#   先 import 本模块时 → NodeRegistry 半初始化 → `ImportError: cannot import name
#   'POINT_TO_POINT_SPECS'`。删掉后 import 顺序不再影响加载。

START_MODES = ("按点", "按坐标")
ANGLE_RANGES = ("-90~90", "-180~180")
# ★ M1 修复：两个点可以分别来自**两路上游**（各产出一个点）⇒ 起点/终点各有"取哪一路"
INPUT_SOURCES = ("输入1", "输入2")


def _float_param(params, key, default):
    try:
        return float(params.get(key, default))
    except Exception:
        return float(default)


def _pick_point(mode, idx, x, y, geo, src="输入1", pick=None):
    """按点 ⇒ 从 geo 里取第 idx 个（1 起）；按坐标 ⇒ 手填的两值。取不到返回 None。

    ★ M1 修复（用户 2026.12.12：`一个点你测量什么东西？`）：点点测量改成 **max_inputs=2**，
      引擎在 `max_inputs>1` 时传的是 `geo_by_inputs()` 的包 —— 里面有 `inputs` 列表：

          {"inputs": [输入1的包, 输入2的包], "points": 合并, "lines": 合并, "circles": 合并}

      · **有 `inputs`**（多输入路径）⇒ 严格按 `src` 取第 1/第 2 路，**不做合并回退**
        （否则"输入2 没连线"会被悄悄当成输入1，就是错的）；
      · **没有 `inputs`**（单输入老路径 / 调用方直接传合并包）⇒ 走合并 `points`，零回归。
    """
    if mode == "按坐标":
        return ((_float_param({"v": x}, "v", 0.0), _float_param({"v": y}, "v", 0.0)), None)
    data = geo if isinstance(geo, dict) else {}
    bundles = data.get("inputs")
    if isinstance(bundles, (list, tuple)):
        # ★ 2026.12.13 用户问题⑥：起点/终点右侧下拉直接选**上游节点**（pp_start_pick/
        #   pp_end_pick 存索引）⇒ 优先用它，不再依赖"输入1/输入2"编号。
        k = 1 if str(src) == "输入2" else 0
        try:
            if pick is not None and int(pick) >= 0:
                k = int(pick)
        except Exception:
            pass
        if k >= len(bundles) or not isinstance(bundles[k], dict):
            return (None, "「{0}」没有接上游".format(src))
        points = bundles[k].get("points") or []
    else:
        points = data.get("points") or []
    if not points:
        return (None, "「{0}」上游没有产出点".format(src))
    try:
        k = int(idx) - 1
    except Exception:
        k = 0
    if k < 0 or k >= len(points):
        # ★ 2026.12.13 用户问题④：这条路上**有点**、只是序号越界 ⇒ 回退取第 1 个并写一行说明，
        #   不再整节点报错（默认序号改成 1 后，老工程打开即可用）。
        pt = points[0]
        try:
            return ((float(pt["x"]), float(pt["y"])),
                    "「{0}」只有 {1} 个点，序号 {2} 越界 ⇒ 已取第 1 个".format(
                        src, len(points), idx))
        except Exception:
            return (None, "「{0}」的点数据不完整".format(src))
    try:
        return ((float(points[k]["x"]), float(points[k]["y"])), None)
    except Exception:
        return (None, "「{0}」的点数据不完整".format(src))


def point_to_point(detector, img, roi, params, geo=None):
    start_mode = str(params.get("pp_start_mode", START_MODES[0]) or START_MODES[0])
    end_mode = str(params.get("pp_end_mode", START_MODES[0]) or START_MODES[0])
    start_src = str(params.get("pp_start_src", INPUT_SOURCES[0]) or INPUT_SOURCES[0])
    end_src = str(params.get("pp_end_src", INPUT_SOURCES[1]) or INPUT_SOURCES[1])
    try:
        start_pick = int(params.get("pp_start_pick", -1))
    except Exception:
        start_pick = -1
    try:
        end_pick = int(params.get("pp_end_pick", -1))
    except Exception:
        end_pick = -1
    start, start_note = _pick_point(start_mode, params.get("pp_start_idx", 1),
                                    params.get("pp_start_x", 0.0),
                                    params.get("pp_start_y", 0.0), geo, start_src, start_pick)
    end, end_note = _pick_point(end_mode, params.get("pp_end_idx", 1),
                                params.get("pp_end_x", 0.0),
                                params.get("pp_end_y", 0.0), geo, end_src, end_pick)
    notes = [n for n in (start_note, end_note) if n]
    if start is None or end is None:
        # ★ 2026.12.13 用户问题④：把「哪一路 / 收到几路 / 各路点数 / 合并数」写进日志，
        #   并区分"没接上游""上游没点""序号越界（已回退）"三种情况。
        inputs = (geo or {}).get("inputs") or []
        counts = [len((b or {}).get("points") or []) for b in inputs]
        merged = len((geo or {}).get("points") or [])
        reasons = [n for n in (start_note, end_note) if n]
        return img, [{"__note__": "没有可用的测量点：{0}（本节点收到 {1} 路几何，"
                                 "各路点数 {2}，合并 {3} 个）".format(
                                     "；".join(reasons) or "取点失败",
                                     len(inputs), counts, merged),
                      "__error__": True}]

    x1, y1 = start
    x2, y2 = end
    dist = math.hypot(x2 - x1, y2 - y1)
    midx, midy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    # 图像坐标 y 向下 ⇒ 取负号让"连线向上"为正（VM：连线在水平线上方为正）
    angle = math.degrees(math.atan2(-(y2 - y1), (x2 - x1)))
    rng = str(params.get("pp_angle_range", ANGLE_RANGES[0]) or ANGLE_RANGES[0])
    if rng not in ANGLE_RANGES:
        rng = ANGLE_RANGES[0]
    if rng == "-90~90":
        if angle > 90.0:
            angle -= 180.0
        elif angle < -90.0:
            angle += 180.0
    info = {
        "测量点1X": round(x1, 2), "测量点1Y": round(y1, 2),
        "测量点2X": round(x2, 2), "测量点2Y": round(y2, 2),
        "中点X": round(midx, 2), "中点Y": round(midy, 2),
        "距离": round(dist, 3), "角度": round(angle, 3),
        "角度量程": rng,
        "提示": list(notes),
    }
    return img, [info]


def _format_point_to_point(results):
    info = results[0] if results and isinstance(results[0], dict) else {}
    text = "距离 {0:.2f}  角度 {1:.1f}°".format(
        float(info.get("距离") or 0.0), float(info.get("角度") or 0.0))
    extra = info.get("提示") or []
    if extra:
        text += "  ← " + "；".join(str(x) for x in extra)
    return text


def _draw_point_to_point(display, results, params):
    """**不往图像里画**（2026.12.13 用户问题④）。

    原来用 `cv2.line` 画进图像，画布一放大就成大小不一的像素块；
    现在改由主画布的 QGraphics 覆盖层（`widgets\measure_overlay.py`）在屏幕坐标里画。
    本函数保留为空实现，避免同一结果被画两遍。
    """
    return


def validate_point_to_point(params):
    fixed, notes = dict(params), []
    for key, label, default in (("pp_start_idx", "起点序号", 1), ("pp_end_idx", "终点序号", 2)):
        try:
            got = int(round(float(fixed.get(key, default))))
        except Exception:
            got = default
        want = max(1, min(9, got))
        if want != got:
            notes.append("{0}必须是 1~9 的整数，已改为 {1}（原 {2}）".format(label, want, got))
        fixed[key] = want
    for key, label in (("pp_start_pick", "起点来源"), ("pp_end_pick", "终点来源")):
        try:
            got_pick = int(round(float(fixed.get(key, -1))))
        except Exception:
            got_pick = -1
        want_pick = max(-1, min(9, got_pick))
        if want_pick != got_pick:
            notes.append("{0}必须是 -1~9 的整数（-1 = 按输入1/输入2），已改为 {1}".format(
                label, want_pick))
        fixed[key] = want_pick
    fixed["pp_show_text"] = bool(fixed.get("pp_show_text", True))
    for key, label, allowed in (("pp_start_mode", "起点方式", START_MODES),
                                ("pp_end_mode", "终点方式", START_MODES),
                                ("pp_start_src", "起点来源", INPUT_SOURCES),
                                ("pp_end_src", "终点来源", INPUT_SOURCES),
                                ("pp_angle_range", "输出角度范围", ANGLE_RANGES)):
        got = fixed.get(key, allowed[0])
        if got not in allowed:
            fixed[key] = allowed[0]
            notes.append("{0}不在可选范围内，已改为「{1}」（原 {2}）".format(label, allowed[0], got))
    return fixed, notes, []


POINT_TO_POINT_SPECS = (
    {
        "name": "点点测量",
        "run": point_to_point,
        "draw": _draw_point_to_point,
        "format_result": _format_point_to_point,
        "validate": validate_point_to_point,
        # ★ 2026.12.13 用户拍板：撤掉"起点/终点两组"，改为**整体搬运**——
        #   运行参数全部搬进基本参数页的一个 groupBox（保留原「图像输入」组），删掉运行参数页。
        "ui": {"roi": "none",
               "params_group": "basic",
               "basic_title": "运行参数",
               "display_judge_title": "结果判断与结果展示",
               # ★ 2026.12.13 用户问题②：显示结果页的只读数值（执行后刷新）
               "result_fields": (("距离", "距离"), ("角度", "角度"),
                                 ("中点X", "中点X"), ("中点Y", "中点Y"),
                                 ("测量点1X", "点1 X"), ("测量点1Y", "点1 Y"),
                                 ("测量点2X", "点2 X"), ("测量点2Y", "点2 Y"))},
        "wants_geo": True,
        "max_inputs": 2,
        "param_specs": [
            ("pp_start_mode", "起点方式", "combo",
             {"options": list(START_MODES), "default": START_MODES[0]}),
            ("pp_start_src", "起点来源", "combo",
             {"options": list(INPUT_SOURCES), "default": INPUT_SOURCES[0],
              "visible_when": ("pp_start_mode", ["按点"])}),
            ("pp_start_idx", "起点序号（按点时用）", "int",
             {"min": 1, "max": 9, "default": 1,
              "visible_when": ("pp_start_mode", ["按点"])}),
            ("pp_start_x", "起点 X", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "visible_when": ("pp_start_mode", ["按坐标"])}),
            ("pp_start_y", "起点 Y", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "visible_when": ("pp_start_mode", ["按坐标"])}),
            ("pp_end_mode", "终点方式", "combo",
             {"options": list(START_MODES), "default": START_MODES[0]}),
            ("pp_end_src", "终点来源", "combo",
             {"options": list(INPUT_SOURCES), "default": INPUT_SOURCES[1],
              "visible_when": ("pp_end_mode", ["按点"])}),
            ("pp_end_idx", "终点序号（按点时用）", "int",
             {"min": 1, "max": 9, "default": 1,
              "visible_when": ("pp_end_mode", ["按点"])}),
            ("pp_end_x", "终点 X", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "visible_when": ("pp_end_mode", ["按坐标"])}),
            ("pp_end_y", "终点 Y", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "visible_when": ("pp_end_mode", ["按坐标"])}),
            ("pp_show_text", "显示距离与角度", "bool",
             {"default": True, "group": "display"}),
            ("pp_angle_range", "输出角度范围", "combo",
             {"options": list(ANGLE_RANGES), "default": ANGLE_RANGES[0]}),
        ],
    },
)
