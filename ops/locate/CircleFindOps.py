# -*- coding: utf-8 -*-
"""「圆查找」（定位类）—— 批次7 目标3-M3。

设计：`plan/VisionFlowNode_批次7目标3-M3_圆查找与点圆测量_技术设计_2026.12.14.md` §一。

卡尺形态（用户 2026.12.14 图 1 口径）：
    · 一个**圆**（= 卡尺内边，半径 `cf_r_in`）+ 圆周上的 N 个**矩形卡尺**（从内圆**向外**到外圆 `cf_r_out`）；
    · 检测区域 ROI = 所有矩形框的**外接圆**（圆心同、半径 = `cf_r_out`）；
    · 画布上：圆心手柄可平移、圆上的手柄可缩放圆（半径）、矩形角上的手柄可调矩形长宽。
算法：扇环/圆周均布卡尺 → 沿径向取灰度剖面 → 梯度 → 极性 + 阈值 → 边缘类型选一点 → 亚像素
      → 剔除离群 → 最小二乘 / huber / tukey 拟合圆 → 输出圆 + 圆心几何（圆心同时进 points）。
"""
import math

import cv2
import numpy as np

# ---- 颜色（BGR，结果层：图像层 cv2 画） ----
_COLOR_LINE = (0, 255, 0)       # 结果圆：绿
_COLOR_CENTER = (0, 0, 255)     # 圆心：红（2px 圆点）
_COLOR_POINTS = (0, 255, 0)     # 轮廓点：绿叉
_COLOR_ROI = (0, 160, 255)      # 检测区域（外接圆）：实橙黄（RGB 255,160,0）
_COLOR_TEXT = (255, 255, 255)

EDGE_TYPES = ("最强", "第一条", "最后一条")
POLARITIES = ("任意", "黑到白", "白到黑")
FIT_INITS = ("局部", "全局")
FIT_MODES = ("最小二乘", "huber", "tukey")


# ------------------------------------------------------------------ 工具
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


def _bilinear(gray, x, y):
    """灰度双线性插值（越界返回 0）。"""
    h, w = gray.shape[:2]
    if x < 0 or y < 0 or x > w - 1 or y > h - 1:
        return 0.0
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(x0 + 1, w - 1), min(y0 + 1, h - 1)
    fx, fy = x - x0, y - y0
    a = float(gray[y0, x0]); b = float(gray[y0, x1])
    c = float(gray[y1, x0]); d = float(gray[y1, x1])
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _gray_of(img):
    if img is None:
        return None
    if len(img.shape) == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _resolve(params, size):
    """解析 ROI：圆心/内径/外径/起始角/角度范围/卡尺数量/投影宽度。

    `cf_cx/cy/r_in/r_out` 若为 -1 表示**自动**（按当前图尺寸），避免"无图创建/换图"越界。
    """
    w, h = int(size[0]), int(size[1])
    cx = _f(params.get("cf_cx"), -1.0)
    cy = _f(params.get("cf_cy"), -1.0)
    if cx < 0:
        cx = (w - 1) / 2.0
    if cy < 0:
        cy = (h - 1) / 2.0
    side = float(min(w, h))
    # ★ 2026.12.14 用户拍板：圆 = 卡尺**中线**（矩形中心过圆）
    #   ⇒ 参数 = 圆半径 cf_radius + 卡尺高 cf_height；ROI 外接圆 = 半径 + 高/2
    r = _f(params.get("cf_radius"), -1.0)
    h = _f(params.get("cf_height"), -1.0)
    # 旧工程/旧节点（cf_r_in / cf_r_out）自动迁移：半径=中点、高=外径−内径
    if r <= 0 and ("cf_r_in" in params or "cf_r_out" in params):
        _ri = _f(params.get("cf_r_in"), -1.0)
        _ro = _f(params.get("cf_r_out"), -1.0)
        if _ri > 0 and _ro > _ri:
            r = (_ri + _ro) / 2.0
            h = _ro - _ri
    if r <= 0:
        r = max(4.0, side * 0.30)
    if h <= 0:
        h = max(4.0, r * 0.5)
    h = min(h, max(2.0, 2.0 * r - 2.0))
    r_in = max(0.0, r - h / 2.0)
    r_out = r + h / 2.0
    start = _f(params.get("cf_angle_start"), 0.0)
    sweep = _f(params.get("cf_angle_sweep"), 360.0)
    sweep = max(1.0, min(360.0, sweep))
    count = max(3, _i(params.get("cf_count"), 36))
    width = max(1.0, _f(params.get("cf_width"), 3.0))
    return {"cx": cx, "cy": cy, "r": r, "h": h, "r_in": r_in, "r_out": r_out,
            "start": start, "sweep": sweep, "count": count, "width": width}


def _angles(geo):
    n = geo["count"]
    if geo["sweep"] >= 359.999:
        return [geo["start"] + 360.0 * i / n for i in range(n)]
    return [geo["start"] + geo["sweep"] * (i + 0.5) / n for i in range(n)]


def _peaks(profile, r0, step, polarity, threshold, edge_type):
    """在剖面里找边缘：返回 [(r, grad_mag)]。"""
    if profile is None or len(profile) < 3:
        return []
    g = np.gradient(np.asarray(profile, dtype=float))
    n = len(g)
    cand = []
    for i in range(1, n - 1):
        gi = g[i]
        if polarity == "黑到白":
            ok = gi > threshold
        elif polarity == "白到黑":
            ok = gi < -threshold
        else:
            ok = abs(gi) > threshold
        if not ok:
            continue
        if not (abs(gi) >= abs(g[i - 1]) and abs(gi) >= abs(g[i + 1])):
            continue
        # 亚像素（抛物线）
        denom = g[i - 1] - 2.0 * g[i] + g[i + 1]
        delta = 0.0
        if abs(denom) > 1e-9:
            delta = 0.5 * (g[i - 1] - g[i + 1]) / denom
            delta = max(-0.5, min(0.5, delta))
        r = r0 + (i + delta) * step
        cand.append((r, abs(gi)))
    if not cand:
        return []
    if edge_type == "最强":
        return [max(cand, key=lambda c: c[1])]
    if edge_type == "第一条":
        return [min(cand, key=lambda c: c[0])]
    return [max(cand, key=lambda c: c[0])]


def _fit_circle(points, weights=None):
    """Kasa 最小二乘圆拟合；weights 为可选权重数组。"""
    arr = np.asarray(points, dtype=float)
    if arr.shape[0] < 3:
        return None
    x, y = arr[:, 0], arr[:, 1]
    if weights is None:
        w = np.ones(arr.shape[0], dtype=float)
    else:
        w = np.asarray(weights, dtype=float)
    A = np.c_[x, y, np.ones(arr.shape[0])]
    b = -(x * x + y * y)
    try:
        sol, _res, _rk, _sv = np.linalg.lstsq(A * w[:, None], b * w, rcond=None)
    except Exception:
        return None
    D, E, F = sol
    cx, cy = -D / 2.0, -E / 2.0
    r2 = cx * cx + cy * cy - F
    if r2 <= 0:
        return None
    return cx, cy, math.sqrt(r2)


def _residuals(points, circle):
    cx, cy, r = circle
    arr = np.asarray(points, dtype=float)
    d = np.hypot(arr[:, 0] - cx, arr[:, 1] - cy) - r
    return np.abs(d)


def _robust_fit(points, circle, mode, iters=10):
    """IRLS：huber / tukey；最小二乘直接返回。"""
    if mode == "最小二乘" or circle is None:
        return circle
    cur = circle
    for _ in range(iters):
        res = _residuals(points, cur)
        if mode == "huber":
            c = 2.0
            w = np.where(res <= c, 1.0, c / np.maximum(res, 1e-9))
        else:  # tukey
            c = 4.0
            w = np.where(res < c, (1.0 - (res / c) ** 2) ** 2, 0.0)
        if float(np.sum(w > 1e-9)) < 3:
            break
        nxt = _fit_circle(points, w)
        if nxt is None:
            break
        cur = nxt
    return cur


# ------------------------------------------------------------------ 运行
def circle_find(detector, img, roi, params, geo=None):
    """圆查找入口：返回 (原图透传, [结果 dict])。"""
    p = dict(params or {})
    if img is None:
        return img, [{"__error__": True, "__note__": "圆查找：没有输入图像"}]
    h, w = img.shape[:2]
    gray = _gray_of(img)
    geo_p = _resolve(p, (w, h))
    cx, cy = geo_p["cx"], geo_p["cy"]
    r_in, r_out = geo_p["r_in"], geo_p["r_out"]
    if r_out <= r_in + 1e-6:
        return img, [{"__error__": True,
                      "__note__": "圆查找：卡尺高必须大于 0（当前 半径 {0:.1f} / 高 {1:.1f}）".format(
                          geo_p.get("r", 0.0), geo_p.get("h", 0.0))}]

    edge_type = _choice(p, "cf_edge_type", EDGE_TYPES, EDGE_TYPES[0])
    polarity = _choice(p, "cf_polarity", POLARITIES, POLARITIES[0])
    threshold = max(0.0, _f(p.get("cf_edge_th"), 20.0))
    ksize = max(1, _i(p.get("cf_filter"), 1))
    count = geo_p["count"]
    width = geo_p["width"]

    # 剖面采样参数：从内径到外径，分布 n 个采样点
    n_samples = max(8, int(round(r_out - r_in)) + 1)
    step = (r_out - r_in) / float(n_samples - 1)
    angles = _angles(geo_p)
    tang = [(-math.sin(math.radians(a)), math.cos(math.radians(a))) for a in angles]

    pts = []
    for idx, ang in enumerate(angles):
        rad = math.radians(ang)
        ux, uy = math.cos(rad), math.sin(rad)
        tx, ty = tang[idx]
        prof = []
        for j in range(n_samples):
            r = r_in + j * step
            base_x = cx + ux * r
            base_y = cy + uy * r
            s = 0.0
            # 环向按宽度平均（3~5 个采样）
            offsets = (-0.5, 0.0, 0.5) if width <= 3 else (-0.5, -0.25, 0.0, 0.25, 0.5)
            for off in offsets:
                s += _bilinear(gray, base_x + tx * off * width, base_y + ty * off * width)
            prof.append(s / len(offsets))
        prof = np.asarray(prof, dtype=float)
        if ksize >= 3:
            k = ksize if ksize % 2 == 1 else ksize + 1
            # ★ 2026.12.14：边缘平滑（边界用端点值填充）—— 否则 np.convolve 补零会在
            #   剖面两端造出假的强梯度、把边缘拉向 r_in（实测 filter=5 半径被拉小 8px）
            _pad = np.pad(prof, k // 2, mode="edge")
            prof = np.convolve(_pad, np.ones(k) / k, mode="valid")
        for (r, _mag) in _peaks(prof, r_in, step, polarity, threshold, edge_type):
            if r < 0:
                continue
            pts.append((cx + ux * r, cy + uy * r))

    if len(pts) < 3:
        return img, [{"__error__": True,
                      "__note__": "有效边缘点不足 3 个（当前极性「{0}」，有效点 {1}；可改「任意」/调阈值/检查内外径）".format(
                          polarity, len(pts))}]

    # 角度范围过滤（相对起始角）
    if geo_p["sweep"] < 359.999:
        keep = []
        for (x, y) in pts:
            a = math.degrees(math.atan2(y - cy, x - cx))
            rel = (a - geo_p["start"]) % 360.0
            if rel <= geo_p["sweep"] + 1e-6:
                keep.append((x, y))
        pts = keep
        if len(pts) < 3:
            return img, [{"__error__": True, "__note__": "扇区内有效边缘点不足 3 个"}]

    # 初始拟合：局部（子集选优） / 全局
    fit_init = _choice(p, "cf_fit_init", FIT_INITS, FIT_INITS[0])
    coarse = bool(p.get("cf_coarse", False))
    downsample = max(1, _i(p.get("cf_downsample"), 1))
    if coarse:
        pts_use = pts[::downsample]
        if len(pts_use) < 3:
            pts_use = pts
    else:
        pts_use = pts
    if fit_init == "局部" and len(pts_use) >= 6:
        best = None
        for stride in (2, 3, 4):
            sub = pts_use[::stride]
            c = _fit_circle(sub)
            if c is None:
                continue
            med = float(np.median(_residuals(pts_use, c)))
            if best is None or med < best[0]:
                best = (med, c)
        circle = best[1] if best else _fit_circle(pts_use)
    else:
        circle = _fit_circle(pts_use)
    if circle is None:
        return img, [{"__error__": True, "__note__": "圆查找：拟合失败（点数 {0}）".format(len(pts))}]

    fit_mode = _choice(p, "cf_fit_mode", FIT_MODES, FIT_MODES[0])
    circle = _robust_fit(pts_use, circle, fit_mode)

    # 剔除离群：按数量上限 + 距离阈值
    rej_pts = max(0, _i(p.get("cf_reject_pts"), 3))
    rej_dist = max(0.0, _f(p.get("cf_reject_dist"), 3.0))
    if rej_pts > 0 and rej_dist > 0:
        res = _residuals(pts_use, circle)
        bad = [i for i in np.argsort(-res) if res[i] > rej_dist][:rej_pts]
        if bad:
            badset = set(int(i) for i in bad)
            kept = [pt for i, pt in enumerate(pts_use) if i not in badset]
            if len(kept) >= 3:
                nc = _fit_circle(kept)
                if nc is not None:
                    circle = _robust_fit(kept, nc, fit_mode)
                    pts_use = kept

    fcx, fcy, fr = circle
    res = _residuals(pts_use, circle)
    fit_err = float(np.sqrt(np.mean(res ** 2))) if len(res) else 0.0

    # 半径合格（NG 不报错）
    judged = bool(p.get("cf_judge_r", False))
    rmin = _f(p.get("cf_r_min"), 0.0)
    rmax = _f(p.get("cf_r_max"), 4096.0)
    radius_ok = (not judged) or (rmin <= fr <= rmax)

    info = {
        "圆心X": round(float(fcx), 3),
        "圆心Y": round(float(fcy), 3),
        "圆半径": round(float(fr), 3),
        "内径": round(float(geo_p.get("r_in", 0.0)), 3),
        "起始角": round(float(geo_p["start"]), 2),
        "角度范围": round(float(geo_p["sweep"]), 2),
        "拟合误差": round(fit_err, 4),
        "边缘点个数": int(len(pts_use)),
        "半径合格": bool(radius_ok),
        "轮廓点": [{"x": round(float(x), 2), "y": round(float(y), 2)} for (x, y) in pts_use],
        "检测区域": {"cx": round(float(cx), 2), "cy": round(float(cy), 2), "r": round(float(r_out), 2)},
    }
    if not radius_ok:
        info["提示"] = ["半径 {0:.2f} 不在合格范围 [{1:.2f}, {2:.2f}]".format(fr, rmin, rmax)]
    info["__geo__"] = {
        "points": [{"x": round(float(fcx), 3), "y": round(float(fcy), 3),
                    "src": "圆查找", "kind": "circle_center"}],
        "circles": [{"cx": round(float(fcx), 3), "cy": round(float(fcy), 3), "r": round(float(fr), 3),
                     "r_in": round(float(geo_p.get("r_in", 0.0)), 3),
                     "start": round(float(geo_p["start"]), 2),
                     "sweep": round(float(geo_p["sweep"]), 2)}],
        "lines": [],
    }
    return img, [info]


# ------------------------------------------------------------------ 显示/日志/校验
def _lw(display):
    """线宽（图像尺寸派生）—— 与顶点/直线查找一致。"""
    try:
        h, w = display.shape[:2]
        return max(1, int(round(min(w, h) / 400.0)))
    except Exception:
        return 1


def _draw_circle_find(display, results, params):
    """★ 2026.12.14 用户拍板：圆查找的**结果**画在结果层（执行后一直显示，不依赖选中）。

    结果圆（绿）+ 圆心（红点 2px）常显；`cf_show_roi` 外接圆（实橙黄）；
    `cf_show_points` 轮廓点（绿叉）；`cf_show_text` 文字（ASCII，cv2 不支持中文）。
    卡尺骨架/手柄仍在编辑层（caliper_edit）。
    """
    if display is None or not results:
        return
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict) or info.get("__error__"):
        return
    try:
        lw = _lw(display)
        cx, cy = float(info["圆心X"]), float(info["圆心Y"])
        r = float(info["圆半径"])
        cv2.circle(display, (int(round(cx)), int(round(cy))), max(1, int(round(r))),
                   _COLOR_LINE, lw, cv2.LINE_AA)
        cv2.circle(display, (int(round(cx)), int(round(cy))), 2, _COLOR_CENTER, -1, cv2.LINE_AA)
        if params.get("cf_show_roi", False):
            roi = info.get("检测区域") or {}
            try:
                rr = float(roi.get("r"))
                rx = float(roi.get("cx", cx))
                ry = float(roi.get("cy", cy))
                cv2.circle(display, (int(round(rx)), int(round(ry))), max(1, int(round(rr))),
                           _COLOR_ROI, max(2, lw * 2), cv2.LINE_AA)
            except Exception:
                pass
        if params.get("cf_show_points", False):
            for p in info.get("轮廓点") or []:
                try:
                    cv2.drawMarker(display, (int(round(p["x"])), int(round(p["y"]))),
                                   _COLOR_POINTS, cv2.MARKER_TILTED_CROSS,
                                   max(5, 8 * lw), max(1, lw), cv2.LINE_AA)
                except Exception:
                    continue
        if params.get("cf_show_text", True):
            text = "C {0:.1f},{1:.1f}  R {2:.2f}  E {3:.2f}".format(
                cx, cy, r, float(info.get("拟合误差") or 0.0))
            org = (max(0, int(round(cx - r))), max(12, int(round(cy - r)) - 6))
            try:
                (tw, tht), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                cv2.rectangle(display, (org[0] - 3, org[1] - tht - 3),
                              (org[0] + tw + 3, org[1] + 3), (0, 0, 0), -1)
            except Exception:
                pass
            cv2.putText(display, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        _COLOR_TEXT, 1, cv2.LINE_AA)
    except Exception:
        return


def _format_circle_find(results):
    if not results:
        return "无结果"
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict):
        return "无结果"
    if info.get("__error__"):
        return str(info.get("__note__") or "错误")
    return "圆心 ({0:.2f}, {1:.2f})  半径 {2:.2f}  误差 {3:.2f}  边缘点 {4}".format(
        _f(info.get("圆心X")), _f(info.get("圆心Y")), _f(info.get("圆半径")),
        _f(info.get("拟合误差")), _i(info.get("边缘点个数")))


def validate_circle_find(params):
    fixed, notes = dict(params or {}), []
    for key, label, allowed in (("cf_edge_type", "边缘类型", EDGE_TYPES),
                                ("cf_polarity", "边缘极性", POLARITIES),
                                ("cf_fit_init", "初始拟合", FIT_INITS),
                                ("cf_fit_mode", "拟合方式", FIT_MODES)):
        value = str(fixed.get(key, "") or "")
        if value not in allowed:
            fixed[key] = allowed[0]
            notes.append("{0}「{1}」无效 ⇒ 改用「{2}」".format(label, value, allowed[0]))
    for key, label, lo, hi, dflt in (
            ("cf_radius", "圆半径", -1, 99999, -1),
            ("cf_height", "卡尺高", -1, 99999, -1),
            ("cf_count", "卡尺数量", 3, 720, 36),
            ("cf_width", "投影宽度", 1, 400, 3),
            ("cf_edge_th", "边缘阈值", 0, 255, 20),
            ("cf_filter", "滤波尺寸", 1, 31, 1),
            ("cf_reject_pts", "剔除点数", 0, 200, 3),
            ("cf_reject_dist", "剔除距离", 0.0, 1000.0, 3.0),
            ("cf_angle_sweep", "角度范围", 1.0, 360.0, 360.0),
            ("cf_downsample", "下采样系数", 1, 16, 1)):
        try:
            v = float(fixed.get(key, dflt))
        except Exception:
            fixed[key] = dflt
            notes.append("{0} 非法 ⇒ 用默认 {1}".format(label, dflt))
            continue
        if lo < 0 and v == lo:
            fixed[key] = v          # -1 = 自动，合法
            continue
        v2 = max(lo, min(hi, v))
        if abs(v2 - v) > 1e-9:
            fixed[key] = v2
            notes.append("{0}→{1}".format(label, v2))
        else:
            fixed[key] = v2
    return fixed, notes[:1], []


CIRCLE_FIND_SPECS = (
    {
        "name": "圆查找",
        "run": circle_find,
        "draw": _draw_circle_find,
        "format_result": _format_circle_find,
        "validate": validate_circle_find,
        "ui": {"roi": "none", "caliper_edit": "circle_find", "new_defaults": "circle_find",
               "display_judge_title": "结果判断与结果展示",
               "result_fields": (("圆心X", "圆心 X"), ("圆心Y", "圆心 Y"),
                                 ("圆半径", "圆半径"), ("内径", "内径"),
                                 ("起始角", "起始角"), ("角度范围", "角度范围"),
                                 ("拟合误差", "拟合误差"), ("边缘点个数", "边缘点个数"),
                                 ("半径合格", "半径合格")),
               "fold": {"label": "卡尺与拟合",
                        "keys": ("cf_cx", "cf_cy", "cf_radius", "cf_height",
                                 "cf_angle_start", "cf_angle_sweep", "cf_count", "cf_width")}},
        "wants_geo": True,
        "param_specs": [
            # ---- ROI ----
            # ★ 用户 2026.12.14：对齐直线查找——运行参数页最前加「ROI 形状」（唯一选项）
            ("cf_shape", "ROI 形状", "combo", {"options": ["圆+基准圆"], "default": "圆+基准圆"}),
            ("cf_cx", "圆心X(-1=自动)", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("cf_cy", "圆心Y(-1=自动)", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("cf_radius", "圆半径(-1=自动)", "int", {"min": -1, "max": 99999, "default": 40}),
            ("cf_height", "卡尺高(-1=自动)", "int", {"min": -1, "max": 99999, "default": 20}),
            ("cf_angle_start", "起始角(°)", "float", {"min": -360.0, "max": 360.0, "default": 0.0}),
            ("cf_angle_sweep", "角度范围(°)", "float", {"min": 1.0, "max": 360.0, "default": 360.0}),
            # ---- 卡尺 ----
            ("cf_count", "卡尺数量", "int", {"min": 3, "max": 720, "default": 10}),
            ("cf_width", "投影宽度", "int", {"min": 1, "max": 400, "default": 10}),
            # ---- 边缘 ----
            ("cf_edge_type", "边缘类型", "combo", {"options": list(EDGE_TYPES), "default": EDGE_TYPES[0]}),
            ("cf_polarity", "边缘极性", "combo", {"options": list(POLARITIES), "default": POLARITIES[0]}),
            ("cf_edge_th", "边缘阈值", "int", {"min": 0, "max": 255, "default": 20}),
            ("cf_filter", "滤波尺寸", "int", {"min": 1, "max": 31, "default": 1}),
            # ---- 剔除 ----
            ("cf_reject_pts", "剔除点数", "int", {"min": 0, "max": 200, "default": 3}),
            ("cf_reject_dist", "剔除距离", "float", {"min": 0.0, "max": 1000.0, "default": 3.0}),
            # ---- 初定位 ----
            ("cf_coarse", "初定位", "bool", {"default": False}),
            ("cf_downsample", "下采样系数", "int",
             {"min": 1, "max": 16, "default": 1, "visible_when": ("cf_coarse", [True])}),
            # ---- 拟合 ----
            ("cf_fit_init", "初始拟合", "combo", {"options": list(FIT_INITS), "default": FIT_INITS[0]}),
            ("cf_fit_mode", "拟合方式", "combo", {"options": list(FIT_MODES), "default": FIT_MODES[0]}),
            # ---- 判断 ----
            ("cf_judge_r", "半径合格", "bool", {"default": False}),
            ("cf_r_min", "最小半径", "float",
             {"min": 0.0, "max": 99999.0, "default": 0.0, "visible_when": ("cf_judge_r", [True])}),
            ("cf_r_max", "最大半径", "float",
             {"min": 0.0, "max": 99999.0, "default": 4096.0, "visible_when": ("cf_judge_r", [True])}),
            # ---- 显示 ----
            ("cf_show_caliper", "显示卡尺形状", "bool", {"default": True, "group": "display"}),
            ("cf_show_points", "显示轮廓点", "bool", {"default": False, "group": "display"}),
            ("cf_show_text", "显示结果文字", "bool", {"default": True, "group": "display"}),
            ("cf_show_roi", "显示检测区域", "bool", {"default": False, "group": "display"}),
        ],
    },
)
