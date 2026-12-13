# -*- coding: utf-8 -*-
"""卡尺几何（**零 Qt、纯函数**）—— 顶点查找 / 直线查找 / 圆查找共用。

★ 2026.12.12 M1 修复第 2 阶段：卡尺模型重做（用户记录 §5 / §8.3「VM 卡尺最重要的可编辑功能」）。

口径（对齐海康 VM「卡尺工具 / 顶点检测」）：
  · **主线**：两个端点 p1 / p2 决定卡尺阵的排布方向与位置（可以任意角度）；
  · **卡尺**：沿主线**等分** count 条，每条是垂直于主线的一段短线（长度 = 扫描长度 width）；
  · **扫描方向**：每条卡尺沿**法向**扫描（正法向 = 主线方向顺时针转 90°，负法向反之）；
  · 旧模型（按 ROI 长边 ÷ 扫描宽度等分条带）**已删除** —— 那只是"矩形框 + 一排竖线"，
    不能旋转、不能改位置、没有任意角度（用户 2026.12.12 明确否定）。

谁在用：
  · 算子算边缘点（`ops/locate/VertexFindOps.py` 按卡尺逐条取一维灰度信号）；
  · 显示层把卡尺阵列 / 箭头画出来（只读叠加，**不参与算法、不影响下游**）；
  · 主画布卡尺编辑（`widgets/caliper_edit.py` 拖动端点 / 整体平移，只写 params）；
  · 判据断言"条数 / 角度 / 扫描长度 / 方向"。

坐标一律是**原图像素坐标**（浮点）。
"""

# 扫描朝向：法向的两个方向（正法向 = 主线方向顺时针转 90°）
SIDES = ("正法向", "负法向")


def _clamp_int(value, low, high, default):
    try:
        value = int(round(float(value)))
    except Exception:
        value = int(default)
    return max(int(low), min(int(high), value))


def default_line(roi):
    """默认主线 = ROI 的水平中线（从 ROI 左边到右边）。

    :param roi: (x, y, w, h)
    :return: (x1, y1, x2, y2)；ROI 退化时返回 (0, 0, 0, 0)
    """
    try:
        x, y, w, h = [int(v) for v in roi]
    except Exception:
        return (0, 0, 0, 0)
    if w <= 0 or h <= 0:
        return (0, 0, 0, 0)
    cy = y + h // 2
    return (x, cy, x + w - 1, cy)


def resolve_line(params, roi):
    """读参数里的卡尺主线；缺省 / 端点重合 / 有负数 ⇒ 退回 ROI 水平中线。

    :return: (x1, y1, x2, y2, source)；source = "params"（参数里写了）或 "auto"（自动）
    """
    data = params or {}
    try:
        x1 = int(round(float(data.get("vf_cal_x1", -1))))
        y1 = int(round(float(data.get("vf_cal_y1", -1))))
        x2 = int(round(float(data.get("vf_cal_x2", -1))))
        y2 = int(round(float(data.get("vf_cal_y2", -1))))
    except Exception:
        x1 = y1 = x2 = y2 = -1
    if min(x1, y1, x2, y2) < 0 or (x1 == x2 and y1 == y2):
        x1, y1, x2, y2 = default_line(roi)
        return (x1, y1, x2, y2, "auto")
    return (x1, y1, x2, y2, "params")


def legacy_calipers(params, roi):
    """**旧工程的参数迁移**：只有 `vf_scan` / `vf_dir` 时，换算成主线 + 数量 + 扫描长度 + 朝向。

    旧语义（M1 首版）：`扫描宽度` = 条带宽度，`搜索方向` = 从左到右 / 从上到下，
    条数 = ROI 长边 ÷ 扫描宽度，每条扫一列 / 一行。

    新语义下的等价换算：
      · 从左到右 ⇒ 主线**竖**（ROI 中线，x 固定），每条沿 +x 扫，条数 = ROI 高 ÷ 扫描宽度；
      · 从上到下 ⇒ 主线**横**（ROI 中线，y 固定），每条沿 +y 扫（= 负法向），条数 = ROI 宽 ÷ 扫描宽度；
    这样旧工程的检出位置与旧版一致，只是模型换成了"主线 + 卡尺"。

    :return: ((x1, y1, x2, y2), count, width, side)
    """
    data = params or {}
    scan = _clamp_int(data.get("vf_scan", 1), 1, 200, 1)
    direction = str(data.get("vf_dir", "从左到右") or "从左到右")
    try:
        x, y, w, h = [int(v) for v in roi]
    except Exception:
        x, y, w, h = 0, 0, 0, 0
    if w <= 0 or h <= 0:
        return (0, 0, 0, 0), 1, 1, SIDES[0]
    if direction == "从上到下":
        cy = y + h // 2
        count = max(1, min(200, w // scan))
        return ((x, cy, x + w - 1, cy), count, max(1, h), "负法向")
    cx = x + w // 2
    count = max(1, min(200, h // scan))
    return ((cx, y, cx, y + h - 1), count, max(1, w), SIDES[0])


def caliper_params(params, roi):
    """统一入口：把节点参数解析成卡尺阵的 5 个要素。

    判定顺序：
      1. 参数里**有** `vf_cal_count` 或四个主线坐标之一 ⇒ 新模型（缺的项用默认值补）；
      2. 只有旧键 `vf_scan` / `vf_dir` ⇒ 走 `legacy_calipers()` 迁移；
      3. 什么都没有（刚拖出来的节点）⇒ 主线 = ROI 水平中线 · 10 条 · 扫描长度 = ROI 高。

    :return: (p1, p2, count, width, side, migrated)
             migrated=True 表示走了旧参数迁移（帮助文本 / 判据需要区分）
    """
    data = params or {}
    new_keys = ("vf_cal_x1", "vf_cal_y1", "vf_cal_x2", "vf_cal_y2", "vf_cal_count",
                "vf_cal_width", "vf_cal_side")
    has_new = any(k in data for k in new_keys)
    if has_new:
        x1, y1, x2, y2, _src = resolve_line(data, roi)
        count = _clamp_int(data.get("vf_cal_count", 10), 1, 200, 10)
        width = _clamp_int(data.get("vf_cal_width", 30), 1, 300, 30)
        side = str(data.get("vf_cal_side", SIDES[0]) or SIDES[0])
        if side not in SIDES:
            side = SIDES[0]
        return (x1, y1), (x2, y2), count, width, side, False
    if ("vf_scan" in data) or ("vf_dir" in data):
        (x1, y1, x2, y2), count, width, side = legacy_calipers(data, roi)
        return (x1, y1), (x2, y2), count, width, side, True
    x1, y1, x2, y2 = default_line(roi)
    try:
        _x, _y, _w, _h = [int(v) for v in roi]
    except Exception:
        _h = 30
    return (x1, y1), (x2, y2), 10, max(3, _h if _h > 0 else 30), SIDES[0], False


def line_calipers(p1, p2, count=10, width=30, side=SIDES[0]):
    """按主线等分出一排卡尺（**支持任意角度**）。

    :param p1: 主线起点 (x, y)（浮点 / 整数都行）
    :param p2: 主线终点 (x, y)
    :param count: 卡尺条数 1~200
    :param width: 每条卡尺的**扫描长度**（沿法向）1~300
    :param side: 扫描朝向 `正法向` / `负法向`
    :return: [dict, ...]，每条含：
             `index` 序号（0 起）· `center` 卡尺中心 · `dir` 主线单位向量 ·
             `normal` 扫描单位向量 · `width` 扫描长度 · `seg` 显示线段 ((x1,y1),(x2,y2))

    退化（主线长度 ≈ 0）⇒ 返回 []（由调用方报"主线退化"）。
    """
    try:
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
    except Exception:
        return []
    count = _clamp_int(count, 1, 200, 10)
    width = _clamp_int(width, 1, 300, 30)
    side = str(side or SIDES[0])
    if side not in SIDES:
        side = SIDES[0]

    dx, dy = x2 - x1, y2 - y1
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        return []
    ux, uy = dx / length, dy / length
    # 正法向 = 主线方向**顺时针**转 90°（图像坐标 y 向下 ⇒ 旋转公式是 (dy, -dx)）
    if side == "负法向":
        nx, ny = -uy, ux
    else:
        nx, ny = uy, -ux

    out = []
    hw = width / 2.0
    for i in range(count):
        t = 0.5 if count == 1 else float(i) / float(count - 1)
        cx = x1 + t * dx
        cy = y1 + t * dy
        out.append({
            "index": i,
            "center": (cx, cy),
            "dir": (ux, uy),
            "normal": (nx, ny),
            "width": float(width),
            "seg": ((cx - nx * hw, cy - ny * hw), (cx + nx * hw, cy + ny * hw)),
        })
    return out


def caliper_segments(p1, p2, count=10, width=30, side=SIDES[0]):
    """只要显示线段：[(p1, p2), ...]（给显示层 / 判据用，等价 `line_calipers` 的 seg 列）。"""
    return [cal["seg"] for cal in line_calipers(p1, p2, count, width, side)]


# ======================================================================================
# ★ 2026.12.12（用户拍板 ①②③）：**矩形驱动**的卡尺阵 —— 顶点查找改成 VM 口径
#
#   用户原话（本轮）：「VM 的顶点查找节点的卡尺只需要使用一个**矩形**框出就可以查找节点，
#   这个矩形框有**顺逆时针极性**（对应运行参数中的搜索方向），也可以进行**旋转**。」
#   以及（问题 7）：「卡尺可以超出 ROI …… ROI 参数是限定只在区域范围内进行检测」
#   ⇒ 本模块把"矩形"同时当作**卡尺范围 + 检测范围**（不再有独立 ROI 参与卡尺）。
#
#   几何约定：
#     · 矩形 = 中心 (cx, cy) + 宽 w + 高 h + 旋转角 angle（度，正 = 逆时针，图像 y 向下）；
#     · 局部轴 u = 沿"宽"方向，v = 沿"高"方向（都与矩形一起旋转）；
#     · A 组卡尺 = 沿 u 的中线排布、**沿 v 扫描** ⇒ 找到与 u 平行的边（上边 / 下边）；
#     · B 组卡尺 = 沿 v 的中线排布、**沿 u 扫描** ⇒ 找到与 v 平行的边（左边 / 右边）；
#     · 两组各拟合一条线 ⇒ 交点 = 角点。`turn`（顺/逆时针）决定扫**哪两条边**：
#         逆时针 ⇒ 上边 + 左边 ⇒ 左上角；顺时针 ⇒ 下边 + 右边 ⇒ 右下角。
#   ★ 卡尺与采样一律限制在矩形内（`scan` 被夹到"中心到边"的距离）⇒ 检测点不会跑到矩形外。
# ======================================================================================

def _angle_axes(angle_deg):
    """矩形局部轴 (u, v)（单位向量）。角度按度数、正 = 逆时针（图像 y 向下 ⇒ 用 -sin）。"""
    import math
    a = math.radians(float(angle_deg or 0.0))
    ca, sa = math.cos(a), math.sin(a)
    return (ca, sa), (-sa, ca)


def default_rect(size):
    """默认矩形：画布中心、宽高各取图像的 1/2（至少 20 px）。"""
    try:
        w, h = int(size[0]), int(size[1])
    except Exception:
        w, h = 640, 480
    return {"cx": w / 2.0, "cy": h / 2.0,
            "w": float(max(20, w // 2)), "h": float(max(20, h // 2)),
            "angle": 0.0, "turn": "逆时针", "count": 10, "scan": 0}


def rect_of(params, size):
    """从 node.params 解析矩形（缺省 / 负数 ⇒ 自动）；返回 dict（cx, cy, w, h, angle, turn, count, scan）。

    ★ 老工程迁移：没有 `vf_rect_*` 但有旧的两条主线（`vf_cal_*`）时，用两条主线算出一个
      外接矩形（取两线端点的包围盒）—— 打开老项目仍能看到一个合理的矩形，不用重设。
    """
    data = params or {}
    base = default_rect(size)
    if not any(k in data for k in ("vf_rect_cx", "vf_rect_cy", "vf_rect_w", "vf_rect_h",
                                   "vf_rect_angle")):
        # 旧模型迁移：用 A/B 两条主线的端点包围盒
        if any(k in data for k in ("vf_cal_x1", "vf_cal_b_x1")):
            xs, ys = [], []
            for prefix in ("vf_cal_", "vf_cal_b_"):
                for suffix, bucket in (("x1", xs), ("x2", xs), ("y1", ys), ("y2", ys)):
                    try:
                        value = float(data.get(prefix + suffix, -1))
                    except Exception:
                        value = -1.0
                    if value >= 0:
                        bucket.append(value)
            if len(xs) >= 2 and len(ys) >= 2:
                x0, x1 = min(xs), max(xs)
                y0, y1 = min(ys), max(ys)
                base.update({"cx": (x0 + x1) / 2.0, "cy": (y0 + y1) / 2.0,
                             "w": max(20.0, x1 - x0), "h": max(20.0, y1 - y0)})
    for key, default_key in (("vf_rect_cx", "cx"), ("vf_rect_cy", "cy"),
                             ("vf_rect_w", "w"), ("vf_rect_h", "h"),
                             ("vf_rect_angle", "angle")):
        try:
            value = float(data.get(key, -1))
        except Exception:
            value = -1.0
        if value >= 0 or key == "vf_rect_angle":
            if value >= 0 or key.endswith("angle"):
                base[default_key] = float(value if key.endswith("angle") else max(10.0, value))
    turn = str(data.get("vf_rect_turn", "逆时针") or "逆时针")
    base["turn"] = turn if turn in ("逆时针", "顺时针") else "逆时针"
    base["count"] = _clamp_int(data.get("vf_rect_count", 10), 1, 200, 10)
    base["scan"] = _clamp_int(data.get("vf_rect_scan", 0), 0, 3000, 0)   # 0 = 自动（到边）
    return base


def rect_lines(rect):
    """矩形 → 两段中线 + 各自扫描宽度/朝向。

    :return: dict，含 a=(p1, p2, width, side) 与 b=(p1, p2, width, side)，以及 half=(hw, hh)
    """
    cx, cy = float(rect["cx"]), float(rect["cy"])
    hw, hh = float(rect["w"]) / 2.0, float(rect["h"]) / 2.0
    u, v = _angle_axes(rect.get("angle", 0.0))
    # A 组：沿 u 的中线，扫 v；B 组：沿 v 的中线，扫 u
    a_p1 = (cx - u[0] * hw, cy - u[1] * hw)
    a_p2 = (cx + u[0] * hw, cy + u[1] * hw)
    b_p1 = (cx - v[0] * hh, cy - v[1] * hh)
    b_p2 = (cx + v[0] * hh, cy + v[1] * hh)
    scan = float(rect.get("scan") or 0.0)
    # ★ 2026.12.13：卡尺以**中线**为中心向外扫，自动长度要**略超矩形边**
    #   （整边 + 两侧各留一点余量），否则"边缘正好压在矩形边上"时采样点全程在图内，
    #   采不到跨越（实测 0 边缘点）。原来取半边 ⇒ 连边都够不到，是更严重的错。
    # ★ 2026.12.13 用户问题②：卡尺从**中线**出发、只朝目标那条边扫 ⇒ 自动长度 =
    #   **半边 + 余量**（跨过那条边一点点）。用"整边"会同时跨过矩形两侧的边，
    #   一条卡尺检出两条边 ⇒ 拟合线落到里侧、交点从角点漂到边上。
    margin = max(3.0, round(min(float(rect["w"]), float(rect["h"])) * 0.1))
    auto_a = hh + margin
    auto_b = hw + margin
    width_a = min(auto_a, scan) if scan > 0 else auto_a
    width_b = min(auto_b, scan) if scan > 0 else auto_b
    if rect.get("turn") == "顺时针":
        side_a, side_b = SIDES[1], SIDES[0]        # A 向下 / B 向右 ⇒ 右下角
    else:
        side_a, side_b = SIDES[0], SIDES[1]        # A 向上 / B 向左 ⇒ 左上角
    return {"a": (a_p1, a_p2, max(1.0, width_a), side_a),
            "b": (b_p1, b_p2, max(1.0, width_b), side_b),
            "u": u, "v": v, "hw": hw, "hh": hh, "center": (cx, cy)}


def point_in_rect(point, rect, tol=1.5):
    """点是否在矩形内（可带容差）—— 顶点必须落在矩形内（问题 7 的硬约束）。"""
    try:
        px, py = float(point[0]), float(point[1])
    except Exception:
        return False
    u, v = _angle_axes(rect.get("angle", 0.0))
    dx, dy = px - float(rect["cx"]), py - float(rect["cy"])
    du = dx * u[0] + dy * u[1]
    dv = dx * v[0] + dy * v[1]
    return (abs(du) <= float(rect["w"]) / 2.0 + tol
            and abs(dv) <= float(rect["h"]) / 2.0 + tol)


def rect_bbox(rect):
    """矩形的轴对齐外接框 (x, y, w, h)（给结果显示 / 判据 / 旧版「检测区域」用）。"""
    import math
    cx, cy = float(rect["cx"]), float(rect["cy"])
    hw, hh = float(rect["w"]) / 2.0, float(rect["h"]) / 2.0
    a = math.radians(float(rect.get("angle", 0.0) or 0.0))
    ca, sa = abs(math.cos(a)), abs(math.sin(a))
    ex = hw * ca + hh * sa
    ey = hw * sa + hh * ca
    return (int(round(cx - ex)), int(round(cy - ey)),
            int(round(2 * ex)), int(round(2 * ey)))


def rect_segments(rect):
    """矩形的 4 条边（给画布编辑层 / 显示层画框用）：[((x1,y1),(x2,y2)) × 4]。"""
    cx, cy = float(rect["cx"]), float(rect["cy"])
    hw, hh = float(rect["w"]) / 2.0, float(rect["h"]) / 2.0
    u, v = _angle_axes(rect.get("angle", 0.0))
    corners = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corners.append((cx + u[0] * hw * sx + v[0] * hh * sy,
                        cy + u[1] * hw * sx + v[1] * hh * sy))
    return [(corners[i], corners[(i + 1) % 4]) for i in range(4)], corners


def line_of(params, size):
    """单线档的线（起点/终点）。缺省 / 重合 ⇒ 图像水平中线。返回 ((x1,y1),(x2,y2), auto)。"""
    data = params or {}
    try:
        x1 = float(data.get("vf_line_x1", -1))
        y1 = float(data.get("vf_line_y1", -1))
        x2 = float(data.get("vf_line_x2", -1))
        y2 = float(data.get("vf_line_y2", -1))
    except Exception:
        x1 = y1 = x2 = y2 = -1.0
    w, h = (int(size[0]), int(size[1])) if size else (640, 480)
    if min(x1, y1, x2, y2) < 0 or (x1 == x2 and y1 == y2):
        cy = h // 2
        return ((0.0, float(cy)), (float(w - 1), float(cy)), True)
    return ((x1, y1), (x2, y2), False)


def line_step(p1, p2, step=1.0):
    """沿线等距采样点（单线档用）：[(x, y, t)]，t = 从起点的距离（像素）。"""
    dx, dy = float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        return []
    step = max(0.25, float(step))
    n = max(2, int(length / step) + 1)
    ux, uy = dx / length, dy / length
    return [(float(p1[0]) + ux * i * step, float(p1[1]) + uy * i * step, i * step)
            for i in range(n + 1)]
