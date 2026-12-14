# -*- coding: utf-8 -*-
"""「点圆测量」（测量类）—— 批次7 目标3-M3。

设计：`plan/VisionFlowNode_批次7目标3-M3_圆查找与点圆测量_技术设计_2026.12.14.md` §二（依据 VM 手册 §13.3.3）。

输入两路：点（顶点查找 / 圆查找圆心 / 其他点）+ 圆（圆查找 / 按参数手填）。
输出：中心距离（点到圆心的连线长度）· 最近距离（到圆周最近）· 最远距离（到圆周最远）· 角度。
最近点/最远点同时写进几何（`kind=circle_nearest` / `circle_farthest`），输入圆透传。
包含：点 按点/按坐标；圆 按圆/按参数；**来源自动匹配**（与点线测量同构）。
"""
import math

from core import ImageOps  # noqa: F401  (保持与其它节点一致的导入习惯)

MODE_POINT = ("按点", "按坐标")
MODE_CIRCLE = ("按圆", "按参数")
AUTO = "自动"
SOURCE_OPTIONS = (AUTO, "输入1", "输入2")
ANGLE_RANGES = ("-180~180", "-90~90")


def _f(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return float(default)


def _i(value, default=0):
    try:
        return int(round(float(value)))
    except Exception:
        return int(default)


def _choice(params, key, options, default=None):
    value = str(params.get(key, "") or "")
    if value in options:
        return value
    return default if default is not None else options[0]


def _bundles(geo):
    data = geo if isinstance(geo, dict) else {}
    inputs = data.get("inputs")
    if isinstance(inputs, (list, tuple)) and inputs:
        return [("输入{0}".format(i + 1), b if isinstance(b, dict) else {})
                for i, b in enumerate(inputs)]
    return [("合并输入", data)]


def _auto_circle_label(geo):
    """自动模式下"圆会取哪一路"——只给点来源做避让用（不报错）。"""
    for label, b in _bundles(geo):
        if b.get("circles"):
            return label
    return None


def _resolve_point_bundle(geo, src, avoid_label=None):
    """★ 2026.12.14 用户拍板：自动点点来源的优先级 ——
    ① 优先「有点、没圆」的纯点路（顶点查找/点点测量…）；
    ② 若各路都同时有点+圆（例如两路都是圆查找），取**与圆不同的一路**；
    ③ 只有一路可用时才同路。
    手动「输入1/输入2」永远优先。"""
    bundles = _bundles(geo)
    if str(src) != AUTO:
        want = "输入2" if str(src) == "输入2" else "输入1"
        for label, b in bundles:
            if label == want or label == "合并输入":
                return b, label, None
        return None, "「{0}」".format(src), "「{0}」没有接上游".format(src)
    cands = [(label, b) for label, b in bundles if (b.get("points") or [])]
    if not cands:
        return None, "自动", "「自动」：上游没有任何一路产出点"
    pure = [(label, b) for label, b in cands if not (b.get("circles") or [])]
    other = [(label, b) for label, b in cands if label != avoid_label]
    if pure:
        label, b = max(pure, key=lambda c: len(c[1].get("points") or []))
    elif avoid_label and other:
        label, b = max(other, key=lambda c: len(c[1].get("points") or []))
        return b, label, "已自动把点来源设为「{0}」（避开圆来源「{1}」）".format(label, avoid_label)
    else:
        label, b = max(cands, key=lambda c: len(c[1].get("points") or []))
    return b, label, "已自动把点来源设为「{0}」".format(label)


def _resolve_circle_bundle(geo, src):
    bundles = _bundles(geo)
    if str(src) != AUTO:
        want = "输入2" if str(src) == "输入2" else "输入1"
        for label, b in bundles:
            if label == want or label == "合并输入":
                return b, label, None
        return None, "「{0}」".format(src), "「{0}」没有接上游".format(src)
    # ★ 2026.12.14：圆自动 = 按输入顺序取第一路有圆的（两路都是圆查找时＝输入1）
    for label, b in bundles:
        if b.get("circles"):
            return b, label, "已自动把圆来源设为「{0}」".format(label)
    return None, "自动", "「自动」：上游没有任何一路产出圆"


def _diag(geo):
    bundles = _bundles(geo)
    pts = [len(b.get("points") or []) for _l, b in bundles]
    cirs = [len(b.get("circles") or []) for _l, b in bundles]
    return "收到 {0} 路几何，各路点数 {1}，各路圆数 {2}".format(len(bundles), pts, cirs)


def _pick_point(geo, src, idx, avoid_label=None):
    bundle, label, note = _resolve_point_bundle(geo, src, avoid_label)
    if bundle is None:
        return None, note
    points = bundle.get("points") or []
    if not points:
        return None, "{0}上游没有产出点".format(label)
    k = max(1, _i(idx, 1)) - 1
    if k >= len(points):
        k = 0
        note = (note + "；" if note else "") + "{0}只有 {1} 个点，序号越界 ⇒ 已取第 1 个".format(label, len(points))
    try:
        pt = points[k]
        return (float(pt["x"]), float(pt["y"])), note
    except Exception:
        return None, "{0}的点数据不完整".format(label)


def _pick_circle(geo, src, idx):
    bundle, label, note = _resolve_circle_bundle(geo, src)
    if bundle is None:
        return None, None, note
    circles = bundle.get("circles") or []
    if not circles:
        return None, None, "{0}上游没有产出圆".format(label)
    k = max(1, _i(idx, 1)) - 1
    if k >= len(circles):
        k = 0
        note = (note + "；" if note else "") + "{0}只有 {1} 个圆，序号越界 ⇒ 已取第 1 个".format(label, len(circles))
    try:
        cir = circles[k]
        meta = {"r_in": cir.get("r_in"), "start": cir.get("start"), "sweep": cir.get("sweep")}
        return (float(cir["cx"]), float(cir["cy"]), float(cir["r"])), meta, note
    except Exception:
        return None, None, "{0}的圆数据不完整".format(label)


def _angle_of(p, c):
    """点相对圆心的方位角：水平向右 0°、上方为正、下方为负。"""
    return math.degrees(math.atan2(-(p[1] - c[1]), p[0] - c[0]))


def _in_angle_range(angle, rng):
    if rng == "-90~90":
        return -90.0 - 1e-6 <= angle <= 90.0 + 1e-6
    return -180.0 - 1e-6 <= angle <= 180.0 + 1e-6


def point_circle(detector, img, roi, params, geo=None):
    """点圆测量入口：返回 (原图透传, [结果 dict])。"""
    p = dict(params or {})
    notes = []
    pt_mode = _choice(p, "pc_point_mode", MODE_POINT, MODE_POINT[0])
    cir_mode = _choice(p, "pc_circle_mode", MODE_CIRCLE, MODE_CIRCLE[0])

    avoid_label = None
    if (pt_mode != "按坐标" and str(p.get("pc_point_src", AUTO)) == AUTO
            and cir_mode == "按圆" and str(p.get("pc_circle_src", AUTO)) == AUTO):
        avoid_label = _auto_circle_label(geo or {})

    if pt_mode == "按坐标":
        point = (_f(p.get("pc_point_x"), 0.0), _f(p.get("pc_point_y"), 0.0))
        point_src_label = "按坐标"
    else:
        point, note = _pick_point(geo or {}, p.get("pc_point_src", AUTO),
                                  p.get("pc_point_idx", 1), avoid_label=avoid_label)
        if note:
            notes.append(note)
        if point is None:
            return img, [{"__error__": True,
                          "__note__": "点来源「{0}」取不到点（{1}）".format(
                              p.get("pc_point_src", AUTO), _diag(geo or {}))}]
        point_src_label = None

    if cir_mode == "按参数":
        cx = _f(p.get("pc_cx"), 0.0)
        cy = _f(p.get("pc_cy"), 0.0)
        r = _f(p.get("pc_radius"), 0.0)
        circle = (cx, cy, r)
        cmeta = {"r_in": _f(p.get("pc_r_in"), 0.0),
                 "start": _f(p.get("pc_angle_start"), 0.0),
                 "sweep": _f(p.get("pc_angle_sweep"), 360.0)}
        if r <= 0:
            return img, [{"__error__": True, "__note__": "按参数模式：圆半径必须大于 0（当前 {0}）".format(r)}]
        circle_src_label = "按参数"
    else:
        circle, cmeta, note = _pick_circle(geo or {}, p.get("pc_circle_src", AUTO),
                                           p.get("pc_circle_idx", 1))
        if cmeta is None:
            cmeta = {}
        if note:
            notes.append(note)
        if circle is None:
            return img, [{"__error__": True,
                          "__note__": "圆来源「{0}」取不到圆（{1}）".format(
                              p.get("pc_circle_src", AUTO), _diag(geo or {}))}]
        circle_src_label = None

    px, py = point
    ccx, ccy, cr = circle
    dx, dy = px - ccx, py - ccy
    d = math.hypot(dx, dy)
    if d < 1e-9:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = dx / d, dy / d
    nearest_d = abs(d - cr)
    farthest_d = d + cr
    nearest_pt = (ccx + cr * ux, ccy + cr * uy)
    farthest_pt = (ccx - cr * ux, ccy - cr * uy)
    angle = 0.0 if d < 1e-9 else _angle_of(point, (ccx, ccy))

    ang_range = _choice(p, "pc_angle_range", ANGLE_RANGES, ANGLE_RANGES[0])
    if not _in_angle_range(angle, ang_range):
        return img, [{"__error__": True,
                      "__note__": "角度 {0:.1f}° 不在输出角度范围「{1}」内".format(angle, ang_range)}]

    info = {
        "测量点X": round(px, 3),
        "测量点Y": round(py, 3),
        "圆心X": round(ccx, 3),
        "圆心Y": round(ccy, 3),
        "圆半径": round(cr, 3),
        "圆内径": round(_f(cmeta.get("r_in", p.get("pc_r_in")), 0.0), 3),
        "圆起始角": round(_f(cmeta.get("start", p.get("pc_angle_start")), 0.0), 2),
        "圆角度范围": round(_f(cmeta.get("sweep", p.get("pc_angle_sweep")), 360.0), 2),
        "中心距离": round(d, 3),
        "最近距离": round(nearest_d, 3),
        "最远距离": round(farthest_d, 3),
        "角度": round(angle, 2),
    }
    if notes:
        info["提示"] = notes
    info["__geo__"] = {
        "points": [{"x": round(nearest_pt[0], 3), "y": round(nearest_pt[1], 3),
                    "src": "点圆测量", "kind": "circle_nearest"},
                   {"x": round(farthest_pt[0], 3), "y": round(farthest_pt[1], 3),
                    "src": "点圆测量", "kind": "circle_farthest"}],
        "circles": [{"cx": round(ccx, 3), "cy": round(ccy, 3), "r": round(cr, 3),
                     "r_in": round(_f(cmeta.get("r_in", p.get("pc_r_in")), 0.0), 3),
                     "start": round(_f(cmeta.get("start", p.get("pc_angle_start")), 0.0), 2),
                     "sweep": round(_f(cmeta.get("sweep", p.get("pc_angle_sweep")), 360.0), 2)}],
        "lines": [],
    }
    return img, [info]


def _draw_point_circle(display, results, params):
    """不往图像里画（主画布由 measure_overlay 在屏幕坐标画）。"""
    return


def _format_point_circle(results):
    if not results:
        return "无结果"
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict):
        return "无结果"
    if info.get("__error__"):
        return str(info.get("__note__") or "错误")
    return "中心 {0:.2f} 最近 {1:.2f} 最远 {2:.2f} 角 {3:.1f}°".format(
        _f(info.get("中心距离")), _f(info.get("最近距离")),
        _f(info.get("最远距离")), _f(info.get("角度")))


def validate_point_circle(params):
    fixed, notes = dict(params or {}), []
    for key, label, allowed in (("pc_point_mode", "点方式", MODE_POINT),
                                ("pc_circle_mode", "圆方式", MODE_CIRCLE),
                                ("pc_point_src", "点来源", SOURCE_OPTIONS),
                                ("pc_circle_src", "圆来源", SOURCE_OPTIONS),
                                ("pc_angle_range", "角度范围", ANGLE_RANGES)):
        value = str(fixed.get(key, "") or "")
        if not value:
            fixed[key] = allowed[0]      # 空值 = 旧工程/默认，静默用默认（不写纠正说明）
            continue
        if value not in allowed:
            fixed[key] = allowed[0]
            notes.append("{0}→{1}".format(label, allowed[0]))
    # ★ 用户 2026.12.14：日志列太窄 ⇒ 最多只带 1 条最短说明
    return fixed, notes[:1], []


POINT_CIRCLE_SPECS = (
    {
        "name": "点圆测量",
        "run": point_circle,
        "draw": _draw_point_circle,
        "format_result": _format_point_circle,
        "validate": validate_point_circle,
        "ui": {"roi": "none",
               "params_group": "basic",
               "basic_title": "点圆测量参数",
               "display_judge_title": "结果判断与结果展示",
               "result_fields": (("测量点X", "测量点 X"), ("测量点Y", "测量点 Y"),
                                 ("圆心X", "圆心 X"), ("圆心Y", "圆心 Y"),
                                 ("圆半径", "圆半径"), ("圆内径", "圆内径"),
                                 ("中心距离", "中心距离"), ("最近距离", "最近距离"),
                                 ("最远距离", "最远距离"), ("角度", "角度"))},
        "wants_geo": True,
        "max_inputs": 2,
        "param_specs": [
            # ---- 点输入 ----
            ("pc_point_mode", "点输入方式", "combo",
             {"options": list(MODE_POINT), "default": MODE_POINT[0]}),
            ("pc_point_src", "点来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": AUTO,
              "visible_when": ("pc_point_mode", ["按点"])}),
            ("pc_point_idx", "点序号（按点时用）", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pc_point_mode", ["按点"])}),
            ("pc_point_x", "点X（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_point_mode", ["按坐标"])}),
            ("pc_point_y", "点Y（按坐标）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_point_mode", ["按坐标"])}),
            # ---- 圆输入 ----
            ("pc_circle_mode", "圆输入方式", "combo",
             {"options": list(MODE_CIRCLE), "default": MODE_CIRCLE[0]}),
            ("pc_circle_src", "圆来源", "combo",
             {"options": list(SOURCE_OPTIONS), "default": AUTO,
              "visible_when": ("pc_circle_mode", ["按圆"])}),
            ("pc_circle_idx", "圆序号（按圆时用）", "int",
             {"min": 1, "max": 9, "default": 1, "visible_when": ("pc_circle_mode", ["按圆"])}),
            ("pc_cx", "圆心X（按参数）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            ("pc_cy", "圆心Y（按参数）", "float",
             {"min": -99999.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            ("pc_radius", "圆半径（按参数）", "float",
             {"min": 0.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            ("pc_r_in", "圆内径（默认0）", "float",
             {"min": 0.0, "max": 99999.0, "default": 0.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            ("pc_angle_start", "圆起始角(°)", "float",
             {"min": -360.0, "max": 360.0, "default": 0.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            ("pc_angle_sweep", "圆角度范围(°)", "float",
             {"min": 1.0, "max": 360.0, "default": 360.0,
              "visible_when": ("pc_circle_mode", ["按参数"])}),
            # ---- 运行参数 ----
            ("pc_angle_range", "输出角度范围", "combo",
             {"options": list(ANGLE_RANGES), "default": ANGLE_RANGES[0]}),
            # ---- 显示 ----
            ("pc_show_text", "显示距离与角度", "bool", {"default": True, "group": "display"}),
        ],
    },
)
