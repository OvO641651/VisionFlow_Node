# -*- coding: utf-8 -*-
"""直线查找（批次7 目标3-M2，2026.12.13）—— **沿基准线排 N 个卡尺 → 提边缘点 → 拟合直线**。

设计依据：方案 §6.6 + `plan\\VisionFlowNode_批次7目标3-M2_直线查找资料整理_2026.12.13.md`。
对外契约（与「顶点查找」一致）：
    · `kind = detect`、`wants_geo = True`；**图像原样透传**，只在显示层画；
    · 结果写 `__geo__ = {"lines": [...], "points": [], "circles": []}`，供下游「点线测量」消费。

算法（官方 7 步的本实现）：
    ① 由「矩形 ROI + 基准线」生成 N 个卡尺；② 沿卡尺法向采样一维灰度剖面（投影宽度平均）；
    ③ 一维平滑 + 中心差分；④ 按边缘阈值 / 极性筛局部极值 + 亚像素抛物线；
    ⑤ 按「边缘类型」每条卡尺取一个点；⑥ 按剔除距离/点数去离群 + 拟合（最小二乘/huber/tukey，局部/全局）；
    ⑦ 端点裁剪到矩形 ROI 内 → 输出起点/终点/中点/角度/拟合误差 + 几何。

★ 用户 2026.12.13 拍板：ROI 形状 = **矩形 + 基准线**（对齐 VM）；运行参数做**完整版**；
  结果**不显示「耗时 / 模块状态」**；**屏蔽区多边形**不做（遗留）。
"""
import math

import cv2
import numpy as np

SHAPES = ("矩形+基准线",)
EDGE_TYPES = ("最强", "第一条", "最后一条", "接近中线")
SEARCH_DIRS = ("从上到下", "从左到右")
POLARITIES = ("从白到黑", "从黑到白", "任意")
FIT_MODES = ("最小二乘", "huber", "tukey")
FIT_SCOPES = ("局部", "全局")

_COLOR_LINE = (0, 255, 0)   # 绿色（BGR；结果线现由覆盖层画，这里仅兜底/NG）
_COLOR_POINTS = (0, 255, 0)
_COLOR_ROI = (0, 255, 255)
_COLOR_TEXT = (255, 255, 255)
_COLOR_NG = (0, 0, 255)


# --------------------------------------------------------------------------- 基础工具
def _to_gray(img):
    if img is None or not hasattr(img, "shape"):
        return None
    if img.ndim == 2:
        return img
    try:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    except Exception:
        return None


def _lw(display):
    """线宽（图像尺寸派生）—— 与顶点查找一致的做法。"""
    try:
        h, w = display.shape[:2]
        return max(1, int(round(min(w, h) / 400.0)))
    except Exception:
        return 1


def _int_param(params, key, default, low, high):
    try:
        v = int(round(float(params.get(key, default))))
    except Exception:
        v = int(default)
    return max(low, min(high, v))


def _float_param(params, key, default, low, high):
    try:
        v = float(params.get(key, default))
    except Exception:
        v = float(default)
    return max(low, min(high, v))


def _choice(params, key, allowed, default):
    v = str(params.get(key, default) or default)
    return v if v in allowed else default


def _region_bbox(caliper_boxes):
    """所有卡尺框的**并集外接矩形**（axis-aligned）—— 检测区域（显示/日志用）。"""
    if not caliper_boxes:
        return None
    xs, ys = [], []
    for box in caliper_boxes:
        try:
            cx, cy = float(box["cx"]), float(box["cy"])
            hw, hh = float(box["w"]) / 2.0, float(box["h"]) / 2.0
            ang = float(box.get("angle") or 0.0)
        except Exception:
            continue
        u, v = _axes(ang)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            xs.append(cx + u[0] * sx * hw + v[0] * sy * hh)
            ys.append(cy + u[1] * sx * hw + v[1] * sy * hh)
    if not xs:
        return None
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return {"cx": (x0 + x1) / 2.0, "cy": (y0 + y1) / 2.0,
            "w": max(1.0, x1 - x0), "h": max(1.0, y1 - y0), "angle": 0.0}


def _axes(angle_deg):
    a = math.radians(float(angle_deg))
    return (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))


def _rect_corners(rect):
    u, v = _axes(rect["angle"])
    hw, hh = rect["w"] / 2.0, rect["h"] / 2.0
    cx, cy = rect["cx"], rect["cy"]
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        pts.append((cx + u[0] * sx * hw + v[0] * sy * hh,
                    cy + u[1] * sx * hw + v[1] * sy * hh))
    return pts


def _point_in_rect(pt, rect, tol=1.0):
    u, v = _axes(rect["angle"])
    dx, dy = pt[0] - rect["cx"], pt[1] - rect["cy"]
    rx = dx * u[0] + dy * u[1]
    ry = dx * v[0] + dy * v[1]
    return abs(rx) <= rect["w"] / 2.0 + tol and abs(ry) <= rect["h"] / 2.0 + tol


def _baseline(params, size):
    """基准线：优先 lf_line_*；缺省 = 图像中部水平线（15%~85% 宽、55% 高）。"""
    try:
        x1 = float(params.get("lf_line_x1", -1))
        y1 = float(params.get("lf_line_y1", -1))
        x2 = float(params.get("lf_line_x2", -1))
        y2 = float(params.get("lf_line_y2", -1))
    except Exception:
        x1 = y1 = x2 = y2 = -1.0
    if min(x1, y1, x2, y2) >= 0 and (abs(x2 - x1) + abs(y2 - y1)) > 1e-6:
        return (x1, y1), (x2, y2), False
    # ★ 用户 2026.12.14：自动基线 = 图像水平中间、从最左到中间（左半），与编辑器一致
    w, h = int(size[0]), int(size[1])
    cy = int(round(h * 0.5))
    return ((0.0, float(cy)), (w * 0.5, float(cy)), True)


def _bilinear(gray, x, y):
    h, w = gray.shape[:2]
    if x < 0 or y < 0 or x > w - 1 or y > h - 1:
        return None
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(x0 + 1, w - 1), min(y0 + 1, h - 1)
    fx, fy = x - x0, y - y0
    try:
        p = gray
        return float(p[y0, x0] * (1 - fx) * (1 - fy) + p[y0, x1] * fx * (1 - fy)
                     + p[y1, x0] * (1 - fx) * fy + p[y1, x1] * fx * fy)
    except Exception:
        return None


# --------------------------------------------------------------------------- 边缘提取
def _profile(gray, center, normal, dirv, scan, proj):
    """沿法向采样一维剖面；投影宽度内多点平均（抗噪）。返回 (ts, 灰度数组)。"""
    half = max(1.0, scan / 2.0)
    ts = np.arange(-half, half + 1e-6, 1.0)
    offs = np.linspace(-proj / 2.0, proj / 2.0, max(3, int(proj) + 1))
    vals = np.full(ts.shape, np.nan, dtype=np.float64)
    for i, t in enumerate(ts):
        acc = []
        for o in offs:
            x = center[0] + normal[0] * t + dirv[0] * o
            y = center[1] + normal[1] * t + dirv[1] * o
            v = _bilinear(gray, x, y)
            if v is not None:
                acc.append(v)
        if acc:
            vals[i] = float(np.mean(acc))
    # 空洞用前值补（跳出图外的采样点）
    if np.all(np.isnan(vals)):
        return None, None
    last = vals[0] if not math.isnan(vals[0]) else 0.0
    for i in range(len(vals)):
        if math.isnan(vals[i]):
            vals[i] = last
        else:
            last = vals[i]
    return ts, vals


def _smooth(vals, k):
    k = int(k)
    if k <= 1:
        return vals
    if k % 2 == 0:
        k += 1
    kern = np.ones(k, dtype=np.float64) / float(k)
    try:
        return np.convolve(vals, kern, mode="same")
    except Exception:
        return vals


def _edges(ts, prof, filt, th, polarity):
    """找边缘候选：局部极值 + 阈值 + 极性 + 亚像素抛物线。"""
    p = _smooth(prof, filt)
    g = np.gradient(p)
    mag = np.abs(g)
    out = []
    for i in range(1, len(p) - 1):
        if mag[i] < th:
            continue
        if mag[i] < mag[i - 1] or mag[i] < mag[i + 1]:
            continue
        if polarity == "从白到黑" and not (g[i] < 0):
            continue
        if polarity == "从黑到白" and not (g[i] > 0):
            continue
        denom = (mag[i - 1] - 2.0 * mag[i] + mag[i + 1])
        off = 0.5 * (mag[i - 1] - mag[i + 1]) / denom if abs(denom) > 1e-9 else 0.0
        t = float(ts[i]) + float(np.clip(off, -0.5, 0.5))
        out.append((t, float(mag[i])))
    return out


def _pick_per_caliper(cands, edge_type, order_key):
    """每条卡尺按「边缘类型」取 1 个候选：(t, score) 或 None。"""
    if not cands:
        return None
    if edge_type == "最强":
        return max(cands, key=lambda c: c[1])
    if edge_type == "接近中线":
        return min(cands, key=lambda c: abs(c[0]))
    ordered = sorted(cands, key=lambda c: order_key(c[0]))
    return ordered[0] if edge_type == "第一条" else ordered[-1]


# --------------------------------------------------------------------------- 拟合
def _fit_line(points, mode):
    """返回 (centroid, dir, rms)。最小二乘 = PCA；huber / tukey = 加权 IRLS。"""
    pts = np.array(points, dtype=np.float64)
    if len(pts) < 2:
        return None, None, 0.0
    c = pts.mean(axis=0)
    d = pts - c
    weights = np.ones(len(pts))
    v = None
    for _ in range(20 if mode != "最小二乘" else 1):
        wd = d * weights[:, None]
        cov = np.cov(wd.T) if len(pts) > 1 else np.eye(2)
        try:
            vals, vecs = np.linalg.eigh(cov)
            v = vecs[:, int(np.argmax(vals))]
        except Exception:
            return None, None, 0.0
        norm = math.hypot(v[0], v[1]) or 1.0
        v = v / norm
        # 点到直线的垂直距离
        dist = np.abs(d[:, 0] * (-v[1]) + d[:, 1] * v[0])
        sigma = float(np.median(dist)) or 1e-6
        if mode == "huber":
            weights = np.where(dist <= 1.345 * sigma, 1.0, 1.345 * sigma / np.maximum(dist, 1e-9))
        elif mode == "tukey":
            u = np.clip(dist / (4.685 * sigma), 0.0, 1.0)
            weights = (1.0 - u ** 2) ** 2
        else:
            weights = np.ones(len(pts))
    rms = float(np.sqrt(np.mean(np.square(np.abs(d[:, 0] * (-v[1]) + d[:, 1] * v[0]) * weights))))
    return c, v, rms


def _rms_of(points, c, v):
    d = np.array(points, dtype=np.float64) - c
    dist = np.abs(d[:, 0] * (-v[1]) + d[:, 1] * v[0])
    return float(np.sqrt(np.mean(dist ** 2))) if len(dist) else 0.0


def _reject(points, c, v, dist_limit, pts_limit):
    """按剔除距离/点数去离群：最多剔除 pts_limit 个、且距离 > dist_limit 的点。"""
    if not points or c is None or v is None:
        return points
    d = np.array(points, dtype=np.float64) - c
    dist = np.abs(d[:, 0] * (-v[1]) + d[:, 1] * v[0])
    order = np.argsort(-dist)
    drop = set()
    for idx in order:
        if len(drop) >= pts_limit:
            break
        if dist[idx] <= dist_limit:
            break
        drop.add(int(idx))
    return [p for i, p in enumerate(points) if i not in drop]


def _clip_to_image(p1, p2, w, h):
    """把线段裁到图像范围（用户 2026.12.14：不再有矩形 ROI，边界只有图像）。"""
    def _c(p):
        return (min(max(p[0], 0.0), float(w - 1)), min(max(p[1], 0.0), float(h - 1)))
    return _c(p1), _c(p2)


def _clip_to_rect(p1, p2, rect, steps=600):
    """把线段裁剪到矩形（旋转矩形用采样法，够用且稳）。"""
    if not _point_in_rect(p1, rect, 2.0) or not _point_in_rect(p2, rect, 2.0):
        inside = []
        for i in range(steps + 1):
            t = i / float(steps)
            p = (p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t)
            if _point_in_rect(p, rect, 1.0):
                inside.append(t)
        if len(inside) >= 2:
            t0, t1 = inside[0], inside[-1]
            return ((p1[0] + (p2[0] - p1[0]) * t0, p1[1] + (p2[1] - p1[1]) * t0),
                    (p1[0] + (p2[0] - p1[0]) * t1, p1[1] + (p2[1] - p1[1]) * t1))
    return p1, p2


# --------------------------------------------------------------------------- 主算法
def line_find(detector, img, roi, params, geo=None):
    """直线查找入口：返回 (原图透传, [结果 dict])。"""
    gray = _to_gray(img)
    if gray is None:
        return img, [{"__note__": "没有输入图像", "__error__": True}]
    h, w = gray.shape[:2]
    params = dict(params or {})
    p1, p2, auto_line = _baseline(params, (w, h))
    length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if length < 1e-6:
        return img, [{"__note__": "基准线退化（起点=终点），请拖动基准线", "__error__": True}]

    ux, uy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
    nx, ny = -uy, ux
    count = _int_param(params, "lf_count", 6, 1, 200)
    scan = _float_param(params, "lf_height", 30.0, 0.0, 4000.0)
    if scan <= 0:
        scan = max(10.0, min(400.0, w * 0.12))
    proj = max(1.0, _float_param(params, "lf_width", 3.0, 1.0, 200.0))
    edge_type = _choice(params, "lf_edge_type", EDGE_TYPES, EDGE_TYPES[0])
    search_dir = _choice(params, "lf_dir", SEARCH_DIRS, SEARCH_DIRS[0])
    polarity = _choice(params, "lf_polarity", POLARITIES, POLARITIES[0])
    th = _float_param(params, "lf_edge_th", 20.0, 0.0, 255.0)
    filt = _int_param(params, "lf_filter", 1, 1, 99)
    reject_pts = _int_param(params, "lf_reject_pts", 3, 0, 99)
    reject_dist = _float_param(params, "lf_reject_dist", 3.0, 0.0, 999.0)
    fit_mode = _choice(params, "lf_fit_mode", FIT_MODES, FIT_MODES[0])
    fit_scope = _choice(params, "lf_fit_scope", FIT_SCOPES, FIT_SCOPES[0])

    # ① 卡尺 + ② 采样 + ③④ 边缘
    points = []
    caliper_boxes = []
    for i in range(count):
        t = (i + 0.5) / float(count)
        cx = p1[0] + (p2[0] - p1[0]) * t
        cy = p1[1] + (p2[1] - p1[1]) * t
        ts, prof = _profile(gray, (cx, cy), (nx, ny), (ux, uy), scan, proj)
        if ts is None:
            continue
        cand = _edges(ts, prof, filt, th, polarity)
        if search_dir == "从左到右":
            order_key = lambda tt: (cx + nx * tt)          # noqa: E731  x 升序
        else:
            order_key = lambda tt: (cy + ny * tt)          # noqa: E731  y 升序
        pick = _pick_per_caliper(cand, edge_type, order_key)
        if pick is None:
            continue
        px = cx + nx * pick[0]
        py = cy + ny * pick[0]
        if px < 0 or py < 0 or px > w - 1 or py > h - 1:
            continue
        points.append((px, py))
        caliper_boxes.append({"cx": cx, "cy": cy, "w": proj, "h": scan,
                               "angle": math.degrees(math.atan2(uy, ux))})

    if len(points) < 2:
        # ★ 2026.12.14 用户拍板：**删除自动反向重试** —— 极性必须真实生效，
        #   否则「从白到黑 / 从黑到白 / 任意」三者失去意义；失败 ⇒ 节点报错 + 日志。
        return img, [{"__note__": "有效边缘点不足 2 个（当前极性「{0}」；可改「任意」或反向基准线/换极性）".format(polarity),
                      "__error__": True}]

    # ⑥ 拟合（局部/全局）
    if fit_scope == "局部" and len(points) >= 4:
        half = len(points) // 2
        best = None
        for seg in (points[:half], points[half:], points):
            c, v, _ = _fit_line(seg, fit_mode)
            if c is None:
                continue
            rms = _rms_of(seg, c, v)
            if best is None or rms < best[2]:
                best = (c, v, rms)
        c, v, rms = best if best else (None, None, 0.0)
    else:
        c, v, _ = _fit_line(points, fit_mode)
        rms = _rms_of(points, c, v) if c is not None else 0.0

    if c is None or v is None:
        return img, [{"__note__": "直线拟合失败（点分布退化）", "__error__": True}]

    # 拟合方向与基准线同向（避免方向翻转导致角度跳 180°）
    if (v[0] * ux + v[1] * uy) < 0:
        v = (-v[0], -v[1])

    # 剔除离群后再拟合一次（官方：剔除点数 + 剔除距离）
    kept = _reject(points, c, v, reject_dist, reject_pts)
    if len(kept) >= 2 and len(kept) < len(points):
        c2, v2, _ = _fit_line(kept, fit_mode)
        if c2 is not None and v2 is not None:
            c, v = c2, v2
            rms = _rms_of(kept, c, v)
            points = kept

    # ⑦ 端点定稿：把点投影到拟合线上取两端 → 裁剪到矩形
    proj_t = [((p[0] - c[0]) * v[0] + (p[1] - c[1]) * v[1]) for p in points]
    t0, t1 = min(proj_t), max(proj_t)
    a = (c[0] + v[0] * t0, c[1] + v[1] * t0)
    b = (c[0] + v[0] * t1, c[1] + v[1] * t1)
    a, b = _clip_to_image(a, b, w, h)
    if params.get("lf_reverse"):
        a, b = b, a

    angle = math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0]))
    if params.get("lf_angle_norm", True):
        if angle > 90.0:
            angle -= 180.0
        elif angle <= -90.0:
            angle += 180.0
    midx, midy = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0

    # 角度使能（NG 只写状态，不抛 __error__）
    ok_angle = True
    if params.get("lf_angle_enable"):
        expect = _float_param(params, "lf_angle_expect", 0.0, -360.0, 360.0)
        tol = _float_param(params, "lf_angle_tol", 0.0, 0.0, 360.0)
        ok_angle = (expect - tol) <= angle <= (expect + tol)

    info = {
        "直线起点X": round(a[0], 2), "直线起点Y": round(a[1], 2),
        "直线终点X": round(b[0], 2), "直线终点Y": round(b[1], 2),
        "中点X": round(midx, 2), "中点Y": round(midy, 2),
        "直线角度": round(angle, 2),
        "拟合误差": round(float(rms), 3),
        "边缘点个数": len(points),
        "轮廓点": [{"x": round(p[0], 2), "y": round(p[1], 2)} for p in points],
        "检测区域": _region_bbox(caliper_boxes),
        "卡尺框": caliper_boxes,
        "基准线": {"x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1], "auto": auto_line},
        "角度合格": ok_angle,
        "__geo__": {"points": [],
                    "lines": [{"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                               "angle": angle, "error": float(rms),
                               "points": [{"x": p[0], "y": p[1]} for p in points]}],
                    "circles": []},
    }
    return img, [info]


# --------------------------------------------------------------------------- 显示 / 日志 / 校验
def _draw_line_find(display, results, params):
    if display is None or not results:
        return
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict) or info.get("__error__"):
        return
    try:
        lw = _lw(display)
        if params.get("lf_show_roi") and isinstance(info.get("检测区域"), dict):
            r = info["检测区域"]
            u, v = _axes(r.get("angle", 0.0))
            hw, hh = r["w"] / 2.0, r["h"] / 2.0
            corners = _rect_corners(r)
            for i in range(4):
                cv2.line(display, (int(round(corners[i][0])), int(round(corners[i][1]))),
                         (int(round(corners[(i + 1) % 4][0])), int(round(corners[(i + 1) % 4][1]))),
                         _COLOR_ROI, lw, cv2.LINE_AA)
        # ★ 用户 2026.12.14：检测直线改由**覆盖层矢量线**画（2px、抗锯齿、缩放不变粗），
        #   不再往图像里 cv2.line（像素描线放大成方块）。
        if params.get("lf_show_points"):
            for p in info.get("轮廓点") or []:
                cv2.drawMarker(display, (int(round(p["x"])), int(round(p["y"]))), _COLOR_POINTS,
                               cv2.MARKER_CROSS, max(6, 8 * lw), max(1, lw))
        if params.get("lf_show_text", True):
            # ★ 用户 2026.12.14：cv2.putText **只支持 ASCII**，中文会变成「?」⇒ 结果层文字改英文/符号
            text = "A {0:.1f}deg  E {1:.2f}".format(float(info["直线角度"]), float(info["拟合误差"]))
            org = (int(round(info["中点X"])) + 6, int(round(info["中点Y"])) - 8)
            try:
                (tw, tht), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                cv2.rectangle(display, (org[0] - 3, org[1] - tht - 3), (org[0] + tw + 3, org[1] + 3),
                              (0, 0, 0), -1)
            except Exception:
                pass
            cv2.putText(display, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.45, _COLOR_TEXT, 1, cv2.LINE_AA)
    except Exception:
        return


def _format_line_find(results):
    if not results:
        return "无结果"
    info = results[0] if isinstance(results, list) else None
    if not isinstance(info, dict):
        return "无结果"
    if info.get("__error__"):
        return str(info.get("__note__") or "错误")
    return "直线 ({0:.1f},{1:.1f})→({2:.1f},{3:.1f})  角度 {4:.1f}°  误差 {5:.2f}  点 {6}".format(
        float(info.get("直线起点X") or 0), float(info.get("直线起点Y") or 0),
        float(info.get("直线终点X") or 0), float(info.get("直线终点Y") or 0),
        float(info.get("直线角度") or 0), float(info.get("拟合误差") or 0),
        int(info.get("边缘点个数") or 0))


def validate_line_find(params):
    """参数校验：夹取范围 + 修非法枚举；不改语义。"""
    fixed, notes = dict(params or {}), []
    for key, label, default, low, high in (
            ("lf_count", "卡尺数量", 10, 1, 200),
            ("lf_filter", "滤波尺寸", 1, 1, 99),
            ("lf_reject_pts", "剔除点数", 3, 0, 99)):
        try:
            got = int(round(float(fixed.get(key, default))))
        except Exception:
            got = default
        want = max(low, min(high, got))
        if want != got:
            notes.append("{0}应为 {1}~{2}，已改为 {3}".format(label, low, high, want))
        fixed[key] = want
    for key, label, default, low, high in (
            ("lf_edge_th", "边缘阈值", 20.0, 0.0, 255.0),
            ("lf_reject_dist", "剔除距离", 3.0, 0.0, 999.0),
            ("lf_height", "卡尺高", 30.0, 0.0, 4000.0),
            ("lf_width", "投影宽度", 5.0, 1.0, 200.0)):
        try:
            got = float(fixed.get(key, default))
        except Exception:
            got = default
        want = max(low, min(high, got))
        if abs(want - got) > 1e-9:
            notes.append("{0}应为 {1}~{2}，已改为 {3}".format(label, low, high, want))
        fixed[key] = want
    return fixed, notes, []


LINE_FIND_SPECS = (
    {
        "name": "直线查找",
        "run": line_find,
        "draw": _draw_line_find,
        "format_result": _format_line_find,
        "validate": validate_line_find,
        # ★ 2026.12.13 用户拍板：ROI = 矩形 + 基准线；形状与参数放运行参数页；
        #   卡尺/拟合参数收进折叠组，避免运行参数页过长。
        "ui": {"roi": "none", "caliper_edit": "line_find", "new_defaults": "line_find",
               "fold": {"label": "卡尺与拟合",
                        "keys": ("lf_line_x1", "lf_line_y1", "lf_line_x2",
                                 "lf_line_y2", "lf_count", "lf_height", "lf_width")}},
        "wants_geo": True,
        "max_inputs": 1,
        "param_specs": [
            ("lf_shape", "ROI 形状", "combo", {"options": list(SHAPES), "default": SHAPES[0]}),
            # 基准线
            ("lf_line_x1", "线起点X", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("lf_line_y1", "线起点Y", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("lf_line_x2", "线终点X", "int", {"min": -99999, "max": 99999, "default": -1}),
            ("lf_line_y2", "线终点Y", "int", {"min": -99999, "max": 99999, "default": -1}),
            # 卡尺布局
            ("lf_count", "卡尺数量", "int", {"min": 1, "max": 200, "default": 6}),
            ("lf_height", "卡尺高(0=自动)", "int", {"min": 0, "max": 4000, "default": 30}),
            ("lf_width", "投影宽度", "int", {"min": 1, "max": 200, "default": 5}),
            # 边缘
            ("lf_edge_type", "边缘类型", "combo", {"options": list(EDGE_TYPES), "default": EDGE_TYPES[0]}),
            ("lf_dir", "排序方式", "combo", {"options": list(SEARCH_DIRS), "default": SEARCH_DIRS[0]}),
            # ★ 用户 2026.12.14：默认「任意」——单极性受基线方向影响，容易"卡尺贴边却 0 点"
            ("lf_polarity", "边缘极性", "combo", {"options": list(POLARITIES), "default": "任意"}),
            ("lf_edge_th", "边缘阈值", "int", {"min": 0, "max": 255, "default": 20}),
            ("lf_filter", "滤波尺寸", "int", {"min": 1, "max": 99, "default": 1}),
            # 输出 / 角度
            ("lf_reverse", "直线查找反向", "bool", {"default": False}),
            ("lf_angle_norm", "角度归一化", "bool", {"default": True}),
            ("lf_angle_enable", "角度使能", "bool", {"default": False}),
            ("lf_angle_expect", "期望角(°)", "float",
             {"min": -180.0, "max": 180.0, "default": 0.0, "visible_when": ("lf_angle_enable", [True])}),
            ("lf_angle_tol", "角度容差(°)", "float",
             {"min": 0.0, "max": 180.0, "default": 0.0, "visible_when": ("lf_angle_enable", [True])}),
            # 剔除 / 拟合
            ("lf_reject_pts", "剔除点数", "int", {"min": 0, "max": 99, "default": 3}),
            ("lf_reject_dist", "剔除距离", "float", {"min": 0.0, "max": 999.0, "default": 3.0}),
            ("lf_fit_scope", "初始拟合", "combo", {"options": list(FIT_SCOPES), "default": FIT_SCOPES[0]}),
            ("lf_fit_mode", "拟合方式", "combo", {"options": list(FIT_MODES), "default": FIT_MODES[0]}),
            # 显示
            ("lf_show_line", "显示直线", "bool", {"default": True, "group": "display"}),
            ("lf_show_points", "显示轮廓点", "bool", {"default": False, "group": "display"}),
            ("lf_show_roi", "显示检测区域", "bool", {"default": False, "group": "display"}),
            ("lf_show_text", "显示角度与误差", "bool", {"default": True, "group": "display"}),
            ("lf_show_caliper", "显示卡尺形状", "bool", {"default": True, "group": "display"}),
        ],
    },
)
