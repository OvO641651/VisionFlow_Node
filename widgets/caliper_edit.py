# -*- coding: utf-8 -*-
"""主画布「卡尺编辑」—— 批次7 目标3-M1 修复（第 5 轮，2026.12.12 用户 8 条问题后重做）。

用户本轮原话（要点）：
  · 「卡尺拖动的手感很差，尤其是对图像进行缩放后再移动卡尺，会直接跳出页面外」；
  · 「卡尺的宽度太小，在图像中甚至看不清楚，需要把卡尺线的宽度调整一下」；
  · 「用户画一条直线，通过鼠标定义起点和终点……只保留一条线」（直线档）；
  · 「VM 的顶点查找……只需要使用一个矩形框出就可以查找节点，这个矩形框有顺逆时针极性，也可以旋转」。

本模块 = **交互层**（卡尺三层里的第一层），只做三件事：
  1. 按节点参数把「矩形 / 直线 / 旧版两条主线」画在右侧主画布上（**只读叠加**）；
  2. 拖角点改大小、拖旋转柄改角度、拖线身整体平移（直线档拖两端点）；
  3. **松手才写 `node.params`**（拖动中不写、不执行）。

★ 手感参数集中在下面的「手感参数区」：**全部是屏幕像素 / 场景单位**，直接改数值即可调整。
★ 三条硬约束（沿用上一轮）：
  · **默认不启用**（`ImageGraphicsView.caliper_editor` 为 None ⇒ 参数窗口的框选工具零影响）；
  · 只写 params、只画叠加层，**不参与算法、不影响下游**；
  · 不新增 `MainWindow` 方法（`dsh_t5g2_api_check` 冻结 117 个方法名）。
"""
from PySide2.QtCore import QPointF, QRectF, Qt
from PySide2.QtGui import QColor, QPen
from PySide2.QtGui import QPolygonF
from PySide2.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem,
                               QGraphicsPolygonItem, QGraphicsView)

from core.NodeRegistry import get_spec
from core.caliper_geometry import (caliper_params, line_calipers, line_of, rect_lines,
                                   rect_of, rect_segments)

# ======================================================================================
# ★★ 手感参数区（用户 2026.12.12：把与手感有关的参数列出来，方便自己调）
#   · 长度单位 = **屏幕像素**（会按当前缩放换算成场景单位），改大 = 更好点中；
#   · 线宽单位 = 屏幕像素（`PEN_WIDTH_PX`）；0 = 1px 细线；
# ======================================================================================
HANDLE_RADIUS_PX = 6.0        # 端点 / 角点手柄半径（屏幕像素）
HIT_RADIUS_PX = 11.0          # 命中半径（屏幕像素）——越大越好点中
ROTATE_HANDLE_PX = 26.0       # 旋转手柄离矩形上边的距离（屏幕像素）
MIN_RECT_PX = 12.0            # 矩形最小边长（场景像素，防止拖成 0）
PEN_WIDTH_PX = 2.0            # 矩形 / 直线 / 卡尺线宽（屏幕像素）
CALIPER_ALPHA = 150           # 卡尺阵列的不透明度 0~255（越小越淡）
BODY_HIT_TOLERANCE_PX = 8.0   # 拖"线身"的命中容差（屏幕像素）★ 用户 2026.12.12：改回原值
ARROW_SIZE_PX = 6.0        # 旧：顶点箭头固定屏幕像素（现改用场景比例 VF_ARROW_RATIO；仅无图时兜底）
VF_ARROW_RATIO = 0.01       # ★ 顶点查找箭头 = min(图宽,图高) × 该比例（随缩放，用户 2026.12.14）

_Z_OVERLAY = 100.0
_LEGACY_SIDES = ("正法向", "负法向")

_COLOR_SHAPE = QColor(0, 200, 255)      # 矩形 / 直线：天蓝
_COLOR_HANDLE = QColor(255, 255, 255)   # 手柄填充：白
_COLOR_HANDLE_EDGE = QColor(20, 20, 20)
_COLOR_ROTATE = QColor(255, 210, 0)     # 旋转手柄：亮黄
_COLOR_CALIPER_A = QColor(255, 110, 110, CALIPER_ALPHA)   # A 组：浅红
_COLOR_CALIPER_B = QColor(120, 170, 255, CALIPER_ALPHA)   # B 组：浅蓝
_COLOR_LEGACY = QColor(255, 196, 0)     # 旧版主线：亮黄
_COLOR_ARROW_ON = QColor(255, 140, 0)   # 极性箭头（当前生效的两条边）
_COLOR_ARROW_OFF = QColor(190, 190, 190)  # 未生效方向（淡灰，帮助理解）
_COLOR_CALIPER = QColor(80, 150, 255, 200)   # 圆查找卡尺框：浅蓝（用户 2026.12.14：不太浅也不太深）
LF_CALIPER_PEN_PX = 2.0      # ★ 直线查找卡尺框线宽（屏幕像素，独立于顶点查找的 PEN_WIDTH_PX）
LF_ARROW_RATIO = 0.01        # ★ 直线查找箭头尺寸 = min(图宽,图高) × 该比例（随缩放）
CT_ARROW_RATIO = 0.02       # ★ 卡尺工具箭头 = min(图宽,图高) × 该比例（随缩放）


def node_supports_caliper_edit(node):
    """这个节点声明了"卡尺可在主画布编辑"吗（能力声明 `ui.caliper_edit`，不认节点名）。"""
    if node is None:
        return False
    spec = get_spec(getattr(node, "name", ""))
    if spec is None:
        return False
    return bool((getattr(spec, "ui", None) or {}).get("caliper_edit"))


def _image_size(view):
    img = getattr(view, "_current_cv_img", None)
    if img is None:
        return None
    try:
        return int(img.shape[1]), int(img.shape[0])
    except Exception:
        return None


def _shape_of(params):
    """节点当前的卡尺形状：矩形 / 直线 / 旧版（老工程只有 vf_cal_* 时）。"""
    data = params or {}
    shape = str(data.get("vf_shape") or "").strip()
    if shape in ("矩形", "直线"):
        return shape
    # ★ 2026.12.13 M2：直线查找（矩形 ROI + 基准线），端点可在画布拖
    if "lf_rect_cx" in data or "lf_count" in data or "lf_line_x1" in data:
        return "直线查找"
    if any(k in data for k in ("vf_cal_x1", "vf_cal_count", "vf_scan", "vf_dir")):
        return "旧版"
    return "矩形"


def _lf_line_of(params, size):
    """直线查找的基准线：优先 lf_line_*；缺省 = 图像中部水平线（15%~85% 宽、55% 高）。"""
    data = params or {}
    try:
        x1 = float(data.get("lf_line_x1", -1))
        y1 = float(data.get("lf_line_y1", -1))
        x2 = float(data.get("lf_line_x2", -1))
        y2 = float(data.get("lf_line_y2", -1))
    except Exception:
        x1 = y1 = x2 = y2 = -1.0
    if min(x1, y1, x2, y2) >= 0 and (abs(x2 - x1) + abs(y2 - y1)) > 1e-6:
        return ((x1, y1), (x2, y2))
    # ★ 用户 2026.12.14：自动基线 = 图像**水平中间、从最左到中间**（左半）
    w, h = int(size[0]), int(size[1])
    cy = float(round(h * 0.5))
    return ((0.0, cy), (w * 0.5, cy))


def _lf_calipers(params, p1, p2):
    """按基准线生成卡尺框列表（与算法同规则）：[{cx,cy,w,h,angle}]。"""
    import math
    data = params or {}
    try:
        count = max(1, int(float(data.get("lf_count") or 6)))
        width = max(1.0, float(data.get("lf_width") or 5))
        height = float(data.get("lf_height") or 0)
    except Exception:
        count, width, height = 6, 5.0, 30.0
    if height <= 0:
        height = 30.0
    length = ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5
    if length < 1e-6:
        return []
    angle = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
    out = []
    for i in range(count):
        t = (i + 0.5) / float(count)
        out.append({"cx": p1[0] + (p2[0] - p1[0]) * t,
                    "cy": p1[1] + (p2[1] - p1[1]) * t,
                    "w": width, "h": height, "angle": angle})
    return out


def _vf_arrow_size(view):
    """顶点查找箭头 = 短边 × VF_ARROW_RATIO（场景单位，随缩放）；无图兜底 ARROW_SIZE_PX。"""
    size = _image_size(view)
    if not size:
        return ARROW_SIZE_PX
    return max(4.0, min(size[0], size[1]) * VF_ARROW_RATIO)


def _cf_geom(params, size):
    """圆查找几何：**直接复用算法 `_resolve`**（单一真源，避免编辑器/算法两套口径）。"""
    try:
        from ops.locate.CircleFindOps import _resolve as _cf_resolve
        return _cf_resolve(params or {}, size)
    except Exception:
        return {}


def _cf_angles(d):
    n = int(d.get("count") or 36)
    if float(d.get("sweep") or 360.0) >= 359.999:
        return [float(d.get("start") or 0.0) + 360.0 * i / n for i in range(n)]
    return [float(d.get("start") or 0.0) + float(d.get("sweep") or 360.0) * (i + 0.5) / n
            for i in range(n)]


def _cf_handles(d):
    """圆查找手柄坐标：圆心 / 圆内径手柄 / 第 0 个卡尺的外角手柄。"""
    import math
    cx, cy = float(d["cx"]), float(d["cy"])
    ang = math.radians(float(d.get("start") or 0.0) - 90.0)
    rr = float(d.get("r", (float(d.get("r_in", 0.0)) + float(d.get("r_out", 0.0))) / 2.0))
    r_handle = (cx + rr * math.cos(ang), cy + rr * math.sin(ang))
    th0 = math.radians(_cf_angles(d)[0])
    ux, uy = math.cos(th0), math.sin(th0)
    tx, ty = -uy, ux
    hw = float(d.get("width") or 3.0) / 2.0
    corner = (cx + float(d["r_out"]) * ux + tx * hw, cy + float(d["r_out"]) * uy + ty * hw)
    return (cx, cy), r_handle, corner


def _ct_geom(params, size):
    """卡尺工具 ROI 几何：复用算法 `_resolve`（单一真源）。"""
    try:
        from ops.locate.CaliperToolOps import _resolve as _ct_resolve
        return _ct_resolve(params or {}, size)
    except Exception:
        return {}


def _ct_handles(d, scale=1.0):
    """卡尺工具手柄：center / size / rot（矩形 rot 在框外黄色点，同顶点查找）。"""
    import math
    shape = d.get("shape")
    cx, cy = float(d["cx"]), float(d["cy"])
    out = [("center", (cx, cy))]
    if shape == "矩形":
        a = math.radians(float(d.get("angle") or 0.0))
        ux, uy = math.cos(a), math.sin(a)
        vx, vy = -uy, ux
        w, h = float(d["w"]), float(d["h"])
        corner = (cx + ux * w / 2.0 + vx * h / 2.0, cy + uy * w / 2.0 + vy * h / 2.0)
        off = ROTATE_HANDLE_PX / max(float(scale), 1e-6)
        rot = (cx - vx * (h / 2.0 + off), cy - vy * (h / 2.0 + off))
        out += [("size", corner), ("rot", rot)]
    else:
        r_in, r_out = float(d["r_in"]), float(d["r_out"])
        start, sweep = float(d.get("start") or 0.0), float(d.get("sweep") or 360.0)
        mid = math.radians(start + sweep / 2.0)
        r_mid = (r_in + r_out) / 2.0
        out += [("size", (cx + r_out * math.cos(mid), cy + r_out * math.sin(mid))),
                ("inner", (cx + r_in * math.cos(mid), cy + r_in * math.sin(mid))),
                ("rot", (cx + r_mid * math.cos(math.radians(start)),
                         cy + r_mid * math.sin(math.radians(start))))]
    return out


def _ct_arc(cx, cy, r, start, sweep, n=48):
    import math
    pts = []
    m = max(2, int(n * max(1.0, abs(sweep)) / 360.0))
    for i in range(m + 1):
        ang = math.radians(start + sweep * i / float(m))
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _capability_shape(node):
    """按 `ui.caliper_edit` 声明取编辑层形状：'rect'（顶点查找）/ 'line_find'（直线查找）/ None。"""
    if node is None:
        return None
    spec = get_spec(getattr(node, "name", ""))
    if spec is None:
        return None
    value = (getattr(spec, "ui", None) or {}).get("caliper_edit")
    if value == "line_find":
        return "直线查找"
    if value == "circle_find":
        return "圆查找"
    if value == "caliper":
        return "卡尺工具"
    return None


def _scale_of(view):
    try:
        return float(view.transform().m11()) or 1.0
    except Exception:
        return 1.0


def _clamp(value, low, high):
    return max(float(low), min(float(high), float(value)))


class CaliperEditor(object):
    """主画布的卡尺编辑器（一个 ImageGraphicsView 实例配一个）。"""

    def __init__(self, view):
        self.view = view
        self.node = None
        self._items = []
        self._drag = None
        self._scale = 1.0
        self._rect = None
        self._line = None
        self._shape = None

    # ------------------------------------------------------------------ 装配
    def set_node(self, node):
        self.node = node
        self._drag = None
        self.rebuild()

    def clear(self):
        self._release_mouse()
        self._remove_items()
        self.node = None
        self._drag = None

    def dragging(self):
        return self._drag is not None

    def _remove_items(self):
        scene = self.view.scene() if self.view is not None else None
        for item in self._items:
            try:
                if scene is not None:
                    scene.removeItem(item)
            except Exception:
                pass
        self._items = []

    # ------------------------------------------------------------------ 几何
    def _geometry(self):
        """返回 (shape, size, data)；data 依形状不同（矩形 dict / 直线两端点 / 旧版主线）。"""
        if self.node is None:
            return None
        size = _image_size(self.view)
        if size is None:
            return None
        params = getattr(self.node, "params", None) or {}
        shape = _capability_shape(self.node) or _shape_of(params)
        if shape == "矩形":
            return (shape, size, rect_of(params, size))
        if shape == "直线":
            p1, p2, _auto = line_of(params, size)
            return (shape, size, (p1, p2))
        if shape == "直线查找":
            line = _lf_line_of(params, size)
            return (shape, size, {"line": line})
        if shape == "圆查找":
            return (shape, size, _cf_geom(params, size))
        if shape == "卡尺工具":
            return (shape, size, _ct_geom(params, size))
        # 旧版：两条主线（老工程）
        try:
            x1 = float(params.get("vf_cal_x1", -1))
            y1 = float(params.get("vf_cal_y1", -1))
            x2 = float(params.get("vf_cal_x2", -1))
            y2 = float(params.get("vf_cal_y2", -1))
        except Exception:
            x1 = y1 = x2 = y2 = -1.0
        if min(x1, y1, x2, y2) < 0 or (x1 == x2 and y1 == y2):
            cx, cy = size[0] / 2.0, size[1] / 2.0
            x1, y1, x2, y2 = 0.0, cy, float(size[0] - 1), cy
        return (shape, size, ((x1, y1), (x2, y2)))

    # ------------------------------------------------------------------ 绘制
    def rebuild(self):
        self._remove_items()
        # ★ 2026.12.13 用户问题⑤：「显示卡尺形状」关掉时，编辑层整块不画
        #   （红点由结果层负责，不受影响）；重新勾选即可再编辑。
        if self.node is not None:
            params = getattr(self.node, "params", None) or {}
            if _capability_shape(self.node) == "直线查找":
                if not bool(params.get("lf_show_caliper", True)):
                    return
            elif _capability_shape(self.node) == "圆查找":
                if not bool(params.get("cf_show_caliper", True)):
                    return
            elif not bool(params.get("vf_show_caliper", True)):
                return
        geom = self._geometry()
        scene = self.view.scene() if self.view is not None else None
        if geom is None or scene is None:
            return
        self._scale = _scale_of(self.view)
        shape, size, data = geom
        self._shape = shape
        self._rect = data if shape == "矩形" else None
        self._line = data if shape != "矩形" else None
        pen_w = max(1.0, PEN_WIDTH_PX)
        if shape == "直线查找":
            self._draw_lf(scene, data, pen_w)
            return
        if shape == "圆查找":
            self._draw_cf(scene, data, pen_w)
            return
        if shape == "卡尺工具":
            self._draw_ct(scene, data, pen_w)
            return
        if shape == "矩形":
            for (a, b) in rect_segments(data)[0]:
                self._add_line(scene, a, b, QPen(_COLOR_SHAPE, pen_w))
            self._draw_calipers(scene, data, pen_w)
            self._draw_rect_arrows(scene, data)
            for (cx, cy) in rect_segments(data)[1]:
                self._add_handle(scene, cx, cy, _COLOR_HANDLE)
            rx, ry = self._rotate_handle_pos(data)
            self._add_handle(scene, rx, ry, _COLOR_ROTATE, radius=HANDLE_RADIUS_PX * 0.8)
        else:
            (p1, p2) = data
            self._add_line(scene, p1, p2, QPen(_COLOR_SHAPE if shape == "直线" else _COLOR_LEGACY, pen_w))
            if shape == "直线":
                self._draw_line_arrow(scene, p1, p2, scale_with_zoom=True,
                                      size_scene=_vf_arrow_size(self.view))
            if shape != "直线":
                # 旧版：按旧参数（数量/扫描长度/朝向）把卡尺骨架也画出来（只读，便于对照）
                params = getattr(self.node, "params", None) or {}
                _p1, _p2, count, width, side, _m = caliper_params(params, (0, 0, size[0], size[1]))
                for cal in line_calipers(_p1, _p2, count, width, side):
                    (a, b) = cal["seg"]
                    self._add_line(scene, a, b, QPen(_COLOR_CALIPER_A, max(1.0, pen_w * 0.9)))
            self._add_handle(scene, p1[0], p1[1], _COLOR_HANDLE)
            self._add_handle(scene, p2[0], p2[1], _COLOR_HANDLE)

    def _add_line(self, scene, a, b, pen):
        # ★ 2026.12.13 用户问题③：cosmetic 画笔 ⇒ 线宽固定为屏幕像素（缩放不变）
        pen.setCosmetic(True)
        item = QGraphicsLineItem(float(a[0]), float(a[1]), float(b[0]), float(b[1]))
        item.setPen(pen)
        item.setZValue(_Z_OVERLAY)
        scene.addItem(item)
        self._items.append(item)

    def _add_handle(self, scene, x, y, color, radius=None):
        # ★ 2026.12.13 用户问题③：手柄半径**固定屏幕像素**（ItemIgnoresTransformations）
        r = radius if radius is not None else HANDLE_RADIUS_PX
        item = QGraphicsEllipseItem(QRectF(-r, -r, 2 * r, 2 * r))
        item.setPen(QPen(_COLOR_HANDLE_EDGE, 0))
        item.setBrush(color)
        item.setPos(QPointF(float(x), float(y)))
        item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        item.setZValue(_Z_OVERLAY + 2)
        scene.addItem(item)
        self._items.append(item)

    def _draw_calipers(self, scene, rect, pen_w):
        """把矩形派生的 A/B 两组卡尺画成**细线骨架**（只帮助理解，不参与算法）。"""
        parts = rect_lines(rect)
        for key, color in (("a", _COLOR_CALIPER_A), ("b", _COLOR_CALIPER_B)):
            (p1, p2, width, side) = parts[key]
            for cal in line_calipers(p1, p2, int(rect.get("count") or 10), width, side):
                (a, b) = cal["seg"]
                self._add_line(scene, a, b, QPen(color, max(1.0, pen_w * 0.6)))

    def _add_arrow(self, scene, tip, direction, color, scale_with_zoom=False, size_scene=None):
        """方向箭头：默认**固定屏幕像素**（顶点查找）；`scale_with_zoom=True` 时改成**场景单位**，
        随图片缩放一起变大变小（直线查找，用户 2026.12.14 拍板）。"""
        import math
        dx, dy = float(direction[0]), float(direction[1])
        angle = math.degrees(math.atan2(dy, dx))      # Qt 的旋转正方向 = 顺时针（y 向下）
        size = ARROW_SIZE_PX if not scale_with_zoom else float(size_scene or ARROW_SIZE_PX)
        poly = QPolygonF([QPointF(size, 0.0),
                          QPointF(-size * 0.6, size * 0.38),
                          QPointF(-size * 0.6, -size * 0.38)])
        item = QGraphicsPolygonItem(poly)
        item.setPen(QPen(color, 0))
        item.setBrush(color)
        item.setPos(QPointF(float(tip[0]), float(tip[1])))
        item.setRotation(angle)
        if not scale_with_zoom:
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        item.setZValue(_Z_OVERLAY + 3)
        scene.addItem(item)
        self._items.append(item)

    def _draw_rect_arrows(self, scene, rect):
        """矩形：**4 条边各画一个箭头**，压在边线上、方向沿边绕行（顺/逆时针由极性决定）。

        ★ 2026.12.13 用户问题①：不要"每条卡尺一个箭头"（上一轮的实现），只要矩形的
          4 条边各一个；生效的两条边橙色、另两条淡灰（保留颜色区分）。
        """
        from core.caliper_geometry import _angle_axes
        u, v = _angle_axes(rect.get("angle", 0.0))
        hw, hh = float(rect["w"]) / 2.0, float(rect["h"]) / 2.0
        cx, cy = float(rect["cx"]), float(rect["cy"])
        turn = str(rect.get("turn") or "逆时针")
        # ★ 2026.12.13 用户问题①：位置必须用**旋转后的局部轴**算（原来写 (cx, cy-hh)
        #   这类屏幕正上/正下 ⇒ 矩形旋转时箭头原地转方向、不跟着边走）。
        top = (cx - v[0] * hh, cy - v[1] * hh)
        bottom = (cx + v[0] * hh, cy + v[1] * hh)
        left = (cx - u[0] * hw, cy - u[1] * hw)
        right = (cx + u[0] * hw, cy + u[1] * hw)
        if turn == "逆时针":
            edges = (
                (top, (-u[0], -u[1]), True),       # 上边 ←
                (left, (v[0], v[1]), True),        # 左边 ↓
                (bottom, (u[0], u[1]), False),     # 下边 →
                (right, (-v[0], -v[1]), False),    # 右边 ↑
            )
        else:
            edges = (
                (top, (u[0], u[1]), False),        # 上边 →
                (bottom, (-u[0], -u[1]), True),    # 下边 ←
                (left, (-v[0], -v[1]), False),     # 左边 ↑
                (right, (v[0], v[1]), True),       # 右边 ↓
            )
        size = _vf_arrow_size(self.view)
        for (pt, direction, active) in edges:
            self._add_arrow(scene, pt, direction, _COLOR_ARROW_ON if active else _COLOR_ARROW_OFF,
                            scale_with_zoom=True, size_scene=size)

    def _draw_line_arrow(self, scene, p1, p2, t=0.78, scale_with_zoom=False, size_scene=None):
        """直线：画 **起点 → 终点** 的箭头（极性沿这个方向判）。

        ★ 用户 2026.12.14：位置从"中点"改到 **78% 处（靠终点）**，避免和中间卡尺的箭头重叠；
          `scale_with_zoom=True` 时尺寸随图片缩放。
        """
        mx = float(p1[0]) + (float(p2[0]) - float(p1[0])) * float(t)
        my = float(p1[1]) + (float(p2[1]) - float(p1[1])) * float(t)
        dx, dy = float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])
        self._add_arrow(scene, (mx, my), (dx, dy), _COLOR_ARROW_ON,
                        scale_with_zoom=scale_with_zoom, size_scene=size_scene)

    def _rotate_handle_pos(self, rect):
        from core.caliper_geometry import _angle_axes
        u, v = _angle_axes(rect.get("angle", 0.0))
        hh = float(rect["h"]) / 2.0
        off = ROTATE_HANDLE_PX / max(self._scale, 1e-6)
        return (float(rect["cx"]) - v[0] * (hh + off),
                float(rect["cy"]) - v[1] * (hh + off))

    # ------------------------------------------------------------------ 交互
    def _scene_pos(self, view_pos):
        try:
            return self.view.mapToScene(view_pos)
        except Exception:
            return None

    def _hit_radius(self):
        return max(2.0, HIT_RADIUS_PX / max(self._scale, 1e-6))

    @staticmethod
    def _distance_to_segment(pt, a, b):
        ax, ay = a
        bx, by = b
        px, py = pt
        vx, vy = bx - ax, by - ay
        length2 = vx * vx + vy * vy
        if length2 <= 1e-9:
            return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
        t = _clamp(((px - ax) * vx + (py - ay) * vy) / length2, 0.0, 1.0)
        cx, cy = ax + t * vx, ay + t * vy
        return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5

    def _grab_mouse(self):
        """按下时抓鼠标：★ 用户问题 3「缩放后拖动会跳出页面外」的根因之一 = 没抓鼠标（事件丢失）。"""
        try:
            self.view.viewport().grabMouse()
        except Exception:
            pass
        try:
            self.view.setDragMode(QGraphicsView.NoDrag)
        except Exception:
            pass

    def _release_mouse(self):
        try:
            self.view.viewport().releaseMouse()
        except Exception:
            pass

    def begin(self, view_pos):
        """左键按下：命中 角点 / 旋转柄 / 线身 ⇒ 开始拖（返回 True 表示吃掉这次按下）。"""
        geom = self._geometry()
        if geom is None:
            return False
        pos = self._scene_pos(view_pos)
        if pos is None:
            return False
        px, py = float(pos.x()), float(pos.y())
        shape, size, data = geom
        r = self._hit_radius()
        kind = None
        before = dict(getattr(self.node, "params", None) or {})
        if shape == "卡尺工具":
            import copy as _copy
            import math
            for _k, _p in _ct_handles(data, self._scale):
                if (px - _p[0]) ** 2 + (py - _p[1]) ** 2 <= r * r:
                    kind = "ct_" + _k
                    break
            if kind is None:
                return False
            self._grab_mouse()
            origin = _copy.deepcopy(data)
            drag = {"kind": kind, "start": (px, py), "size": size, "shape": shape,
                    "data": _copy.deepcopy(origin), "origin": origin,
                    "moved": False, "before": before}
            if kind == "ct_rot":
                drag["grab_ang"] = math.atan2(py - float(data["cy"]), px - float(data["cx"]))
            self._drag = drag
            return True
        if shape == "圆查找":
            import copy as _copy
            cpos, rpos, hpos = _cf_handles(data)
            if (px - cpos[0]) ** 2 + (py - cpos[1]) ** 2 <= r * r:
                kind = "cf_center"
            elif (px - rpos[0]) ** 2 + (py - rpos[1]) ** 2 <= r * r:
                kind = "cf_r"
            elif (px - hpos[0]) ** 2 + (py - hpos[1]) ** 2 <= r * r:
                kind = "cf_corner"
            if kind is None:
                return False
            self._grab_mouse()
            origin = _copy.deepcopy(data)
            self._drag = {"kind": kind, "start": (px, py), "size": size,
                          "shape": shape, "data": _copy.deepcopy(origin), "origin": origin,
                          "moved": False, "before": before}
            return True
        if shape == "直线查找":
            p1, p2 = data.get("line") or ((0, 0), (0, 0))
            if (px - p1[0]) ** 2 + (py - p1[1]) ** 2 <= r * r:
                kind = "lf_p1"
            elif (px - p2[0]) ** 2 + (py - p2[1]) ** 2 <= r * r:
                kind = "lf_p2"
            elif self._distance_to_segment((px, py), p1, p2) <= max(
                    r, BODY_HIT_TOLERANCE_PX / max(self._scale, 1e-6)):
                kind = "lf_body"
            if kind is None:
                return False
            self._grab_mouse()
            import copy as _copy
            origin = _copy.deepcopy(data)
            self._drag = {"kind": kind, "start": (px, py), "size": size,
                          "shape": shape, "data": _copy.deepcopy(origin), "origin": origin,
                          "moved": False, "before": before}
            return True
        if shape == "矩形":
            corners = rect_segments(data)[1]
            for i, (cx, cy) in enumerate(corners):
                if (px - cx) ** 2 + (py - cy) ** 2 <= r * r:
                    kind = "corner:%d" % i
                    break
            if kind is None:
                rx, ry = self._rotate_handle_pos(data)
                if (px - rx) ** 2 + (py - ry) ** 2 <= r * r:
                    kind = "rotate"
            if kind is None and self._inside_rect((px, py), data, r):
                kind = "body"
        else:
            (p1, p2) = data
            if (px - p1[0]) ** 2 + (py - p1[1]) ** 2 <= r * r:
                kind = "p1"
            elif (px - p2[0]) ** 2 + (py - p2[1]) ** 2 <= r * r:
                kind = "p2"
            elif self._distance_to_segment((px, py), p1, p2) <= max(
                    r, BODY_HIT_TOLERANCE_PX / max(self._scale, 1e-6)):
                kind = "body"
        if kind is None:
            return False
        self._grab_mouse()
        # ★ 用户 2026.12.12 问题⑤：拖动必须**以起点几何为基准**算总位移；
        #   之前每帧拿"上一帧几何"再加相对起点的位移 ⇒ 位移逐帧累加（动一点跳一大段）。
        origin = dict(data) if shape == "矩形" else (tuple(data[0]), tuple(data[1]))
        self._drag = {"kind": kind, "start": (px, py), "size": size,
                      "shape": shape, "data": data, "origin": origin,
                      "moved": False, "before": before}
        if str(kind).startswith("corner:"):
            try:
                idx = int(str(kind).split(":")[1])
                self._drag["anchor"] = tuple(corners[(idx + 2) % 4])
            except Exception:
                pass
        return True

    @staticmethod
    def _inside_rect(pt, rect, tol=0.0):
        from core.caliper_geometry import point_in_rect
        return point_in_rect(pt, rect, tol)

    def move_to(self, view_pos):
        """拖动中：更新几何 + 重建叠加层（**不写 params**）。"""
        if self._drag is None:
            return False
        pos = self._scene_pos(view_pos)
        if pos is None:
            return False
        drag = self._drag
        px, py = _clamp(pos.x(), 0, drag["size"][0] - 1), _clamp(pos.y(), 0, drag["size"][1] - 1)
        if drag["shape"] == "矩形":
            self._drag_rect(drag, px, py)
        elif drag["shape"] == "直线查找":
            self._drag_lf(drag, px, py)
        elif drag["shape"] == "圆查找":
            self._drag_cf(drag, px, py)
        elif drag["shape"] == "卡尺工具":
            self._drag_ct(drag, px, py)
        else:
            self._drag_line(drag, px, py)
        drag["moved"] = True
        self._rebuild_live(drag)
        return True

    def _drag_rect(self, drag, px, py):
        rect = dict(drag.get("origin") or drag["data"])
        kind = drag["kind"]
        if kind == "body":
            dx = px - drag["start"][0]
            dy = py - drag["start"][1]
            rect["cx"] = _clamp(rect["cx"] + dx, 0, drag["size"][0] - 1)
            rect["cy"] = _clamp(rect["cy"] + dy, 0, drag["size"][1] - 1)
        elif kind == "rotate":
            import math
            ang = math.degrees(math.atan2(py - rect["cy"], px - rect["cx"])) + 90.0
            while ang > 180.0:
                ang -= 360.0
            while ang < -180.0:
                ang += 360.0
            rect["angle"] = round(ang, 1)
        elif str(kind).startswith("corner:"):
            # ★ 2026.12.13 用户问题③：改成「**对角点锚定 + 1:1**」——
            #   老实现用"到中心的距离 ×2"，拖 1px 宽高各变 2px（拖一点框就大很多）。
            from core.caliper_geometry import _angle_axes
            u, v = _angle_axes(rect.get("angle", 0.0))
            anchor = drag.get("anchor")
            if anchor is None:
                dx, dy = px - rect["cx"], py - rect["cy"]
                anchor = (rect["cx"] - dx, rect["cy"] - dy)
            du = (px - anchor[0]) * u[0] + (py - anchor[1]) * u[1]
            dv = (px - anchor[0]) * v[0] + (py - anchor[1]) * v[1]
            rect["w"] = max(MIN_RECT_PX, abs(du))
            rect["h"] = max(MIN_RECT_PX, abs(dv))
            # 中心 = 锚点与鼠标连线中点（对角点固定）
            rect["cx"] = anchor[0] + u[0] * (du / 2.0) + v[0] * (dv / 2.0)
            rect["cy"] = anchor[1] + u[1] * (du / 2.0) + v[1] * (dv / 2.0)
        drag["data"] = rect

    def _drag_lf(self, drag, px, py):
        """直线查找：拖基准线两端点 / 平移整条基准线（只改 geometry，松手才写 params）。"""
        origin = drag.get("origin") or drag["data"]
        (p1, p2) = origin.get("line") or ((0, 0), (0, 0))
        kind = drag["kind"]
        w, h = drag["size"]
        if kind == "lf_p1":
            p1 = (_clamp(px, 0, w - 1), _clamp(py, 0, h - 1))
        elif kind == "lf_p2":
            p2 = (_clamp(px, 0, w - 1), _clamp(py, 0, h - 1))
        else:
            dx = px - drag["start"][0]
            dy = py - drag["start"][1]
            p1 = (_clamp(p1[0] + dx, 0, w - 1), _clamp(p1[1] + dy, 0, h - 1))
            p2 = (_clamp(p2[0] + dx, 0, w - 1), _clamp(p2[1] + dy, 0, h - 1))
        drag["data"] = dict(origin)
        drag["data"]["line"] = (p1, p2)

    def _add_circle(self, scene, cx, cy, r, pen):
        pen.setCosmetic(True)
        item = QGraphicsEllipseItem(QRectF(float(cx) - r, float(cy) - r, 2 * r, 2 * r))
        item.setPen(pen)
        item.setZValue(_Z_OVERLAY)
        scene.addItem(item)
        self._items.append(item)
        return item

    def _draw_cf(self, scene, data, pen_w):
        """圆查找编辑层：内圆（= 卡尺内边）+ 外圆（ROI 外接圆，按开关）+ N 个径向矩形卡尺
        + 圆心十字 + 三个手柄（圆心 / 内径 / 第 0 个卡尺外角）。"""
        import math
        node = self.node
        params = getattr(node, "params", None) or {}
        if not bool(params.get("cf_show_caliper", True)):
            return
        d = data
        cx, cy = float(d["cx"]), float(d["cy"])
        r_in, r_out = float(d["r_in"]), float(d["r_out"])
        r_mid = float(d.get("r", (r_in + r_out) / 2.0))
        width = float(d.get("width") or 3.0)
        # 圆 = 卡尺中线（矩形中心过圆）
        self._add_circle(scene, cx, cy, r_mid, QPen(_COLOR_SHAPE, max(1.0, pen_w)))
        for ang in _cf_angles(d):
            rad = math.radians(ang)
            ux, uy = math.cos(rad), math.sin(rad)
            tx, ty = -uy, ux
            hw = width / 2.0
            pts = [(cx + r_in * ux + tx * hw, cy + r_in * uy + ty * hw),
                   (cx + r_out * ux + tx * hw, cy + r_out * uy + ty * hw),
                   (cx + r_out * ux - tx * hw, cy + r_out * uy - ty * hw),
                   (cx + r_in * ux - tx * hw, cy + r_in * uy - ty * hw)]
            for k in range(4):
                self._add_line(scene, pts[k], pts[(k + 1) % 4],
                               QPen(_COLOR_CALIPER, LF_CALIPER_PEN_PX))
        cross = max(6.0, r_in * 0.04)
        self._add_line(scene, (cx - cross, cy), (cx + cross, cy), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
        self._add_line(scene, (cx, cy - cross), (cx, cy + cross), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
        cpos, rpos, hpos = _cf_handles(d)
        self._add_handle(scene, cpos[0], cpos[1], _COLOR_ROTATE, radius=HANDLE_RADIUS_PX * 0.8)
        self._add_handle(scene, rpos[0], rpos[1], _COLOR_HANDLE)
        self._add_handle(scene, hpos[0], hpos[1], _COLOR_HANDLE)

    def _drag_cf(self, drag, px, py):
        """圆查找拖动：圆心平移 / 内径（外径同位移）/ 卡尺外角（改高与宽）。"""
        import math
        origin = drag.get("origin") or drag["data"]
        d = dict(origin)
        kind = drag["kind"]
        w, h = drag["size"]
        cx, cy = float(origin["cx"]), float(origin["cy"])
        if kind == "cf_center":
            dx = px - drag["start"][0]
            dy = py - drag["start"][1]
            d["cx"] = _clamp(cx + dx, 0, w - 1)
            d["cy"] = _clamp(cy + dy, 0, h - 1)
        elif kind == "cf_r":
            rr = math.hypot(px - cx, py - cy)
            hh = float(origin.get("h") or 10.0)
            rr = max(2.0, rr)
            d["r"] = rr
            d["r_in"] = max(0.0, rr - hh / 2.0)
            d["r_out"] = rr + hh / 2.0
        elif kind == "cf_corner":
            th0 = math.radians(_cf_angles(origin)[0])
            ux, uy = math.cos(th0), math.sin(th0)
            tx, ty = -uy, ux
            vx, vy = px - cx, py - cy
            radial = vx * ux + vy * uy
            tang = vx * tx + vy * ty
            rr = float(origin.get("r") or 0.0)
            r_out_new = max(rr + 1.0, radial)
            hh = max(2.0, 2.0 * (r_out_new - rr))
            d["h"] = hh
            d["r_in"] = max(0.0, rr - hh / 2.0)
            d["r_out"] = rr + hh / 2.0
            d["width"] = max(1.0, 2.0 * abs(tang))
        drag["data"] = d

    def _draw_ct(self, scene, data, pen_w):
        """卡尺工具编辑层：ROI（矩形/扇环）+ 投影方向箭头 + 手柄（矩形3个；扇环4个：中心/外径/内径/起始角）。"""
        import math
        d = data
        node = self.node
        params = getattr(node, "params", None) or {}
        if not bool(params.get("ct_show_caliper", True)):
            return
        shape = d.get("shape")
        cx, cy = float(d["cx"]), float(d["cy"])
        if shape == "矩形":
            a = math.radians(float(d.get("angle") or 0.0))
            ux, uy = math.cos(a), math.sin(a)
            vx, vy = -uy, ux
            w, h = float(d["w"]), float(d["h"])
            pts = []
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                pts.append((cx + ux * sx * w / 2 + vx * sy * h / 2,
                            cy + uy * sx * w / 2 + vy * sy * h / 2))
            for i in range(4):
                self._add_line(scene, pts[i], pts[(i + 1) % 4], QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            cross = max(5.0, min(w, h) * 0.05)
            self._add_line(scene, (cx - cross, cy), (cx + cross, cy), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            self._add_line(scene, (cx, cy - cross), (cx, cy + cross), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            _dd = str(params.get("ct_dir_rect") or "纵向投影")
            ax = (ux, uy) if _dd == "纵向投影" else (vx, vy)
            extent = w if _dd == "纵向投影" else h
        else:
            r_in, r_out = float(d["r_in"]), float(d["r_out"])
            start, sweep = float(d.get("start") or 0.0), float(d.get("sweep") or 360.0)
            for rr in (r_in, r_out):
                pts = _ct_arc(cx, cy, rr, start, sweep)
                for i in range(len(pts) - 1):
                    self._add_line(scene, pts[i], pts[i + 1], QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            if sweep < 359.9:
                for ang in (start, start + sweep):
                    rad = math.radians(ang)
                    self._add_line(scene, (cx + r_in * math.cos(rad), cy + r_in * math.sin(rad)),
                                   (cx + r_out * math.cos(rad), cy + r_out * math.sin(rad)),
                                   QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            cross = max(5.0, (r_out - r_in) * 0.05)
            self._add_line(scene, (cx - cross, cy), (cx + cross, cy), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            self._add_line(scene, (cx, cy - cross), (cx, cy + cross), QPen(_COLOR_SHAPE, max(1.0, pen_w)))
            mid = math.radians(start + sweep / 2.0)
            if str(params.get("ct_dir_fan") or "径向投影") == "径向投影":
                ax = (math.cos(mid), math.sin(mid))
                extent = r_out - r_in
            else:
                ax = (-math.sin(mid), math.cos(mid))
                extent = max(20.0, (r_in + r_out) / 2.0 * math.radians(min(90.0, sweep)))
        _size = _image_size(self.view) or (640, 480)
        arrow = max(4.0, min(_size[0], _size[1]) * CT_ARROW_RATIO)
        if shape == "矩形":
            # 两个箭头：放在**与查找方向平行的两条对边**上、沿边同向（用户 2026.12.15）
            #   纵向投影（查找 → 右）：上/下边各一个、都向右；
            #   横向投影（查找 ↓ 下）：左/右边各一个、都向下。
            _dd2 = str(params.get("ct_dir_rect") or "纵向投影")
            if _dd2 == "纵向投影":
                ax = (ux, uy)
                edge_centers = ((cx - vx * h / 2.0, cy - vy * h / 2.0),
                                (cx + vx * h / 2.0, cy + vy * h / 2.0))
            else:
                ax = (vx, vy)
                edge_centers = ((cx - ux * w / 2.0, cy - uy * w / 2.0),
                                (cx + ux * w / 2.0, cy + uy * w / 2.0))
            for ec in edge_centers:
                self._add_arrow(scene, ec, ax, _COLOR_ARROW_ON, scale_with_zoom=True, size_scene=arrow)
        else:
            # ★ 2026.12.15 用户：箭头与内/外径手柄（中角）错开 180°，每侧一对（内/外弧各一个）
            _arr_ang = math.radians(start + sweep / 2.0 + 180.0)
            _arr_rx, _arr_ry = math.cos(_arr_ang), math.sin(_arr_ang)
            if str(params.get("ct_dir_fan") or "径向投影") == "径向投影":
                for rr in (r_in, r_out):
                    tip = (cx + rr * _arr_rx, cy + rr * _arr_ry)
                    self._add_arrow(scene, tip, (_arr_rx, _arr_ry), _COLOR_ARROW_ON,
                                    scale_with_zoom=True, size_scene=arrow)
            else:
                tang = (-math.sin(_arr_ang), math.cos(_arr_ang))
                for rr in (r_in, r_out):
                    tip = (cx + rr * _arr_rx, cy + rr * _arr_ry)
                    self._add_arrow(scene, tip, tang, _COLOR_ARROW_ON,
                                    scale_with_zoom=True, size_scene=arrow)
        for k, p in _ct_handles(d, self._scale):
            self._add_handle(scene, p[0], p[1],
                             _COLOR_ROTATE if k in ("center", "rot") else _COLOR_HANDLE)

    def _drag_ct(self, drag, px, py):
        import math
        origin = drag.get("origin") or drag["data"]
        d = dict(origin)
        kind = drag["kind"]
        w, h = drag["size"]
        cx, cy = float(origin["cx"]), float(origin["cy"])
        if kind == "ct_center":
            dx = px - drag["start"][0]
            dy = py - drag["start"][1]
            d["cx"] = _clamp(cx + dx, 0, w - 1)
            d["cy"] = _clamp(cy + dy, 0, h - 1)
        elif origin.get("shape") == "矩形":
            a = math.radians(float(origin.get("angle") or 0.0))
            ux, uy = math.cos(a), math.sin(a)
            vx, vy = -uy, ux
            if kind == "ct_size":
                dx, dy = px - cx, py - cy
                d["w"] = max(4.0, 2.0 * abs(dx * ux + dy * uy))
                d["h"] = max(4.0, 2.0 * abs(dx * vx + dy * vy))
            elif kind == "ct_rot":
                cur = math.atan2(py - cy, px - cx)
                d["angle"] = float(origin.get("angle") or 0.0) + math.degrees(
                    cur - float(drag.get("grab_ang") or 0.0))
        else:
            if kind == "ct_size":
                rr = math.hypot(px - cx, py - cy)
                d["r_out"] = max(float(origin.get("r_in") or 0.0) + 1.0, rr)
            elif kind == "ct_inner":
                rr = math.hypot(px - cx, py - cy)
                d["r_in"] = max(0.0, min(float(origin.get("r_out") or 1.0) - 1.0, rr))
            elif kind == "ct_rot":
                d["start"] = math.degrees(math.atan2(py - cy, px - cx))
        drag["data"] = d

    def _draw_lf(self, scene, data, pen_w):
        """直线查找编辑层：基准线（+箭头）+ N 个卡尺框 + **中间一个卡尺的两条对边箭头** + 两端点。

        用户 2026.12.14：① 不需要每个卡尺都画箭头，只画**中间那个**（偶数取中间靠左）；
        ② 卡尺框线宽固定 2px（`LF_CALIPER_PEN_PX`），与顶点查找的 `PEN_WIDTH_PX` 独立；
        ③ 不再有矩形 ROI（检测范围 = 卡尺并集），`lf_show_roi` 只画并集外接框且默认关。
        """
        node = self.node
        params = getattr(node, "params", None) or {}
        if not bool(params.get("lf_show_caliper", True)):
            return
        from core.caliper_geometry import _angle_axes
        p1, p2 = data.get("line") or ((0, 0), (0, 0))
        self._add_line(scene, p1, p2, QPen(_COLOR_SHAPE, pen_w))
        # 箭头尺寸 = 场景单位（跟图缩放）：取短边的 3%，至少 6px
        _size = _image_size(self.view)
        _arrow = max(4.0, min(_size[0], _size[1]) * LF_ARROW_RATIO) if _size else ARROW_SIZE_PX
        self._draw_line_arrow(scene, p1, p2, scale_with_zoom=True, size_scene=_arrow)
        boxes = _lf_calipers(params, p1, p2)
        if not boxes:
            return
        u, v = _angle_axes(boxes[0]["angle"])
        for box in boxes:
            cx, cy, hw, hh = box["cx"], box["cy"], box["w"] / 2.0, box["h"] / 2.0
            pts = [(cx + u[0] * sx * hw + v[0] * sy * hh, cy + u[1] * sx * hw + v[1] * sy * hh)
                   for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            for k in range(4):
                self._add_line(scene, pts[k], pts[(k + 1) % 4],
                               QPen(_COLOR_CALIPER, LF_CALIPER_PEN_PX))
        # 中间卡尺：两条对边各一个同向箭头（方向 = 法向）
        mid = boxes[(len(boxes) - 1) // 2]
        cx, cy, hw, hh = mid["cx"], mid["cy"], mid["w"] / 2.0, mid["h"] / 2.0
        for side in (-1.0, 1.0):
            tip = (cx + u[0] * side * hw, cy + u[1] * side * hw)
            self._add_arrow(scene, tip, (v[0], v[1]), _COLOR_ARROW_ON,
                            scale_with_zoom=True, size_scene=_arrow)
        if bool(params.get("lf_show_roi", False)):
            xs, ys = [], []
            for box in boxes:
                bx, by = box["cx"], box["cy"]
                bw, bh = box["w"] / 2.0, box["h"] / 2.0
                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    xs.append(bx + u[0] * sx * bw + v[0] * sy * bh)
                    ys.append(by + u[1] * sx * bw + v[1] * sy * bh)
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            for (ax, ay, bx2, by2) in ((x0, y0, x1, y0), (x1, y0, x1, y1),
                                       (x1, y1, x0, y1), (x0, y1, x0, y0)):
                self._add_line(scene, (ax, ay), (bx2, by2), QPen(_COLOR_LEGACY, 1.0))
        self._add_handle(scene, p1[0], p1[1], _COLOR_HANDLE)
        self._add_handle(scene, p2[0], p2[1], _COLOR_HANDLE)

    def _drag_line(self, drag, px, py):
        (p1, p2) = drag.get("origin") or drag["data"]
        kind = drag["kind"]
        if kind == "p1":
            p1 = (px, py)
        elif kind == "p2":
            p2 = (px, py)
        else:
            dx = px - drag["start"][0]
            dy = py - drag["start"][1]
            p1 = (_clamp(p1[0] + dx, 0, drag["size"][0] - 1), _clamp(p1[1] + dy, 0, drag["size"][1] - 1))
            p2 = (_clamp(p2[0] + dx, 0, drag["size"][0] - 1), _clamp(p2[1] + dy, 0, drag["size"][1] - 1))
        drag["data"] = (p1, p2)

    def _rebuild_live(self, drag):
        """按临时几何重建叠加层（拖动中用，不碰 params）。"""
        self._remove_items()
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        self._scale = _scale_of(self.view)
        pen_w = max(1.0, PEN_WIDTH_PX)
        if drag["shape"] == "直线查找":
            self._draw_lf(scene, drag["data"], pen_w)
            return
        if drag["shape"] == "圆查找":
            self._draw_cf(scene, drag["data"], pen_w)
            return
        if drag["shape"] == "卡尺工具":
            self._draw_ct(scene, drag["data"], pen_w)
            return
        if drag["shape"] == "矩形":
            rect = drag["data"]
            for (a, b) in rect_segments(rect)[0]:
                self._add_line(scene, a, b, QPen(_COLOR_SHAPE, pen_w))
            self._draw_calipers(scene, rect, pen_w)
            self._draw_rect_arrows(scene, rect)
            for (cx, cy) in rect_segments(rect)[1]:
                self._add_handle(scene, cx, cy, _COLOR_HANDLE)
            rx, ry = self._rotate_handle_pos(rect)
            self._add_handle(scene, rx, ry, _COLOR_ROTATE, radius=HANDLE_RADIUS_PX * 0.8)
        else:
            (p1, p2) = drag["data"]
            self._add_line(scene, p1, p2, QPen(_COLOR_SHAPE if drag["shape"] == "直线" else _COLOR_LEGACY, pen_w))
            if drag["shape"] == "直线":
                self._draw_line_arrow(scene, p1, p2, scale_with_zoom=True,
                                      size_scene=_vf_arrow_size(self.view))
            if drag["shape"] != "直线":
                params = getattr(self.node, "params", None) or {}
                _p1, _p2, count, width, side, _m = caliper_params(params, drag["size"])
                for cal in line_calipers(_p1, _p2, count, width, side):
                    (a, b) = cal["seg"]
                    self._add_line(scene, a, b, QPen(_COLOR_CALIPER_A, max(1.0, pen_w * 0.6)))
            self._add_handle(scene, p1[0], p1[1], _COLOR_HANDLE)
            self._add_handle(scene, p2[0], p2[1], _COLOR_HANDLE)

    def end(self):
        """松手：把最终几何写进 `node.params`（+ 标脏 / 记撤销），然后重建叠加层。"""
        drag = self._drag
        self._drag = None
        self._release_mouse()
        if drag is None:
            return False
        if not drag.get("moved"):
            self.rebuild()
            return False
        node = self.node
        params = getattr(node, "params", None) if node is not None else None
        if params is None:
            self.rebuild()
            return False
        try:
            if drag["shape"] == "矩形":
                rect = drag["data"]
                params.update({
                    "vf_shape": "矩形",
                    "vf_rect_cx": int(round(rect["cx"])),
                    "vf_rect_cy": int(round(rect["cy"])),
                    "vf_rect_w": max(10, int(round(rect["w"]))),
                    "vf_rect_h": max(10, int(round(rect["h"]))),
                    "vf_rect_angle": round(float(rect.get("angle") or 0.0), 1),
                })
            elif drag["shape"] == "卡尺工具":
                d = drag["data"]
                params.update({
                    "ct_cx": int(round(float(d.get("cx") or 0))),
                    "ct_cy": int(round(float(d.get("cy") or 0))),
                })
                if d.get("shape") == "矩形":
                    params.update({
                        "ct_w": max(4, int(round(float(d.get("w") or 4)))),
                        "ct_h": max(4, int(round(float(d.get("h") or 4)))),
                        "ct_angle": round(float(d.get("angle") or 0.0), 2),
                    })
                else:
                    params.update({
                        "ct_r_in": max(0, int(round(float(d.get("r_in") or 0)))),
                        "ct_r_out": max(1, int(round(float(d.get("r_out") or 1)))),
                        "ct_start": round(float(d.get("start") or 0.0), 2),
                    })
            elif drag["shape"] == "圆查找":
                d = drag["data"]
                params.update({
                    "cf_cx": int(round(float(d.get("cx") or 0))),
                    "cf_cy": int(round(float(d.get("cy") or 0))),
                    "cf_radius": int(round(float(d.get("r") or 1))),
                    "cf_height": max(2, int(round(float(d.get("h") or 2)))),
                    "cf_width": int(round(float(d.get("width") or 1))),
                })
            elif drag["shape"] == "直线查找":
                (p1, p2) = drag["data"].get("line") or ((0, 0), (0, 0))
                params.update({
                    "lf_line_x1": int(round(p1[0])), "lf_line_y1": int(round(p1[1])),
                    "lf_line_x2": int(round(p2[0])), "lf_line_y2": int(round(p2[1])),
                })
                # ★ 2026.12.14：矩形 ROI 已删，拖线身不再回写 rect
            elif drag["shape"] == "直线":
                (p1, p2) = drag["data"]
                params.update({
                    "vf_shape": "直线",
                    "vf_line_x1": int(round(p1[0])), "vf_line_y1": int(round(p1[1])),
                    "vf_line_x2": int(round(p2[0])), "vf_line_y2": int(round(p2[1])),
                })
            else:
                (p1, p2) = drag["data"]
                params.update({
                    "vf_cal_x1": int(round(p1[0])), "vf_cal_y1": int(round(p1[1])),
                    "vf_cal_x2": int(round(p2[0])), "vf_cal_y2": int(round(p2[1])),
                })
        except Exception:
            self.rebuild()
            return False
        self._notify_params_changed(drag.get("before") or {})
        self.rebuild()
        return True

    def _notify_params_changed(self, before):
        """标脏 + 记一条「改参数」撤销命令（宿主有现成入口就用，没有就静默跳过）。"""
        host = getattr(self.view, "host_window", None)
        node = self.node
        if host is None or node is None:
            return
        try:
            image_key = getattr(host, "current_image_key", None)
            host._mark_dirty_if_params_changed(node, before, image_key)
        except Exception:
            pass

    def cancel(self):
        self._release_mouse()
        self._drag = None
        self.rebuild()


def sync_caliper_editor(host):
    """按"当前选中节点"同步主画布的卡尺编辑模式（模块级，供 main.py 调用）。"""
    view = getattr(host, "image_view", None)
    if view is None:
        return None
    editor = getattr(view, "caliper_editor", None)
    if editor is None:
        editor = CaliperEditor(view)
        try:
            view.caliper_editor = editor
            view.host_window = host
        except Exception:
            return None
    node = getattr(host, "selected_node", None)
    editor.set_node(node if node_supports_caliper_edit(node) else None)
    # ★ 2026.12.13：选中节点变化时同步"测量覆盖层"（点点测量的线/点/文字）
    try:
        from widgets.measure_overlay import sync_measure_overlay
        sync_measure_overlay(host)
    except Exception:
        pass
    return editor


def clear_caliper_editor(host):
    """**强制**退出卡尺编辑（切页 / 删节点 / 载入项目时用）。"""
    view = getattr(host, "image_view", None)
    if view is None:
        return None
    editor = getattr(view, "caliper_editor", None)
    if editor is None:
        return None
    try:
        editor.clear()
    except Exception:
        return None
    return editor
