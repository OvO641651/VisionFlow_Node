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
ARROW_SIZE_PX = 11.0         # 极性方向箭头长度（屏幕像素）★ 用户 2026.12.12 问题④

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
    if any(k in data for k in ("vf_cal_x1", "vf_cal_count", "vf_scan", "vf_dir")):
        return "旧版"
    return "矩形"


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
        shape = _shape_of(params)
        if shape == "矩形":
            return (shape, size, rect_of(params, size))
        if shape == "直线":
            p1, p2, _auto = line_of(params, size)
            return (shape, size, (p1, p2))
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
            if not bool(params.get("vf_show_caliper", True)):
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
                self._draw_line_arrow(scene, p1, p2)
            if shape != "直线":
                # 旧版：按旧参数（数量/扫描长度/朝向）把卡尺骨架也画出来（只读，便于对照）
                params = getattr(self.node, "params", None) or {}
                _p1, _p2, count, width, side, _m = caliper_params(params, (0, 0, size[0], size[1]))
                for cal in line_calipers(_p1, _p2, count, width, side):
                    (a, b) = cal["seg"]
                    self._add_line(scene, a, b, QPen(_COLOR_CALIPER_A, max(1.0, pen_w * 0.6)))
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

    def _add_arrow(self, scene, tip, direction, color):
        """方向箭头：**固定屏幕像素**（尺寸 ARROW_SIZE_PX），位置在 tip、按方向旋转。"""
        import math
        dx, dy = float(direction[0]), float(direction[1])
        angle = math.degrees(math.atan2(dy, dx))      # Qt 的旋转正方向 = 顺时针（y 向下）
        size = ARROW_SIZE_PX
        poly = QPolygonF([QPointF(size, 0.0),
                          QPointF(-size * 0.6, size * 0.38),
                          QPointF(-size * 0.6, -size * 0.38)])
        item = QGraphicsPolygonItem(poly)
        item.setPen(QPen(color, 0))
        item.setBrush(color)
        item.setPos(QPointF(float(tip[0]), float(tip[1])))
        item.setRotation(angle)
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
        for (pt, direction, active) in edges:
            self._add_arrow(scene, pt, direction, _COLOR_ARROW_ON if active else _COLOR_ARROW_OFF)

    def _draw_line_arrow(self, scene, p1, p2):
        """直线：在线中间画一个 **起点 → 终点** 的箭头（极性沿这个方向判）。"""
        mx = (float(p1[0]) + float(p2[0])) / 2.0
        my = (float(p1[1]) + float(p2[1])) / 2.0
        dx, dy = float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])
        self._add_arrow(scene, (mx, my), (dx, dy), _COLOR_ARROW_ON)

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
            from core.caliper_geometry import _angle_axes
            u, v = _angle_axes(rect.get("angle", 0.0))
            dx, dy = px - rect["cx"], py - rect["cy"]
            du = abs(dx * u[0] + dy * u[1])
            dv = abs(dx * v[0] + dy * v[1])
            rect["w"] = max(MIN_RECT_PX, du * 2.0)
            rect["h"] = max(MIN_RECT_PX, dv * 2.0)
            # 大小变了之后把中心拉回图内，保证矩形不出图
            rect["cx"] = _clamp(rect["cx"], rect["w"] / 2.0, drag["size"][0] - rect["w"] / 2.0)
            rect["cy"] = _clamp(rect["cy"], rect["h"] / 2.0, drag["size"][1] - rect["h"] / 2.0)
        drag["data"] = rect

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
                self._draw_line_arrow(scene, p1, p2)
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
