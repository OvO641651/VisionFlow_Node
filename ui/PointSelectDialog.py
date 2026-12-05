# -*- coding: utf-8 -*-
"""多点「点选对应点」窗口（批次7 目标1-M1b；**纯代码搭、不新增 .ui**）。

为什么单独一个文件、为什么不用 .ui：
    · 工程里的 `.ui` 只有三份（`main.ui` / `SetCameraID.ui` / `ui/LineParamsDialog.ui`），
      而**框选工具本来就没有 .ui**（`ROISelectDialog` 是纯代码搭的）⇒ 点选照它的做法；
    · 参数窗口的「基本参数」页只加**一个按钮**，点开进本窗口（用户 2026.12.5 拍板）。

交互（用户 2026.12.5 拍板 ⑦ 甲：加点 / 拖点 / 删点都要）：
    · **左键空白处** = 加一个点（到 `count` 个为止）
    · **左键按住已有点拖动** = 微调位置
    · **右键** = 删掉最近的那个点
    · 点上显示序号，点之间连成折线 / 多边形（方便看映射方向）

坐标语义（★ 与框选工具一致）：`setSceneRect(0, 0, w, h)` 且不缩放场景内容
⇒ `mapToScene()` 拿到的就是**原图像素坐标**，不随窗口缩放 / DPI 变化。

★ 自动排序（批次7 目标1-M1b 第 2 次修改，用户 2026.12.5 拍板 ①）：
    「摆正」档点的是**源点**（比如二维码的四个角点），用户**点什么顺序都行** ——
    `sort_clockwise=True` 时 `get_points()` 会按 `clockwise_order()` 重排成
    **左上 → 右上 → 右下 → 左下**（顺时针），与算子里"缺省角点"的顺序一致。
    「整图映射」档保留点击顺序（老语义）。
"""
import math
import sys

import cv2
from PySide2.QtCore import Qt, QPointF, QRectF
from PySide2.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide2.QtWidgets import (QApplication, QDialog, QGraphicsEllipseItem,
                               QGraphicsPathItem, QGraphicsScene, QGraphicsSimpleTextItem,
                               QGraphicsView, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

HIT_RADIUS = 10.0        # 命中已有点的屏幕半径（像素）：小图上也能点得动


def clockwise_order(points):
    """把点按「左上 → 右上 → 右下 → 左下」**顺时针**重排（用户 2026.12.5：点什么顺序都行）。

    做法（屏幕坐标：**y 向下**）：
      ① 起点 = `x+y` 最小的点（并列取 y 小的 = 更靠上）—— 也就是"左上"那个角；
      ② 以质心为原点算极角 `atan2(dy, dx)`：y 向下时**角度增大 = 顺时针**，
         所以按极角升序就是 左上 → 右上 → 右下 → 左下；
      ③ 把排好的环**旋转**到"起点"打头（斜四边形也能对）。
    :return: 重排后的 [(x, y)]（元素本身不动，仍是 float / int 原值）
    """
    pts = [(float(x), float(y)) for x, y in points]
    total = len(pts)
    if total < 3:
        return pts
    center_x = sum(p[0] for p in pts) / float(total)
    center_y = sum(p[1] for p in pts) / float(total)
    start = min(range(total), key=lambda i: (pts[i][0] + pts[i][1], pts[i][1]))
    ring = sorted(range(total),
                  key=lambda i: math.atan2(pts[i][1] - center_y, pts[i][0] - center_x))
    offset = ring.index(start)
    return [pts[i] for i in ring[offset:] + ring[:offset]]


def bgr_to_pixmap(img_bgr):
    """OpenCV BGR → QPixmap（与 ImageGraphicsView / ROISelectDialog 同一做法）"""
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    height, width, channels = rgb.shape
    q_img = QImage(rgb.data, width, height, channels * width, QImage.Format_RGB888)
    return QPixmap.fromImage(q_img)


class PointSelectGraphicsView(QGraphicsView):
    """显示图像 + 若干可拖动的点；坐标 = 原图像素。"""

    def __init__(self, pixmap, count=3, on_changed=None, parent=None, sort_clockwise=False):
        super().__init__(parent)
        self.point_count = max(1, int(count))
        self.sort_clockwise = bool(sort_clockwise)
        self.on_changed = on_changed
        self.points = []            # [(x, y)] 场景坐标（= 原图像素）
        self._drag_index = None

        # 属性不能叫 self.scene：会遮蔽 QGraphicsView.scene()
        self.point_scene = QGraphicsScene(self)
        self.setScene(self.point_scene)
        self.pixmap_item = self.point_scene.addPixmap(pixmap)
        self.setSceneRect(0, 0, pixmap.width(), pixmap.height())
        self.setRenderHints(QPainter.Antialiasing)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setDragMode(QGraphicsView.NoDrag)

        self._polygon_item = QGraphicsPathItem()
        self._polygon_item.setPen(QPen(QColor(0, 255, 0), 2, Qt.SolidLine))
        self._polygon_item.setZValue(10)
        self.point_scene.addItem(self._polygon_item)

        self._dots = []             # [(椭圆项, 序号文字项)]
        self._redraw()

    # ------------------------------------------------------------------
    # 视图适配（★ 教训：fitInView 必须在 resize 之后 / show 时再做一次）
    # ------------------------------------------------------------------
    def fit_to_window(self):
        rect = self.sceneRect()
        if rect.isEmpty():
            return
        self.fitInView(rect, Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        try:
            self.fit_to_window()
        except Exception as exc:      # 别静默吞（教训：except 吞异常会伪装成"没生效"）
            sys.stderr.write("PointSelectGraphicsView.fit 失败: %r\n" % (exc,))

    # ------------------------------------------------------------------
    # 点的增删改（用例直接调这三个，不必模拟鼠标）
    # ------------------------------------------------------------------
    def add_point(self, x, y):
        """加一个点；已经满 count 个时**不再加**（返回 False）"""
        if len(self.points) >= self.point_count:
            return False
        self.points.append((float(x), float(y)))
        self._redraw()
        return True

    def set_point(self, index, x, y):
        """改第 index 个点的位置（拖点用）"""
        if 0 <= index < len(self.points):
            self.points[index] = (float(x), float(y))
            self._redraw()

    def nearest_index(self, x, y, radius=HIT_RADIUS):
        """离 (x, y) 最近的点的下标；都不在 radius 内返回 None"""
        best = None
        best_dist = None
        for index, (px, py) in enumerate(self.points):
            dist = ((px - x) ** 2 + (py - y) ** 2) ** 0.5
            if dist <= radius and (best_dist is None or dist < best_dist):
                best, best_dist = index, dist
        return best

    def remove_nearest(self, x, y, radius=HIT_RADIUS):
        """删掉离 (x, y) 最近的点（右键用）"""
        index = self.nearest_index(x, y, radius)
        if index is None:
            return False
        self.points.pop(index)
        self._redraw()
        return True

    def clear_points(self):
        self.points = []
        self._redraw()

    def undo_last(self):
        if self.points:
            self.points.pop()
            self._redraw()

    def get_points(self):
        """返回整数像素坐标：[{x, y}] —— 与参数里的 int 参数一一对应

        `sort_clockwise=True`（摆正档）⇒ 先按「左上 → 右上 → 右下 → 左下」顺时针重排，
        用户点什么顺序都不影响结果（用户 2026.12.5 拍板 ①）。
        """
        points = self.points
        if self.sort_clockwise:
            points = clockwise_order(points)
        # ★ 第 3 次修改（用户 2026.12.5 报「628 超过上限」）：**夹进图像范围**再返回。
        #   原来直接 int(round())：点在右边缘附近（627.6）会变成 628 > W-1，写进参数后
        #   看着像「上限没生效」——其实上限一直是 627，是回写没夹。
        rect = self.sceneRect()
        max_x = max(0, int(round(rect.width())) - 1)
        max_y = max(0, int(round(rect.height())) - 1)
        out = []
        for px, py in points:
            out.append((max(0, min(max_x, int(round(px)))),
                        max(0, min(max_y, int(round(py))))))
        return out

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def _redraw(self):
        for dot, text in self._dots:
            self.point_scene.removeItem(dot)
            self.point_scene.removeItem(text)
        self._dots = []

        path = QPainterPath()
        for index, (x, y) in enumerate(self.points):
            if index == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        self._polygon_item.setPath(path)

        for index, (x, y) in enumerate(self.points):
            radius = 5.0
            dot = QGraphicsEllipseItem(x - radius, y - radius, radius * 2, radius * 2)
            dot.setPen(QPen(QColor(0, 200, 0), 2, Qt.SolidLine))
            dot.setBrush(QBrush(QColor(255, 255, 0)))
            dot.setZValue(20)
            self.point_scene.addItem(dot)
            text = QGraphicsSimpleTextItem(str(index + 1))
            text.setFont(QFont("Arial", 11, QFont.Bold))
            text.setBrush(QBrush(QColor(255, 0, 0)))
            text.setPos(x + radius + 2, y - radius - 4)
            text.setZValue(21)
            self.point_scene.addItem(text)
            self._dots.append((dot, text))

        if callable(self.on_changed):
            self.on_changed(len(self.points), self.point_count)

    # ------------------------------------------------------------------
    # 鼠标
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        pos = self.mapToScene(event.pos())
        if event.button() == Qt.RightButton:
            if self.remove_nearest(pos.x(), pos.y()):
                event.accept()
                return
        elif event.button() == Qt.LeftButton:
            index = self.nearest_index(pos.x(), pos.y())
            if index is not None:
                self._drag_index = index          # 按住已有点 ⇒ 拖动它
            else:
                self.add_point(pos.x(), pos.y())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_index is not None and event.buttons() == Qt.LeftButton:
            pos = self.mapToScene(event.pos())
            self.set_point(self._drag_index, pos.x(), pos.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_index is not None and event.button() == Qt.LeftButton:
            self._drag_index = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


class PointSelectDialog(QDialog):
    """点选对应点：确定后 `get_points()` 给出 count 组原图像素坐标。

    :param sort_clockwise: True ⇒ 确定时按「左上 → 右上 → 右下 → 左下」顺时针重排
        （「摆正」档用：点的是源点，用户点什么顺序都行）；False ⇒ 保留点击顺序。
    """

    def __init__(self, img_bgr, count=3, node_name="", parent=None, sort_clockwise=False):
        super().__init__(parent)
        self.point_count = max(1, int(count))
        self.sort_clockwise = bool(sort_clockwise)
        title = "点选对应点"
        if node_name:
            title += "（%s）" % node_name
        self.setWindowTitle(title)
        self.setModal(True)

        self.pixmap = bgr_to_pixmap(img_bgr)
        layout = QVBoxLayout(self)

        self.tip = QLabel(self._tip_text(0))
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet("color:#444444;")
        layout.addWidget(self.tip)

        self.view = PointSelectGraphicsView(self.pixmap, count=self.point_count,
                                            on_changed=self._on_points_changed,
                                            sort_clockwise=self.sort_clockwise)
        layout.addWidget(self.view)

        buttons = QHBoxLayout()
        self.btn_undo = QPushButton("撤销上一个")
        self.btn_clear = QPushButton("清空")
        self.btn_ok = QPushButton("确定")
        self.btn_cancel = QPushButton("取消")
        # ★ 继承 M1a 第 17 次修改的教训：QDialog 里按钮的 autoDefault 默认 True
        #   ⇒ 焦点在哪，回车就点哪个。这里一律关掉，回车只提交输入框里的值。
        for button in (self.btn_undo, self.btn_clear, self.btn_ok, self.btn_cancel):
            button.setAutoDefault(False)
            button.setDefault(False)
        self.btn_undo.clicked.connect(self.view.undo_last)
        self.btn_clear.clicked.connect(self.view.clear_points)
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        buttons.addWidget(self.btn_undo)
        buttons.addWidget(self.btn_clear)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_ok)
        buttons.addWidget(self.btn_cancel)
        layout.addLayout(buttons)

        # 窗口上限按**屏幕可用区域**算（框选工具同口径，不写死 800×600）
        try:
            screen = QApplication.desktop().availableGeometry()
            max_w = max(320, int(screen.width() * 0.9))
            max_h = max(280, int(screen.height() * 0.9))
        except Exception:
            max_w, max_h = 800, 600
        self.resize(min(max_w, self.pixmap.width() + 30),
                    min(max_h, self.pixmap.height() + 90))
        # ★ 窗口尺寸定稿之后再整图适配（顺序反了会按视图默认尺寸算缩放比 ⇒ 溢出 / 滚动条）
        try:
            self.view.fit_to_window()
        except Exception as exc:
            sys.stderr.write("PointSelectDialog.fit 失败: %r\n" % (exc,))

    def _tip_text(self, done):
        """提示语：按档位说清楚"点的是哪一组点、要不要按顺序点"。

        ★ 第 2 次修改（用户 2026.12.5）：摆正档点的是**源点**、且会**自动排序**，
          所以要在窗口里就写明「已按 左上→右上→右下→左下 自动排序」，用户不用管点击顺序。
        """
        head = ("左键空白处加一个点 · 按住已有点可拖动 · 右键删掉最近的点。"
                "已点 %d / %d 个" % (done, self.point_count))
        if self.sort_clockwise:
            return (head + "（点 = 源点，点什么顺序都行；"
                           "已按 左上→右上→右下→左下 自动排序）")
        return (head + "（点 = 源点要落到的「目标位置」，按 1→%d 的顺序点）"
                % (self.point_count,))

    def _on_points_changed(self, done, _total):
        self.tip.setText(self._tip_text(done))

    def showEvent(self, event):
        """show 之后布局才定稿 ⇒ 再适配一次（幂等，框选工具同做法）"""
        super().showEvent(event)
        try:
            self.view.fit_to_window()
        except Exception as exc:
            sys.stderr.write("PointSelectDialog.showEvent.fit 失败: %r\n" % (exc,))

    def get_points(self):
        """已点好的点（整数像素）；没点满也照实返回，由调用方判断够不够"""
        return self.view.get_points()
