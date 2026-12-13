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
from PySide2.QtCore import QLineF, QPointF, QRectF
from PySide2.QtGui import QBrush, QColor, QFont, QPen
from PySide2.QtWidgets import (QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem,
                               QGraphicsRectItem, QGraphicsSimpleTextItem, QGraphicsView)

Z = 100.0
PEN_WIDTH_PX = 2.0          # 连线线宽（屏幕像素）★ 手感参数
POINT_R_PX = 5.0            # 点半径（屏幕像素）★ 手感参数
MID_R_PX = 3.5              # 中点半径 ★ 手感参数
FONT_PT = 9                 # 文字字号（pt）★ 手感参数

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
    if not info or "测量点1X" not in info or "测量点2X" not in info:
        return None
    return info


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
    def rebuild(self):
        scene = self.view.scene() if self.view is not None else None
        if scene is None:
            return
        info = self._info
        self.clear()
        if not info:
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
        line = QGraphicsLineItem(QLineF(QPointF(x1, y1), QPointF(x2, y2)))
        line.setPen(pen)
        line.setZValue(Z)
        scene.addItem(line)
        self._items.append(line)

        def _dot(px, py, radius_px, color):
            item = QGraphicsEllipseItem(QRectF(-radius_px, -radius_px, 2 * radius_px, 2 * radius_px))
            item.setPen(QPen(color.darker(140), 0))
            item.setBrush(QBrush(color))
            item.setPos(QPointF(px, py))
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
            pos = QPointF(min(x1, x2), min(y1, y2) - rect.height() - 6)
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
