# -*- coding: utf-8 -*-
"""「顶点查找」（定位类）—— 批次7 目标3-M1。

★ 2026.12.12 M1 修复第 2 阶段：**卡尺重做**（用户记录 §5 / §8.3）。
  · 卡尺模型：**主线（可任意角度）+ 等分卡尺 + 扫描长度 + 正/负法向**（进节点 params）；
  · 算法按 VM 的 7 步做一个可用子集：沿扫描方向投影出一维灰度 → 平滑 → 一维差分 →
    按极性找峰/谷 → 阈值 → **抛物线亚像素** → 评分 → 边缘对配对 → 每卡尺取前 N 个；
  · 卡尺可在**主画布**上直接拖（端点改主线、线身整体平移），松手才写 params。

★ 2026.12.12 M1 修复第 3 阶段：**顶点 = 两条拟合直线的交点**（用户记录 §8.2 / §5.7）。
  旧实现是「相邻条带灰度差 → 取分数最高的一个边缘点」，只对**垂直于扫描方向**的边有效
  ⇒ 用户实测「只有黑白像素的图片，找了多个位置才测出一个点，很多位置测不出点」。
  现在按 VM 的口径：
    ① **卡尺组 A**（`vf_cal_*`，默认 ROI 水平中线）扫出一条边 → 边缘点集 → 最小二乘直线 `A`；
    ② **卡尺组 B**（`vf_cal_b_*`，默认 ROI 竖直中线）扫出另一条边 → 边缘点集 → 直线 `B`；
    ③ **顶点 = A × B 的交点**（亚像素）；两组都拟合不出（只有一边可见）时**退化**为
       「该组分数最高的边缘点」，并在结果里写 `拟合方式 = 单边（xx 组）`（不假装是角点）；
    ④ 两组都拟合出来但**平行 / 交点在图外** ⇒ `__error__` + 日志写原因（不猜、不硬给点）；
    ⑤ `剔除点数(%)` = 按残差把离群边缘点剔掉（默认 10%），提高斜边/毛刺下的稳定性；
    ⑥ 结果新增 `模块状态`（OK / NG）与 `结果判断`：判断项只在**结果显示页**里配置，
       口径对齐 VM 与《M1 完整记录》§3-5：**数量判断（边缘个数）/ 边缘点X判断 / 边缘点Y判断**；
       NG **不**走 `__error__`（判断不通过 ≠ 执行失败：画布照刷、缓存照写、节点不变红）。
       ★ 2026.12.12 复审修正轮：判断对象从「顶点」改成"**全部边缘点**"（逐个判 X / Y 是否在闭区间内），
         旧键 `vf_judge_x/vf_x_min/vf_x_max`（顶点X判断）与本轮新键 `vf_judge_ex/...` 自动迁移。
  · `geo` 除 `points`（顶点）外，**新增 `lines`（两条拟合线）**，供后续「线线测量」等消费；
  · 圆卡尺 / 圆弧 / 扇环 → 随 M3 圆查找做（本版明确不支持，判据里钉死"不支持"）。

旧参数（`vf_scan` / `vf_dir`）走 `core.caliper_geometry.legacy_calipers()` 迁移，老工程不会报错。
"""
import cv2
import numpy as np

from core.caliper_geometry import (SIDES, caliper_params, line_calipers, line_of, line_step,
                                    point_in_rect, rect_bbox, rect_lines, rect_of, rect_segments)
from core.draw_guard import display_ok, info_dict  # 显示层安全守卫

POLARITIES = ("从黑到白", "从白到黑", "二者均支持")
DIRECTIONS = ("从左到右", "从上到下")   # 旧参数（迁移用，已不出现在参数表里）
SHAPES = ("矩形", "直线")              # ★ 用户 2026.12.12：两种形状都做，默认矩形
TURNS = ("逆时针", "顺时针")            # 矩形极性：决定扫哪两条边（左上角 / 右下角）
# 显示颜色（结果显示页可选的颜色名 → BGR）；不写死 RGB 常量，用户可改
_COLORS = {"红": (0, 0, 255), "绿": (0, 200, 0), "蓝": (255, 0, 0),
           "黄": (0, 255, 255), "青": (255, 255, 0), "洋红": (255, 0, 255),
           "橙": (0, 140, 255), "白": (255, 255, 255)}

# 每条卡尺沿主线方向取 3 条像素求平均（跨截面投影，抑制单像素噪声）
_CROSS_OFFSETS = (-1.0, 0.0, 1.0)
# 每条卡尺至少取这么多采样点（扫描长度再小也不会退化成一两个点）
_MIN_SAMPLES = 9
# 单次最多返回的边缘点（每卡尺 vf_max_results，总数上限防爆）
_MAX_TOTAL_EDGES = 2000
# 两条拟合线的夹角小于这个 |sin| 就判"平行"（≈1.15°）
_PARALLEL_SIN = 0.02


def _to_gray(img):
    if img is None:
        return None
    if img.ndim == 2:
        return img
    if img.shape[2] == 1:
        return img[:, :, 0]
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _int_param(params, key, default, low, high):
    try:
        value = int(round(float(params.get(key, default))))
    except Exception:
        value = default
    return max(low, min(high, value))


def _float_param(params, key, default):
    try:
        return float(params.get(key, default))
    except Exception:
        return float(default)


# ★ 2026.12.12 复审修正轮：判断项改名（顶点X/Y判断 → **边缘点X/Y判断**）的旧键迁移表。
#   目的：老 .vfproj / 直接调 run() 的老脚本仍能按原语义工作，且**只在新键缺失时**迁移
#   （新键一旦存在就绝不被旧键覆盖 —— 否则每次 validate 都会把用户改过的新值顶回去）。
_LEGACY_JUDGE_KEYS = (
    ("vf_judge_x", "vf_judge_ex"),
    ("vf_x_min", "vf_ex_min"),
    ("vf_x_max", "vf_ex_max"),
    ("vf_judge_y", "vf_judge_ey"),
    ("vf_y_min", "vf_ey_min"),
    ("vf_y_max", "vf_ey_max"),
)


def _migrate_judge_keys(params):
    """把旧判断键迁移到新键（返回**新 dict**，不改调用方的 params —— 保持 run 无副作用）。"""
    data = dict(params or {})
    for old_key, new_key in _LEGACY_JUDGE_KEYS:
        if new_key not in data and old_key in data:
            data[new_key] = data.pop(old_key)
    return data


def _bilinear(gray, xs, ys):
    """双线性采样（越界按边缘像素复制 —— 与 VM"边界外填充"同口径）。"""
    h, w = gray.shape[:2]
    xs = np.clip(xs, 0, w - 1)
    ys = np.clip(ys, 0, h - 1)
    x0 = np.floor(xs).astype(np.int32)
    y0 = np.floor(ys).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = xs - x0
    fy = ys - y0
    top = gray[y0, x0] * (1.0 - fx) + gray[y0, x1] * fx
    bot = gray[y1, x0] * (1.0 - fx) + gray[y1, x1] * fx
    return top * (1.0 - fy) + bot * fy


def _profiles(gray, calipers):
    """一排卡尺的**一维灰度信号**：形状 (卡尺数, 采样点数)。

    每条卡尺：中心 ± width/2 沿法向采样，并在主线方向取 ±1 像素共 3 条求平均。
    """
    if not calipers:
        return np.zeros((0, 0), np.float32)
    width = float(calipers[0]["width"])
    n = max(_MIN_SAMPLES, int(round(width)) + 1)
    ts = np.linspace(-width / 2.0, width / 2.0, n).astype(np.float32)
    centers = np.array([c["center"] for c in calipers], np.float32)      # (k, 2)
    normals = np.array([c["normal"] for c in calipers], np.float32)      # (k, 2)
    dirs = np.array([c["dir"] for c in calipers], np.float32)            # (k, 2)
    pts = centers[:, None, :] + ts[None, :, None] * normals[:, None, :]  # (k, n, 2)
    offs = np.array(_CROSS_OFFSETS, np.float32)[None, None, :, None]
    coords = pts[:, :, None, :] + offs * dirs[:, None, None, :]          # (k, n, 3, 2)
    vals = _bilinear(gray.astype(np.float32), coords[..., 0], coords[..., 1])
    return vals.mean(axis=2).astype(np.float32)


def _smooth_rows(prof, kernel_size):
    """逐行均值滤波（核宽 = kernel_size，边缘复制填充）。"""
    size = int(kernel_size)
    if size <= 1 or prof.size == 0:
        return prof
    if size % 2 == 0:
        size += 1
    pad = size // 2
    padded = np.pad(prof, ((0, 0), (pad, pad)), mode="edge")
    cs = np.cumsum(padded.astype(np.float64), axis=1)
    cs = np.concatenate([np.zeros((prof.shape[0], 1)), cs], axis=1)
    return ((cs[:, size:] - cs[:, :-size]) / float(size)).astype(np.float32)


def _pol_ok(polarity, pol):
    """某条候选边的极性符号（1 = 沿扫描方向变亮，2 = 变暗）是否被要求接受。"""
    if polarity == "从黑到白":
        return pol == 1
    if polarity == "从白到黑":
        return pol == 2
    return True


def _profile_edges(prof, step, t0, polarity, thresh):
    """逐卡尺找峰/谷（向量化），返回 [[(t, pol, score), ...], ...]。

    一阶差分 `d[i] = prof[i+1] - prof[i]` 落在区间中点 `t0 + (i+0.5)·step` 上；
    「从黑到白」找 d 的极大值、「从白到黑」找 d 的极小值、「二者均支持」找 |d| 的极大值；
    峰位再用**抛物线插值**取亚像素。
    """
    rows_count = prof.shape[0]
    out = [[] for _ in range(rows_count)]
    if prof.shape[1] < 3:
        return out
    d = prof[:, 1:] - prof[:, :-1]                      # (k, n-1)
    if polarity == "从黑到白":
        s = d
    elif polarity == "从白到黑":
        s = -d
    else:
        s = np.abs(d)
    mid = s[:, 1:-1]
    mask = (mid > s[:, :-2]) & (mid >= s[:, 2:]) & (mid >= float(thresh))
    rr, cc = np.nonzero(mask)
    if rr.size == 0:
        return out
    idx = cc + 1                                        # 在 s 里的下标（1..n-2）
    y0 = s[rr, idx - 1].astype(np.float64)
    y1 = s[rr, idx].astype(np.float64)
    y2 = s[rr, idx + 1].astype(np.float64)
    den = y0 - 2.0 * y1 + y2
    delta = np.zeros_like(y1)
    good = np.abs(den) > 1e-9
    delta[good] = 0.5 * (y0[good] - y2[good]) / den[good]
    delta = np.clip(delta, -0.5, 0.5)
    t_arr = t0 + (idx.astype(np.float64) + 0.5) * float(step) + delta * float(step)
    signed = d[rr, idx]
    pol_arr = np.where(signed > 0, 1, 2)
    score_arr = np.clip(np.abs(s[rr, idx].astype(np.float64)) / 255.0, 0.0, 1.0)
    for k in range(rr.size):
        out[int(rr[k])].append((float(t_arr[k]), int(pol_arr[k]), float(score_arr[k])))
    return out


def _pair_edges(candidates, polarity, polarity1, pair_width):
    """**边缘对**：每条卡尺里把「边缘0（按极性）+ 边缘1（按极性1）」配成一对。

    `pair_width > 0` ⇒ 只接受间距落在 `pair_width ± max(2, 25%)` 内的组合（取最接近者）；
    `pair_width = 0` ⇒ 取最近的一条后继边缘（自动测宽）。
    """
    first = [c for c in candidates if _pol_ok(polarity, c[1])]
    second = [c for c in candidates if _pol_ok(polarity1, c[1])]
    out = []
    for a in first:
        best = None
        for b in second:
            gap = b[0] - a[0]
            if gap <= 1e-6:
                continue
            cost = abs(gap - pair_width) if pair_width > 0 else gap
            if best is None or cost < best[0]:
                best = (cost, b, gap)
        if best is None:
            continue
        cost, b, gap = best
        if pair_width > 0 and cost > max(2.0, 0.25 * float(pair_width)):
            continue
        out.append({"t": (a[0] + b[0]) / 2.0, "pol": a[1],
                    "score": min(a[2], b[2]),
                    "pair": (round(a[0], 3), round(b[0], 3), round(gap, 3))})
    return out


def _extract_edges(gray, calipers, half, thresh, polarity, pair_on, pair_width,
                   polarity1, max_results):
    """一组卡尺 → 边缘点列表（`[{卡尺序号, x, y, t, 分数, 极性, 边缘对}]`）。

    ★ 第 3 阶段把这段从 `vertex_find()` 里抽成**两组共用**的函数（A 组 / B 组各调一次），
      避免"两份实现各自演化"。
    """
    edges = []
    if not calipers:
        return edges
    prof = _profiles(gray, calipers)
    if half > 1:
        # ★ 只在「滤波核半宽 > 1」时平滑（1 = 不滤波，与 VM「滤波尺寸 1 = 不处理」一致）
        prof = _smooth_rows(prof, 2 * half + 1)
    width = float(calipers[0]["width"])
    n = prof.shape[1]
    step = width / float(n - 1) if n > 1 else 1.0
    t0 = -width / 2.0
    # ★ 边缘对模式要同时拿"变亮 / 变暗"两类候选 ⇒ 先按"二者均支持"取全部，再按极性过滤
    scan_polarity = POLARITIES[2] if pair_on else polarity
    candidates = _profile_edges(prof, step, t0, scan_polarity, thresh)
    for cal, cand in zip(calipers, candidates):
        if pair_on:
            items = _pair_edges(cand, polarity, polarity1, pair_width)
        else:
            items = [{"t": t, "pol": pol, "score": sc, "pair": None}
                     for (t, pol, sc) in cand if _pol_ok(polarity, pol)]
        items.sort(key=lambda e: -float(e["score"]))
        for item in items[:max_results]:
            ex = cal["center"][0] + item["t"] * cal["normal"][0]
            ey = cal["center"][1] + item["t"] * cal["normal"][1]
            edges.append({
                "卡尺序号": int(cal["index"]),
                "x": round(float(ex), 3),
                "y": round(float(ey), 3),
                "t": round(float(item["t"]), 3),
                "分数": round(float(item["score"]), 4),
                "极性": int(item["pol"]),
                "边缘对": item["pair"],
            })
            if len(edges) >= _MAX_TOTAL_EDGES:
                return edges
    return edges


def _fit_line(points, reject_pct=0.0):
    """边缘点集 → **最小二乘直线**（总最小二乘 / SVD，任意角度都稳）。

    :param points: [边缘点 dict]（只取 x / y）
    :param reject_pct: 剔除离群点的百分比（0~50，按残差从大到小剔；剔完至少留 2 点）
    :return: dict(p1, p2, dir, angle, residual, kept, points) 或 None（点 < 2）

    为什么用总最小二乘而不是 `y = kx + b`：竖直边斜率无穷大，按 y 回归会除零 / 数值放大。
    """
    pts = [(float(p["x"]), float(p["y"])) for p in points if isinstance(p, dict)]
    if len(pts) < 2:
        return None
    keep = list(pts)
    reject_pct = max(0.0, min(50.0, float(reject_pct)))
    # 最多迭代两轮：一轮剔除后重新拟合，避免"剔一个又露一个"
    for _ in range(2):
        arr = np.asarray(keep, np.float64)
        mean = arr.mean(axis=0)
        _u, _s, vt = np.linalg.svd(arr - mean)
        d = vt[0]
        nrm = np.array([-d[1], d[0]])
        resid = np.abs((arr - mean) @ nrm)
        k = int(round(len(keep) * reject_pct / 100.0))
        if k <= 0 or len(keep) - k < 2:
            break
        order = np.argsort(resid)[::-1]
        drop = set(int(i) for i in order[:k])
        keep = [p for i, p in enumerate(keep) if i not in drop]
    arr = np.asarray(keep, np.float64)
    mean = arr.mean(axis=0)
    _u, _s, vt = np.linalg.svd(arr - mean)
    d = vt[0]
    nrm = np.array([-d[1], d[0]])
    resid = np.abs((arr - mean) @ nrm)
    rms = float(np.sqrt(float((resid ** 2).mean())))
    proj = (arr - mean) @ d
    p1 = mean + d * float(proj.min())
    p2 = mean + d * float(proj.max())
    angle = float(np.degrees(np.arctan2(d[1], d[0])))
    if angle > 90.0:
        angle -= 180.0
    elif angle <= -90.0:
        angle += 180.0
    return {"p1": (float(p1[0]), float(p1[1])), "p2": (float(p2[0]), float(p2[1])),
            "dir": (float(d[0]), float(d[1])), "angle": round(angle, 3),
            "residual": round(rms, 4), "kept": len(keep), "points": keep}


def _intersect(line_a, line_b):
    """两条**无限长直线**求交：返回 ((x, y), None) 或 (None, 原因文案)。

    平行判定用单位方向叉积（|sin 夹角| < 0.02 ≈ 1.15°）—— 近乎平行时交点会跑到几万像素外，
    对定位没有意义，按"平行"报错更诚实。
    """
    ax, ay = line_a["dir"]
    bx, by = line_b["dir"]
    den = ax * by - ay * bx
    if abs(den) < _PARALLEL_SIN:
        return None, "两条拟合线平行（夹角＜1.2°），没有唯一交点"
    px, py = line_a["p1"]
    qx, qy = line_b["p1"]
    t = ((qx - px) * by - (qy - py) * bx) / den
    return (px + t * ax, py + t * ay), None


def _judge(params, edges, vertex):
    """**结果显示页**的判断项：返回 (是否通过, 失败原因列表)。

    口径对齐 VM「结果判断」（《M1 完整记录》§3-5 / §4.1）：
      · **数量判断**：判**边缘个数**（启用时，无边缘点 ⇒ 0 不落在范围 ⇒ NG）；
      · **边缘点X / 边缘点Y判断**：对**全部边缘点**逐个判 X / Y 是否在闭区间内，任一超限 ⇒ NG；
      · 某档未启用 ⇒ 该档不参与判定（无点也不算 NG）。

    ★ 刻意**不**用 `__error__`：判断不通过 ≠ 执行失败（`__error__` 会让引擎"不刷画布、
      不覆盖缓存"，把一次正常的 NG 判断变成"这一行没跑"）。NG 只写 `模块状态` / `结果判断`。
    """
    fails = []
    edges = list(edges or [])
    if bool(params.get("vf_judge_count", False)):
        low = _int_param(params, "vf_count_min", 1, 0, 999999)
        high = _int_param(params, "vf_count_max", 99, 0, 999999)
        if not (low <= len(edges) <= high):
            fails.append("边缘个数 {0} 不在 [{1}, {2}]".format(len(edges), low, high))
    for axis, judge_key, low_key, high_key, field in (
            ("X", "vf_judge_ex", "vf_ex_min", "vf_ex_max", "x"),
            ("Y", "vf_judge_ey", "vf_ey_min", "vf_ey_max", "y")):
        if not bool(params.get(judge_key, False)):
            continue
        low = _float_param(params, low_key, 0.0)
        high = _float_param(params, high_key, 4096.0)
        bad = []
        for k, edge in enumerate(edges, 1):
            try:
                value = float(edge[field])
            except Exception:
                continue
            if not (low <= value <= high):
                bad.append("#{0} {1}={2:.2f}".format(k, axis, value))
        if bad:
            more = "…" if len(bad) > 3 else ""
            fails.append("边缘点{0} {1}{2} 不在 [{3:g}, {4:g}]（共 {5} 个）".format(
                axis, "；".join(bad[:3]), more, low, high, len(bad)))
    if not fails and vertex is None and not edges:
        # 无点且未启用数量判断 ⇒ 无从判，视为 OK（由 format_result 写"未找到顶点"）
        return True, []
    return (not fails), fails


def _b_calipers(params, roi, p1, p2):
    """**卡尺组 B** 的几何。

    默认 = **与 A 组主线正交**的 ROI 中线：A 近水平 ⇒ B 取竖中线（扫左右边）；
    A 近竖直 ⇒ B 取横中线（扫上下边）。这样默认配置就一定能导出"两条边 → 一个角点"，
    同时**旧参数迁移**（`vf_scan`/`vf_dir` 把 A 组主线摆成竖/横）也不会与 B 撞成平行。

    B 组与 A 组共用同一套 `line_calipers()` / `_extract_edges()`，只是参数前缀不同。
    """
    x, y, w, h = [int(v) for v in roi]
    try:
        x1 = int(round(float(params.get("vf_cal_b_x1", -1))))
        y1 = int(round(float(params.get("vf_cal_b_y1", -1))))
        x2 = int(round(float(params.get("vf_cal_b_x2", -1))))
        y2 = int(round(float(params.get("vf_cal_b_y2", -1))))
    except Exception:
        x1 = y1 = x2 = y2 = -1
    if min(x1, y1, x2, y2) < 0 or (x1 == x2 and y1 == y2):
        ax = float(p2[0]) - float(p1[0])
        ay = float(p2[1]) - float(p1[1])
        if abs(ax) >= abs(ay):
            # A 近水平 ⇒ B 竖中线（扫左右方向的边）
            cx = x + w // 2
            x1, y1, x2, y2 = cx, y, cx, y + h - 1
        else:
            # A 近竖直 ⇒ B 横中线（扫上下方向的边）
            cy = y + h // 2
            x1, y1, x2, y2 = x, cy, x + w - 1, cy
    count = _int_param(params, "vf_cal_b_count", 10, 1, 200)
    width = _int_param(params, "vf_cal_b_width", 30, 1, 300)
    side = str(params.get("vf_cal_b_side", SIDES[0]) or SIDES[0])
    if side not in SIDES:
        side = SIDES[0]
    return (x1, y1), (x2, y2), count, width, side


def _run_line_shape(img, gray, params, x, y, w, h):
    """**直线档**：沿用户画的那条线取一维灰度剖面，按极性翻转处取查找点。

    ★ 用户 2026.12.12 原话：「用户画一条直线，通过鼠标定义起点和终点，如果在这一条线的路径中
      经过了逻辑上的由黑到白（或其他逻辑，比如白到黑）时，那么就把那个点作为查找点……
      只保留一条线。」⇒ 本档不做两线拟合、不画第二条线/箭头/网格。
    """
    (l1, l2, _auto) = line_of(params, (gray.shape[1], gray.shape[0]))
    half = _int_param(params, "vf_filter", 1, 1, 15)
    thresh = _int_param(params, "vf_thresh", 75, 0, 255)
    polarity = str(params.get("vf_polarity", POLARITIES[0]) or POLARITIES[0])
    if polarity not in POLARITIES:
        polarity = POLARITIES[0]
    max_results = _int_param(params, "vf_max_results", 1, 1, 99)
    pts = line_step(l1, l2, 1.0)
    if len(pts) < 3:
        return img, [{"__note__": "卡尺直线太短（起点与终点重合），已跳过；"
                                 "请拖动两个端点拉开距离", "__error__": True}]
    xs = np.array([p[0] for p in pts], np.float32)
    ys = np.array([p[1] for p in pts], np.float32)
    vals = _bilinear(gray.astype(np.float32), xs, ys).astype(np.float32).reshape(1, -1)
    if half > 1:
        vals = _smooth_rows(vals, 2 * half + 1)
    cand = _profile_edges(vals, 1.0, 0.0, polarity, thresh)[0]
    cand.sort(key=lambda c: -float(c[2]))
    length = float(len(pts) - 1)
    edges = []
    for (t_val, pol, score) in cand[:max_results]:
        t_val = max(0.0, min(length, float(t_val)))
        k = int(round(t_val))
        edges.append({"卡尺序号": 0, "x": round(float(xs[k]), 3), "y": round(float(ys[k]), 3),
                      "t": round(t_val, 3), "分数": round(float(score), 4),
                      "极性": int(pol), "边缘对": None})
    vertex = edges[0] if edges else None
    vx = None if vertex is None else float(vertex["x"])
    vy = None if vertex is None else float(vertex["y"])
    ok, fails = _judge(params, edges, None if vertex is None else (vx, vy))
    x0 = int(round(min(xs.min(), xs.max())))
    y0 = int(round(min(ys.min(), ys.max())))
    bw = max(1, int(round(abs(float(xs.max() - xs.min())))) + 1)
    bh = max(1, int(round(abs(float(ys.max() - ys.min())))) + 1)
    info = {
        "顶点X": vx, "顶点Y": vy,
        "顶点分数": 0.0 if vertex is None else float(vertex["分数"]),
        "顶点极性": 0 if vertex is None else int(vertex["极性"]),
        "顶点距离": None if vertex is None else float(vertex["t"]),
        "拟合方式": "单线扫边",
        "模块状态": "OK" if ok else "NG",
        "结果判断": "OK" if ok else "NG（{0}）".format("；".join(fails)),
        "拟合线A": None, "拟合线B": None, "残差A": None, "残差B": None,
        "边缘个数": len(edges), "边缘个数A": len(edges), "边缘个数B": 0,
        "边缘点": [(e["x"], e["y"]) for e in edges],
        "边缘明细": [{"卡尺序号": 0, "x": e["x"], "y": e["y"], "分数": e["分数"],
                   "极性": e["极性"], "边缘对": None} for e in edges],
        "边缘明细A": [], "边缘明细B": [],
        "卡尺条数": 0, "卡尺": [], "卡尺箭头": [], "卡尺B": [], "卡尺B箭头": [],
        "主线": (float(l1[0]), float(l1[1]), float(l2[0]), float(l2[1])),
        "主线B": None, "扫描朝向": SIDES[0], "边缘对模式": False, "参数迁移": False,
        "检测区域": (x0, y0, bw, bh), "形状": "直线", "矩形": [],
    }
    points = [] if vertex is None else [{"x": round(vx, 2), "y": round(vy, 2), "src": "顶点查找"}]
    if points:
        info["__geo__"] = {"points": points, "lines": [], "circles": []}
    return img, [info]


def vertex_find(detector, img, roi, params, geo=None):
    """顶点查找：返回 (原图透传, [结果 dict])。

    :param roi: (x, y, w, h)，引擎按输入图裁好（只用于"自动主线"与"检测区域"显示）
    """
    gray = _to_gray(img)
    if gray is None:
        return img, [{"__note__": "没有输入图像", "__error__": True}]
    # ★ 复审修正轮：判断项旧键（顶点X/Y判断）→ 新键（边缘点X/Y判断）；直接调 run 的老工程也能迁移
    params = _migrate_judge_keys(params)
    x, y, w, h = [int(v) for v in roi]
    if w <= 0 or h <= 0:
        return img, [{"__note__": "ROI 尺寸为 0，已跳过（图像原样传给下游）", "__error__": True}]

    # ---- 形状分派（★ 2026.12.12 用户拍板：矩形 / 直线 两种都做，默认矩形；旧工程走「旧版」）----
    shape = str(params.get("vf_shape") or "").strip()
    legacy_keys = any(k in params for k in (
        "vf_cal_x1", "vf_cal_y1", "vf_cal_x2", "vf_cal_y2", "vf_cal_count",
        "vf_cal_width", "vf_cal_side", "vf_scan", "vf_dir"))
    if shape not in SHAPES:
        shape = "旧版" if legacy_keys else SHAPES[0]
    rect = None
    if shape == "直线":
        return _run_line_shape(img, gray, params, x, y, w, h)
    if shape == "矩形":
        rect = rect_of(params, (gray.shape[1], gray.shape[0]))
        parts = rect_lines(rect)
        (p1, p2, width, side) = parts["a"]
        (b1, b2, b_width, b_side) = parts["b"]
        count = b_count = int(rect["count"])
        migrated = False
        calipers_a = line_calipers(p1, p2, count, width, side)
        calipers_b = line_calipers(b1, b2, b_count, b_width, b_side)
        if not calipers_a or not calipers_b:
            return img, [{"__note__": "卡尺矩形太小（宽或高为 0），已跳过；"
                                     "请拖动矩形角点放大后再执行", "__error__": True}]
    else:
        p1, p2, count, width, side, migrated = caliper_params(params, roi)
        calipers_a = line_calipers(p1, p2, count, width, side)
        if not calipers_a:
            return img, [{"__note__": "卡尺主线 A 退化为一个点（两端点重合），已跳过；"
                                     "请拖动主线端点或在参数里填两个不同的点", "__error__": True}]
        b1, b2, b_count, b_width, b_side = _b_calipers(params, roi, p1, p2)
        calipers_b = line_calipers(b1, b2, b_count, b_width, b_side)
        if not calipers_b:
            return img, [{"__note__": "卡尺主线 B 退化为一个点（两端点重合），已跳过；"
                                     "请拖动主线端点或在参数里填两个不同的点", "__error__": True}]

    # ---- 公共算法参数 ----
    half = _int_param(params, "vf_filter", 1, 1, 15)
    thresh = _int_param(params, "vf_thresh", 75, 0, 255)
    polarity = str(params.get("vf_polarity", POLARITIES[0]) or POLARITIES[0])
    if polarity not in POLARITIES:
        polarity = POLARITIES[0]
    pair_on = bool(params.get("vf_edge_pair", False))
    pair_width = _int_param(params, "vf_pair_width", 0, 0, 500)
    polarity1 = str(params.get("vf_polarity1", POLARITIES[2]) or POLARITIES[2])
    if polarity1 not in POLARITIES:
        polarity1 = POLARITIES[2]
    max_results = _int_param(params, "vf_max_results", 1, 1, 99)
    reject = _int_param(params, "vf_reject", 10, 0, 50)

    edges_a = _extract_edges(gray, calipers_a, half, thresh, polarity, pair_on,
                             pair_width, polarity1, max_results)
    edges_b = _extract_edges(gray, calipers_b, half, thresh, polarity, pair_on,
                             pair_width, polarity1, max_results)
    edges = edges_a + edges_b

    # ---- 拟合（两组各一条）----
    fit_a = _fit_line(edges_a, reject) if len(edges_a) >= 2 else None
    fit_b = _fit_line(edges_b, reject) if len(edges_b) >= 2 else None

    vertex = None
    mode = ""
    fatal = None
    if fit_a is not None and fit_b is not None:
        vertex, fatal = _intersect(fit_a, fit_b)
        if vertex is not None:
            inside = (0 <= vertex[0] <= (gray.shape[1] - 1)
                      and 0 <= vertex[1] <= (gray.shape[0] - 1))
            if not inside:
                fatal = ("两条拟合线的交点在图像外（{0:.1f}, {1:.1f}），"
                         "请检查卡尺位置 / 极性").format(vertex[0], vertex[1])
                vertex = None
            else:
                mode = "两线交点"
    if vertex is None and fatal is None:
        # ★ 退化：只有一组能拟合（另一边不在搜索范围内）⇒ 取该组"分数最高、且离卡尺中心最近"的边缘点。
        #   为什么加"最近"这个次序：单边时所有卡尺分数往往相同（都是 1.0），只按分数取会永远选中
        #   第一条卡尺（顶点贴在图边），对用户没有意义。
        def _best(items):
            return max(items, key=lambda e: (float(e["分数"]), -abs(float(e["t"]))))

        if fit_a is not None:
            best = _best(edges_a)
            vertex = (float(best["x"]), float(best["y"]))
            mode = "单边（A 组）"
        elif fit_b is not None:
            best = _best(edges_b)
            vertex = (float(best["x"]), float(best["y"]))
            mode = "单边（B 组）"
        else:
            # ★ 两条边都没凑够点：**不是错误**（用户只框到一条边时就是这样），
            #   与旧版一致地返回「边缘个数 = 0 / 顶点为空」，日志由 format_result 写「未找到顶点」。
            mode = "无（边缘点不足）"
    # ★ 用户问题 7：**矩形就是检测范围** —— 两线交点跑到矩形外 ⇒ 判定无效（不再是"照报坐标"）
    if shape == "矩形" and vertex is not None and fatal is None and rect is not None:
        if not point_in_rect(vertex, rect):
            fatal = ("两线拟合出的交点不在卡尺矩形内（{0:.1f}, {1:.1f}）；"
                     "请把矩形套住角点，或切换「顺/逆时针」极性").format(vertex[0], vertex[1])
            vertex = None
    if vertex is None and fatal is not None:
        return img, [{"__note__": "未找到顶点：{0}".format(fatal), "__error__": True}]

    # ---- 顶点辅助量 ----
    if vertex is not None:
        vx, vy = float(vertex[0]), float(vertex[1])
        lx, ly = p2[0] - p1[0], p2[1] - p1[1]
        llen = max(1e-6, (lx * lx + ly * ly) ** 0.5)
        dist = (vx - p1[0]) * lx / llen + (vy - p1[1]) * ly / llen
        nearest = min(edges, key=lambda e: (e["x"] - vx) ** 2 + (e["y"] - vy) ** 2)
        polar = int(nearest["极性"])
    else:
        vx = vy = None
        dist = None
        polar = 0
    quality = []
    for fit, width_i in ((fit_a, width), (fit_b, b_width)):
        if fit is None:
            continue
        quality.append(max(0.0, min(1.0, 1.0 - float(fit["residual"]) / max(1.0, width_i / 2.0))))
    score = min(quality) if quality else 0.0

    ok, fails = _judge(params, edges, None if vertex is None else (vx, vy))
    info = {
        "顶点X": None if vertex is None else round(vx, 2),
        "顶点Y": None if vertex is None else round(vy, 2),
        "顶点分数": round(float(score), 4),
        "顶点极性": polar,
        # ★ 语义：顶点沿**主线 A** 方向到主线 A 起点的距离（第 2 阶段定的口径，未变）
        "顶点距离": None if dist is None else round(float(dist), 2),
        "拟合方式": mode,
        "模块状态": "OK" if ok else "NG",
        "结果判断": "OK" if ok else "NG（{0}）".format("；".join(fails)),
        "拟合线A": {"p1": [round(fit_a["p1"][0], 2), round(fit_a["p1"][1], 2)],
                    "p2": [round(fit_a["p2"][0], 2), round(fit_a["p2"][1], 2)],
                    "角度": fit_a["angle"]} if fit_a is not None else None,
        "拟合线B": {"p1": [round(fit_b["p1"][0], 2), round(fit_b["p1"][1], 2)],
                    "p2": [round(fit_b["p2"][0], 2), round(fit_b["p2"][1], 2)],
                    "角度": fit_b["angle"]} if fit_b is not None else None,
        "残差A": None if fit_a is None else fit_a["residual"],
        "残差B": None if fit_b is None else fit_b["residual"],
        "边缘个数": len(edges),
        "边缘个数A": len(edges_a),
        "边缘个数B": len(edges_b),
        "边缘点": [(round(e["x"], 2), round(e["y"], 2)) for e in edges],
        "边缘明细": [{"卡尺序号": e["卡尺序号"], "x": e["x"], "y": e["y"], "分数": e["分数"],
                   "极性": e["极性"], "边缘对": e["边缘对"]} for e in edges],
        "边缘明细A": [{"卡尺序号": e["卡尺序号"], "x": e["x"], "y": e["y"], "分数": e["分数"],
                    "极性": e["极性"], "边缘对": e["边缘对"]} for e in edges_a],
        "边缘明细B": [{"卡尺序号": e["卡尺序号"], "x": e["x"], "y": e["y"], "分数": e["分数"],
                    "极性": e["极性"], "边缘对": e["边缘对"]} for e in edges_b],
        "卡尺条数": len(calipers_a),
        "卡尺": [cal["seg"] for cal in calipers_a],
        "卡尺箭头": [(cal["center"], cal["normal"]) for cal in calipers_a],
        "卡尺B": [cal["seg"] for cal in calipers_b],
        "卡尺B箭头": [(cal["center"], cal["normal"]) for cal in calipers_b],
        "主线": (float(p1[0]), float(p1[1]), float(p2[0]), float(p2[1])),
        "主线B": (float(b1[0]), float(b1[1]), float(b2[0]), float(b2[1])),
        "扫描朝向": side,
        "边缘对模式": pair_on,
        "参数迁移": migrated,
        "检测区域": rect_bbox(rect) if (shape == "矩形" and rect is not None) else (x, y, w, h),
        "形状": shape,
        "矩形": rect_segments(rect)[0] if (shape == "矩形" and rect is not None) else [],
    }
    # ★ geo：点（顶点）+ 线（两条拟合线，给下游「线线测量」等消费）
    lines = []
    for fit in (fit_a, fit_b):
        if fit is None:
            continue
        lines.append({"p1": [round(fit["p1"][0], 2), round(fit["p1"][1], 2)],
                      "p2": [round(fit["p2"][0], 2), round(fit["p2"][1], 2)],
                      "angle": fit["angle"], "src": "顶点查找"})
    points = [] if vertex is None else [{"x": round(vx, 2), "y": round(vy, 2),
                                         "src": "顶点查找"}]
    if points or lines:
        info["__geo__"] = {"points": points, "lines": lines, "circles": []}
    return img, [info]


def _format_vertex(results):
    info = results[0] if results and isinstance(results[0], dict) else {}
    if info.get("顶点X") is None:
        return "顶点查找：未找到顶点（边缘 {0} 个）".format(int(info.get("边缘个数") or 0))
    text = "顶点 ({0}, {1}) {2} 边缘 {3} 个".format(
        info.get("顶点X"), info.get("顶点Y"), info.get("拟合方式") or "",
        int(info.get("边缘个数") or 0))
    if info.get("模块状态") == "NG":
        return "NG " + text + " ← " + str(info.get("结果判断") or "")
    return text


def _lw(display):
    """线宽（**按图像短边派生**，不写死像素）：小图 1~2px、大图更粗，缩放后仍看得清。"""
    try:
        h, w = display.shape[:2]
    except Exception:
        return 1
    return max(1, int(round(min(h, w) / 500.0)) + 1)


def _bgr(params, key, default):
    """取结果显示页选的颜色名 → BGR（名字不认识 ⇒ 用默认色）。"""
    name = str((params or {}).get(key) or "")
    return _COLORS.get(name, default)


def _draw_vertex(display, results, params):
    """显示层（★ 用户 2026.12.12 问题 4/5/6/8 重做）：

    · **卡尺阵列与箭头不再由这里画**（改由主画布编辑层画，避免"两条线各走各的"）；
    · 线宽按图像短边派生、全部 `cv2.LINE_AA`（缩放后不糊）；
    · 顶点 = **空心圆环 + 十字**（不再是实心小圆）；
    · 坐标文字 = **半透明黑底 + 白字**，字号按图像尺寸派生；
    · 颜色 / 透明度来自结果显示页参数（`vf_ok_color` / `vf_ng_color` / `vf_alpha`）。
    """
    if not display_ok(display):
        return
    info = info_dict(results)
    if info is None:
        return
    try:
        alpha = float(params.get("vf_alpha", 1.0))
    except Exception:
        alpha = 1.0
    alpha = max(0.0, min(1.0, alpha))
    layer = display.copy()
    th = _lw(layer)
    fs = max(0.35, min(1.2, min(layer.shape[:2]) / 900.0))
    ok_col = _bgr(params, "vf_ok_color", (0, 0, 255))
    ng_col = _bgr(params, "vf_ng_color", (255, 0, 255))
    try:
        # ★ 2026.12.13 用户拍板：**结果层不再画"直线档检测线"**（蓝线）。
        #   直线只由主画布的**编辑层**在"选中该节点"时画 ⇒ 跑别的节点时不会被旧线干扰。
        #   `__editing__` 标记保留给其它显示项使用（引擎只对选中节点传副本）。
        editing = bool(params.get("__editing__"))
        show_caliper = bool(params.get("vf_show_caliper", True))
        # ★ 用户 2026.12.12 问题③：**默认不显示检测区域**；且**直线档不画包围盒**
        #   （直线档的"检测区域"只是线段的外接框，画出来会被误认成矩形）。
        if params.get("vf_show_roi", False) and info.get("检测区域"):
            segs = info.get("矩形") or []
            if segs:
                for (a, b) in segs:
                    _seg(layer, a, b, (0, 200, 255), th)
            elif info.get("形状") != "直线":
                x, y, w, h = [int(v) for v in info["检测区域"]]
                cv2.rectangle(layer, (x, y), (x + w, y + h), (0, 200, 255), th)
        # ★ 2026.12.13 用户问题③：缺键时必须按**界面默认（关）**处理，
        #   否则老节点一执行就冒绿叉（params 里没有这个键 ⇒ 原来按 True 画）。
        if params.get("vf_show_edges", False):
            for (px, py) in info.get("边缘点") or []:
                cv2.drawMarker(layer, (int(round(px)), int(round(py))), (0, 255, 180),
                               cv2.MARKER_TILTED_CROSS, max(5, th * 4), max(1, th),
                               cv2.LINE_AA)
        # ★ 用户 2026.12.12：「蓝线（B 组拟合线）/ 绿线（A 组拟合线）加开关，默认隐藏」
        if params.get("vf_show_fit", False):
            for key, color in (("拟合线A", (0, 200, 0)), ("拟合线B", (255, 160, 0))):
                line = info.get(key)
                if line:
                    _seg(layer, line["p1"], line["p2"], color, th)
        status = str(info.get("模块状态") or "OK")
        color = ok_col if status == "OK" else ng_col
        if params.get("vf_show_vertex", True) and info.get("顶点X") is not None:
            cx, cy = int(round(float(info["顶点X"]))), int(round(float(info["顶点Y"])))
            # ★ 用户 2026.12.12 问题⑥：半径做成参数（0 = 自动派生），样式改**实心圆 + 十字**
            try:
                radius = int(round(float(params.get("vf_vertex_radius", 6))))
            except Exception:
                radius = 6
            rr = radius if radius > 0 else max(5, int(round(min(layer.shape[:2]) / 120.0)))
            rr = max(1, min(200, rr))
            cv2.circle(layer, (cx, cy), rr, color, -1, cv2.LINE_AA)
            # ★ 2026.12.13 用户问题⑤：点和十字**整体等比缩放**（原来 max(4,…) 把十字尺寸托住，
            #   半径调小后圆变小、十字不变）。
            ext = max(1, int(round(rr * 1.6)))
            cv2.line(layer, (cx - ext, cy), (cx + ext, cy), color, max(1, th - 1), cv2.LINE_AA)
            cv2.line(layer, (cx, cy - ext), (cx, cy + ext), color, max(1, th - 1), cv2.LINE_AA)
            # ★ 2026.12.13 用户问题⑥：坐标文字单独开关（默认显示）
            if bool(params.get("vf_show_text", True)):
                text = "({0:.2f}, {1:.2f}) {2}".format(
                    float(info["顶点X"]), float(info["顶点Y"]), status)
                org = (cx + rr + 7, max(int(18 * fs / 0.5) + 4, cy - rr))
                try:
                    (tw, tht), _base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
                except Exception:
                    tw, tht = 8 * len(text), 12
                cv2.rectangle(layer, (org[0] - 4, org[1] - tht - 4),
                              (org[0] + tw + 4, org[1] + 4), (0, 0, 0), -1)
                cv2.putText(layer, text, org, cv2.FONT_HERSHEY_SIMPLEX, fs,
                            (255, 255, 255), 1, cv2.LINE_AA)
    except Exception:
        return
    if alpha < 0.999:
        cv2.addWeighted(layer, alpha, display, 1.0 - alpha, 0, display)
    else:
        display[:] = layer


def _seg(display, a, b, color, width=None):
    """画一条 int 线段（显示层小工具，坏数据静默跳过）。线宽默认按图像派生、抗锯齿。"""
    try:
        lw = int(width) if width else _lw(display)
        cv2.line(display, (int(round(a[0])), int(round(a[1]))),
                 (int(round(b[0])), int(round(b[1]))), color, lw, cv2.LINE_AA)
    except Exception:
        return


def _draw_pair(display, info, edge, t0, t1):
    """把一对边缘之间的连线画出来（只画显示层，失败静默）。"""
    try:
        main_line = info.get("主线") or (0, 0, 0, 0)
        p1 = (float(main_line[0]), float(main_line[1]))
        p2 = (float(main_line[2]), float(main_line[3]))
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = max(1e-6, (dx * dx + dy * dy) ** 0.5)
        ux, uy = dx / length, dy / length
        nx, ny = uy, -ux
        # 用中心点反推：edge 是配对中点 ⇒ 中心 = edge - t_mid·n
        tmid = (t0 + t1) / 2.0
        cx = float(edge["x"]) - tmid * nx
        cy = float(edge["y"]) - tmid * ny
        a = (int(round(cx + t0 * nx)), int(round(cy + t0 * ny)))
        b = (int(round(cx + t1 * nx)), int(round(cy + t1 * ny)))
        cv2.line(display, a, b, (0, 220, 255), 1)
    except Exception:
        return


def validate_vertex(params):
    """参数校验：夹取 + 极性白名单 + 主线端点静默夹紧（错值改回默认并说明）。"""
    # ★ 复审修正轮：先做判断项旧键迁移（顶点X/Y判断 → 边缘点X/Y判断），再按新键校验
    fixed, notes = _migrate_judge_keys(params), []
    if fixed != dict(params or {}):
        notes.append("判断项已按新口径迁移：顶点X/Y判断 → **边缘点X/Y判断**（判定对象改为全部边缘点）")
    for key, label, low, high, default in (
            ("vf_filter", "滤波核半宽", 1, 15, 1),
            ("vf_thresh", "对比阈值", 0, 255, 75),
            ("vf_rect_count", "数量", 1, 200, 10),
            ("vf_rect_scan", "扫描长度", 0, 3000, 0),
            ("vf_cal_count", "数量", 1, 200, 10),
            ("vf_cal_width", "扫描长度", 1, 300, 30),
            ("vf_cal_b_count", "卡尺B数量", 1, 200, 10),
            ("vf_cal_b_width", "卡尺B扫描长度", 1, 300, 30),
            ("vf_pair_width", "边缘对宽度", 0, 500, 0),
            ("vf_max_results", "最大结果数", 1, 99, 1),
            ("vf_reject", "剔除点数", 0, 50, 10),
            ("vf_count_min", "边缘个数下限", 0, 999999, 1),
            ("vf_count_max", "边缘个数上限", 0, 999999, 99)):
        got = fixed.get(key, default)
        want = max(low, min(high, _int_param({key: got}, key, default, low, high)))
        if want != got:
            notes.append("{0}必须是 {1}~{2} 内的整数，已改为 {3}（原 {4}）".format(
                label, low, high, want, got))
        fixed[key] = want
    # 主线四个坐标（A / B）：负数 = 自动（留 -1 不动）；非负但端点重合 ⇒ 说明会退回自动
    for prefix, label_prefix in (("vf_cal_", "卡尺主线 A"), ("vf_cal_b_", "卡尺主线 B")):
        for suffix, axis in (("x1", "X1"), ("y1", "Y1"), ("x2", "X2"), ("y2", "Y2")):
            key = prefix + suffix
            got = fixed.get(key, -1)
            try:
                want = int(round(float(got)))
            except Exception:
                want = -1
            if want < -1:
                want = -1
            if want != got:
                notes.append("{0} {1} 必须是整数（-1 = 自动），已改为 {2}（原 {3}）".format(
                    label_prefix, axis, want, got))
            fixed[key] = want
        if min(fixed.get(prefix + "x1", -1), fixed.get(prefix + "y1", -1)) >= 0:
            if (fixed.get(prefix + "x1") == fixed.get(prefix + "x2")
                    and fixed.get(prefix + "y1") == fixed.get(prefix + "y2")):
                notes.append("{0} 两端点重合，执行时按「自动」放置".format(label_prefix))
    # ★ 2026.12.12：形状 / 矩形极性白名单（新参数）
    for key, label, allowed in (("vf_shape", "形状", SHAPES),
                                ("vf_rect_turn", "极性", TURNS)):
        got = fixed.get(key, allowed[0])
        if got not in allowed:
            fixed[key] = allowed[0]
            notes.append("{0}不在可选范围内，已改为「{1}」（原 {2}）".format(label, allowed[0], got))
        else:
            fixed[key] = got
    # 矩形四个几何量：-1 = 自动；角度允许负数
    for key, label in (("vf_rect_cx", "中心X"), ("vf_rect_cy", "中心Y"),
                       ("vf_rect_w", "宽"), ("vf_rect_h", "高")):
        got = fixed.get(key, -1)
        try:
            want = int(round(float(got)))
        except Exception:
            want = -1
        want = max(-1, min(20000, want))
        if want != got:
            notes.append("{0}必须是整数（-1 = 自动），已改为 {1}（原 {2}）".format(label, want, got))
        fixed[key] = want
    got = fixed.get("vf_vertex_radius", 6)
    try:
        want = int(round(float(got)))
    except Exception:
        want = 6
    want = max(0, min(200, want))
    if want != got:
        notes.append("顶点半径必须是 0~200 的整数（0 = 自动），已改为 {0}（原 {1}）".format(want, got))
    fixed["vf_vertex_radius"] = want
    got = fixed.get("vf_rect_angle", 0.0)
    try:
        angle = float(got)
    except Exception:
        angle = 0.0
    angle = max(-180.0, min(180.0, angle))
    if angle != got:
        notes.append("矩形角度必须在 -180~180，已改为 {0}（原 {1}）".format(angle, got))
    fixed["vf_rect_angle"] = angle
    # 透明度（结果显示页）
    try:
        alpha = float(fixed.get("vf_alpha", 1.0))
    except Exception:
        alpha = 1.0
    fixed["vf_alpha"] = max(0.0, min(1.0, alpha))
    for key, label, allowed in (("vf_polarity", "边缘极性", POLARITIES),
                                ("vf_polarity1", "边缘1极性", POLARITIES),
                                ("vf_cal_side", "扫描朝向", SIDES),
                                ("vf_cal_b_side", "卡尺B扫描朝向", SIDES)):
        got = fixed.get(key, allowed[0])
        if got not in allowed:
            fixed[key] = allowed[0]
            notes.append("{0}不在可选范围内，已改为「{1}」（原 {2}）".format(label, allowed[0], got))
    # 旧键（迁移用）：只做白名单，不参与显示
    if "vf_dir" in fixed and fixed["vf_dir"] not in DIRECTIONS:
        fixed["vf_dir"] = DIRECTIONS[0]
    # ★ 2026.12.13：显示开关的**缺键补默认**（老工程没存过这些键 ⇒ 界面说"关"、
    #   draw 却按 True 画，出现"第一次执行就冒绿叉"）。只补**缺失**的键，已有值一律不动。
    for _key, _default in (("vf_show_vertex", True), ("vf_show_caliper", True),
                           ("vf_show_edges", False), ("vf_show_fit", False),
                           ("vf_show_roi", False), ("vf_show_text", True)):
        fixed.setdefault(_key, _default)
    for flag in ("vf_edge_pair", "vf_judge_count", "vf_judge_ex", "vf_judge_ey",
                 "vf_show_caliper", "vf_show_text", "vf_show_fit", "vf_show_edges",
                 "vf_show_roi", "vf_show_vertex"):
        try:
            fixed[flag] = bool(fixed.get(flag, False))
        except Exception:
            fixed[flag] = False
    if fixed["vf_edge_pair"] and fixed.get("vf_pair_width", 0) < 0:
        fixed["vf_pair_width"] = 0
    # 判断上下限：下限 > 上限 ⇒ 互换（否则永远 NG，属静默错误）
    for low_key, high_key, label in (("vf_count_min", "vf_count_max", "边缘个数"),
                                     ("vf_ex_min", "vf_ex_max", "边缘点X"),
                                     ("vf_ey_min", "vf_ey_max", "边缘点Y")):
        low = _float_param(fixed, low_key, 0.0)
        high = _float_param(fixed, high_key, 4096.0)
        if low > high:
            fixed[low_key], fixed[high_key] = high, low
            notes.append("{0}的下限 > 上限，已互换（{1} / {2}）".format(label, high, low))
    return fixed, notes, []


def _spec_param(key, label, kind, options):
    return (key, label, kind, options)


VERTEX_FIND_SPECS = (
    {
        "name": "顶点查找",
        "run": vertex_find,
        "draw": _draw_vertex,
        "format_result": _format_vertex,
        "validate": validate_vertex,
        # ★ 卡尺可在主画布拖拽编辑；★ 用户 2026.12.12 问题 7：不再用独立 ROI（矩形即检测范围）
        #   ★ 折叠：几何类参数收进「卡尺几何」折叠组（用户 2026.12.12 要求「参数加折叠按钮」）
        "ui": {"roi": "none", "caliper_edit": "rect",
               "fold": {"label": "卡尺几何",
                        "keys": ("vf_rect_cx", "vf_rect_cy", "vf_rect_w", "vf_rect_h",
                                 "vf_rect_angle", "vf_rect_turn", "vf_rect_count",
                                 "vf_rect_scan", "vf_line_x1", "vf_line_y1", "vf_line_x2",
                                 "vf_line_y2")}},
        "param_specs": [
            # ---- 形状（两套都做，参数按形状显隐）----
            ("vf_shape", "形状", "combo",
             {"options": list(SHAPES), "default": SHAPES[0]}),
            # ---- 矩形档：中心 / 宽高 / 角度 / 顺逆时针极性 / 数量 / 扫描长度 ----
            ("vf_rect_cx", "中心X", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_cy", "中心Y", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_w", "宽", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_h", "高", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_angle", "角度(°)", "float",
             {"min": -180.0, "max": 180.0, "decimals": 1, "default": 0.0,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_turn", "极性", "combo",
             {"options": list(TURNS), "default": TURNS[0],
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_count", "数量", "int",
             {"min": 1, "max": 200, "default": 10,
              "visible_when": ("vf_shape", ["矩形"])}),
            ("vf_rect_scan", "扫描长度", "int",
             {"min": 0, "max": 3000, "default": 0,
              "visible_when": ("vf_shape", ["矩形"])}),
            # ---- 直线档：一条线的两个端点 + 最大结果数 ----
            ("vf_line_x1", "起点X", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["直线"])}),
            ("vf_line_y1", "起点Y", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["直线"])}),
            ("vf_line_x2", "终点X", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["直线"])}),
            ("vf_line_y2", "终点Y", "int",
             {"min": -1, "max": 20000, "default": -1,
              "visible_when": ("vf_shape", ["直线"])}),
            # ---- 公共找边参数（VM 的运行参数）----
            ("vf_filter", "滤波核半宽", "int",
             {"min": 1, "max": 15, "default": 1}),
            ("vf_thresh", "对比阈值", "int",
             {"min": 0, "max": 255, "default": 75}),
            ("vf_polarity", "边缘极性", "combo",
             {"options": list(POLARITIES), "default": POLARITIES[0]}),
            ("vf_max_results", "最大结果数", "int",
             {"min": 1, "max": 99, "default": 1}),
            # ★ 2026.12.13 用户问题⑤：隐藏卡尺形状（放运行参数页，默认显示）
            ("vf_show_caliper", "显示卡尺形状", "bool", {"default": True}),
            ("vf_reject", "剔除点数（%）", "int",
             {"min": 0, "max": 50, "default": 10,
              "visible_when": ("vf_shape", ["矩形"])}),
            # ---- 结果显示页：结果判断 ----
            ("vf_judge_count", "边缘个数判断", "bool",
             {"default": False, "group": "display"}),
            ("vf_count_min", "边缘个数下限", "int",
             {"min": 0, "max": 999999, "default": 1, "group": "display",
              "visible_when": ("vf_judge_count", [True])}),
            ("vf_count_max", "边缘个数上限", "int",
             {"min": 0, "max": 999999, "default": 99, "group": "display",
              "visible_when": ("vf_judge_count", [True])}),
            ("vf_judge_ex", "边缘点X判断", "bool",
             {"default": False, "group": "display"}),
            ("vf_ex_min", "边缘点X下限", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "group": "display", "visible_when": ("vf_judge_ex", [True])}),
            ("vf_ex_max", "边缘点X上限", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 4096.0,
              "group": "display", "visible_when": ("vf_judge_ex", [True])}),
            ("vf_judge_ey", "边缘点Y判断", "bool",
             {"default": False, "group": "display"}),
            ("vf_ey_min", "边缘点Y下限", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 0.0,
              "group": "display", "visible_when": ("vf_judge_ey", [True])}),
            ("vf_ey_max", "边缘点Y上限", "float",
             {"min": -99999.0, "max": 99999.0, "decimals": 2, "default": 4096.0,
              "group": "display", "visible_when": ("vf_judge_ey", [True])}),
            # ---- 结果显示页：图像显示 + 颜色 / 透明度（VM 口径）----
            ("vf_show_vertex", "显示顶点", "bool",
             {"default": True, "group": "display"}),
            ("vf_vertex_radius", "顶点半径（0 = 自动）", "int",
             {"min": 0, "max": 200, "default": 6, "group": "display"}),
            ("vf_show_edges", "显示边缘点", "bool",
             {"default": False, "group": "display"}),
            ("vf_show_fit", "显示拟合线", "bool",
             {"default": False, "group": "display"}),
            ("vf_show_roi", "显示检测区域", "bool",
             {"default": False, "group": "display"}),
            # ★ 2026.12.13 用户问题⑥：隐藏坐标文字（放「图像显示」组，默认显示）
            ("vf_show_text", "显示坐标文字", "bool",
             {"default": True, "group": "display"}),
            ("vf_ok_color", "OK 颜色", "combo",
             {"options": list(_COLORS.keys()), "default": "红", "group": "display"}),
            ("vf_ng_color", "NG 颜色", "combo",
             {"options": list(_COLORS.keys()), "default": "洋红", "group": "display"}),
            ("vf_alpha", "透明度", "float",
             {"min": 0.0, "max": 1.0, "decimals": 2, "default": 1.0, "group": "display"}),
        ],
    },
)
