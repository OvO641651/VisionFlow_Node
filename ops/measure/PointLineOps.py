# -*- coding: utf-8 -*-
"""点线测量（批次7 目标3-M2，2026.12.13）—— 点到直线的**垂线段长度**（= 点到线距离）。

设计依据：方案 §6.7 + `plan\\VisionFlowNode_批次7目标3-M2_点线测量资料整理_2026.12.13.md`。
契约（与「点点测量」一致）：
    · `kind = detect`、`wants_geo = True`、**`max_inputs = 2`**（一路点 + 一路线）；
    · 图像原样透传，只在显示层 / 覆盖层画；结果写进 `__geo__.points`（垂足）+ 透传直线。

★ 用户 2026.12.13 拍板：完整版；**不显示「耗时 / 模块状态」**；坐标系本批只做**图像坐标系**
  （「特定坐标系 + 标定矩阵文件」记遗留）。
"""
import math

MODE_POINT = ("按点", "按坐标")
MODE_LINE = ("按线", "按点", "按坐标")
INPUT_SOURCES = ("输入1", "输入2")
COORD_SYSTEMS = ("图像坐标系",)
ANGLE_RANGES = ("-90~90", "-180~180")


# --------------------------------------------------------------------------- 取数
AUTO = "自动"
SOURCE_OPTIONS = (AUTO, "输入1", "输入2")


def _float_or(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return float(default)


def _bundles(geo):
    """把 geo 拆成 [(label, bundle), ...]；无 inputs 时退回合并包。"""
    data = geo if isinstance(geo, dict) else {}
    inputs = data.get("inputs")
    if isinstance(inputs, (list, tuple)) and inputs:
        return [("输入{0}".format(i + 1), b if isinstance(b, dict) else {})
                for i, b in enumerate(inputs)]
    return [("合并输入", data)]


def _resolve_point_bundle(geo, src):
    """按来源选一路点：显式 输入1/输入2，或「自动」= 选**有点且点数最多**的那一路。"""
    bundles = _bundles(geo)
    if str(src) != AUTO:
        want = "输入2" if str(src) == "输入2" else "输入1"
        for label, b in bundles:
            if label == want:
                return b, label, None
            if label == "合并输入":
                return b, label, None
        return None, "「{0}」".format(src), "「{0}」没有接上游".format(src)
    best = None
    for label, b in bundles:
        n = len(b.get("points") or [])
        if n > 0 and (best is None or n > best[0]):
            best = (n, label, b)
    if best is None:
        return None, "自动", "「自动」：上游没有任何一路产出点"
    return best[2], best[1], "已自动把点来源设为「{0}」".format(best[1])


def _resolve_line_bundle(geo, src):
    """按来源选一路线：「自动」优先"只有 1 条线且没有点"的那路（=直线查找），否则第一条有线的。"""
    bundles = _bundles(geo)
    if str(src) != AUTO:
        want = "输入2" if str(src) == "输入2" else "输入1"
        for label, b in bundles:
            if label == want:
                return b, label, None
            if label == "合并输入":
                return b, label, None
        return None, "「{0}」".format(src), "「{0}」没有接上游".format(src)
    best = None
    for label, b in bundles:
        lines = b.get("lines") or []
        if not lines:
            continue
        score = (0 if len(b.get("points") or []) == 0 else 1, len(lines))
        if best is None or score < best[0]:
            best = (score, label, b)
    if best is None:
        return None, "自动", "「自动」：上游没有任何一路产出直线"
    return best[2], best[1], "已自动把直线来源设为「{0}」".format(best[1])


def _pick_point(geo, src, idx):
    """按点订阅：取某一路的第 idx 个点（1 起）；「自动」= 自动找有点的那一路。"""
    bundle, label, note = _resolve_point_bundle(geo, src)
    if bundle is None:
        return None, note
    points = bundle.get("points") or []
    if not points:
        return None, "{0}上游没有产出点".format(label)
    k = max(1, int(_float_or(idx, 1))) - 1
    if k >= len(points):
        k = 0
        note = (note + "；" if note else "") + "{0}只有 {1} 个点，序号越界 ⇒ 已取第 1 个".format(label, len(points))
    try:
        pt = points[k]
        return (float(pt["x"]), float(pt["y"])), note
    except Exception:
        return None, "{0}的点数据不完整".format(label)


def _pick_line(geo, src, idx):
    """按线订阅：取某一路的第 idx 条直线；「自动」= 自动找有直线的那一路。"""
    bundle, label, note = _resolve_line_bundle(geo, src)
    if bundle is None:
        return None, note
    lines = bundle.get("lines") or []
    if not lines:
        return None, "{0}上游没有产出直线".format(label)
    k = max(1, int(_float_or(idx, 1))) - 1
    if k >= len(lines):
        k = 0
        note = (note + "；" if note else "") + "{0}只有 {1} 条直线，序号越界 ⇒ 已取第 1 条".format(label, len(lines))
    try:
        line = lines[k]
        if isinstance(line, dict):
            return (float(line["x1"]), float(line["y1"]),
                    float(line["x2"]), float(line["y2"])), note
        x1, y1, x2, y2 = [float(v) for v in line[:4]]
        return (x1, y1, x2, y2), note
    except Exception:
        return None, "{0}的直线数据不完整".format(label)


def _diag(geo):
    """缺几何时的可核对信息：几路 / 各路点数 / 合并数。"""
    inputs = (geo or {}).get("inputs") or []
    pts = [len((b or {}).get("points") or []) for b in inputs]
    lns = [len((b or {}).get("lines") or []) for b in inputs]
    return len(inputs), pts, lns


# --------------------------------------------------------------------------- 几何
def _nearest_on_segment(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-9:
        return a
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / denom
    t = max(0.0, min(1.0, t))
    return (ax + dx * t, ay + dy * t)


def _perpendicular_foot(p, a, b):
    """点到**无限直线**的垂足。"""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-9:
        return a
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / denom
    return (ax + dx * t, ay + dy * t)


def point_line(detector, img, roi, params, geo=None):
    """点线测量入口：返回 (原图透传, [结果 dict])。"""
    p = dict(params or {})
    point_mode = str(p.get("pl_point_mode", MODE_POINT[0]) or MODE_POINT[0])
    line_mode = str(p.get("pl_line_mode", MODE_LINE[0]) or MODE_LINE[0])
    notes = []

    # ---- ① 取点 ----
    if point_mode == "按坐标":
        point = (float(_float_or(p.get("pl_point_x"), 0.0)), float(_float_or(p.get("pl_point_y"), 0.0)))
    else:
        point, note = _pick_point(geo, p.get("pl_point_src", INPUT_SOURCES[0]),
                                  p.get("pl_point_idx", 1))
        if note:
            notes.append(note)

    # ---- ② 取直线 ----
    line = None
    if line_mode == "按坐标":
        line = (float(_float_or(p.get("pl_line_x1"), 0.0)), float(_float_or(p.get("pl_line_y1"), 0.0)),
                float(_float_or(p.get("pl_line_x2"), 0.0)), float(_float_or(p.get("pl_line_y2"), 0.0)))
    elif line_mode == "按线":
        line, note = _pick_line(geo, p.get("pl_line_src", INPUT_SOURCES[1]),
                                p.get("pl_line_idx", 1))
        if note:
            notes.append(note)
    else:
        a, note1 = _pick_point(geo, p.get("pl_lp1_src", INPUT_SOURCES[0]), p.get("pl_lp1_idx", 1))
        b, note2 = _pick_point(geo, p.get("pl_lp2_src", INPUT_SOURCES[1]), p.get("pl_lp2_idx", 1))
        for n in (note1, note2):
            if n:
                notes.append(n)
        if a is not None and b is not None:
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 1e-6:
                notes.append("「按点」取到的是同一个点 ⇒ 直线退化，已忽略")
            else:
                line = (a[0], a[1], b[0], b[1])

    if point is None or line is None:
        n_in, pts, lns = _diag(geo)
        which = []
        if point is None:
            which.append("点「{0}」".format(point_mode if point_mode == "按坐标" else p.get("pl_point_src", "输入1")))
        if line is None:
            which.append("直线「{0}」".format(line_mode if line_mode == "按坐标" else p.get("pl_line_src", "输入2")))
        return img, [{"__note__": "没有可用的测量输入：{0}（本节点收到 {1} 路，各路点数 {2}，各路直线 {3}）".format(
            "、".join(which), n_in, pts, lns), "__error__": True}]

    x1, y1, x2, y2 = line
    a_pt, b_pt = (x1, y1), (x2, y2)
    seg_len = math.hypot(x2 - x1, y2 - y1)
    if seg_len < 1e-9:
        return img, [{"__note__": "测量直线退化（起点=终点），请检查直线来源", "__error__": True}]

    # ---- ③ 垂足 / 垂距 / 最近 / 最远 ----
    foot = _perpendicular_foot(point, a_pt, b_pt)
    vdist = math.hypot(point[0] - foot[0], point[1] - foot[1])
    near_pt = _nearest_on_segment(point, a_pt, b_pt)
    ndist = math.hypot(point[0] - near_pt[0], point[1] - near_pt[1])
    far_pt = a_pt if math.hypot(point[0] - a_pt[0], point[1] - a_pt[1]) >= \
        math.hypot(point[0] - b_pt[0], point[1] - b_pt[1]) else b_pt
    fdist = math.hypot(point[0] - far_pt[0], point[1] - far_pt[1])

    # ---- ④ 角度：α = 点→垂足 连线与水平线夹角（上方为正 / 下方为负）----
    alpha = math.degrees(math.atan2(-(foot[1] - point[1]), foot[0] - point[0])) if vdist > 1e-9 else 0.0
    rng = str(p.get("pl_angle_range", ANGLE_RANGES[0]) or ANGLE_RANGES[0])
    if rng not in ANGLE_RANGES:
        rng = ANGLE_RANGES[0]
    angle = alpha
    if rng == "-90~90":
        if angle > 90.0:
            angle -= 180.0
        elif angle <= -90.0:
            angle += 180.0
    line_angle = math.degrees(math.atan2(-(y2 - y1), x2 - x1))
    if line_angle > 90.0:
        line_angle -= 180.0
    elif line_angle <= -90.0:
        line_angle += 180.0

    info = {
        "测量点X": round(point[0], 2), "测量点Y": round(point[1], 2),
        "直线起点X": round(x1, 2), "直线起点Y": round(y1, 2),
        "直线终点X": round(x2, 2), "直线终点Y": round(y2, 2),
        "测量直线角度": round(line_angle, 2),
        "垂足点X": round(foot[0], 2), "垂足点Y": round(foot[1], 2),
        "垂线角度": round(angle, 2),
        "垂直距离": round(vdist, 3),
        "最近距离": round(ndist, 3),
        "最远距离": round(fdist, 3),
        "角度量程": rng,
        "提示": notes,
        "__geo__": {"points": [{"x": foot[0], "y": foot[1]}],
                    "lines": [{"x1": x1, "y1": y1, "x2": x2, "y2": y2, "angle": line_angle}],
                    "circles": []},
    }
    return img, [info]


# --------------------------------------------------------------------------- 显示 / 日志 / 校验
def _draw_point_line(display, results, params):
    """不往图像里画（主画布由 measure_overlay 在屏幕坐标画；此处留空防重复）。"""
    return


def _format_point_line(results):
    if not results:
        return "无结果"
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict):
        return "无结果"
    if info.get("__error__"):
        return str(info.get("__note__") or "错误")
    text = "垂距 {0:.2f}  垂线角 {1:.1f}°  垂足 ({2:.1f},{3:.1f})".format(
        float(info.get("垂直距离") or 0), float(info.get("垂线角度") or 0),
        float(info.get("垂足点X") or 0), float(info.get("垂足点Y") or 0))
    extra = info.get("提示") or []
    if extra:
        text += "  ← " + "；".join(str(x) for x in extra)
    return text


def validate_point_line(params):
    fixed, notes = dict(params or {}), []
    for key, label, allowed in (("pl_point_mode", "点输入方式", MODE_POINT),
                                ("pl_line_mode", "线输入方式", MODE_LINE),
                                ("pl_angle_range", "输出角度范围", ANGLE_RANGES)):
        got = str(fixed.get(key, allowed[0]) or allowed[0])
        if got not in allowed:
            notes.append("{0}「{1}」非法，已改为「{2}」".format(label, got, allowed[0]))
            got = allowed[0]
        fixed[key] = got
    for key in ("pl_point_idx", "pl_line_idx", "pl_lp1_idx", "pl_lp2_idx"):
        try:
            got = int(round(float(fixed.get(key, 1))))
        except Exception:
            got = 1
        want = max(1, min(9, got))
        if want != got:
            notes.append("{0} 应在 1~9，已改为 {1}".format(key, want))
        fixed[key] = want
    for key, label, allowed in (("pl_point_src", "点来源", SOURCE_OPTIONS),
                                ("pl_line_src", "线来源", SOURCE_OPTIONS),
                                ("pl_lp1_src", "线起点来源", SOURCE_OPTIONS),
                                ("pl_lp2_src", "线终点来源", SOURCE_OPTIONS)):
        got = str(fixed.get(key, allowed[0]) or allowed[0])
        if got not in allowed:
            notes.append("{0}「{1}」非法，已改为「{2}」".format(label, got, allowed[0]))
            got = allowed[0]
        fixed[key] = got
    fixed["pl_show_text"] = bool(fixed.get("pl_show_text", True))
    return fixed, notes, []


POINT_LINE_SPECS = (
    {
        "name": "点线测量",
        "run": point_line,
        "draw": _draw_point_line,
        "format_result": _format_point_line,
        "validate": validate_point_line,
        # ★ 2026.12.13 用户拍板：窗口形态照「点点测量」（整体搬运 + 两路订阅 + 显示结果数值区）
        "ui": {"roi": "none",
               "params_group": "basic",
               "basic_title": "点线测量参数",
               "display_judge_title": "结果判断与结果展示",
               "result_fields": (("垂直距离", "垂直距离"), ("垂线角度", "垂线角度"),
                                 ("垂足点X", "垂足 X"), ("垂足点Y", "垂足 Y"),
                                 ("最近距离", "最近距离"), ("最远距离", "最远距离"),
                                 ("测量点X", "测量点 X"), ("测量点Y", "测量点 Y"),
                                 ("测量直线角度", "直线角度"))},
        "wants_geo": True,
        "max_inputs": 2,
        "param_specs": [
            # ---- 点输入 ----
            ("pl_point_mode", "点输入方式", "combo",
             {"options": list(MODE_POINT), "default": MODE_POINT[0]}),
            ("pl_point_src", "点来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": AUTO,
              "visible_when": ("pl_point_mode", ["按点"])}),
            ("pl_point_idx", "点序号（按点时用）", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pl_point_mode", ["按点"])}),
            ("pl_point_x", "点X（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pl_point_mode", ["按坐标"])}),
            ("pl_point_y", "点Y（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pl_point_mode", ["按坐标"])}),
            # ---- 线输入 ----
            ("pl_line_mode", "线输入方式", "combo",
             {"options": list(MODE_LINE), "default": MODE_LINE[0]}),
            ("pl_line_src", "直线来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": AUTO,
              "visible_when": ("pl_line_mode", ["按线"])}),
            ("pl_line_idx", "直线序号（按线时用）", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pl_line_mode", ["按线"])}),
            ("pl_lp1_src", "线起点来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": INPUT_SOURCES[0],
              "visible_when": ("pl_line_mode", ["按点"])}),
            ("pl_lp1_idx", "线起点序号", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pl_line_mode", ["按点"])}),
            ("pl_lp2_src", "线终点来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": INPUT_SOURCES[1],
              "visible_when": ("pl_line_mode", ["按点"])}),
            ("pl_lp2_idx", "线终点序号", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pl_line_mode", ["按点"])}),
            ("pl_line_x1", "直线起点X（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pl_line_mode", ["按坐标"])}),
            ("pl_line_y1", "直线起点Y（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pl_line_mode", ["按坐标"])}),
            ("pl_line_x2", "直线终点X（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 100.0,
              "visible_when": ("pl_line_mode", ["按坐标"])}),
            ("pl_line_y2", "直线终点Y（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pl_line_mode", ["按坐标"])}),
            # ---- 运行参数 ----
            ("pl_coord_sys", "坐标系选择", "combo",
             {"options": list(COORD_SYSTEMS), "default": COORD_SYSTEMS[0]}),
            ("pl_angle_range", "输出角度范围", "combo",
             {"options": list(ANGLE_RANGES), "default": ANGLE_RANGES[0]}),
            # ---- 显示 ----
            ("pl_show_text", "显示距离与角度", "bool", {"default": True, "group": "display"}),
        ],
    },
)
