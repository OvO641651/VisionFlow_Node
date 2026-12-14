# -*- coding: utf-8 -*-
"""主画布「测量结果」覆盖层 —— 批次7 目标3-M1 修复第 10 轮（2026.12.13）。

用户问题④：「点点测量两个点之间的连线不是直线，而是一个一个像素点组成的线……
像素点的大小还不等大的，能否直接改成直线方案，不用像素点。」

原因：原来的连线是**画进图像里**的 1px 线（`cv2.line`），画布一放大就变成大小不一的方块。
本模块把测量结果改成 **QGraphics 覆盖层**在**屏幕坐标**里绘制：
  · 缩放 / 平移不改变线宽与点的圆度（不会变成像素块）；
  · 只读叠加，不参与算法、不影响下游、也不写进"带检测叠加"的输出图（输出图仍用算子 draw）。

它按"当前选中节点"显示：选中「点点测量」⇒ 画出它的线 / 两点 / 中点 / 文字；
选中别的节点或取消选中 ⇒ 自动清掉（与卡尺编辑层同一套时机）。
"""
from PySide2.QtCore import QLineF, QPointF, QRectF, Qt
from PySide2.QtGui import QBrush, QColor, QFont, QPen
from PySide2.QtGui import QPainterPath
from PySide2.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem, QGraphicsPathItem,
                               QGraphicsRectItem, QGraphicsSimpleTextItem, QGraphicsView)

Z = 100.0
PEN_WIDTH_PX = 2.0          # 连线线宽（屏幕像素）★ 手感参数
POINT_R_PX = 5.0            # 点半径（屏幕像素）★ 手感参数
MID_R_PX = 3.5              # 中点半径 ★ 手感参数
FONT_PT = 9                 # 文字字号（pt）★ 手感参数
LF_LINE_PX = 2.0            # 直线查找结果线宽（屏幕像素）★ 手感参数
LF_LINE_COLOR = QColor(0, 200, 0)   # 直线查找结果线：绿色（与深蓝卡尺区分，用户 2026.12.14）
PC_CIRCLE_COLOR = QColor(120, 200, 255) # 点圆测量：圆
PC_LINE_COLOR = QColor(255, 180, 0)     # 点圆测量：圆心→点连线
PC_NEAR_COLOR = QColor(0, 200, 0)       # 点圆测量：最近点
PC_FAR_COLOR = QColor(255, 0, 255)      # 点圆测量：最远点
CT_WIDTH_COLOR = QColor(255, 200, 0)    # 卡尺工具：测量宽度辅助线（矢量、非绿）
CT_WIDTH_PX = 1.6                        # 卡尺工具：宽度辅助线线宽（屏幕像素）
PIXEL_OFFSET = 0.5          # ★ 坐标口径：算法"像素中心=整数"、画布"左上角=整数" ⇒ 绘制 +0.5


def _pf(x, y):
    """把"像素中心"坐标转成画布场景坐标（+0.5，用户 2026.12.14 拍板）。"""
    return QPointF(float(x) + PIXEL_OFFSET, float(y) + PIXEL_OFFSET)

_C_LINE = QColor(0, 200, 0)
_C_POINT = QColor(0, 0, 255)
_C_MID = QColor(255, 210, 0)
_C_TEXT_FG = QColor(255, 255, 255)
_C_TEXT_BG = QColor(0, 0, 0, 190)


def _scale_of(view):
    try:
        return float(view.transform().m11()) or 1.0
    except Exception:
        return 1.0


def node_result_info(host, node):
    """取这个节点最近一次执行的"测量结果"（dict）；不是测量结果 ⇒ None。"""
    results = getattr(node, "_last_results", None)
    if not results or not isinstance(results, list):
        return None
    info = results[0] if isinstance(results[0], dict) else None
    if not info:
        return None
    has_pp = "测量点1X" in info and "测量点2X" in info
    has_pl = "测量点X" in info and "垂足点X" in info and "直线起点X" in info
    # ★ 2026.12.14：直线查找结果（只有直线，没有测量点/垂足）
    has_lf = ("直线起点X" in info and "直线终点X" in info
              and "垂足点X" not in info and "测量点1X" not in info)
    # ★ 2026.12.14 M3：点圆测量（中心距离）；圆查找结果已改画在**结果层**（图像层），不走这里
    has_pc = ("中心距离" in info and "测量点X" in info and "圆心X" in info and "圆半径" in info)
    # ★ 2026.12.15 M4：卡尺工具的宽度辅助线（矢量；边线仍画在结果层/图像层）
    has_ct = ("结果列表" in info and "边线数" in info and "边缘0位置" in info)
    return info if (has_pp or has_pl or has_lf or has_pc or has_ct) else None


class MeasureOverlay(object):
    """一个 ImageGraphicsView 配一个（默认不装 ⇒ 其它实例行为不变）。"""

    def __init__(self, view):
        self.view = view
        self._items = []
        self._info = None

    # ------------------------------------------------------------------ 生命周期
    def clear(self):
        scene = self.view.scene() if self.view is not None else None
        for item in self._items:
            try:
                if scene is not None:
                    scene.removeItem(item)
            except Exception:
                pass
        self._items = []
        self._info = None

    def set_info(self, info):
        if info is None:
            self.clear()
            return
        self._info = dict(info)
        self.rebuild()

    # ------------------------------------------------------------------ 绘制
    def _rebuild_point_line(self, info):
        """点线测量：直线 + 测量点 + 垂足 + 垂线段（虚线）+ 距离/角度文字。"""
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return

        def _fixed(item, z=Z):
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            item.setZValue(z)
            scene.addItem(item)
            self._items.append(item)
            return item
        try:
            px, py = float(info["测量点X"]), float(info["测量点Y"])
            fx, fy = float(info["垂足点X"]), float(info["垂足点Y"])
            x1, y1 = float(info["直线起点X"]), float(info["直线起点Y"])
            x2, y2 = float(info["直线终点X"]), float(info["直线终点Y"])
        except Exception:
            return
        pen = QPen(_C_LINE)
        pen.setCosmetic(True)
        pen.setWidthF(PEN_WIDTH_PX)
        line = QGraphicsLineItem(QLineF(_pf(x1, y1), _pf(x2, y2)))
        line.setPen(pen)
        line.setZValue(Z)
        scene.addItem(line)
        self._items.append(line)
        # 垂线段：虚线（屏幕像素，cosmetic）
        dpen = QPen(_C_MID)
        dpen.setCosmetic(True)
        dpen.setWidthF(max(1.0, PEN_WIDTH_PX * 0.8))
        dpen.setStyle(Qt.DashLine)
        seg = QGraphicsLineItem(QLineF(_pf(px, py), _pf(fx, fy)))
        seg.setPen(dpen)
        seg.setZValue(Z)
        scene.addItem(seg)
        self._items.append(seg)

        def _dot(x, y, radius_px, color):
            item = QGraphicsEllipseItem(QRectF(-radius_px, -radius_px, 2 * radius_px, 2 * radius_px))
            item.setPen(QPen(color.darker(140), 0))
            item.setBrush(QBrush(color))
            item.setPos(_pf(x, y))
            return _fixed(item, Z + 1)

        _dot(px, py, POINT_R_PX, _C_POINT)
        _dot(fx, fy, MID_R_PX, _C_MID)
        node = getattr(getattr(self.view, "host_window", None), "selected_node", None)
        if node is not None and not bool((node.params or {}).get("pl_show_text", True)):
            return
        label = QGraphicsSimpleTextItem("垂距 {0:.2f}   角度 {1:.1f}°".format(
            float(info.get("垂直距离") or 0.0), float(info.get("垂线角度") or 0.0)))
        font = QFont()
        font.setPointSize(FONT_PT)
        label.setFont(font)
        label.setBrush(QBrush(_C_TEXT_FG))
        label.setZValue(Z + 2)
        scene.addItem(label)
        self._items.append(label)
        try:
            rect = label.boundingRect()
            bg = QGraphicsRectItem(QRectF(0, 0, rect.width() + 8, rect.height() + 4))
            bg.setPen(QPen(QColor(0, 0, 0, 0), 0))
            bg.setBrush(QBrush(_C_TEXT_BG))
            bg.setZValue(Z + 1)
            scene.addItem(bg)
            self._items.append(bg)
            pos = QPointF(min(px, fx) + PIXEL_OFFSET,
                          min(py, fy) + PIXEL_OFFSET - rect.height() - 6)
            label.setPos(pos + QPointF(4, 2))
            bg.setPos(pos)
            for it in (label, bg):
                it.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        except Exception:
            pass

    def _rebuild_point_circle(self, info):
        """点圆测量：圆 + 测量点 + 圆心连线 + 最近点/最远点 + 文字。"""
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        try:
            px, py = float(info["测量点X"]), float(info["测量点Y"])
            cx, cy = float(info["圆心X"]), float(info["圆心Y"])
            r = float(info["圆半径"])
            d = float(info["中心距离"])
            nd = float(info["最近距离"])
            fd = float(info["最远距离"])
            ang = float(info.get("角度") or 0.0)
        except Exception:
            return
        pen = QPen(PC_CIRCLE_COLOR)
        pen.setCosmetic(True)
        pen.setWidthF(PEN_WIDTH_PX)
        circle = QGraphicsEllipseItem(QRectF(float(cx) - r + PIXEL_OFFSET,
                                             float(cy) - r + PIXEL_OFFSET, 2.0 * r, 2.0 * r))
        circle.setPen(pen)
        circle.setZValue(Z)
        scene.addItem(circle)
        self._items.append(circle)
        # 圆心 → 测量点 连线（虚线）
        lpen = QPen(PC_LINE_COLOR)
        lpen.setCosmetic(True)
        lpen.setWidthF(max(1.0, PEN_WIDTH_PX * 0.8))
        lpen.setStyle(Qt.DashLine)
        line = QGraphicsLineItem(QLineF(_pf(cx, cy), _pf(px, py)))
        line.setPen(lpen)
        line.setZValue(Z)
        scene.addItem(line)
        self._items.append(line)

        def _dot(x, y, radius_px, color):
            item = QGraphicsEllipseItem(QRectF(-radius_px, -radius_px, 2 * radius_px, 2 * radius_px))
            item.setPen(QPen(color.darker(140), 0))
            item.setBrush(QBrush(color))
            item.setPos(_pf(x, y))
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            item.setZValue(Z + 1)
            scene.addItem(item)
            self._items.append(item)
        _dot(px, py, POINT_R_PX, _C_POINT)
        _dot(cx, cy, MID_R_PX, _C_MID)
        # 最近/最远点（由 geometry 里取，退化为按距离估算方向）
        npt = None
        fpt = None
        geo = info.get("__geo__") or {}
        for pt in (geo.get("points") or []):
            if pt.get("kind") == "circle_nearest":
                npt = (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)))
            elif pt.get("kind") == "circle_farthest":
                fpt = (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)))
        if npt:
            _dot(npt[0], npt[1], max(2.5, POINT_R_PX * 0.6), PC_NEAR_COLOR)
        if fpt:
            _dot(fpt[0], fpt[1], max(2.5, POINT_R_PX * 0.6), PC_FAR_COLOR)
        node = getattr(getattr(self.view, "host_window", None), "selected_node", None)
        if node is not None and not bool((node.params or {}).get("pc_show_text", True)):
            return
        text = "中心 {0:.2f}  最近 {1:.2f}  最远 {2:.2f}  角 {3:.1f}°".format(d, nd, fd, ang)
        label = QGraphicsSimpleTextItem(text)
        font = QFont()
        font.setPointSize(FONT_PT)
        label.setFont(font)
        label.setBrush(QBrush(_C_TEXT_FG))
        label.setZValue(Z + 2)
        scene.addItem(label)
        self._items.append(label)
        try:
            rect = label.boundingRect()
            bg = QGraphicsRectItem(QRectF(0, 0, rect.width() + 8, rect.height() + 4))
            bg.setPen(QPen(QColor(0, 0, 0, 0), 0))
            bg.setBrush(QBrush(_C_TEXT_BG))
            bg.setZValue(Z + 1)
            scene.addItem(bg)
            self._items.append(bg)
            pos = QPointF(float(px) + PIXEL_OFFSET, float(py) + PIXEL_OFFSET - rect.height() - 8)
            label.setPos(pos + QPointF(4, 2))
            bg.setPos(pos)
            for it in (label, bg):
                it.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        except Exception:
            pass

    def _rebuild_caliper_tool(self, info):
        """卡尺工具：每对的测量宽度辅助线（矢量、黄色，cosmetic；+0.5 口径）。"""
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        for r in (info.get("结果列表") or []):
            try:
                x0, y0 = float(r["边缘0点X"]), float(r["边缘0点Y"])
                if "边缘1点X" not in r:
                    continue
                x1, y1 = float(r["边缘1点X"]), float(r["边缘1点Y"])
            except Exception:
                continue
            pen = QPen(CT_WIDTH_COLOR)
            pen.setCosmetic(True)
            pen.setWidthF(CT_WIDTH_PX)
            item = QGraphicsLineItem(QLineF(_pf(x0, y0), _pf(x1, y1)))
            item.setPen(pen)
            item.setZValue(Z + 1)
            scene.addItem(item)
            self._items.append(item)

    def rebuild(self):
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        info = self._info
        self.clear()
        if not info:
            return
        # ★ 2026.12.15 M4：卡尺工具——只画**宽度辅助线**（矢量、黄）；边线在图像层（绿）
        if "结果列表" in info and "边线数" in info and "边缘0位置" in info:
            self._rebuild_caliper_tool(info)
            return
        # ★ 2026.12.14 M3：点圆测量（圆查找结果已改画在结果层）
        if ("中心距离" in info and "测量点X" in info and "圆心X" in info and "圆半径" in info):
            self._rebuild_point_circle(info)
            return
        # ★ 2026.12.14：直线查找结果 —— 覆盖层画**矢量直线**（2px、cosmetic，缩放不变粗）
        if ("直线起点X" in info and "直线终点X" in info
                and "垂足点X" not in info and "测量点1X" not in info):
            try:
                x1, y1 = float(info["直线起点X"]), float(info["直线起点Y"])
                x2, y2 = float(info["直线终点X"]), float(info["直线终点Y"])
            except Exception:
                return
            pen = QPen(LF_LINE_COLOR)
            pen.setCosmetic(True)
            pen.setWidthF(LF_LINE_PX)
            line = QGraphicsLineItem(QLineF(_pf(x1, y1), _pf(x2, y2)))
            line.setPen(pen)
            line.setZValue(Z)
            scene.addItem(line)
            self._items.append(line)
            return
        # ★ 2026.12.13 M2：点线测量（点 / 直线 / 垂线段 / 垂足 / 距离文字）
        if "垂足点X" in info and "直线起点X" in info and "测量点1X" not in info:
            self._rebuild_point_line(info)
            return

        def _fixed(item):
            # ★ 2026.12.13 用户问题③：图元尺寸**固定为屏幕像素**（放大/缩小图像不变形）
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            item.setZValue(Z)
            scene.addItem(item)
            self._items.append(item)
            return item

        try:
            x1, y1 = float(info["测量点1X"]), float(info["测量点1Y"])
            x2, y2 = float(info["测量点2X"]), float(info["测量点2Y"])
            mx, my = float(info["中点X"]), float(info["中点Y"])
        except Exception:
            return
        # 连线：cosmetic 画笔 ⇒ 线宽不随缩放变化
        pen = QPen(_C_LINE)
        pen.setCosmetic(True)
        pen.setWidthF(PEN_WIDTH_PX)
        line = QGraphicsLineItem(QLineF(_pf(x1, y1), _pf(x2, y2)))
        line.setPen(pen)
        line.setZValue(Z)
        scene.addItem(line)
        self._items.append(line)

        def _dot(px, py, radius_px, color):
            item = QGraphicsEllipseItem(QRectF(-radius_px, -radius_px, 2 * radius_px, 2 * radius_px))
            item.setPen(QPen(color.darker(140), 0))
            item.setBrush(QBrush(color))
            item.setPos(_pf(px, py))
            return _fixed(item)

        _dot(x1, y1, POINT_R_PX, _C_POINT)
        _dot(x2, y2, POINT_R_PX, _C_POINT)
        _dot(mx, my, MID_R_PX, _C_MID)

        # 文字：受「显示距离与角度」开关控制
        node = getattr(getattr(self.view, "host_window", None), "selected_node", None)
        if node is not None and not bool((node.params or {}).get("pp_show_text", True)):
            return
        text = "距离 {0:.2f}   角度 {1:.1f}°".format(
            float(info.get("距离") or 0.0), float(info.get("角度") or 0.0))
        label = QGraphicsSimpleTextItem(text)
        font = QFont()
        font.setPointSize(FONT_PT)
        label.setFont(font)
        label.setBrush(QBrush(_C_TEXT_FG))
        label.setZValue(Z + 2)
        scene.addItem(label)
        self._items.append(label)
        try:
            rect = label.boundingRect()
            bg = QGraphicsRectItem(QRectF(0, 0, rect.width() + 8, rect.height() + 4))
            bg.setPen(QPen(QColor(0, 0, 0, 0), 0))
            bg.setBrush(QBrush(_C_TEXT_BG))
            bg.setZValue(Z + 1)
            scene.addItem(bg)
            self._items.append(bg)
            pos = QPointF(min(x1, x2) + PIXEL_OFFSET,
                          min(y1, y2) + PIXEL_OFFSET - rect.height() - 6)
            label.setPos(pos + QPointF(4, 2))
            bg.setPos(pos)
            for it in (label, bg):
                it.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        except Exception:
            pass


def sync_measure_overlay(host):
    """按"当前选中节点"同步测量覆盖层（模块级，供引擎 / 卡尺编辑层调用）。"""
    view = getattr(host, "image_view", None)
    if view is None:
        return None
    overlay = getattr(view, "measure_overlay", None)
    if overlay is None:
        overlay = MeasureOverlay(view)
        try:
            view.measure_overlay = overlay
            view.host_window = host
        except Exception:
            return None
    node = getattr(host, "selected_node", None)
    overlay.set_info(node_result_info(host, node) if node is not None else None)
    return overlay


def clear_measure_overlay(host):
    view = getattr(host, "image_view", None)
    if view is None:
        return None
    overlay = getattr(view, "measure_overlay", None)
    if overlay is not None:
        overlay.clear()
    return overlay
