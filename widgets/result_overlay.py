# -*- coding: utf-8 -*-
"""卡尺工具：持久矢量结果层（绿边线/绿圆弧/边缘点/检测区域 ROI）。

用户 2026.12.15：
  · 绿线 / 绿圆改矢量（不要像素）；
  · 结果文字保持像素（与圆查找、直线查找一致，走图像层 `_draw_caliper_tool`）；
  · 结果层**常驻**（与选中无关；执行后/切图回读缓存后重建）。
数据来自结果自带的 `边线列表` / `点列表` / `检测区域`（不读被引擎提前 pop 的 `__geo__`）。
"""
import math

from PySide2.QtCore import QLineF, QPointF
from PySide2.QtGui import QColor, QPainterPath, QPen
from PySide2.QtWidgets import QGraphicsLineItem, QGraphicsPathItem

Z = 50.0                         # 结果矢量层（图像之上、覆盖层/编辑层之下）
CT_EDGE_COLOR = QColor(0, 255, 0)      # 绿色结果边线 / 圆弧 / 点
CT_EDGE_PX = 2.0                        # 线宽（屏幕像素，cosmetic）
CT_POINT_PX = 1.6                       # 边缘点十字线宽
CT_POINT_HALF = 4.0                     # 边缘点十字半长（图像单位）
CT_ROI_COLOR = QColor(255, 160, 0)     # 检测区域（橙黄，与旧像素层同色）
CT_ROI_PX = 1.6
PIXEL_OFFSET = 0.5


def _pf(x, y):
    return QPointF(float(x) + PIXEL_OFFSET, float(y) + PIXEL_OFFSET)


def _pen(color, width):
    pen = QPen(color)
    pen.setCosmetic(True)
    pen.setWidthF(float(width))
    return pen


def _arc_path(cx, cy, r, start, sweep):
    """按图像角度（0°=+X、顺时针）采样成矢量路径（矢量、平滑）。"""
    path = QPainterPath()
    n = max(16, int(abs(float(sweep)) * 2))
    for k in range(n + 1):
        ang = math.radians(float(start) + float(sweep) * k / float(n))
        pt = _pf(cx + r * math.cos(ang), cy + r * math.sin(ang))
        if k == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    return path


def _rect_path(det):
    a = math.radians(float(det.get("angle") or 0.0))
    ux, uy = math.cos(a), math.sin(a)
    vx, vy = -uy, ux
    cx, cy = float(det["cx"]), float(det["cy"])
    w, h = float(det["w"]), float(det["h"])
    path = QPainterPath()
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        pts.append((cx + ux * sx * w / 2 + vx * sy * h / 2,
                    cy + uy * sx * w / 2 + vy * sy * h / 2))
    path.moveTo(_pf(*pts[0]))
    for p in pts[1:]:
        path.lineTo(_pf(*p))
    path.closeSubpath()
    return path


class ResultOverlay(object):
    """持久矢量结果层（每个 ImageGraphicsView 一份）。"""

    def __init__(self, view):
        self.view = view
        self._items = []

    def clear(self):
        scene = self.view.scene() if self.view is not None else None
        if scene is not None:
            for item in self._items:
                try:
                    scene.removeItem(item)
                except Exception:
                    pass
        self._items = []

    def _add(self, scene, item, z):
        item.setZValue(z)
        scene.addItem(item)
        self._items.append(item)

    def _add_path(self, scene, path, color, width, z):
        item = QGraphicsPathItem(path)
        item.setPen(_pen(color, width))
        self._add(scene, item, z)

    def rebuild(self, infos):
        self.clear()
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        for info in (infos or []):
            if not isinstance(info, dict) or info.get("__error__"):
                continue
            if "边线列表" not in info:
                continue
            show = info.get("显示选项") or {}
            # 1) 检测区域 ROI（矢量、在边线下面）
            if show.get("roi"):
                det = info.get("检测区域") or {}
                if det.get("shape") == "矩形":
                    self._add_path(scene, _rect_path(det), CT_ROI_COLOR, CT_ROI_PX, Z)
                elif det.get("shape") == "扇环":
                    for rr in (det["r_in"], det["r_out"]):
                        self._add_path(scene, _arc_path(det["cx"], det["cy"], rr,
                                                       det.get("start", 0.0), det.get("sweep", 360.0)),
                                       CT_ROI_COLOR, CT_ROI_PX, Z)
            # 2) 绿色边线 / 圆弧（全部结果、全部边）
            for it in (info.get("边线列表") or []):
                if it.get("kind") == "line":
                    line = QGraphicsLineItem(QLineF(_pf(it["x1"], it["y1"]),
                                                    _pf(it["x2"], it["y2"])))
                    line.setPen(_pen(CT_EDGE_COLOR, CT_EDGE_PX))
                    self._add(scene, line, Z + 1)
                elif it.get("kind") == "arc":
                    path = _arc_path(it["cx"], it["cy"], it["r"], it.get("start", 0.0),
                                     it.get("sweep", 360.0))
                    self._add_path(scene, path, CT_EDGE_COLOR, CT_EDGE_PX, Z + 1)
            # 3) 边缘点（矢量十字）
            if show.get("points"):
                for pt in (info.get("点列表") or []):
                    x, y = float(pt["x"]), float(pt["y"])
                    path = QPainterPath()
                    path.moveTo(_pf(x - CT_POINT_HALF, y))
                    path.lineTo(_pf(x + CT_POINT_HALF, y))
                    path.moveTo(_pf(x, y - CT_POINT_HALF))
                    path.lineTo(_pf(x, y + CT_POINT_HALF))
                    self._add_path(scene, path, CT_EDGE_COLOR, CT_POINT_PX, Z + 2)


def sync_result_overlay(host, data=None):
    """按当前显示结果重建卡尺工具矢量结果层（持久，不随选中清掉）。"""
    view = getattr(host, "image_view", None)
    if view is None:
        return
    overlay = getattr(view, "result_overlay", None)
    if overlay is None:
        overlay = ResultOverlay(view)
        view.result_overlay = overlay
    if data is None:
        data = getattr(host, "last_detected_data", None)
    infos = [d for d in (data or [])
             if isinstance(d, dict) and "边线列表" in d and not d.get("__error__")]
    overlay.rebuild(infos)
