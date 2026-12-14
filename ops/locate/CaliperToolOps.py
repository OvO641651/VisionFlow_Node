# -*- coding: utf-8 -*-
"""「卡尺工具」（定位类）—— 批次7 目标3-M4（设计 v3.4.1）。

设计：`plan/VisionFlowNode_批次7目标3-M4_卡尺工具_技术设计_2026.12.14.md`（VM §13.2.24）。

独立节点：不是查找节点的内置卡尺。ROI（矩形 / 扇环）→ 投影成 1D 均值信号 → 一维差分滤波
→ 按极性找峰/谷 → 亚像素 → 评分（位置/间距/对比度/灰度）→ 排序输出边缘 / 边缘对。
输出：边缘点 / 边缘直线 / 边缘圆弧 / 测量宽度；几何写 `__geo__.points/lines/circles`。
"""
import math

import cv2
import numpy as np

_COLOR_EDGE = (0, 255, 0)
_COLOR_POINTS = (0, 255, 0)
_COLOR_ROI = (0, 160, 255)
_COLOR_TEXT = (255, 255, 255)

EDGE_MODES = ("单边缘", "边缘对")
POLARITIES = ("黑到白", "白到黑", "任意")
SORTS = ("分数降序", "分数升序", "方向正向", "方向逆向")
SHAPES = ("矩形", "扇环")
DIR_RECT = ("纵向投影", "横向投影")
DIR_FAN = ("径向投影", "环向投影")

# 单边评分项：(prefix, 名称, 仅边缘对?, 默认 x0,x1,xc, 默认曲线)
_SCORES_SINGLE = (
    ("pos", "位置", False, (0.0, 1.0, 3.0), "递减"),
    ("rpos", "相对位置", False, (-3.0, 1.0, 3.0), "递减"),
    ("npos", "归一位置", True, (0.0, 0.02, 0.1), "递减"),
    ("nrpos", "归一相对位置", True, (-0.1, 0.02, 0.1), "递减"),
    ("gap", "间距", True, (0.9, 1.0, 1.1), "递减"),
    ("gapd", "间距差", True, (-0.1, 0.01, 0.1), "递减"),
    ("con", "对比度", False, (0.0, 128.0, 255.0), "递增"),
    ("gray", "灰度", False, (0.0, 64.0, 128.0), "递增"),
)
_DOUBLE_CURVES = ("递增+递减", "递增+递增", "递减+递减", "递减+递增")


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


def _axes(angle_deg):
    a = math.radians(float(angle_deg or 0.0))
    u = (math.cos(a), math.sin(a))
    v = (-math.sin(a), math.cos(a))
    return u, v


def _clamp01(v):
    return max(0.0, min(1.0, float(v)))


def _single_score(v, curve, x0, x1, xc, y0, y1):
    """单边计分：递增=([x0,x1] 平 y0 → [x1,xc] 升到 y1)；递减=([x0,x1] 平 y1 → [x1,xc] 降到 y0)。"""
    x0, x1, xc = float(x0), float(x1), float(xc)
    if x1 <= x0:
        x1 = x0 + 1e-6
    if xc <= x1:
        xc = x1 + 1e-6
    y0, y1 = _clamp01(y0), _clamp01(y1)
    v = float(v)
    if curve == "递减":
        if v <= x1:
            return y1
        if v >= xc:
            return y0
        return y1 + (y0 - y1) * (v - x1) / (xc - x1)
    if v <= x1:
        return y0
    if v >= xc:
        return y1
    return y0 + (y1 - y0) * (v - x1) / (xc - x1)


def _double_score(v, curve, a, b):
    """双边计分：左右两个单边曲线取较小值（4 种组合：递增/递减）。"""
    c1, c2 = curve.split("+")
    left = _single_score(v, c1, a["x0"], a["x1"], a["xc"], a["y0"], a["y1"])
    right = _single_score(v, c2, b["xh0"], b["xh1"], b["xhc"], b["yh0"], b["yh1"])
    return min(left, right)


def _resolve(params, size):
    """解析 ROI（-1=自动）：返回 shape/cx/cy + 矩形(w,h,angle) 或 扇环(r_in,r_out,start,sweep)。"""
    p = params or {}
    try:
        w, h = int(size[0]), int(size[1])
    except Exception:
        w, h = 640, 480
    cx = _f(p.get("ct_cx"), -1.0)
    cy = _f(p.get("ct_cy"), -1.0)
    if cx < 0:
        cx = (w - 1) / 2.0
    if cy < 0:
        cy = (h - 1) / 2.0
    shape = _choice(p, "ct_shape", SHAPES, SHAPES[0])
    side = float(min(w, h))
    if shape == "扇环":
        r_in = _f(p.get("ct_r_in"), -1.0)
        r_out = _f(p.get("ct_r_out"), -1.0)
        if r_in <= 0:
            r_in = max(4.0, side * 0.15)
        if r_out <= r_in:
            r_out = max(r_in + 8.0, side * 0.30)
        return {"shape": shape, "cx": cx, "cy": cy, "r_in": r_in, "r_out": r_out,
                "start": _f(p.get("ct_start"), 0.0),
                "sweep": max(1.0, min(360.0, _f(p.get("ct_sweep"), 360.0)))}
    ww = _f(p.get("ct_w"), 120.0)
    hh = _f(p.get("ct_h"), 120.0)
    if ww < 4:
        ww = 4.0
    if hh < 4:
        hh = 4.0
    return {"shape": shape, "cx": cx, "cy": cy, "w": ww, "h": hh,
            "angle": _f(p.get("ct_angle"), 0.0)}


def _sample_profile(gray, geo, params):
    """返回 (prof, step, s0, ctx)。prof 为 1D 均值信号；s 为相对投影中心的像素坐标。"""
    cx, cy = geo["cx"], geo["cy"]
    ctx = {"geo": geo}
    if geo["shape"] == "矩形":
        u, v = _axes(geo.get("angle", 0.0))
        w, h = geo["w"], geo["h"]
        d = _choice(params, "ct_dir_rect", DIR_RECT, DIR_RECT[0])
        if d == "纵向投影":       # 沿高度（v）平均 → 剖面沿宽度（u）
            extent, perp = w, h
            axis, other = u, v
            ctx["dir"] = "纵向"
        else:                      # 沿宽度（u）平均 → 剖面沿高度（v）
            extent, perp = h, w
            axis, other = v, u
            ctx["dir"] = "横向"
        n = max(4, min(1024, int(round(extent))))
        m = max(3, min(64, int(round(perp))))
        step = extent / float(n - 1)
        prof = []
        for i in range(n):
            s = -extent / 2.0 + i * step
            base_x = cx + axis[0] * s
            base_y = cy + axis[1] * s
            acc = 0.0
            for j in range(m):
                t = -perp / 2.0 + (perp * j / float(m - 1) if m > 1 else 0.0)
                acc += _bilinear(gray, base_x + other[0] * t, base_y + other[1] * t)
            prof.append(acc / m)
        ctx["extent"] = extent
        return np.asarray(prof, dtype=float), step, -extent / 2.0, ctx

    # 扇环
    r_in, r_out = geo["r_in"], geo["r_out"]
    start, sweep = geo["start"], geo["sweep"]
    r_mid = (r_in + r_out) / 2.0
    d = _choice(params, "ct_dir_fan", DIR_FAN, DIR_FAN[0])
    mid_ang = start + sweep / 2.0
    if d == "径向投影":            # 沿角度平均 → 剖面沿半径
        extent = r_out - r_in
        n = max(8, min(1024, int(round(extent))))
        m = max(8, min(180, int(round(sweep / 360.0 * 2 * math.pi * max(1.0, r_mid) / 4.0))))
        prof = []
        for i in range(n):
            s = -extent / 2.0 + i * (extent / float(n - 1))
            r = r_mid + s
            acc = 0.0
            for j in range(m):
                ang = math.radians(start + sweep * j / float(m - 1) if m > 1 else mid_ang)
                acc += _bilinear(gray, cx + r * math.cos(ang), cy + r * math.sin(ang))
            prof.append(acc / m)
        ctx.update({"dir": "径向", "r_mid": r_mid, "mid_ang": mid_ang, "r": r_mid})
        return np.asarray(prof, dtype=float), extent / float(n - 1), -extent / 2.0, ctx

    # 环向投影：沿半径平均 → 剖面沿角度（以中径弧长计，单位像素）
    arc = max(8.0, sweep / 360.0 * 2 * math.pi * r_mid)
    n = max(8, min(2048, int(round(arc))))
    m = max(3, min(64, int(round(r_out - r_in))))
    step = arc / float(n - 1)
    prof = []
    for i in range(n):
        s = -arc / 2.0 + i * step
        ang = math.radians(mid_ang + math.degrees(s / max(1.0, r_mid)))
        acc = 0.0
        for j in range(m):
            r = r_in + (r_out - r_in) * j / float(m - 1) if m > 1 else r_mid
            acc += _bilinear(gray, cx + r * math.cos(ang), cy + r * math.sin(ang))
        prof.append(acc / m)
    ctx.update({"dir": "环向", "r_mid": r_mid, "mid_ang": mid_ang,
                "arc": arc, "r": r_mid})
    return np.asarray(prof, dtype=float), step, -arc / 2.0, ctx


def _smooth(vals, k):
    if k is None or k < 3:
        return vals
    k = k if k % 2 == 1 else k + 1
    pad = np.pad(vals, k // 2, mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")


def _candidates(prof, step, s0, polarization, thresh, blur, kfilter):
    """极值候选：返回 [(s, polarity, gray, contrast)]；候选按位置排序。"""
    sm = _smooth(prof, kfilter) if kfilter and kfilter >= 3 else prof
    g = np.gradient(sm)
    if len(g) < 3:
        return []
    thr = float(thresh) * (0.6 if blur else 1.0)
    out = []
    for i in range(1, len(g) - 1):
        gi = g[i]
        is_peak = gi > thr and gi >= g[i - 1] and gi >= g[i + 1]
        is_valley = gi < -thr and gi <= g[i - 1] and gi <= g[i + 1]
        if polarization == "黑到白" and not is_peak:
            continue
        if polarization == "白到黑" and not is_valley:
            continue
        if polarization == "任意" and not (is_peak or is_valley):
            continue
        delta = 0.0
        denom = g[i - 1] - 2.0 * gi + g[i + 1]
        if abs(denom) > 1e-9:
            delta = 0.5 * (g[i - 1] - g[i + 1]) / denom
            delta = max(-0.5, min(0.5, delta))
        s = s0 + (i + delta) * step
        gray_val = float(sm[i] + (sm[min(i + 1, len(sm) - 1)] - sm[i]) * delta)
        out.append({"s": s, "pol": "黑到白" if gi > 0 else "白到黑",
                    "gray": gray_val, "contrast": abs(gi)})
    return out


def _score_metrics(edge_ctx, mode, params):
    """计算启用的评分项与合成分数。"""
    enabled = []
    for (pre, label, pair_only, _dflt, _curve) in _SCORES_SINGLE:
        kp = "ct_" + pre
        if not bool(params.get(kp + "_en", False)):
            continue
        if pair_only and mode != "边缘对":
            continue
        curve = _choice(params, kp + "_curve", ("递增", "递减"), "递减")
        x0 = _f(params.get(kp + "_x0"), 0.0)
        x1 = _f(params.get(kp + "_x1"), 1.0)
        xc = _f(params.get(kp + "_xc"), 2.0)
        y0 = _f(params.get(kp + "_y0"), 0.0)
        y1 = _f(params.get(kp + "_y1"), 1.0)
        v = edge_ctx.get(pre)
        if v is None:
            continue
        enabled.append(_single_score(v, curve, x0, x1, xc, y0, y1))
    if bool(params.get("ct_rgapd_en", False)) and mode == "边缘对":
        curve = _choice(params, "ct_rgapd_curve", _DOUBLE_CURVES, _DOUBLE_CURVES[0])
        a = {"x0": _f(params.get("ct_rgapd_x0"), -0.5), "x1": _f(params.get("ct_rgapd_x1"), -0.1),
             "xc": _f(params.get("ct_rgapd_xc"), 0.0), "y0": _f(params.get("ct_rgapd_y0"), 0.0),
             "y1": _f(params.get("ct_rgapd_y1"), 1.0)}
        b = {"xh0": _f(params.get("ct_rgapd_xh0"), -0.1), "xh1": _f(params.get("ct_rgapd_xh1"), 0.1),
             "xhc": _f(params.get("ct_rgapd_xhc"), 0.5), "yh0": _f(params.get("ct_rgapd_yh0"), 0.0),
             "yh1": _f(params.get("ct_rgapd_yh1"), 1.0)}
        enabled.append(_double_score(edge_ctx.get("rgapd", 0.0), curve, a, b))
    if not enabled:
        return 1.0, []
    prod = 1.0
    for s in enabled:
        prod *= max(0.0, s)
    return _clamp01(math.sqrt(prod)), enabled


def _make_metrics(center_s, width, e0, e1, params, mode):
    den = _f(params.get("ct_pair_w"), 10.0)
    if den <= 1e-6:
        den = max(1e-6, width)
    m = {
        "pos": abs(center_s),
        "rpos": center_s,
        "npos": abs(center_s) / den,
        "nrpos": center_s / den,
        "gap": (width / den) if mode == "边缘对" else 0.0,
        "gapdiff": ((width - den) / den) if mode == "边缘对" else 0.0,
        "rgapd": ((width - den) / den) if mode == "边缘对" else 0.0,
        "con": e0.get("contrast", 0.0) if e1 is None else
               (e0.get("contrast", 0.0) + e1.get("contrast", 0.0)) / 2.0,
        "gray": e0.get("gray", 0.0) if e1 is None else
                (e0.get("gray", 0.0) + e1.get("gray", 0.0)) / 2.0,
    }
    return m


def _geometry_of(ctx, s, shape, direction):
    """把投影位置 s 映射为图像坐标：返回 (point, line_or_None, arc_or_None)。"""
    geo = ctx["geo"]
    cx, cy = geo["cx"], geo["cy"]
    if shape == "矩形":
        u, v = _axes(geo.get("angle", 0.0))
        if direction in ("纵向", "纵向投影"):
            point = (cx + u[0] * s, cy + u[1] * s)
            a = (cx + u[0] * s - v[0] * geo["h"] / 2.0, cy + u[1] * s - v[1] * geo["h"] / 2.0)
            b = (cx + u[0] * s + v[0] * geo["h"] / 2.0, cy + u[1] * s + v[1] * geo["h"] / 2.0)
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            return point, (a, b, ang), None
        point = (cx + v[0] * s, cy + v[1] * s)
        a = (cx + v[0] * s - u[0] * geo["w"] / 2.0, cy + v[1] * s - u[1] * geo["w"] / 2.0)
        b = (cx + v[0] * s + u[0] * geo["w"] / 2.0, cy + v[1] * s + u[1] * geo["w"] / 2.0)
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        return point, (a, b, ang), None
    if direction in ("径向", "径向投影"):
        r = ctx["r_mid"] + s
        ang = math.radians(ctx["mid_ang"])
        point = (cx + r * math.cos(ang), cy + r * math.sin(ang))
        return point, None, (cx, cy, r, geo["start"], geo["sweep"])
    ang = math.radians(ctx["mid_ang"] + math.degrees(s / max(1.0, ctx["r_mid"])))
    point = (cx + ctx["r_mid"] * math.cos(ang), cy + ctx["r_mid"] * math.sin(ang))
    a = (cx + geo["r_in"] * math.cos(ang), cy + geo["r_in"] * math.sin(ang))
    b = (cx + geo["r_out"] * math.cos(ang), cy + geo["r_out"] * math.sin(ang))
    ang_deg = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    return point, (a, b, ang_deg), None


def _angle_norm(a):
    while a > 90.0:
        a -= 180.0
    while a <= -90.0:
        a += 180.0
    return a


def _norm_dir(q):
    q = dict(q)
    if q["shape"] == "矩形":
        if q["dir"] not in DIR_RECT:
            q["dir"] = DIR_RECT[0]
    else:
        if q["dir"] not in DIR_FAN:
            q["dir"] = DIR_FAN[0]
    return q


def caliper_tool(detector, img, roi, params, geo=None):
    """卡尺工具入口：返回 (原图透传, [结果 dict])。"""
    p = dict(params or {})
    if img is None:
        return img, [{"__error__": True, "__note__": "卡尺工具：没有输入图像"}]
    h, w = img.shape[:2]
    gray = _gray_of(img)
    geo_p = _resolve(p, (w, h))
    shape = geo_p["shape"]
    direction = _choice(p, "ct_dir_rect" if shape == "矩形" else "ct_dir_fan",
                        DIR_RECT if shape == "矩形" else DIR_FAN,
                        DIR_RECT[0] if shape == "矩形" else DIR_FAN[0])
    mode = _choice(p, "ct_edge_mode", EDGE_MODES, EDGE_MODES[0])
    pol0 = _choice(p, "ct_pol0", POLARITIES, "任意")
    pol1 = _choice(p, "ct_pol1", POLARITIES, "任意")
    thresh = max(0.0, _f(p.get("ct_th"), 20.0))
    kfilter = max(0, _i(p.get("ct_filter"), 1))
    blur = bool(p.get("ct_blur", False))
    try:
        prof, step, s0, ctx = _sample_profile(gray, geo_p, p)
    except Exception:
        return img, [{"__error__": True, "__note__": "卡尺工具：ROI 采样失败"}]
    if len(prof) < 4:
        return img, [{"__error__": True, "__note__": "卡尺工具：ROI 太小（剖面采样点不足 4）"}]
    ctx["shape"] = shape
    ctx["dir"] = direction
    c0 = _candidates(prof, step, s0, pol0, thresh, blur, kfilter)
    if mode == "单边缘":
        results = []
        for e in c0:
            point, line, arc = _geometry_of(ctx, e["s"], shape, direction)
            m = _make_metrics(e["s"], 0.0, e, None, p, mode)
            sc, used = _score_metrics(m, mode, p)
            if used and sc <= 0.0:
                continue
            if _f(p.get("ct_min_score"), 0.0) > 0 and sc < _f(p.get("ct_min_score"), 0.0) - 1e-9:
                continue
            results.append({"score": sc, "e0": e, "e1": None, "point0": point,
                            "line": line, "arc": arc, "width": 0.0, "center_s": e["s"]})
    else:
        # 边缘对：两条边一对（必须偶数）；相邻候选按位置配对、不重叠；落单边不输出
        raw_all = _candidates(prof, step, s0, "任意", thresh, blur, kfilter)
        def _match(e, pol):
            return pol == "任意" or e["pol"] == pol
        edges = [e for e in raw_all if _match(e, pol0) or _match(e, pol1)]
        edges.sort(key=lambda e: e["s"])
        pairs = []
        i = 0
        while i < len(edges) - 1:
            e0, e1 = edges[i], edges[i + 1]
            if _match(e0, pol0) and _match(e1, pol1):
                pairs.append((e0, e1))
                i += 2
            else:
                i += 1
        results = []
        min_score = _f(p.get("ct_min_score"), 0.0)
        for (e0, e1) in pairs:
            width = e1["s"] - e0["s"]
            center_s = (e0["s"] + e1["s"]) / 2.0
            m = _make_metrics(center_s, width, e0, e1, p, mode)
            sc, used = _score_metrics(m, mode, p)
            if used and sc <= 0.0:
                continue
            if min_score > 0 and sc < min_score - 1e-9:
                continue
            point0, line0, arc0 = _geometry_of(ctx, e0["s"], shape, direction)
            point1, line1, arc1 = _geometry_of(ctx, e1["s"], shape, direction)
            results.append({"score": sc, "e0": e0, "e1": e1, "point0": point0,
                            "point1": point1, "line": line0, "arc": arc0,
                            "line1": line1, "arc1": arc1,
                            "width": width, "center_s": center_s})
    if not results:
        _cand_n = len(c0) if mode == "单边缘" else len(raw_all)
        return img, [{"__error__": True,
                      "__note__": "卡尺工具：未找到边缘（模式={0} 极性0={1} 阈值={2:g}；候选 {3}）".format(
                          mode, pol0, thresh, _cand_n)}]
    sort = _choice(p, "ct_sort", SORTS, SORTS[0])
    if sort == "分数升序":
        results.sort(key=lambda r: r["score"])
    elif sort == "方向正向":
        results.sort(key=lambda r: r["center_s"])
    elif sort == "方向逆向":
        results.sort(key=lambda r: -r["center_s"])
    else:
        results.sort(key=lambda r: -r["score"])
    maxn = max(1, _i(p.get("ct_max"), 1))
    results = results[:maxn]

    r0 = results[0]
    e0 = r0["e0"]
    e1 = r0["e1"]
    p0 = r0["point0"]
    info = {
        "边缘个数": (len(results) * 2) if mode == "边缘对" else len(results),
        "分数": round(float(r0["score"]), 4),
        "测量宽度": round(float(r0["width"]), 3),
        "边缘0极性": e0["pol"],
        "边缘0位置": round(float(e0["s"]), 3),
        "边缘0点X": round(float(p0[0]), 3),
        "边缘0点Y": round(float(p0[1]), 3),
    }
    if e1 is not None:
        info.update({
            "边缘1极性": e1["pol"],
            "边缘1位置": round(float(e1["s"]), 3),
            "边缘1点X": round(float(r0["point1"][0]), 3),
            "边缘1点Y": round(float(r0["point1"][1]), 3),
        })
    line = r0["line"]
    arc = r0["arc"]
    if e1 is not None:
        ln1 = r0.get("line1")
        ac1 = r0.get("arc1")
        if ln1 is not None:
            a1, b1, ang1 = ln1
            info.update({
                "直线1起点X": round(float(a1[0]), 3), "直线1起点Y": round(float(a1[1]), 3),
                "直线1终点X": round(float(b1[0]), 3), "直线1终点Y": round(float(b1[1]), 3),
                "直线1角度": round(_angle_norm(float(ang1)), 2),
            })
        if ac1 is not None:
            ax1, ay1, ar1, ast1, asw1 = ac1
            info.update({
                "圆弧1中心X": round(float(ax1), 3), "圆弧1中心Y": round(float(ay1), 3),
                "圆弧1半径": round(float(ar1), 3),
                "圆弧1起始角": round(float(ast1), 2), "圆弧1角度范围": round(float(asw1), 2),
            })
    if line is not None:
        a, b, ang = line
        info.update({
            "直线起点X": round(float(a[0]), 3), "直线起点Y": round(float(a[1]), 3),
            "直线终点X": round(float(b[0]), 3), "直线终点Y": round(float(b[1]), 3),
            "直线角度": round(_angle_norm(float(ang)), 2),
        })
    if arc is not None:
        acx, acy, ar, ast, asw = arc
        info.update({
            "圆弧中心X": round(float(acx), 3), "圆弧中心Y": round(float(acy), 3),
            "圆弧半径": round(float(ar), 3),
            "圆弧起始角": round(float(ast), 2), "圆弧角度范围": round(float(asw), 2),
        })
    det = {"shape": shape, "cx": round(float(geo_p["cx"]), 2), "cy": round(float(geo_p["cy"]), 2)}
    if shape == "矩形":
        det.update({"w": round(float(geo_p["w"]), 2), "h": round(float(geo_p["h"]), 2),
                    "angle": round(float(geo_p.get("angle", 0.0)), 2)})
    else:
        det.update({"r_in": round(float(geo_p["r_in"]), 2), "r_out": round(float(geo_p["r_out"]), 2),
                    "start": round(float(geo_p["start"]), 2), "sweep": round(float(geo_p["sweep"]), 2)})
    info["检测区域"] = det

    # 几何：所有选中结果的边缘点 / 线 / 弧
    pts, lines, cirlces = [], [], []
    for r in results:
        for e, pt, ln, ac in ((r["e0"], r["point0"], r["line"], r["arc"]),
                              (r["e1"], r.get("point1"), r.get("line1"), r.get("arc1"))):
            if e is None:
                continue
            pts.append({"x": round(float(pt[0]), 3), "y": round(float(pt[1]), 3),
                        "src": "卡尺工具", "kind": "caliper_edge"})
            if ln is not None:
                a, b, ang = ln
                lines.append({"x1": round(float(a[0]), 3), "y1": round(float(a[1]), 3),
                              "x2": round(float(b[0]), 3), "y2": round(float(b[1]), 3),
                              "src": "卡尺工具", "kind": "caliper_edge_line"})
            if ac is not None:
                acx, acy, ar, ast, asw = ac
                cirlces.append({"cx": round(float(acx), 3), "cy": round(float(acy), 3),
                                "r": round(float(ar), 3), "r_in": 0.0,
                                "start": round(float(ast), 2), "sweep": round(float(asw), 2),
                                "src": "卡尺工具", "kind": "caliper_edge_arc"})
    info["__geo__"] = {"points": pts, "lines": lines, "circles": cirlces}
    # ★ 2026.12.15：结果层绘制不能依赖 __geo__（引擎会在 _render_display 前把它 pop 掉）
    #   ⇒ 另存一份纯结果字段的边线/点列表（不参与 geo 协议、不会被 pop）
    edge_list, point_list = [], []
    for r in results:
        for e, pt, ln, ac in ((r["e0"], r["point0"], r["line"], r["arc"]),
                              (r["e1"], r.get("point1"), r.get("line1"), r.get("arc1"))):
            if e is None:
                continue
            point_list.append({"x": round(float(pt[0]), 3), "y": round(float(pt[1]), 3)})
            if ln is not None:
                a, b, ang = ln
                edge_list.append({"kind": "line",
                                  "x1": round(float(a[0]), 3), "y1": round(float(a[1]), 3),
                                  "x2": round(float(b[0]), 3), "y2": round(float(b[1]), 3)})
            if ac is not None:
                acx, acy, ar, ast, asw = ac
                edge_list.append({"kind": "arc",
                                  "cx": round(float(acx), 3), "cy": round(float(acy), 3),
                                  "r": round(float(ar), 3),
                                  "start": round(float(ast), 2), "sweep": round(float(asw), 2)})
    info["边线列表"] = edge_list
    info["点列表"] = point_list
    info["显示选项"] = {"points": bool(p.get("ct_show_points", False)),
                        "roi": bool(p.get("ct_show_roi", False))}
    rlist = []
    for r in results:
        rr = {"分数": round(float(r["score"]), 4),
              "边缘0点X": round(float(r["point0"][0]), 3),
              "边缘0点Y": round(float(r["point0"][1]), 3),
              "边缘0位置": round(float(r["e0"]["s"]), 3)}
        if r.get("e1") is not None:
            rr.update({
                "边缘1点X": round(float(r["point1"][0]), 3),
                "边缘1点Y": round(float(r["point1"][1]), 3),
                "边缘1位置": round(float(r["e1"]["s"]), 3),
                "测量宽度": round(float(r["width"]), 3),
            })
        rlist.append(rr)
    info["结果列表"] = rlist
    info["边线数"] = (len(results) * 2) if mode == "边缘对" else len(results)
    return img, [info]


def _lw(display):
    try:
        h, w = display.shape[:2]
        return max(1, int(round(min(w, h) / 400.0)))
    except Exception:
        return 1


def _draw_caliper_tool(display, results, params):
    """结果层（图像层）只画**结果文字**（像素；与圆查找/直线查找一致）。

    ★ 2026.12.15 用户拍板：绿边线/绿圆弧/边缘点/检测区域 ROI 全部改由
      `widgets/result_overlay.py` 的持久矢量结果层画；结果文字仍走图像层。
    """
    if display is None or not results:
        return
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict) or info.get("__error__"):
        return
    if not params.get("ct_show_text", False):
        return
    try:
        text = "E0 {0:.1f}  W {1:.2f}  S {2:.2f}".format(
            float(info.get("边缘0位置") or 0.0), float(info.get("测量宽度") or 0.0),
            float(info.get("分数") or 0.0))
        org = (max(0, int(round(info["边缘0点X"])) + 6),
               max(14, int(round(info["边缘0点Y"])) - 8))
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


def _format_caliper_tool(results):
    if not results:
        return "无结果"
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict):
        return "无结果"
    if info.get("__error__"):
        return str(info.get("__note__") or "错误")
    text = "边缘 {0} 分数 {1:.2f} 宽 {2:.2f}".format(
        _i(info.get("边缘个数")), _f(info.get("分数")), _f(info.get("测量宽度")))
    if info.get("直线角度") is not None:
        text += " 角 {0:.1f}°".format(_f(info.get("直线角度")))
    elif info.get("圆弧半径") is not None:
        text += " R {0:.2f}".format(_f(info.get("圆弧半径")))
    return text


def validate_caliper_tool(params):
    fixed, notes = dict(params or {}), []
    for key, label, allowed in (("ct_shape", "ROI 形状", SHAPES),
                                ("ct_dir_rect", "矩形投影方向", DIR_RECT),
                                ("ct_dir_fan", "扇环投影方向", DIR_FAN),
                                ("ct_edge_mode", "边缘模式", EDGE_MODES),
                                ("ct_pol0", "边缘0极性", POLARITIES),
                                ("ct_pol1", "边缘1极性", POLARITIES),
                                ("ct_sort", "排序方式", SORTS)):
        value = str(fixed.get(key, "") or "")
        _dflt = "任意" if key in ("ct_pol0", "ct_pol1") else allowed[0]
        if not value:
            fixed[key] = _dflt
            continue
        if value not in allowed:
            fixed[key] = _dflt
            notes.append("{0}→{1}".format(label, _dflt))
    for key, label, lo, hi, dflt in (
            ("ct_filter", "滤波尺寸", 0, 31, 1),
            ("ct_th", "边缘阈值", 0, 255, 20),
            ("ct_max", "最大结果数", 1, 99, 1),
            ("ct_pair_w", "边缘对宽度", 0.1, 10000.0, 10.0),
            ("ct_min_score", "最低分数", 0.0, 1.0, 0.0)):
        try:
            v = float(fixed.get(key, dflt))
        except Exception:
            fixed[key] = dflt
            continue
        v2 = max(lo, min(hi, v))
        if abs(v2 - v) > 1e-9:
            notes.append("{0}→{1:g}".format(label, v2))
        fixed[key] = v2
    return fixed, notes[:1], []


def _score_specs():
    rows = []
    for (pre, label, pair_only, dflt, curve) in _SCORES_SINGLE:
        x0, x1, xc = dflt
        kp = "ct_" + pre
        vis = ("ct_score_edit", [label])
        rows.append((kp + "_en", label + "评分", "bool", {"default": False, "visible_when": vis}))
        opts = {"options": ["递增", "递减"], "default": curve, "visible_when": vis}
        rows.append((kp + "_curve", label + "曲线", "combo", opts))
        for k, dv in (("x0", x0), ("x1", x1), ("xc", xc), ("y0", 0.0), ("y1", 1.0)):
            rows.append((kp + "_" + k, label + "_" + k, "float",
                         {"min": -99999.0, "max": 99999.0, "default": dv, "visible_when": vis}))
    vis = ("ct_score_edit", ["相对间距差"])
    rows.append(("ct_rgapd_en", "相对间距差评分", "bool", {"default": False, "visible_when": vis}))
    rows.append(("ct_rgapd_curve", "相对间距差曲线", "combo",
                 {"options": list(_DOUBLE_CURVES), "default": _DOUBLE_CURVES[0], "visible_when": vis}))
    for k, dv in (("x0", -0.5), ("x1", -0.1), ("xc", 0.0), ("y0", 0.0), ("y1", 1.0),
                  ("xh0", -0.1), ("xh1", 0.1), ("xhc", 0.5), ("yh0", 0.0), ("yh1", 1.0)):
        rows.append(("ct_rgapd_" + k, "相对间距差_" + k, "float",
                     {"min": -99999.0, "max": 99999.0, "default": dv, "visible_when": vis}))
    return rows


CALIPER_TOOL_SPECS = (
    {
        "name": "卡尺工具",
        "run": caliper_tool,
        "draw": _draw_caliper_tool,
        "format_result": _format_caliper_tool,
        "validate": validate_caliper_tool,
        "ui": {"roi": "none",
               "caliper_edit": "caliper",
               "display_judge_title": "结果判断与结果展示",
               "fold": {"label": "卡尺几何",
                        "keys": ("ct_shape", "ct_cx", "ct_cy", "ct_w", "ct_h", "ct_angle",
                                 "ct_r_in", "ct_r_out", "ct_start", "ct_sweep",
                                 "ct_dir_rect", "ct_dir_fan", "ct_edge_mode", "ct_filter",
                                 "ct_th", "ct_pol0", "ct_pol1", "ct_pair_w", "ct_max",
                                 "ct_sort", "ct_blur")},
               "result_fields": (("边缘个数", "边缘个数"), ("分数", "分数"),
                                 ("测量宽度", "测量宽度"),
                                 ("边缘0位置", "边缘0位置"), ("边缘0点X", "边缘0点X"),
                                 ("边缘0点Y", "边缘0点Y"), ("边缘1位置", "边缘1位置"),
                                 ("边缘1点X", "边缘1点X"), ("边缘1点Y", "边缘1点Y"),
                                 ("直线角度", "直线角度"), ("直线1角度", "直线1角度"),
                                 ("圆弧半径", "圆弧半径"), ("圆弧1半径", "圆弧1半径"))},
        "wants_geo": True,
        "max_inputs": 1,
        "param_specs": [
            # ---- ROI ----
            ("ct_shape", "ROI 形状", "combo", {"options": list(SHAPES), "default": SHAPES[0]}),
            ("ct_cx", "中心X(-1=自动)", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("ct_cy", "中心Y(-1=自动)", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("ct_w", "矩形宽", "int", {"min": 4, "max": 99999, "default": 120,
                                       "visible_when": ("ct_shape", ["矩形"])}),
            ("ct_h", "矩形高", "int", {"min": 4, "max": 99999, "default": 120,
                                       "visible_when": ("ct_shape", ["矩形"])}),
            ("ct_angle", "矩形角度(°)", "float", {"min": -180.0, "max": 180.0, "default": 0.0,
                                                 "visible_when": ("ct_shape", ["矩形"])}),
            ("ct_r_in", "扇环内径(-1=自动)", "int", {"min": -1, "max": 99999, "default": -1,
                                                     "visible_when": ("ct_shape", ["扇环"])}),
            ("ct_r_out", "扇环外径(-1=自动)", "int", {"min": -1, "max": 99999, "default": -1,
                                                      "visible_when": ("ct_shape", ["扇环"])}),
            ("ct_start", "起始角(°)", "float", {"min": -360.0, "max": 360.0, "default": 0.0,
                                                 "visible_when": ("ct_shape", ["扇环"])}),
            ("ct_sweep", "角度范围(°)", "float", {"min": 1.0, "max": 360.0, "default": 360.0,
                                                   "visible_when": ("ct_shape", ["扇环"])}),
            # ---- 投影方向 ----
            ("ct_dir_rect", "矩形投影方向", "combo",
             {"options": list(DIR_RECT), "default": DIR_RECT[0], "visible_when": ("ct_shape", ["矩形"])}),
            ("ct_dir_fan", "扇环投影方向", "combo",
             {"options": list(DIR_FAN), "default": DIR_FAN[0], "visible_when": ("ct_shape", ["扇环"])}),
            # ---- 边缘核心 ----
            ("ct_edge_mode", "边缘模式", "combo", {"options": list(EDGE_MODES), "default": EDGE_MODES[0]}),
            ("ct_max", "最大结果数", "int", {"min": 1, "max": 99, "default": 1}),
            ("ct_filter", "滤波尺寸", "int", {"min": 0, "max": 31, "default": 1}),
            ("ct_th", "边缘阈值", "int", {"min": 0, "max": 255, "default": 20}),
            ("ct_pol0", "边缘0极性", "combo", {"options": list(POLARITIES), "default": "任意"}),
            ("ct_pol1", "边缘1极性", "combo",
             {"options": list(POLARITIES), "default": "任意",
              "visible_when": ("ct_edge_mode", ["边缘对"])}),
            ("ct_pair_w", "边缘对宽度", "float", {"min": 0.1, "max": 10000.0, "default": 10.0,
                                                  "visible_when": ("ct_edge_mode", ["边缘对"])}),
            ("ct_min_score", "最低分数(0=不滤)", "float", {"min": 0.0, "max": 1.0, "default": 0.0}),
            ("ct_sort", "排序方式", "combo", {"options": list(SORTS), "default": SORTS[0]}),
            ("ct_blur", "模糊边缘", "bool", {"default": False}),
            ("ct_score_edit", "评分项编辑", "combo",
             {"options": ["位置", "相对位置", "归一位置", "归一相对位置", "间距",
                          "间距差", "相对间距差", "对比度", "灰度"], "default": "位置"}),
        ] + _score_specs() + [
            # ---- 显示 ----
            ("ct_show_caliper", "显示卡尺", "bool", {"default": True, "group": "display"}),
            ("ct_show_points", "显示边缘点", "bool", {"default": False, "group": "display"}),
            ("ct_show_text", "显示结果文字", "bool", {"default": False, "group": "display"}),
            ("ct_show_roi", "显示检测区域", "bool", {"default": False, "group": "display"}),
        ],
    },
)
