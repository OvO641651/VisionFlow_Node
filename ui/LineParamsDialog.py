import sys
import os
import cv2
import numpy as np
from PySide2.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout,
                               QComboBox, QSpinBox, QDoubleSpinBox, QPushButton, QRadioButton,
                               QWidget, QSlider, QLabel, QCheckBox, QSizePolicy, QScrollArea,
                               QGroupBox, QFrame,
                               QGraphicsView, QGraphicsScene, QGraphicsRectItem,
                               QGraphicsEllipseItem, QMessageBox, QGridLayout)
from PySide2.QtUiTools import QUiLoader
from PySide2.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QBrush, QFontMetrics
from PySide2.QtCore import Qt, QRectF, QTimer
# 数据流引擎的公共词汇：SOURCE_KEY = 全局图像源，AUTO_SOURCE = 图像源"自动"
from core.NodeRegistry import SOURCE_KEY, AUTO_SOURCE, get_spec
# 参数校验（批次4 目标4）：规则表写在各算子里，这里只负责"跑一遍 + 把结果显示出来"
from core.ParamRules import run_validation
# ★ 批次7 目标1-M2：多输入端口的两件引擎侧零件（模块级函数，不新增 MainWindow 方法）
from core.flow_engine import multi_input_sources
# ★ 批次7 目标1-M1b：多点「点选对应点」窗口（纯代码搭、不占 .ui —— 与框选工具同一做法）
from ui.PointSelectDialog import PointSelectDialog

# ★ 批次7 目标1-M1a 第 15 次修改（2b）：「逐级求值」版的输入图。
#   老 `_node_input_frame()` 追到起点就停（假设处理类不改尺寸），批次7 起裁剪/缩放/旋转
#   会改尺寸 ⇒ 预览与 ROI 默认宽高必须用逐级求值版，否则下游看到的是"原图"、框的位置全错。
try:
    from core.flow_engine import _evaluated_node_input_frame as _eval_input_frame
except Exception:  # 极端情况下（导入顺序/循环导入）退回老实现，不崩
    _eval_input_frame = None


def refresh_caliper_overlay(dialog):
    """参数提交后**强制刷新主画布的卡尺编辑层**（模块级，避免加窗口方法）。

    ★ 2026.12.13 用户问题②：编辑层原来只在"选中节点"时同步一次 ⇒ 在参数窗口把
      「形状」从矩形改成直线后，画布上还是旧的矩形（还以为没生效）。
      这里在每次提交参数后重建一次，编辑层就会按 `params["vf_shape"]` 立刻改画。
    """
    host = getattr(dialog, "main_window", None)
    if host is None:
        return
    try:
        from widgets.caliper_edit import sync_caliper_editor
        sync_caliper_editor(host)
    except Exception:
        pass


def _node_preview_frame(main_window, node):
    """★ 2b：参数窗口"预览 / ROI 默认宽高 / 框选底图"用的那一张图。

    优先级：**逐级求值**（裁剪/缩放会改尺寸，必须真的算一遍）
          → 老 `_node_input_frame()`（只追到起点，逐级求值失败时兜底）
          → 主窗口当前图（最后兜底）

    :return: BGR 图；都没有返回 None
    """
    if main_window is None:
        return None
    frame = None
    if node is not None and _eval_input_frame is not None:
        try:
            frame = _eval_input_frame(main_window, node)
        except Exception as exc:
            # ★ 不静默：逐级求值失败要能看见（历史上 except: pass 吞过 NameError）
            try:
                print("[node-frame] 预览图逐级求值失败：%s" % exc, file=sys.stderr)
            except Exception:
                pass
            frame = None
    if frame is None and node is not None and hasattr(main_window, "_node_input_frame"):
        try:
            frame = main_window._node_input_frame(node)
        except Exception:
            frame = None
    if frame is None:
        frame = getattr(main_window, "current_static_image", None)
    return frame


# ======================================================================
# ★ 批次7 目标1-M1b 第 2 次修改：「点选对应点」两组点（源点 / 目标点）的公用口径
#
# 用户 2026.12.5 拍板 ①「摆正，也就是我上面说的源点和目标点反了的问题」：
#     · 「摆正」档   ⇒ 点选 / 手填写的是**源点**，目标点由算子自动算；
#     · 「整图映射」档 ⇒ 点选 / 手填写的是**目标点**（老语义）。
# 下面两个常量是**文案即口径**（与 ops/process/AffineOps.py / PerspectiveOps.py 的
# DIR_FIX / DIR_MAP 同值）：改文案要两边一起改。
# ======================================================================
PICK_DIR_FIX = "摆正"          # 摆正档：点选写 *_src*
PICK_DIR_MAP = "整图映射"      # 整图映射档：点选写 *_dst*

# 点参数键的形状：<前缀>_(src|dst)<序号><x|y>（如 aff_src1x / per_dst4y）
POINT_BASES = ("src", "dst")


def default_point_corners(width, height, count=3):
    """缺省角点 = 输入图的角点（**统一用 W-1 / H-1**）。

    与 `ops/process/AffineOps.py::default_corners()` / `PerspectiveOps.py` 同一口径
    （两边各写一份，不让 ui 去 import 算子模块）：
        count=4 ⇒ 左上 / 右上 / 右下 / 左下（顺时针）
        count=3 ⇒ 左上 / 右上 / 左下
    """
    w = max(0, int(width) - 1)
    h = max(0, int(height) - 1)
    if int(count) == 4:
        return [(0, 0), (w, 0), (w, h), (0, h)]
    return [(0, 0), (w, 0), (0, h)]


def is_point_key(key):
    """这个参数键是不是"对应点"的数值框（`<前缀>_src1x` / `<前缀>_dst3y` …）。

    ★ 别用 `"src" in key` 这种宽松判断：ROI 那套（roi_x / roi_y / roi_w / roi_h）里
      没有 src / dst，但其它算子的键以后可能撞上 —— 这里按"`_src<数字>x|y`"精确认。
    """
    text = str(key or "")
    if len(text) < 2 or text[-1] not in ("x", "y"):
        return False
    stem = text[:-1]
    for base in POINT_BASES:
        marker = "_" + base
        pos = stem.rfind(marker)
        if pos < 0:
            continue
        tail = stem[pos + len(marker):]
        if tail.isdigit() and int(tail) >= 1:
            return True
    return False

# ===== 用于在弹窗中显示图片并绘制框选的画布 =====
class ROISelectGraphicsView(QGraphicsView):
    def __init__(self, pixmap, shape_type="矩形", parent=None):
        """
        :param pixmap: 图像数据载体，QPixmap 类的一个实例，用来在屏幕上显示和处理图像
        :param shape_type: 框选的形状 (矩形 或 圆)
        :param parent: 父对象
        """
        super().__init__(parent)
        self.shape_type = shape_type
        # 属性不能叫 self.scene：会遮蔽 QGraphicsView.scene() 方法
        self.roi_scene = QGraphicsScene(self) # 作为背景存放画面
        self.setScene(self.roi_scene)

        # 将图片添加到场景中
        self.pixmap_item = self.roi_scene.addPixmap(pixmap)
        # 设置场景大小和图片完全一致
        self.setSceneRect(0, 0, pixmap.width(), pixmap.height())

        # 开启抗锯齿和更新优化，作用是确保画布的交互体验丝滑、图像清晰，并且与后续的鼠标框选逻辑不产生冲突。
        self.setRenderHints(QPainter.Antialiasing) # 开启抗锯齿，使画出的矩形框的边光滑
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate) # 将视口的更新模式设置为"全视口更新"
        self.setDragMode(QGraphicsView.NoDrag) # 禁用拖拽模式

        self.start_point = None # 记录鼠标开始的起始点
        self.rect_item = None # 记录矩形对象
        self.final_rect = None # 矩形最终的位置
        # 绘制圆使用的参数
        self.center_point = None  # 圆形的圆心
        self.ellipse_item = None  # 记录圆形对象，ellipse：椭圆(圆为特殊的椭圆)
        self.center_dot_item = None  # 记录圆心点对象
        self.final_ellipse = None  # 圆形最终数据 (cx, cy, r)
        # ★ 第 17 次修改（用户 2026.12.4）：**「滚轮缩放」需求已由用户明确取消**
        #   （原话：「你对我上一轮『滚轮缩放要做』的理解错误了，都是没有影响，你把这一点需求删掉即可」）
        #   ⇒ 这里不再记「用户手动缩放过」的状态：框选工具**永远**整图适配。
        #   ★ 第 16 次留下的 `_user_zoomed` / `wheelEvent` 已删（属用户"删残留"的要求）。

    def fit_to_window(self):
        """★ 第 16 次修改：把**整幅图**缩放到视口内（保持宽高比、居中）⇒ 不再出现滚动条。

        用户实测报：图缩小后点「框选」，弹窗只显示一角、还带滚动条。根因见 ROISelectDialog：
        `fitInView` 原来在**窗口还没 resize 之前**调用，用的是视图默认尺寸 ⇒ 算错缩放比。
        这里只动**视图变换**，不动 `setSceneRect(0, 0, w, h)` ⇒
        `mapToScene()` 拿到的仍然是**原图像素坐标**（框选结果语义不变）。
        """
        rect = self.sceneRect()
        if rect.isEmpty():
            return
        self.fitInView(rect, Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        """★ 第 17 次修改：窗口尺寸一变就重新整图适配。

        （第 16 次这里是「用户还没手动缩放过才适配」；滚轮缩放需求取消后，
         不再存在"用户手动缩放"这回事 ⇒ 始终适配。）
        """
        super().resizeEvent(event)
        try:
            self.fit_to_window()
        except Exception as exc:
            # 别静默吞（教训：except 吞异常会伪装成"没生效"）
            sys.stderr.write("fit_to_window 失败: %r\n" % (exc,))

    def mousePressEvent(self, event):
        """鼠标按下事件"""
        if event.button() == Qt.LeftButton:
            # 判断是否为左键按下
            self.start_point = self.mapToScene(event.pos())# mapToScene 会自动计算因为图片缩放产生的坐标差异，拿到绝对像素坐标

            # 如果是画圆，记录圆心
            if self.shape_type == "圆":
                self.center_point = self.start_point

                # 绘制并显示圆心点（绿色小实心圆）
                if self.center_dot_item:
                    # 如果圆心点对象存在
                    self.roi_scene.removeItem(self.center_dot_item) # 清空原本的圆心点对象
                # 用来绘制圆，Ellipse：椭圆；中心为6的小圆心
                self.center_dot_item = QGraphicsEllipseItem(self.center_point.x() - 3,
                                                            self.center_point.y() - 3,
                                                            6, 6)
                self.center_dot_item.setBrush(QBrush(QColor(0, 255, 0)))  # 填充绿色
                self.roi_scene.addItem(self.center_dot_item) # 添加到画布中

            # 清除画布上已有的图形
            if self.shape_type == "矩形" and self.rect_item:
                # 如果有矩形对象已经存在
                self.roi_scene.removeItem(self.rect_item) # 去除已有的矩形对象
                self.rect_item = None # 重置矩形对象的记录
            elif self.shape_type == "圆" and self.ellipse_item:
                # 如果有圆形对象已经存在
                self.roi_scene.removeItem(self.ellipse_item) # 去除已有的圆形对象
                self.ellipse_item = None # 重置圆形对象的记录


    def mouseMoveEvent(self, event):
        """鼠标拖动事件"""
        if self.start_point and event.buttons() == Qt.LeftButton:
            # 判断已经按下了鼠标左键，且当前依然按着左键拖拽时，才执行
            current_point = self.mapToScene(event.pos())

            if self.shape_type == "矩形":
                # # 计算矩形的左上角和宽高
                x = min(self.start_point.x(), current_point.x()) # 开始和末尾的最小值(预防反向拖拽的情况)
                y = min(self.start_point.y(), current_point.y())
                w = abs(self.start_point.x() - current_point.x()) #绝对值(反向时也可以获取长度)
                h = abs(self.start_point.y() - current_point.y())

                if self.rect_item is None:
                    # 画笔上原来没有矩形框
                    self.rect_item = QGraphicsRectItem(x, y, w, h) # 创建一个新的矩形图元对象
                    self.rect_item.setPen(QPen(QColor(0, 255, 0), 2, Qt.SolidLine)) # 设置矩形的画笔样式：绿色、线宽2、实线
                    self.roi_scene.addItem(self.rect_item) # 将绿框添加到场景画布中
                else:
                    # 矩形框已经存在
                    self.rect_item.setRect(x, y, w, h) # 直接更新它的坐标和宽高

            elif self.shape_type == "圆":
                # 计算半径：鼠标当前位置 到 圆心的距离
                cx = self.center_point.x() # 圆心(cx,cy)
                cy = self.center_point.y()
                dx = current_point.x() - cx # x轴上圆心到终点的距离
                dy = current_point.y() - cy # y轴上圆心到终点的距离
                r = np.sqrt(dx * dx + dy * dy) # 半径

                # 保持圆心点固定不动
                if self.center_dot_item:
                    # 在用户拖拽的过程中，保持圆心点的位置固定不变并确保它被绘制出来
                    self.center_dot_item.setRect(cx - 3, cy - 3, 6, 6)

                if self.ellipse_item is None:
                    # 如果椭圆(圆)不存在时
                    # 实时绘制跟随鼠标拖拽的绿色大圆圈（ROI区域）
                    self.ellipse_item = QGraphicsEllipseItem(cx - r, cy - r, 2 * r, 2 * r)
                    self.ellipse_item.setPen(QPen(QColor(0, 255, 0), 2, Qt.SolidLine)) # 设置画笔
                    self.roi_scene.addItem(self.ellipse_item) # 添加到画布上
                else:
                    # 如果椭圆存在时
                    self.ellipse_item.setRect(cx - r, cy - r, 2 * r, 2 * r) # 绘制外界矩形


    def mouseReleaseEvent(self, event):
        """鼠标释放事件"""
        if event.button() == Qt.LeftButton and self.start_point:
            # 只有当松开的键是左键，且之前有记录过起点坐标时，才执行收尾动作
            # 记录松开鼠标时，鼠标位置的原始真实像素坐标（作为终点）
            current_point = self.mapToScene(event.pos())

            if self.shape_type == "矩形":
                # 根据起点和终点生成一个矩形，并调用 .normalized() 进行规范化
                self.final_rect = QRectF(self.start_point, current_point).normalized()
            elif self.shape_type == "圆":
                cx = self.center_point.x()
                cy = self.center_point.y()
                dx = current_point.x() - cx
                dy = current_point.y() - cy
                r = np.sqrt(dx * dx + dy * dy)
                self.final_ellipse = (cx, cy, r)

            # 将起点坐标重置为 None，彻底结束这一次的框选动作
            self.start_point = None

    def get_roi(self):
        """获取框选的坐标 (x, y, w, h)"""
        if self.shape_type == "矩形":
            if hasattr(self, 'final_rect') and self.final_rect:
                return (int(self.final_rect.x()), int(self.final_rect.y()),
                        int(self.final_rect.width()), int(self.final_rect.height()))

        elif self.shape_type == "圆":
            if hasattr(self, 'final_ellipse') and self.final_ellipse:
                cx, cy, r = self.final_ellipse
                # 返回圆心xy和半径，h暂时返回0
                return (int(cx), int(cy), int(r), 0) # noqa

        return 0, 0, 0, 0


# ===== 创建框选 ROI 的独立对话框 =====
class ROISelectDialog(QDialog):
    def __init__(self, img_bgr, parent=None, shape_type="矩形"):
        """
        :param img_bgr: OpenCV 读取的 BGR 格式图像数据
        :param parent: 父窗口控件
        :param shape_type: 选择框选的形状
        """
        super().__init__(parent)
        self.setWindowTitle("ROI 框选工具") # ROI窗口名字
        self.setModal(True) # Modal模态窗口

        # 将 OpenCV 的 BGR 图片转换为 Qt 的 QPixmap（同 ImageGraphicsView.set_image 的做法）
        img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        h, w, ch = img_rgb.shape
        bytes_per_line = ch * w
        q_img = QImage(img_rgb.data, w, h, bytes_per_line, QImage.Format_RGB888) # type:ignore
        self.pixmap = QPixmap.fromImage(q_img)

        # 主布局
        layout = QVBoxLayout(self)

        # 实例化专门用于显示和交互的画布
        self.view = ROISelectGraphicsView(self.pixmap, shape_type=shape_type)
        # ★ 第 16 次修改（用户 2026.12.4）：**不要在这里 fitInView** ——
        #   此刻布局还没做、视图还是默认尺寸 ⇒ 算出来的缩放比是错的
        #   （实测：256×256 的图被按 ~1.87 倍放大 ⇒ 反而超出窗口 ⇒ 滚动条 + 只看到一角）。
        #   正确时机在下面 `self.resize(...)` 之后 + `showEvent` 里再兜一次。
        # 把画布加入到窗口的布局中
        layout.addWidget(self.view)

        # 底部按钮区
        btn_layout = QHBoxLayout()
        self.btn_ok = QPushButton("确定")
        self.btn_cancel = QPushButton("取消")
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_ok)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

        # 点击(槽)事件
        self.btn_ok.clicked.connect(self.accept) # type:ignore
        self.btn_cancel.clicked.connect(self.reject) # type:ignore

        # 调整窗口自适应图片大小：★ 第 16 次修改 —— 上限按**屏幕可用区域**算，
        #   避免大图+小屏时窗口超出屏幕（原来写死 800×600）。
        try:
            scr = QApplication.desktop().availableGeometry()
            max_w = max(320, int(scr.width() * 0.9))
            max_h = max(280, int(scr.height() * 0.9))
        except Exception:
            max_w, max_h = 800, 600
        self.resize(min(max_w, w + 30), min(max_h, h + 60))
        # ★ 批次7 目标1-M1a 第 2 次修改（用户 2026.12.4）：点「绘制」后 ROI 参数区显隐会改变
        #   窗口尺寸（之前修过又复发）。这里把初始尺寸记下来当**最小尺寸** ⇒ ROI 区怎么显隐
        #   都不会把窗口缩小或撑宽，用户看到的窗口大小保持不变。
        self._size0 = (self.width(), self.height())
        self.setMinimumWidth(max(390, self.width()))
        self.setMinimumHeight(max(430, self.height()))
        # ★ 第 16 次修改：窗口尺寸已定稿 ⇒ 在这里**第一次**整图适配
        #   （再配 showEvent 里的那次兜底：布局定稿发生在 show 时，可能还会微调视口尺寸）
        try:
            self.view.fit_to_window()
        except Exception as exc:
            sys.stderr.write("ROISelectDialog.fit 失败: %r\n" % (exc,))

    def showEvent(self, event):
        """★ 第 17 次修改：show 之后布局才定稿 ⇒ 再适配一次（幂等、开销极小）。

        用户要求「**每次打开框选工具都显示整幅图**」⇒ 每次 show 都 fit。
        （第 16 次这里还有「用户手动滚轮放大过就不适配」的分支；滚轮缩放需求取消后已删。）
        """
        super().showEvent(event)
        try:
            self.view.fit_to_window()
        except Exception as exc:
            sys.stderr.write("ROISelectDialog.showEvent.fit 失败: %r\n" % (exc,))

    def get_roi(self):
        """获取画布上框选的坐标 (x, y, w, h)"""
        return self.view.get_roi()


def _ensure_display_labels_visible(dialog):
    """保证「显示结果」页的只读标签**可见且不会被撑到看不见**（2026.12.13 用户问题④）。

    用户实机报"直线识别 / 圆识别的显示结果页一打开就空白"。做法：给「检测结果」组加一个
    纵向布局，把已有标签放进去（**同一父控件内**移动，不跨 parent reparent、不碰 `.ui`
    静态结构），并显式 `setVisible(True)`。
    """
    ui = getattr(dialog, "ui", None)
    if ui is None:
        return
    group = ui.findChild(QGroupBox, "groupBox_4")
    labels = [ui.findChild(QLabel, name) for name in ("label_6", "label_7")]
    labels = [w for w in labels if w is not None]
    if group is None or not labels:
        return
    for w in labels:
        w.setVisible(True)
    if group.layout() is None:
        lay = QVBoxLayout(group)
        lay.setContentsMargins(6, 4, 6, 4)
        row = QHBoxLayout()
        for w in labels:
            row.addWidget(w)
        lay.addLayout(row)
        lay.addStretch(1)


# ===== 主配置窗口类 =====
class LineParamsDialog(QDialog):
    def __init__(self, parent=None, node=None, main_window=None):
        """
        :param parent:标准父类窗口参数，父类窗口关闭时，该窗口也关闭
        :param node:传入流程图中双击的方框对象，用于修改ui中的XY等值
        :param main_window:传入主窗口示例
        """
        super().__init__(parent)
        self.node = node
        self.main_window = main_window

        # 修改窗口的名字 Text
        self.setWindowTitle("直线检测")

        # 加载 UI 文件
        loader = QUiLoader()
        self.ui = loader.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'LineParamsDialog.ui'))

        # 将加载的 UI 嵌入到当前 Dialog 的垂直布局中
        layout = QVBoxLayout(self)
        layout.addWidget(self.ui)
        layout.setContentsMargins(0, 0, 0, 0) # 去除布局的四周内边距

        # ★ "运行参数"页做成可滚动的（用户 2026.10.7 要求）：
        #   提示行**不许改变窗口大小** —— 参数下面有富余空间就直接显示（不出滚动条），
        #   空间不够才出滚动条（例：直线节点）。见 _wrap_run_params_in_scroll()。
        self._wrap_run_params_in_scroll()

        # 通过findChild函数来获取 UI 内部的控件引用，即获取各控件的名字 Name
        # 获取下拉框：图像源（数据流引擎里"这个节点从谁的图像输出开始算"）
        self.input_source = self.ui.findChild(QComboBox, "input_source")
        self._populate_input_source()
        if self.input_source:
            # 换图像源就立刻记到节点上，免得用户直接点 × 关窗口时绑定丢了
            self.input_source.currentIndexChanged.connect(self._on_input_source_changed)

        # 获取 "绘制" 和 "继承" 两个单选框
        self.roi_draw = self.ui.findChild(QRadioButton, "roi_draw")
        self.roi_inherit = self.ui.findChild(QRadioButton, "roi_inherit")

        # 获取 ROI 区域的四个计数框
        self.spin_roi_x = self.ui.findChild(QSpinBox, "spin_roi_x")
        self.spin_roi_y = self.ui.findChild(QSpinBox, "spin_roi_y")
        self.spin_roi_w = self.ui.findChild(QSpinBox, "spin_roi_w")
        self.spin_roi_h = self.ui.findChild(QSpinBox, "spin_roi_h")
        # ★ 批次7 目标1-M1b：`spin_roi_margin` / `combo_roi_source` 的 findChild 已删 ——
        #   这两个控件在 .ui 里也一并删除（M1a 第 3 次修改后它们就成了没人读的孤儿 UI，
        #   引擎早已不读 roi_margin / roi_source，但 roi_margin 还会跟着进 .vfproj）。

        # 获取 "ROI参数" 这个按钮，用来实现下面 XYWH 的显示与隐藏
        self.btn_roi_toggle = self.ui.findChild(QPushButton, "btn_roi_toggle")
        self.roi_params_widget = self.ui.findChild(QWidget, "roi_params_widget")

        # ROI区域 这一组在 .ui 里是"绝对定位"（子控件写死几何、没有布局管理器），
        # 行数一变（比如"外扩""作用于整图"多出来、或者选"继承"少了几行）就会挤在一起。
        # 这里在代码里给这三块套一个垂直布局，让高度自动跟着内容走：
        #   行组（ROI创建/形状/屏蔽形状/外扩/作用于整图/位置修正）
        #   -> 框选 / ROI参数 按钮
        #   -> XYWH 参数区（选"继承"时整块隐藏，布局会自动收起来）
        self.roi_group_box = self.ui.findChild(QWidget, "groupBox_2")
        self.roi_rows_widget = self.ui.findChild(QWidget, "roi_rows_widget")
        self.roi_buttons_widget = self.ui.findChild(QWidget, "roi_buttons_widget")
        if (self.roi_group_box is not None and self.roi_rows_widget is not None
                and self.roi_buttons_widget is not None and self.roi_params_widget is not None):
            roi_group_layout = QVBoxLayout(self.roi_group_box)
            roi_group_layout.addWidget(self.roi_rows_widget)
            roi_group_layout.addWidget(self.roi_buttons_widget)
            roi_group_layout.addWidget(self.roi_params_widget)
            # ★ 第 4 次修改（用户 2026.12.4 报「框选按钮上方一大片空白」）：
            #   根因 = 「ROI区域」这个 groupBox 会被**外层布局拉高**，而这里没有弹簧时，
            #   QVBoxLayout 会把"多余的高度"**分散到各 item 之间** ⇒ 按钮被推到中间，
            #   上方留出 230px 空白（实测）。加一根**底部弹簧**把多余高度全吃在底部，
            #   三块就紧贴顶部排列（按钮上方不再有空白）。
            #   ★ 同时这也让「继承 ↔ 绘制」切换时**按钮位置基本不动**（尺寸稳定）。
            roi_group_layout.addStretch(1)
            # ★ 第 4 次修改：**在动任何显隐之前**把行组的原始高度记成基线
            #   （否则第一次 showEvent 里布局已定稿时它已经收缩了，基线就取小了 ⇒
            #   「继承 / 绘制」切换时按钮位置仍会跳，实测跳 63px）。
            self._rows_h_base = self.roi_rows_widget.height() or self.roi_rows_widget.sizeHint().height()

        # 获取滑动条（即位置修正右边的左右移动条）
        self.pos_correction_slider = self.ui.findChild(QSlider, "pos_correction_slider")
        self.pos_correction_slider.setValue(0) # 设置默认状态的代码 (0 代表关闭,左滑)

        # 获取形状右边的下拉框(选择矩阵或者圆) 和  WH 的文本内容(label)
        self.shape_combo = self.ui.findChild(QComboBox, "comboBox")
        self.label_w = self.ui.findChild(QLabel, "label_w")
        self.label_h = self.ui.findChild(QLabel, "label_h")

        # 从 UI 文件中获取底部的 3 个按钮
        self.btn_cont = self.ui.findChild(QPushButton, "btn_cont")
        self.btn_run = self.ui.findChild(QPushButton, "btn_run")
        self.btn_ok = self.ui.findChild(QPushButton, "btn_ok")

        # 获取隐藏 "ROI参数" 绘制的黄色框的复选框
        self.cb_hide_roi = self.ui.findChild(QCheckBox, "cb_hide_roi")

        # "作用于整图"（只有灰度的参数窗口才显示它，直线 / 圆的窗口里隐藏）
        self.cb_gray_full_image = self.ui.findChild(QCheckBox, "cb_gray_full_image")
        if self.cb_gray_full_image:
            self.cb_gray_full_image.setVisible(False)

        # 获取框选按钮
        self.btn_select = self.ui.findChild(QPushButton, "pushButton")
        if self.btn_select:
            self.btn_select.clicked.connect(self.on_select_click)

        # ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：「沿用上游」按钮 ——
        #   位置在「框选」与「ROI参数」之间（.ui 里已加 btn_use_upstream）。
        #   作用：把上游节点的 ROI 框一键复制过来（覆盖当前框，之后可再微调）。
        self.btn_use_upstream = self.ui.findChild(QPushButton, "btn_use_upstream")
        if self.btn_use_upstream:
            self.btn_use_upstream.clicked.connect(self.on_use_upstream)

        # ★ 批次7 目标1-M1b（用户 2026.12.5 拍板）：「点选对应点」按钮（仿射 / 透视用）。
        #   ★ 它**不能放在「ROI区域」里** —— 那两个算子声明 ui["roi"] = "none"，
        #     整块 ROI 区会被隐藏，按钮会被一起藏掉 ⇒ 放在「图像输入」下面的单独一行。
        #   显隐由能力声明 ui["pick"] 决定（数据驱动，dialog 里不写节点名）。
        self.pick_row_widget = self.ui.findChild(QWidget, "pick_row_widget")
        self.btn_pick_points = self.ui.findChild(QPushButton, "btn_pick_points")
        self.pick_hint = self.ui.findChild(QLabel, "pick_hint")
        if self.btn_pick_points:
            self.btn_pick_points.clicked.connect(self.on_pick_points)

        # 界面初始化与事件绑定
        self.roi_params_widget.setVisible(True) # 控件是否可见，用于选择继承时隐藏 XYWH 部分
        self.btn_roi_toggle.setText("ROI参数 ▲") # 设置 "ROI参数" 这个按钮的箭头形式
        self.btn_roi_toggle.clicked.connect(self.toggle_roi_params) # 通过点击来控制 "ROI参数"这个按钮的箭头形式

        # 绘制和继承两种形式时 "ROI参数" 这个按钮的显示控制，绘制时显示，继承时隐藏
        self.roi_draw.toggled.connect(self._update_roi_params_visibility)
        self.roi_inherit.toggled.connect(self._update_roi_params_visibility)
        # 控制四个计数框，如果形状选择矩形时，为 XYWH;如果选择圆时，为 XYR，第四个参数隐藏
        self.shape_combo.currentTextChanged.connect(self._update_shape_layout)


        # 绑定 UI 中的三个按钮事件，使用if判断这三个按钮是否存在
        if self.btn_run:
            self.btn_run.clicked.connect(self.on_step_click) # 执行按钮
        if self.btn_ok:
            self.btn_ok.clicked.connect(self.on_ok) #确定按钮
        if self.btn_cont:
            self.btn_cont.clicked.connect(self.on_cont_click) # 连续执行按钮

        # ★ 批次7 目标1-M1a 第 17 次修改（用户 2026.12.4 实测）：
        #   用户原话：「我输入 ROI 参数后点击回车键（ENTER），**会自动触发框选按钮**，
        #   并会取消这一次输入的参数值，这对使用习惯有很大的影响。现在需要取消触发框选按钮的作用。」
        #   根因：Qt 里 QPushButton 放进 QDialog 后 **autoDefault 默认是 True**
        #   ⇒ 「谁有焦点，按回车就激活谁」⇒ 焦点停在「框选」上时按回车 = 点了「框选」✗
        #   （改前探针实测：pushButton / btn_use_upstream / btn_roi_toggle /
        #     btn_run / btn_cont / btn_ok **六个按钮全是 autoDefault=True**）
        #   改法：**所有按钮一律关掉 autoDefault，并且不设任何默认按钮** ⇒
        #   回车不会被任何按钮截走，微调框里的值正常提交（interpretText → valueChanged 夹回范围）。
        #   ★ 故意**不**把「确定」设成默认按钮：那样回车 = 连续执行 + 关窗，是新的"手滑"风险。
        for _btn_name in ("btn_select", "btn_use_upstream", "btn_roi_toggle",
                          "btn_pick_points", "btn_run", "btn_cont", "btn_ok"):
            _btn = getattr(self, _btn_name, None)
            if _btn is None:
                continue
            try:
                _btn.setAutoDefault(False)
                _btn.setDefault(False)
            except AttributeError:
                # 不是 QPushButton（例如 QToolButton）就没有这两个接口，跳过即可
                continue


        # 获取运行参数中的控件
        self.spin_canny_low = self.ui.findChild(QSpinBox, "spin_canny_low")
        self.spin_canny_high = self.ui.findChild(QSpinBox, "spin_canny_high")
        self.spin_hough_threshold = self.ui.findChild(QSpinBox, "spin_hough_threshold")
        self.spin_min_line_length = self.ui.findChild(QSpinBox, "spin_min_line_length")
        self.spin_max_line_gap = self.ui.findChild(QSpinBox, "spin_max_line_gap")

        # ★ 参数校验（批次4 目标4 轮2）：窗口层要"把纠正后的值写回控件"，
        #   所以先把"参数名 → 控件"登记起来（子类 CircleParamsDialog / GenericProcessDialog
        #   会把各自的控件追加进来）。
        self._validate_widgets = {
            "canny_low": self.spin_canny_low,
            "canny_high": self.spin_canny_high,
            "hough_threshold": self.spin_hough_threshold,
            "min_line_length": self.spin_min_line_length,
            "max_line_gap": self.spin_max_line_gap,
        }


        # 获取显示结果中的 label 控件
        self.label_result_count = self.ui.findChild(QLabel, "label_7")
        if self.label_result_count:
            self.label_result_count.setText("0")  # 初始化置0


        # 加载节点已有的参数
        # "ROI创建"默认选"继承上游"（用户 2026.10.5 要求：新节点默认继承上游的处理区域，
        # 想自己画框的点一下"绘制"即可，两档都还在）
        self.roi_inherit.setChecked(True)
        # ★ 数值输入的"软范围"（用户 2026.10.7 要求）：先把所有数值控件改成
        #   "越界值可以先打进去、提交时才夹回上下限"，再加载参数
        #   （放在 _load_params() 之前：老方案文件里带着越界值时，加载那一刻就会夹回来）。
        self._soft_range_all()
        self._load_params() # 设置 XYWH 的默认值
        self._update_shape_layout(self.shape_combo.currentText()) # 强制执行一次 UI 布局对齐

        # 强制默认显示“基本参数”选项卡
        self.ui.tabWidget.setCurrentIndex(0)

        # ★ 参数校验提示行（批次4 目标4 轮2）：.ui 里摆在"运行参数"页最上面、默认隐藏；
        #   找不到就自己补一行（"控件真源只有运行时那一套"）。**默认隐藏**很关键 ——
        #   QLabel 的 sizeHint 是按整行文字宽度算的，常显的长提示会把窗口顶宽（变更第 15 条那个坑）。
        self.validate_hint = self.ui.findChild(QLabel, "validate_hint")
        if self.validate_hint is None:
            self.validate_hint = self._build_validate_hint()
        if self.validate_hint is not None:
            self.validate_hint.setWordWrap(True)
            # 限宽 + 最小宽度一起用：上限防"顶宽窗口"（变更第 15 条那个坑），
            # 下限防"被挤成一列字"（GenericProcessDialog 那类窗口里没有控件撑着列宽时，
            # 光有 wordWrap 的 QLabel 会被压到最窄、变成"一列一个字"）。
            # 下限取 200 是量出来的：240 会把对话框宽度从 274 顶到 312，200 则**宽度不变**。
            self.validate_hint.setMinimumWidth(200)
            self.validate_hint.setMaximumWidth(300)
            # ★ 竖直方向"只占自己那一行、不分食多余空间"（用户 2026.10.7 实测要求）：
            #   直线窗口那一列是 5 行参数、没有间隔项，多出来的高度由各行**平分**；
            #   提示行若用默认策略（可伸展）就会被当成第 6 个"平分者"，
            #   把原本的布局撑变形（截图里：提示在上、参数被挤到下面、中间空一大块）。
            #   用 Maximum 策略 + 把它放在那一列的**最后**，参数行就保持原样，提示贴在它们下面。
            self.validate_hint.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        # ★ 第 6 次修改（用户 2026.12.4）：基本参数页「框选」下方新增的提示标签
        self.hint_basic = self.ui.findChild(QLabel, "hint_basic")
        if self.hint_basic is not None:
            self.hint_basic.setWordWrap(True)
            self.hint_basic.setVisible(False)
            # ★ 第 7 次修改（用户 2026.12.4 报「提示跑到 GroupBox 外面」）：
            #   根因（实测）= hint_basic 在 .ui 里是「基本参数」页的**顶层子控件**，与
            #   「图像输入 / ROI区域」两个 GroupBox 平级 ⇒ 于是显示在 ROI区域 外面下方 ✗
            #   修法（两段）：
            #     ① `.ui` 里把 hint_basic 改成 **groupBox_2 的子控件**（祖先链含 groupBox_2）；
            #     ② 这里把它**插进 roi_group_layout 的 index=3**（顺序 = rows(0) /
            #        buttons(1) / params(2) / **hint(3)** / 底部弹簧）
            #   ★ 第 8 次修改（用户 2026.12.4）：「提示放到 XYWH **下方**」
            #     —— 原来插在 index=2（XYWH 之前）⇒ 提示一出现就把 XYWH **往下挤**，
            #     参数位置跟着变 ✗ ⇒ 改到 XYWH **之后**：提示只会**往下长**，
            #     X/Y/W/H 的 y 坐标**完全不动** ✓
            #   ★ 只用 insertWidget（同一父控件内换布局层），**不做跨控件 reparent**
            #     —— 运行时 reparent 会引发 0xC0000409 析构崩溃（本项目实测过）。
            if self.roi_group_box is not None and self.roi_group_box.layout() is not None:
                self.roi_group_box.layout().insertWidget(3, self.hint_basic)
        # ★★ 第 12 次修改（2026.12.4）：ROI 参数区换成**单一 QGridLayout**（.ui 里 `gridLayout_roi`）。
        #   ★ 为什么必须换布局：原来是**两个独立的 QHBoxLayout**（第 1 行 X/Y、第 2 行 W/H），
        #     两行列宽**互不相干** ⇒ 一行里"标签宽度差 1px"就会让另一行的框错位；
        #     而且每行各自带 stretch ⇒ 窗口一变宽，两行按各自比例拉伸 ⇒ 错位更明显 ✗
        #   ⇒ 换成**一个 2×4 网格**：列宽由两行共享 ⇒ X 与 W 天然同列、Y 与 H 天然同列 ✓
        #     （列 4 是起吸宽作用的 spacer，见 .ui 里的 `roi_grid_spacer`）
        self._roi_grid = self.ui.findChild(QGridLayout, "gridLayout_roi")
        # ★★ 第 12 次修改（2026.12.4）：布局固化改成**DPI 无关**的一套实现。
        #   ★ 删掉的旧做法（前 9~11 轮，全部已证伪，见日志「清理清单」）：
        #     · 标签 `setFixedSize(17, h)` / 微调框 `setFixedSize(87, 28)`——**写死像素**；
        #       用户真机是 **125% 缩放**（DPI=120），字体与控件放大 25% ⇒ 写死的值装不下 ✗
        #     · 微调框 `QSizePolicy.Ignored`——该策略允许压到 0 宽 ⇒ 圆形状下 R 的框被压没 ✗
        #     · 两个独立 QHBoxLayout——两行列宽互不相干 ⇒ 天然会错位 ✗
        #   ⇒ 现在只保留一套 `_apply_roi_layout()`：尺寸由 `sizeHint()` / 字体度量派生、
        #     对齐靠**网格的列**（两行共享）、空余宽度全吃在第 4 列 spacer。
        self._apply_roi_layout()
        self._show_validate_hint(None, None)          # 初始隐藏
        # ★ 微调框挪到紧挨标签（用户 2026.10.7 要求）；通用窗口在生成动态行之后会再调一次
        self._tighten_param_rows()

        # 窗口弹出时，主动读取主窗口最后一次检测的数据，用于"显示结果"中的数值的显示
        if self.main_window and hasattr(self.main_window, 'last_detected_data'):
            self.update_result_count(self.main_window.last_detected_data)


    # ------------------------------------------------------------------
    # 图像源（数据流引擎的输入绑定）
    # ------------------------------------------------------------------
    def _candidate_sources(self):
        """
        列出可以当图像源的上游方框：直接或间接连到当前节点的所有方框。
        返回顺序是先直接上游、再往上一层，最可能用到的一般排在最前面。
        """
        if self.node is None or self.main_window is None:
            return []
        edges = getattr(self.main_window, 'flow_edges', None) or []

        # 先把连线整理成 {下游节点: [上游节点, ...]}
        parents = {}
        for edge in edges:
            parents.setdefault(edge.end_node, []).append(edge.start_node)

        candidates = []
        seen = {self.node}
        queue = list(parents.get(self.node, []))
        while queue:
            upstream = queue.pop(0)
            if upstream in seen:
                # 已经找过了（也顺便挡住了连线成环时的无限循环）
                continue
            seen.add(upstream)
            candidates.append(upstream)
            queue.extend(parents.get(upstream, []))
        return candidates

    def _populate_input_source(self):
        """
        填"图像源"下拉框：
            第 1 项：自动（沿连线继承上游的图像输出）—— 数据流引擎的默认行为
            第 2 项：全局图像源（原图）        —— 想让这个模块只看原图就选它，
                                                以前"每个节点都从原图算"的独立模式靠它实现
            后面：  每一个上游节点的图像输出   —— 多上游时手动指定用谁的图
        最后按节点上已经保存的绑定，把下拉框选中项恢复回来。
        """
        if not self.input_source:
            return
        self.input_source.clear()
        self.input_source.addItem("自动（继承上游图像）", AUTO_SOURCE)
        self.input_source.addItem("全局图像源（原图）", SOURCE_KEY)
        for upstream in self._candidate_sources():
            self.input_source.addItem("节点：{0}".format(upstream.name), upstream)

        # 找回原来选中的那一项：
        # 不直接用 Qt 的 findData()，因为它比对的是 QVariant，装 Python 对象时不可靠；
        # 这里自己遍历：字符串按值比，节点对象按身份（is）比。
        binding = getattr(self.node, 'input_source', None) if self.node is not None else None
        index = 0
        if binding is not None:
            for i in range(self.input_source.count()):
                data = self.input_source.itemData(i)
                if data is binding or (isinstance(data, str) and data == binding):
                    index = i
                    break
        # 没绑过（None）或者绑定的节点已经不在了，就回到第 0 项"自动"
        self.input_source.setCurrentIndex(index)

    def _on_input_source_changed(self, _index):
        """下拉框一改就写回节点（这个绑定不是"运行参数"，不跟图片走）"""
        self._save_input_source()

    def _save_input_source(self):
        """把下拉框当前的图像源绑定写到节点上"""
        if self.node is None or not self.input_source:
            return
        # ★ M2 第 2 次修改：多输入节点的这个下拉只用来**只读展示**输入1，不写绑定
        #   （每路来源由连线顺序决定，见 core/flow_engine.py::_resolve_inputs）
        if self._multi_input_spec() is not None:
            return
        binding = self.input_source.currentData()
        if isinstance(binding, str) and binding == AUTO_SOURCE:
            # 自动：清掉绑定，引擎会沿连线去找上游
            self.node.input_source = None
        else:
            self.node.input_source = binding

    def _load_params(self):
        """从 node.params 加载参数到 UI 控件，并使用当前图像尺寸作为默认值"""
        if self.node:
            params = self.node.params
            # 设置 XY 的默认值为 0
            self.spin_roi_x.setValue(params.get("roi_x", 0))
            self.spin_roi_y.setValue(params.get("roi_y", 0))

            # 设定 ROI 宽高的默认值：**优先取"这个节点实际会收到的图"的尺寸**——
            # 也就是沿它声明的"图像源"往上追到的起点那张图（图片源指定的文件 / 主窗口当前图）。
            # 老实现只看主窗口当前图，于是"图像源绑到图片源"的下游节点，
            # ROI 默认尺寸与上游那张图对不上（用户实测反馈：读不到上游图像源的整图大小）。
            default_w = 640
            default_h = 480

            if self.main_window:
                # ★ 2b（2026.12.4）：改用「逐级求值」的输入图 —— 裁剪 / 缩放 / 旋转会改图像
                #   尺寸，老 `_node_input_frame()` 追到起点就停，会让下游的 ROI 默认宽高
                #   与真实输入图对不上（用户实测报的"裁剪/缩放后 ROI 坐标错位"）。
                input_frame = _node_preview_frame(self.main_window, self.node)
                if input_frame is not None:
                    h, w = input_frame.shape[:2]
                    default_w, default_h = w, h

                # 当前打开的是摄像头或视频流
                elif self.main_window.cap is not None and self.main_window.cap.isOpened():
                    # 获取视频流的真实宽高
                    stream_w = self.main_window.cap.get(cv2.CAP_PROP_FRAME_WIDTH)
                    stream_h = self.main_window.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
                    # 只有正确读到了宽高才覆盖默认值
                    if stream_w > 0 and stream_h > 0:
                        default_w, default_h = int(stream_w), int(stream_h)

            # 加载复选框状态 (如果节点没保存过，默认设为 False 即显示黄框)
            if self.cb_hide_roi:
                self.cb_hide_roi.setChecked(params.get("hide_roi", False))

            # 将默认值写入 UI (如果 node.params 里没有存过数据，就会使用计算出的 default_w/h)
            self.spin_roi_w.setValue(params.get("roi_w", default_w))
            self.spin_roi_h.setValue(params.get("roi_h", default_h))

            # 读取并恢复保存的形状
            saved_shape = params.get("roi_shape", "矩形")
            self.shape_combo.setCurrentText(saved_shape)

            # ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：ROI 语义重构
            #   「继承」= 全图（不再复制上游的框）；「绘制」= 自己框，且**自动带上游 ROI 初值**。
            if params.get("roi_inherit", True):
                # 老方案里存过 roi_inherit=True（旧语义=复制上游框）⇒ 迁移成「绘制 + 上游初值」
                # ★ 第 4 次修改：_upstream_roi_box() 现在返回 (box, 来源节点名) 两元组
                legacy, _legacy_src = self._upstream_roi_box()
                if legacy is not None:
                    self._fill_roi_spins(legacy)
                    self.roi_draw.setChecked(True)
                    self._legacy_inherit_migrated = True
                else:
                    self.roi_inherit.setChecked(True)
            else:
                self.roi_draw.setChecked(True)
                # 新节点（从没存过 ROI 坐标）⇒ 用上游 ROI 当初值；没有就保持整图默认
                if not any(k in params for k in ("roi_x", "roi_y", "roi_w", "roi_h")):
                    upstream_box = self._upstream_roi_box()
                    if upstream_box is not None:
                        self._fill_roi_spins(upstream_box)

            # ★ 第 16 次修改：ROI 阈值按**输入图尺寸**设（静默夹紧，无提示）
            self._apply_roi_soft_limits(default_w, default_h)

            # ★ 批次7 目标1-M1a 第 3 次修改：「继承自」（roi_source）已废弃
            #   —— 继承已 = 全图，两档（ROI 框 / 结果外接框）没有意义，控件也不再显示。

            # 加载运行参数到界面
            self.spin_canny_low.setValue(params.get("canny_low", 50))
            self.spin_canny_high.setValue(params.get("canny_high", 150))
            self.spin_hough_threshold.setValue(params.get("hough_threshold", 100))
            self.spin_min_line_length.setValue(params.get("min_line_length", 100))
            self.spin_max_line_gap.setValue(params.get("max_line_gap", 10))


    # ------------------------------------------------------------------
    # 数值输入的"软范围"（用户 2026.10.7 要求）
    #
    # 用户原话的诉求：现在范围是 1~10 时输入 11 直接"打不进去、只留一个 1"；
    # 想要的是"**可以先打完越界值，回车 / 点别处（和现在确定数字的方式一样）时自动变成上限或下限**"。
    #
    # 为什么不能只靠 `setKeyboardTracking(False)`（实测过）：
    #   QSpinBox 的 validator 对越界文本直接返回 **Invalid**（范围 1~10 时 `validate("11")` 就是 Invalid），
    #   关不关 keyboardTracking 都一样 ⇒ 第二个字符会被吃掉。
    # 做法（三步）：
    #   ① 把控件**自身的范围放宽**（validator 放行，用户想打多少打多少）；
    #   ② 关掉 `keyboardTracking`（打字过程中不改 value、不发 valueChanged，不会边打边跳）；
    #   ③ 在 `valueChanged`（只在**提交**时来：回车 / 失焦 / 点箭头 / interpretText）里夹回真范围。
    # 真范围存在控件自己的动态属性 `_soft_min` / `_soft_max` 上，任何窗口都能复用这一套。
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # ★ 批次7 目标1-M1a 第 3 次修改：ROI 语义重构的配套方法
    #   「继承」= 全图；「绘制」自动带上游初值；「沿用上游」按钮一键复制上游框。
    # ------------------------------------------------------------------
    def _upstream_roi_box(self):
        """取「上游节点」的 ROI 框 (x, y, w, h) 和来源节点名；拿不到返回 (None, None)。

        ★ 第 4 次修改（用户 2026.12.4 拍板）：原来**只看紧邻的上一个节点** ⇒ 那一个要是
          「继承」（= 全图，没框）就拿不到东西，可用户想复用的往往是**上一次真正框过的那块**。
          改成：**沿上游链往上找第一个「绘制」且有有效框的祖先节点**。

        ★ 两条约束（否则会拿到坐标系对不上的框）：
          1. 遇到**改尺寸**的节点（裁剪 / 缩放或旋转且「ROI 处理方式=裁出」）就**停** ——
             它之后的框是按另一套尺寸坐标算的，挪到当前图上没意义；
          2. 静态读取（只读 node.params），不依赖引擎那一轮的 roi_info。
        """
        if self.node is None or self.main_window is None:
            return None, None
        try:
            candidates = self._candidate_sources()
        except Exception:
            candidates = []
        # 优先用「图像源」绑定指定的那个上游排在最前（和引擎取图一致）
        bound = getattr(self.node, "input_source", None)
        if isinstance(bound, (tuple, list)) and bound and bound[0] == "uid":
            for cand in candidates:
                if getattr(cand, "_undo_uid", None) == bound[1]:
                    candidates = [cand] + [c for c in candidates if c is not cand]
                    break
        for cand in candidates:
            if self._node_changes_size(cand):
                # 改尺寸的节点之后，坐标系已经不是当前图的了 ⇒ 到此为止
                break
            params = getattr(cand, "params", None) or {}
            # 它自己是「继承」⇒ 没框，继续往上一层找
            if params.get("roi_inherit", True):
                continue
            try:
                x = int(params.get("roi_x", 0) or 0)
                y = int(params.get("roi_y", 0) or 0)
                w = int(params.get("roi_w", 0) or 0)
                h = int(params.get("roi_h", 0) or 0)
            except (TypeError, ValueError):
                continue
            if w <= 0 or h <= 0:
                continue
            self._last_upstream_shape = params.get("roi_shape") or "矩形"
            return (x, y, w, h), getattr(cand, "name", "")
        return None, None

    @staticmethod
    def _node_changes_size(node):
        """这个节点会不会改变图像尺寸（裁剪，或缩放/旋转选了「裁出」）。"""
        from core.NodeRegistry import get_spec
        spec = get_spec(getattr(node, "name", ""))
        ui_cap = (getattr(spec, "ui", None) or {}) if spec is not None else {}
        if ui_cap.get("roi") == "draw_sync":
            return True
        params = getattr(node, "params", None) or {}
        for key in ("zoom_roi_mode", "rot_roi_mode"):
            if str(params.get(key, "")).startswith("裁出"):
                return True
        return False

    def _fill_roi_spins(self, box):
        """把 (x, y, w, h) 填进四个计数框（只在控件存在时填）。

        ★★ 第 12 次修改（2026.12.4，用户口径「可能是在传数据时导致的布局错位」）：
          这里原来直接 `setValue` ⇒ 每个框都会发 `valueChanged` ⇒ 被
          `_clamp_soft_range` 接住、可能**再 setValue 一次**（夹回真范围）
          ⇒ 于是"填一次值"会引发**两次**数值提交 + 布局重算
          ⇒ 框的位置在"刚创建 / 连线后 / 沿用上游后"三态之间漂移 ✗
          （用户实测：**不框选、只用原图 ROI 尺寸也会错位** —— 与"框"无关，就是填值引起的 ✓）
          ⇒ 修法：**填值期间 `blockSignals(True)`**（try/finally 保证复位），
            填完**只统一走一次** `_apply_roi_layout()`。
        """
        x, y, w, h = box
        pairs = ((getattr(self, "spin_roi_x", None), x),
                 (getattr(self, "spin_roi_y", None), y),
                 (getattr(self, "spin_roi_w", None), w),
                 (getattr(self, "spin_roi_h", None), h))
        _blocked = []
        try:
            for widget, _v in pairs:
                if widget is not None:
                    widget.blockSignals(True)
                    _blocked.append(widget)
            for widget, value in pairs:
                if widget is not None:
                    widget.setValue(int(value))
        finally:
            for widget in _blocked:
                widget.blockSignals(False)
        if getattr(self, "shape_combo", None) is not None:
            self._update_shape_layout(self.shape_combo.currentText())
        self._apply_roi_layout()

    def on_use_upstream(self):
        """「沿用上游」按钮：把**上游链上最近一块真正框过的 ROI** 复制到四个计数框，并切到「绘制」。

        ★ 第 4 次修改：提示语**改用 `_show_info_hint()`** —— 原来把一句话塞给
          `_show_validate_hint(corrections, errors)` 的 `corrections`（那是 list！），
          于是 `"；".join("上游没有…")` **把这个字符串逐字拼**，界面上显示成
          「上；游；没；有；可；沿；用…」（用户实机截图报的 bug）。
        """
        box, src = self._upstream_roi_box()
        if box is None:
            self._show_info_hint("上游链上没有可沿用的 ROI 框（都是「继承」或没框）")
            return
        self._show_info_hint(None)
        # 切到「绘制」再填值：顺序反了会被 _update_roi_params_visibility 覆盖
        if getattr(self, "roi_draw", None) is not None:
            self.roi_draw.setChecked(True)
        # ★ 第 6 次修改（用户拍板）：沿用上游时**形状也一起强制同步**（不做矩形↔圆换算）。
        #   ★ 必须先设形状、再填数值 —— 形状切换会重建/隐藏第 4 个框，顺序反了会填进隐藏的框。
        shape = getattr(self, "_last_upstream_shape", None)
        if shape and getattr(self, "shape_combo", None) is not None:
            self.shape_combo.setCurrentText(shape)
        self._fill_roi_spins(box)
        # ★ 第 6 次修改：提示里带**形状**（用户要求沿用上游时形状也一起同步）
        # ★ 第 8 次修改（用户 2026.12.4）：「ROI 为圆时黄字显示有 4 个参数，不应该 3 个吗
        #   （X,Y,R）」⇒ 按形状拼文案：圆只列 3 个、矩形列 4 个 ✓
        shape_txt = shape or "矩形"
        if shape_txt == "圆":
            self._show_info_hint("已沿用「%s」的 ROI（圆）：(%d, %d, %d)"
                                 % (src or "上游节点", box[0], box[1], box[2]))
        else:
            self._show_info_hint("已沿用「%s」的 ROI（矩形）：(%d, %d, %d, %d)"
                                 % (src or "上游节点",
                                    box[0], box[1], box[2], box[3]))

    def _show_info_hint(self, text):
        """在参数校验提示行里显示一句**普通提示**（黄字），传 None 表示清掉。

        ★ 与 `_show_validate_hint(corrections, errors)` 的区别：那个收 list、内部会
          `"；".join(...)`；这个收**一整句字符串**，直接 setText —— 用于「沿用上游」
          这类操作反馈，避免"字符串被逐字 join"的 bug。
        """
        # ★ 第 6 次修改（用户 2026.12.4）：信息提示改到「基本参数」页「框选」下方
        #   （hint_basic）；运行参数页那份 validate_hint 不再显示信息提示。
        label = getattr(self, "hint_basic", None) or getattr(self, "validate_hint", None)
        if label is None:
            return
        if not text:
            label.clear()
            label.setVisible(False)
            if hasattr(self, "_pin_roi_layout"):
                self._pin_roi_layout()
            return
        label.setText(str(text))
        label.setStyleSheet("color: #8a6d00;")
        label.setVisible(True)
        # ★ 第 10 次修改：提示显隐会改 sizeHint ⇒ 可能引发重排 ⇒ 显完再固化一次
        if hasattr(self, "_pin_roi_layout"):
            self._pin_roi_layout()

    def showEvent(self, event):
        """★ 修「点绘制后窗口变宽」（批次7 目标1-M1a 第 3 次修改）。

        ★ 第一版把宽度 setFixedWidth 锁死 ⇒ **反而把窗口撑宽**（实测「取反」窗口从 260 顶到 327，
          多个通用窗口宽度也不一致了 ⇒ 被 dsh_roi_default_check 的宽度判据抓到）。
        ⇒ 改成"**不锁窗口、只让 ROI 参数区不再撑宽窗口**"：给它和子控件 `setMinimumWidth(0)`
          + `Ignored` 水平策略（见 _loosen_roi_params_width）。窗口宽度回到由内容自然决定。
        """
        super().showEvent(event)
        # ★ 第 8 次修改（2026.12.4）：**合并两个 showEvent** —— 本类原来有**两个**
        #   `def showEvent`（一个在 ROI 能力那段之前、一个在其后），**后者把前者整个覆盖**
        #   ⇒ 前一个里的 `_loosen_roi_params_width()` / retainSizeWhenHidden /
        #   高度预留**全都没生效过** ✗（诊断实证：`_hint_height_reserved` 一直是 None）
        #   ⇒ 现在合并成这一个，顺序 = 能力声明 → 不顶宽 → 保留占位 → 预留提示高度。
        try:
            self._apply_roi_caps()
        except Exception as exc:
            # ★ 别静默吞（教训：except 吞 NameError 会伪装成"没生效"）
            import sys as _sys
            _sys.stderr.write("showEvent._apply_roi_caps 失败: %r\n" % (exc,))
        # ★ 批次7 目标1-M2：多输入节点把「图像源」下拉换成两行只读 + 交换按钮（幂等）
        try:
            self._install_multi_input_row()
        except Exception as exc:
            import sys as _sys2
            _sys2.stderr.write("showEvent._install_multi_input_row 失败: %r\n" % (exc,))
        self._loosen_roi_params_width()
        # ★ M1a 第 5 次修改（2026.12.4）：被隐藏时**保留占位尺寸**，
        #   否则「继承 / 绘制」两态的最小宽高不同 ⇒ 窗口尺寸跳变。
        for _nm in ("roi_params_widget", "roi_buttons_widget"):
            _w = self.ui.findChild(QWidget, _nm)
            if _w is not None:
                _sp = _w.sizePolicy()
                _sp.setRetainSizeWhenHidden(True)
                _w.setSizePolicy(_sp)
        # ★ 第 8 次修改（用户 2026.12.4）：提示行挪到 XYWH **下方**之后，提示一出现
        #   仍会把窗口**拉长**。用户原话：「如果位置太长导致窗口会被拉长的话，可以把
        #   窗口的初始大小设置长一点，这样出现文字时就不会导致窗口变形」
        #   ⇒ 打开时**一次性**把高度预留出「提示两行字」的位置。
        #   ★ 不用 setFixedHeight 硬锁（历轮锁尺寸都被带偏过：撑宽 / 高度漂移）。
        #   ★★ **不要用 QTimer.singleShot(0, ...) 来实现**：实测无头下那次 0ms 回调
        #     **根本没被触发**（诊断：showEvent 走到了、`_reserve_hint_height` 一次没调）
        #     ⇒ 直接在这里按 `sizeHint()` 算目标高度，**不依赖定时器** ✓
        if not getattr(self, "_hint_height_reserved", False):
            self._hint_height_reserved = True
            if (getattr(self, "hint_basic", None) is not None
                    and self._roi_cap() != "none"):     # ★ M1b：ROI 整块不显示时不预留
                _need = self.sizeHint().height() + 36    # 提示两行（10pt 字 + 行距）
                if self.height() < _need:
                    self.resize(self.width(), _need)
        # ★ 第 10 次修改（2026.12.4）：**「连线后再打开窗口」走的就是这个入口** ——
        #   用户报此时 X/Y 框会错位。上面 `_apply_roi_caps` / `_loosen_roi_params_width`
        #   都会重设 sizePolicy ⇒ 前面 `__init__` 里那次固化被抹掉 ✗
        #   ⇒ 在这里（所有重排动作之后）再固化一次，宽高都已 setFixedSize ⇒ 不会再动 ✓
        if hasattr(self, "_pin_roi_layout"):
            self._pin_roi_layout()
        # ★ 批次7 目标1-M1b 第 2 次修改：show 之后布局才定稿 ⇒ **这时才知道竖向滚动条在不在**，
        #   把竖向条吃掉的那 14px 补进"滚动区最小宽"（否则右侧微调框会被裁掉几像素，
        #   `dsh_dlg_width_check` 会抓到：内容 228 > 视口 214）。
        #   ★ 不用 QTimer.singleShot —— 见上面第 8 次修改的教训（无头下 0ms 回调不触发）。
        try:
            self._sync_scroll_min_width()
        except Exception as exc:
            sys.stderr.write("showEvent._sync_scroll_min_width 失败: %r\n" % (exc,))
        # ★ 2026.12.13 用户问题④：显示结果页标签显式可见（防"一打开就空白"）
        try:
            _ensure_display_labels_visible(self)
        except Exception as exc:
            sys.stderr.write("showEvent._ensure_display_labels_visible 失败: %r\n" % (exc,))

    def _reserve_hint_height(self):
        """★ 第 8 次修改：一次性把窗口高度**预留**出「提示行两行字」的位置（幂等）。

        ★ 现在由 `showEvent` 直接算（不依赖定时器）；这个方法留作**外部手动补偿**用
          （例如主窗口加载完图、调过 `refresh_size()` 之后想再对齐一次）。
        """
        if getattr(self, "_hint_height_reserved", False):
            return
        if getattr(self, "hint_basic", None) is None:
            return
        if self.height() <= 0:
            return
        _need = self.sizeHint().height() + 36
        if self.height() < _need:
            self.resize(self.width(), _need)
        self._hint_height_reserved = True

    def _loosen_roi_params_width(self):
        """★ 第 12 次修改（2026.12.4）：**只保留「隐藏时保留占位」这一件事**（幂等）。

        ★ 这里删掉了前几轮的两套错误做法（见日志「清理清单」）：
          · `QSizePolicy.Ignored`（给 roi_rows_widget / roi_buttons_widget 及其子控件）——
            该策略允许把控件**压到 0 宽**，实测圆形状下 R 的数值框被压成 0×28、界面上看不见 ✗
          · 给 spin 设 `setMinimumWidth(max(60, sizeHint))` + 固定策略 —— **60 是写死像素** ✗
        ⇒ 现在**只做 retainSizeWhenHidden**：让「继承 / 绘制」两态的最小宽高一致
          （否则整块隐藏后窗口会缩、切换时尺寸跳变）。
          宽度是否顶宽由 `_apply_roi_layout()` 里"把 spin 宽度上限压到 sizeHint"来控制 ✓
        """
        for _nm in ("roi_params_widget", "roi_buttons_widget", "roi_rows_widget"):
            _w = self.ui.findChild(QWidget, _nm)
            if _w is not None:
                _sp = _w.sizePolicy()
                _sp.setRetainSizeWhenHidden(True)
                _w.setSizePolicy(_sp)
    def _apply_soft_range(self, widget):
        """把一个数值控件改成"软范围"（幂等：同一个控件只装一次）"""
        if not isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            return widget
        if widget.property("_soft_ready"):
            return widget
        low, high = widget.minimum(), widget.maximum()
        # ★ 放宽之前先记下它"刚好装得下真范围"的宽度，放宽后**锁回这个宽度 + 12px**：
        #   范围一放宽，位数就变多（-309 比 31 宽、"220.00" 比 "20.00" 宽），
        #   控件会把整行、整窗顶宽（实测"滤波"窗口从 321px 涨到 341px，被门禁 `dsh_roi_default_check` 抓到）；
        #   锁宽度之后框里照样能打完超范围的值（QLineEdit 会自动横向滚动）。
        #   **+12px** 是用户 2026.10.7 要求的"微调框长一点点"：原来刚好贴着箭头、三位的值看着挤。
        width = widget.sizeHint().width() + 12
        span = max(abs(low), abs(high), 1)
        if isinstance(widget, QDoubleSpinBox):
            widget.setRange(float(low) - span * 10.0, float(high) + span * 10.0)
        else:
            widget.setRange(int(low) - span * 10, int(high) + span * 10)
        widget.setFixedWidth(width)
        widget.setProperty("_soft_min", low)
        widget.setProperty("_soft_max", high)
        widget.setKeyboardTracking(False)
        widget.valueChanged.connect(lambda value, box=widget: self._clamp_soft_range(box, value))
        widget.setProperty("_soft_ready", True)
        return widget

    def _clamp_soft_range(self, widget, value):
        """提交时把值夹回真范围（打字过程中不会走到这里 —— keyboardTracking 已关）"""
        low = widget.property("_soft_min")
        high = widget.property("_soft_max")
        if low is None or high is None:
            return
        if value < low or value > high:
            # ★ 第 12 次修改：夹回去时**屏蔽信号** —— 否则会再发一次 valueChanged，
            #   让"填值 / 提交"引发二次布局重算（实测会把 ROI 参数框顶偏）。
            widget.blockSignals(True)
            try:
                widget.setValue(max(low, min(high, value)))
            finally:
                widget.blockSignals(False)

    def _soft_range_all(self):
        """把窗口里**所有**数值控件都改成软范围（.ui 里的 + 运行时动态生成的，都会被子类再调一次）"""
        for cls in (QSpinBox, QDoubleSpinBox):
            for widget in self.ui.findChildren(cls):
                self._apply_soft_range(widget)

    # ------------------------------------------------------------------
    # ★ 第 16 次修改（用户 2026.12.4）：ROI 参数的**阈值**
    #
    # 用户原话：「ROI参数的设置没有阈值，需要添加一个阈值，(X,Y)最小为(0,0)，负数时
    #   自动纠正为0。0。(W,H)最大为图片的尺寸，大于时自动纠正为最大值，同时还需要
    #   保证不为负值。调整后不需要使用黄字提醒或者其他提醒。」
    #   ⇒ 做法：把 X/Y 的软范围夹成 [0, 图宽-1]，W/H 夹成 [0, 图宽/高]，
    #     **静默夹紧**（复用 `_clamp_soft_range`，不加任何提示文字）。
    #   ★ 只动 ROI 这 4 个控件，不碰其它参数的软范围机制（那是全局的）。
    #   ★ 尺寸来源 = 本节点**输入图**（2b 的逐级求值，注释见 `_load_params`）。
    # ------------------------------------------------------------------
    def _apply_roi_soft_limits(self, img_w=None, img_h=None):
        """按「本节点输入图的尺寸」设置 ROI 四个参数的阈值（静默，无提示）。

        · X / Y：最小 0（负数自动纠正为 0）、最大 图宽-1 / 图高-1
        · W / H：最小 0（**0 仍表示"到边缘"，这是既有语义**）、最大 图宽 / 图高
        · 圆的第三个框是半径 R ⇒ 上限取 max(图宽, 图高)
        """
        try:
            iw, ih = int(img_w), int(img_h)
        except (TypeError, ValueError):
            return
        if iw <= 0 or ih <= 0:
            return
        # 记下来：换形状时（R 的上限不同）要重算一次
        self._roi_img_size = (iw, ih)
        try:
            shape_text = self.shape_combo.currentText()
        except Exception:
            shape_text = ""
        plan = (
            ("spin_roi_x", 0, max(0, iw - 1)),
            ("spin_roi_y", 0, max(0, ih - 1)),
            ("spin_roi_w", 0, max(iw, ih) if shape_text == "圆" else iw),
            ("spin_roi_h", 0, ih),
        )
        for name, low, high in plan:
            box = getattr(self, name, None)
            if box is None:
                continue
            if not box.property("_soft_ready"):
                # 还没装软范围就先装（幂等），保证下面写属性有效
                self._apply_soft_range(box)
            # ① 先把控件**自身的宽范围**放宽，保证能装下新的上下限
            #    （否则 setValue(上限) 会被 validator 截断）
            span = max(abs(high), 1) * 2
            try:
                hard_lo = min(int(box.minimum()), low - 1)
                hard_hi = max(int(box.maximum()), high + span)
                box.blockSignals(True)
                try:
                    box.setRange(hard_lo, hard_hi)
                finally:
                    box.blockSignals(False)
            except Exception as exc:
                sys.stderr.write("_apply_roi_soft_limits.setRange 失败: %r\n" % (exc,))
            # ② 真范围写进动态属性 ⇒ `_clamp_soft_range` 生效
            box.setProperty("_soft_min", low)
            box.setProperty("_soft_max", high)
            # ③ 当前值越界就**静默**夹回（用户要求：不需要任何提示）
            try:
                cur = int(box.value())
                fixed = max(low, min(high, cur))
                if fixed != cur:
                    box.blockSignals(True)
                    try:
                        box.setValue(fixed)
                    finally:
                        box.blockSignals(False)
            except Exception as exc:
                sys.stderr.write("_apply_roi_soft_limits.clamp 失败: %r\n" % (exc,))

    def _commit_number_edits(self):
        """
        把"已经打了字、但还没回车 / 还没失焦"的输入提交掉（顺带夹回上下限）。

        为什么要在读参数之前做：`value()` 读的是**已提交**的值。用户把 500 打进框里、
        没按回车就点"执行"，不先提交的话读到的还是旧值 —— 用户会以为白填了。
        """
        for cls in (QSpinBox, QDoubleSpinBox):
            for widget in self.ui.findChildren(cls):
                widget.interpretText()

    def _update_params(self):
        """从 UI 控件保存参数到 node.params"""
        self._commit_number_edits()   # ★ 先把"打了字还没回车"的输入提交掉（并夹回上下限）
        if self.node:
            # 将 XYWH 进度条的数值写到 params 里面
            self.node.params["roi_x"] = self.spin_roi_x.value()
            self.node.params["roi_y"] = self.spin_roi_y.value()
            self.node.params["roi_w"] = self.spin_roi_w.value()
            self.node.params["roi_h"] = self.spin_roi_h.value()

            # 保存当前选择的形状
            self.node.params["roi_shape"] = self.shape_combo.currentText()

            # 保存"ROI创建"的选择（继承 = 用上游结果的包围盒当 ROI，也就是"结果数据流"）
            self.node.params["roi_inherit"] = self.roi_inherit.isChecked()

            # ★ 批次7 目标1-M1b：不再写 roi_margin / roi_source（孤儿键，引擎早已不读）

            # 顺手把图像源绑定也存一次（正常情况下下拉框一变就已经存过了）
            self._save_input_source()

            # 保存运行参数
            self.node.params["canny_low"] = self.spin_canny_low.value()
            self.node.params["canny_high"] = self.spin_canny_high.value()
            self.node.params["hough_threshold"] = self.spin_hough_threshold.value()
            self.node.params["min_line_length"] = self.spin_min_line_length.value()
            self.node.params["max_line_gap"] = self.spin_max_line_gap.value()

            # 将复选框状态写入节点参数
            if self.cb_hide_roi:
                self.node.params["hide_roi"] = self.cb_hide_roi.isChecked()


    # ------------------------------------------------------------------
    # 参数校验（批次4 目标4 轮2）——窗口层这一遍
    #
    # 与引擎层（main.py::_execute_node）跑的是**同一张规则表**（ParamRules.run_validation），
    # 只是出口不同：这里把纠正了什么显示成一行提示、并把纠正后的值写回控件；
    # 纠正不了的**不拦用户**（照样让他执行，由引擎层跳过那个节点、把原因写进执行日志），
    # 这样窗口层与引擎层的语义完全一致，也不违反"执行路径绝不弹 QMessageBox"的铁律。
    # ------------------------------------------------------------------
    def _build_validate_hint(self):
        """`.ui` 里找不到 validate_hint 时，自己往"运行参数"页**参数行的下面**补一行"""
        hint = QLabel()
        hint.setWordWrap(True)
        hint.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        layout = getattr(self, "param_layout", None)
        if layout is None:
            layout = self.ui.findChild(QVBoxLayout, "verticalLayout_8")
        if layout is None:
            return hint                       # 布局都找不到：返回孤儿 label，显示不了也不许崩
        # 放到最后：通用窗口那一列末尾有个"弹簧"（addStretch），要插在它**之前**，
        # 这样提示贴在参数行下面，而不是被弹到分组框最底下。
        last = layout.itemAt(layout.count() - 1) if layout.count() else None
        if last is not None and last.spacerItem() is not None:
            layout.insertWidget(layout.count() - 1, hint)
        else:
            layout.addWidget(hint)
        return hint

    def _validate_widget_for(self, key):
        """这个参数在窗口里对应哪个控件（子类把新控件登记进 _validate_widgets 即可）"""
        return (getattr(self, "_validate_widgets", None) or {}).get(key)

    def _apply_fixed_to_widgets(self, fixed):
        """
        把被自动纠正的值写回控件。

        为什么必须写回：不写回的话用户会以为"我填的还是原值"，而引擎那边已经按纠正后的值跑了
        —— 这正是目标4 要消灭的那种"静默"。
        """
        for key, value in (fixed or {}).items():
            widget = self._validate_widget_for(key)
            if widget is None:
                continue
            try:
                if hasattr(widget, "setValue"):           # QSpinBox / QDoubleSpinBox
                    widget.setValue(value)
                elif hasattr(widget, "edit"):             # file / dir 那种复合控件
                    widget.edit.setText(str(value))
                elif hasattr(widget, "setCurrentText"):   # QComboBox
                    widget.setCurrentText(str(value))
                elif hasattr(widget, "setChecked"):       # QCheckBox
                    widget.setChecked(bool(value))
                elif hasattr(widget, "setText"):          # QLineEdit
                    widget.setText(str(value))
            except (TypeError, ValueError):
                continue

    # ------------------------------------------------------------------
    # "运行参数"页的布局护栏（用户 2026.10.7 要求）
    #
    # 两条要求：
    #   ① **提示行不许改变窗口大小**：参数下面有富余空间就直接显示（不出滚动条）；
    #      空间不够才出滚动条（用户举的例子：直线节点）——而"微调框右移、右边留富余"之后，
    #      滚动条也不会盖住微调框（滚动条占的是 QScrollArea 右侧的**保留位**，不是浮在控件上）；
    #   ② **微调框要紧挨着前面的文本**（原来标签在左、微调框被 stretch 推到最右，中间一大段空白）。
    # ------------------------------------------------------------------
    def _wrap_run_params_in_scroll(self):
        """
        把"运行参数"的分组框放进一个 `QScrollArea`（窗口大小从此不受提示行影响）。

        为什么用滚动区：`QScrollArea + setWidgetResizable(True)` 天然就是用户要的语义 ——
        内容按自己的需要长高；装得下就没有滚动条，装不下自动出现竖直滚动条，**窗口本身不变**。
        """
        group = self.ui.findChild(QGroupBox, "groupBox_3")
        if group is None or group.parentWidget() is None:
            return
        parent_layout = group.parentWidget().layout()
        if parent_layout is None:
            return
        scroll = QScrollArea()
        scroll.setObjectName("run_params_scroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 横向**永不出现**滚动条：用户要的是"竖直那一条"，而且横向滚动区会跟竖直滚动条打架 ——
        # 竖直条一出现（宽 14px），视口变窄，内容就被判成"宽了 14px"，于是又冒出一条横向条（实测）。
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # 宽度上"忽略滚动区自己的 sizeHint"：QScrollArea 的 sizeHint 会把滚动条的宽度也算进去，
        # 直接挂上去会把参数窗口从 274px 顶到 312px（实测）—— 用 Ignored 让宽度仍由原有内容决定。
        scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        parent_layout.removeWidget(group)
        scroll.setWidget(group)          # setWidget 会把分组框重新挂到滚动区里
        parent_layout.addWidget(scroll)
        self.run_params_scroll = scroll

    def _tighten_param_rows(self):
        """
        把"运行参数"页里每行的**微调框挪到紧挨标签**的位置（用户 2026.10.7 要求）。

        做法：① 每行末尾补一个弹簧，把控件推到左边；② 所有行的标签统一成"最宽标签"的宽度，
        这样各行的控件左边缘对齐（否则"方法：""核大小："长度不同，控件会参差不齐）。
        只处理"标签 + 数值微调框"这种两栏行：
          · 下拉框 / 文件 / 目录 / 文本输入框不动 —— 那些本来就是需要宽度的控件（路径框要能看全路径）；
          · 被 `_hide_line_rows()` 显式藏起来的行也不动（`isHidden()` 判据，与父窗口是否已 show 无关）；
          · ★ "进度条 + 微调框"行（`slider_int`，目标5-M2）**参与标签对齐**，但**不补弹簧** ——
            进度条本来就要撑满右边；而且它在运行时会被"行联动"显隐，所以**不能**按 `isHidden()` 跳过
            （否则切到 RGB 时那一套阈值的滑块会跟别行对不齐）。
        """
        layout = getattr(self, "param_layout", None)
        if layout is None:
            layout = self.ui.findChild(QVBoxLayout, "verticalLayout_8")
        if layout is None:
            return
        rows = []
        max_label = 0
        for index in range(layout.count()):
            item = layout.itemAt(index)
            row = item.layout() if item is not None else None
            if row is None or row.count() < 2:
                continue
            label = row.itemAt(0).widget()
            widget = row.itemAt(1).widget()
            if not isinstance(label, QLabel):
                continue
            slider_row = bool(widget is not None and widget.property("_slider_row"))
            if not isinstance(widget, (QSpinBox, QDoubleSpinBox)) and not slider_row:
                continue
            if not slider_row and (label.isHidden() or widget.isHidden()):
                continue
            rows.append((row, label, slider_row))
            max_label = max(max_label, label.sizeHint().width())
        for row, label, slider_row in rows:
            label.setFixedWidth(max_label)
            row.setStretch(0, 0)
            if slider_row:
                # 进度条行：控件（进度条 + 微调框）撑满右边，不补弹簧
                row.setStretch(1, 1)
                continue
            row.setStretch(1, 0)
            row.addStretch(1)            # 富余宽度全留给右边（滚动条的保留位也在这里）
        # ★ 收口成"…参数行… → 提示行 → **唯一一根**弹簧"。
        #   为什么必须收口：父类这一次收编已经在末尾加过弹簧；而 GenericProcessDialog 是**动态追加**行、
        #   还会把提示行挪到末尾（`_hint_to_bottom()`）⇒ 那根弹簧会被留在中间，
        #   于是**两根弹簧分食富余空间**，提示行一出现参数行整体位移（实测 33px）。
        #   做法：先把已有的弹簧全部摘掉，再按"提示行 + 一根弹簧"的顺序放回去。
        hint = getattr(self, "validate_hint", None)
        for index in reversed(range(layout.count())):
            item = layout.itemAt(index)
            if item is not None and item.spacerItem() is not None:
                layout.takeAt(index)
        if hint is not None:
            layout.removeWidget(hint)
            layout.addWidget(hint)
        # 弹簧放在**提示行之后**：参数行固定在自己的高度上，富余高度留在最下面；
        # 提示出现时吃掉的是弹簧的空间，参数行动都不动；富余不够时由滚动区出竖直滚动条。
        layout.addStretch(1)
        self._sync_scroll_min_width()

    def _sync_scroll_min_width(self):
        """
        让"运行参数"页的滚动区**不小于内容的最小宽** —— 于是**窗口不允许被缩到装不下内容**。

        为什么需要：横向滚动条是**禁用**的（用户 2026.10.7 定的"横向条永不出现"），
        窗口一旦比内容窄，右边就被**静默裁掉**（连滚动条都没有）。实测（2026.10.12）：
        "圆"窗口的标签 + 微调框需要 255px，而 .ui 允许把窗口缩到 274px（视口只剩 226px）
        ⇒ 手动缩到最小时右侧控件被切；"输出图像"窗口那次是下拉框太长顶出去的。
        抬高**最小宽**（不碰 sizeHint / 默认宽度）之后，Qt 自己就不会再把窗口缩到裁掉控件。

        ★ 批次7 目标1-M1b 第 2 次修改：**竖向滚动条一出现就吃掉 ~14px 视口宽** —— 内容高的
          窗口（比如「透视变换」：源点 8 行 + 目标点 8 行）在矮窗口里既出竖向条、又正好宽出
          那 14px ⇒ 右侧微调框被裁掉 2px（`dsh_dlg_width_check` 实测抓到）。
          所以这里把竖向条自己的宽度也算进"内容要占的宽"里。
        """
        scroll = getattr(self, "run_params_scroll", None)
        content = scroll.widget() if scroll is not None else None
        if content is None:
            return
        need = content.minimumSizeHint().width()
        bar = None
        try:
            bar = scroll.verticalScrollBar()
        except Exception as exc:            # 别静默吞（教训：except 吞异常会伪装成"没生效"）
            sys.stderr.write("_sync_scroll_min_width.bar 失败: %r\n" % (exc,))
        # ★ 2026.12.15：始终预留竖向滚动条宽度 —— 否则「边缘对新增两行→竖条出现」时
        #   最小宽突然 +14~21px，窗口跟着变宽（用户实测）。
        if bar is not None:
            need += bar.sizeHint().width()
        scroll.setMinimumWidth(need)

    def _grow_for_hint(self, label):
        """
        【2026.10.7 22:4x 起不再使用】把窗口长高来给提示行腾位置。

        用户随后要求"提示**不许改变窗口大小**"（有富余空间就直接显示、没空间就出滚动条），
        改成 `_wrap_run_params_in_scroll()` 的方案，本方法保留只作历史参考，不要再调用。
        """
        return 0

    def _show_validate_hint(self, corrections, errors):
        """
        显示 / 隐藏参数校验提示行：纠正了 = 黄字，纠正不了（会被引擎跳过）= 红字。
        **不弹任何对话框**（项目铁律：执行 / 渲染路径绝不弹 QMessageBox，提醒只写日志 / 提示）。
        """
        label = getattr(self, "validate_hint", None)
        if label is None:
            return
        parts = []
        if corrections:
            parts.append("已自动纠正：" + "；".join(corrections))
        if errors:
            # 文案尽量短（"结果数据"/提示行的宽度都紧张），详细说明在 tooltip 里
            parts.append("参数非法，执行时会被跳过（图像原样传给下游）：" + "；".join(errors))
        if not parts:
            label.clear()
            label.setVisible(False)
            # 注：**不还原窗口大小、也不长高窗口** —— 提示行装在滚动区里（见 _wrap_run_params_in_scroll），
            # 有富余空间它就占富余的地方，空间不够就出滚动条，窗口本身始终不变（用户 2026.10.7 要求）。
            return
        label.setText("　".join(parts))
        label.setStyleSheet("color: #b00020;" if errors else "color: #8a6d00;")
        # 注意：GenericProcessDialog 生成"运行参数"页时会把这一列里**已有的行**全藏起来
        # （`_hide_line_rows()`），所以显示时要显式 setVisible(True) 把它捞回来。
        label.setVisible(True)

    def _validate_params(self):
        """
        跑一遍这个算子的参数校验（批次4 目标4）——**窗口层**这一遍。
        :return: errors 列表（纠正不了的参数；窗口层不据此拦人，只提示）
        """
        if self.node is None:
            return []
        fixed, corrections, errors = run_validation(get_spec(self.node.name), self.node.params)
        if fixed:
            self.node.params.update(fixed)
            self._apply_fixed_to_widgets(fixed)
        self._show_validate_hint(corrections, errors)
        return errors

    def on_step_click(self):
        """点击'执行'按钮时触发：实现单步执行（只执行当前节点）"""
        self._update_params()  # 先保存当前UI中的参数
        refresh_caliper_overlay(self)   # ★ 提交后立刻刷新画布上的卡尺（用户问题②）
        self._validate_params()  # ★ 再跑一遍参数校验（批次4 目标4）：纠正 + 把结果显示出来

        # 拦截无效的 ROI 区域，即ROI区域全为0时弹出小窗口警告，避免代码出错
        if self.spin_roi_w.value() == 0 or self.spin_roi_h.value() == 0:
            QMessageBox.warning(self, "提示", "请输入ROI区域！")
            # 返回 False 表示执行被阻断，不进行后续关闭操作，
            # 用于判断ROI区域是否数值为 0，如果为 0 然后点击"确定"按钮则不关闭窗口
            return False

        if self.main_window:
            main_window = self.main_window
            # 当前没有静态图、但有视频/摄像头时，才走视频那条路
            video_ready = (main_window.current_static_image is None
                           and main_window.cap is not None and main_window.cap.isOpened())
            if not video_ready:
                # 静态图统一走主窗口的执行入口（它决定用哪张帧：
                # 有当前图就用当前图；图库为空但流程里有"图片源"就用它那张）
                # 计算 -> 显示 -> 写结果缓存 -> 更新日志，全项目只有这一条执行路径，
                # 所以从配置窗口点"执行"和从主界面点"单步执行"，结果完全一致。
                if main_window.run_flow_step(self.node):
                    # 更新检查到的直线的数量
                    self.update_result_count(main_window.last_detected_data)
                    # 执行成功，用于判断ROI区域是否数值为 0，如果不为 0 然后点击"确定"按钮则关闭窗口
                    return True
                # 既没有图、流程里也没有可用的图片源：run_flow_step 已经弹过提示，窗口保持不关闭
                return False

            # 视频 / 摄像头单步执行（老行为）
            # 告诉主窗口切换为"单步执行"状态
            main_window.video_processing_mode = "step"
            # 指定当前要单步执行的节点
            main_window.video_step_node = self.node
            # 主动触发刷新一帧画面，让视频流立刻响应单步检测
            main_window.update_frame()
            return True

        # 如果因为没有图片/视频而导致无法执行，也保持窗口不关闭
        return False

    def on_cont_click(self):
        """点击'连续执行'按钮时触发：按完整的流程图顺序执行。

        ★ 批次7 目标1-M1a 第 7 次修改（2026.12.4）：**改成返回 True/False**（原来无返回值）。
          原因：`on_ok()` 写的是 `if self.on_cont_click(): self.accept()`，
          而它原来 `return` 什么都不返回 ⇒ 永远 falsy ⇒ **点「确定」执行了但窗口不关** ✗
        返回约定（与 `on_step_click` 对齐）：
          True  = 这一轮确实执行了 ⇒ 「确定」可以关窗
          False = 被拦截（ROI 全 0）或执行失败 ⇒ 窗口保持不关
        """
        self._update_params()  # 先保存当前UI中的参数
        refresh_caliper_overlay(self)   # ★ 提交后立刻刷新画布上的卡尺（用户问题②）
        self._validate_params()  # ★ 再跑一遍参数校验（批次4 目标4）：纠正 + 把结果显示出来

        # 拦截无效的 ROI 区域，即ROI区域全为0时弹出小窗口警告，避免代码出错
        if self.spin_roi_w.value() == 0 or self.spin_roi_h.value() == 0:
            QMessageBox.warning(self, "提示", "请输入ROI区域！")
            return False

        if self.main_window:
            main_window = self.main_window
            # 当前没有静态图、但有视频/摄像头时，才走视频那条路
            video_ready = (main_window.current_static_image is None
                           and main_window.cap is not None and main_window.cap.isOpened())
            if not video_ready:
                # 静态图（或"图片源"兜底）：统一走主窗口的连续执行入口
                # （它会跑完整个流程图、显示结果、写结果缓存、刷新日志表格）
                # ★ 2026.12.13 用户问题②：窗口里的「连续执行」必须**跑到本节点**，
                #   否则选中别的节点时这条链根本不会被执行（用户实测"点了没生效"）。
                if main_window.run_flow_continuous(self.node):
                    # 更新检查到的直线的数量
                    self.update_result_count(main_window.last_detected_data)
                    return True
                # 没有图、流程里也没有可用的图片源：run_flow_continuous 已经弹过提示，窗口保持不关
                return False

            # 视频 / 摄像头连续执行（老行为）
            # 告诉主窗口切换为"连续执行"状态
            main_window.video_processing_mode = "continuous"
            main_window.video_step_node = None
            # 主动触发刷新一帧画面，恢复完整的流程图检测
            main_window.update_frame()
            return True

        # 没有主窗口（纯探针场景）：不算成功
        return False

    def on_ok(self):
        """点击确定：执行一次**连续执行**并关闭配置窗口。

        ★ 批次7 目标1-M1a 第 6 次修改（用户 2026.12.4 拍板）：原来是「单步执行」，
          用户实测「按连续执行调试，点确定却变成单步，还得再点一次连续执行」⇒ 改成连续执行。
          ★ 「执行」「连续执行」两个按钮各自的语义**不变**。
        """
        if self.on_cont_click():
            self.accept()



    def toggle_roi_params(self):
        """点击"ROI参数"这个按钮后触发，切换 "ROI参数" 区域的展开与折叠状态，并同步修改按钮图标

        ★ 批次7 目标1-M1a 第 2 次修改：算子声明 ui["roi"] 为 draw_sync / none 时，X/Y/W/H 不该出现
          ⇒ 这个按钮本来就是隐藏的，这里再兜一道，防止别处调用把它放出来。
        """
        if self._roi_cap() in ("draw_sync", "none"):
            return
        # 获取当前参数区域 XYWH 是否处于可见状态，True表示可见，False表示不可见
        current_visible = self.roi_params_widget.isVisible()
        # 取反，可见变隐藏，隐藏变可见
        self.roi_params_widget.setVisible(not current_visible)
        # 根据点击前的状态同步更新按钮上的箭头方向
        if not current_visible:
            self.btn_roi_toggle.setText("ROI参数 ▲")
        else:
            self.btn_roi_toggle.setText("ROI参数 ▼")

    # ★ 批次7 目标1-M1b：`_set_roi_margin_visible` / `_set_roi_source_visible` /
    #   `_set_roi_source_to_ui` / `_roi_source_from_ui` / `ROI_SOURCE_ITEMS` 五个
    #   "孤儿 UI"已整体删除（控件在 .ui 里也删了，残留 0 处）。

    # ------------------------------------------------------------------
    # ★ 批次7 目标1-M1b：「点选对应点」（仿射 / 透视）
    # ------------------------------------------------------------------
    def _pick_config(self):
        """读算子声明的「点选」能力：

            ui["pick"] = {"count": 4, "src": "per_src", "dst": "per_dst"}

        ★ 第 2 次修改（用户 2026.12.5 拍板 ①）：从 `{prefix, count}` 改成 `{count, src, dst}`
          —— 因为两档方向要写**不同的组**（摆正写源点、整图映射写目标点）。
          老结构（只有 prefix）也认，见 `_pick_prefix()` / `_pick_base()`。
        """
        ui = getattr(getattr(self, "spec", None), "ui", None) or {}
        pick = ui.get("pick")
        return pick if isinstance(pick, dict) else None

    def _apply_pick_caps(self):
        """按声明显隐「点选对应点」那一行。

        ★ 第 5 次修改：除了"算子声明了 pick"，还要满足声明的**档位条件**
          （仿射的 `pick.mode_key = aff_mode` / `mode_value = 自定义`）——
          缩放 / 镜像 / 平移 三档给的是参数，点选没有意义 ⇒ 整行不显示。
        """
        pick = self._pick_config()
        row = getattr(self, "pick_row_widget", None)
        if row is None:
            return
        self._bind_pick_mode()
        row.setVisible(bool(pick) and self._pick_mode_ok())
        if pick:
            self._sync_pick_hint()
            if self._roi_cap() == "none":
                self._loosen_basic_page_for_none()

    # ------------------------------------------------------------------
    # ★ 第 5 次修改：「点选对应点」按「变换类型」显隐
    # ------------------------------------------------------------------
    def _param_default(self, key):
        """从 param_specs 的 options["default"] 取默认值（改文案 / 默认值不用改这里）"""
        for name, _label, _kind, options in list(getattr(getattr(self, "spec", None),
                                                       "param_specs", None) or []):
            if name == key:
                return str((options or {}).get("default") or "")
        return ""

    def _pick_mode_ok(self):
        """当前档位要不要显示「点选对应点」：声明的 `mode_key` 取到 `mode_value` 才算。

        没声明 `mode_key` 的算子（透视变换）恒为 True。读值顺序与旧 `_pick_direction` 一致：
        **先看界面控件**（用户可能刚切档、还没保存）→ 再看 params → 最后回退声明的默认值。
        """
        pick = self._pick_config() or {}
        key = pick.get("mode_key")
        if not key:
            return True
        want = str(pick.get("mode_value") or "")
        controls = getattr(self, "param_controls", None) or {}
        combo = controls.get(key)
        if combo is not None and hasattr(combo, "currentText"):
            current = str(combo.currentText() or "")
        elif self.node is not None:
            current = str(self.node.params.get(key) or self._param_default(key))
        else:
            current = self._param_default(key)
        return current == want

    def _bind_pick_mode(self):
        """把「变换类型」下拉接到 pick 行刷新上（幂等；控件/声明没到位就什么都不做）"""
        if getattr(self, "_pick_mode_bound", False):
            return
        pick = self._pick_config() or {}
        key = pick.get("mode_key")
        if not key:
            return
        combo = (getattr(self, "param_controls", None) or {}).get(key)
        if combo is None or not hasattr(combo, "currentIndexChanged"):
            return
        try:
            combo.currentIndexChanged.connect(lambda *_args: self._refresh_pick_row())
            self._pick_mode_bound = True
        except Exception as exc:      # 别静默吞
            sys.stderr.write("_bind_pick_mode 失败: %r\n" % (exc,))

    def _refresh_pick_row(self):
        """切「变换类型」后：刷新点选行 + 同步滚动区最小宽（窗口尺寸不跳）"""
        self._apply_pick_caps()
        try:
            self._sync_scroll_min_width()
        except Exception as exc:      # 别静默吞
            sys.stderr.write("_refresh_pick_row 失败: %r\n" % (exc,))

    def _loosen_basic_page_for_none(self):
        """★ M1b：ROI 整块不显示时，「图像输入」组会把基本参数页撑高、点选按钮被顶到最下面
        （用户看就是一大片空白）。这里给它松绑：组不再抢布局高度 + 页尾补一根弹簧。
        ★ 只做「改 stretch + 加弹簧」两件事，**不搬控件**（M1a 教训：搬控件会改 sizeHint）。"""
        lay = self.ui.findChild(QVBoxLayout, "verticalLayout_4")
        if lay is None or getattr(self, "_basic_loosened", False):
            return
        try:
            lay.setStretch(0, 0)      # 「图像输入」组按内容高度
            lay.addStretch(1)         # 多余高度全落到页尾
            self._basic_loosened = True
        except Exception as exc:      # 别静默吞
            import sys as _sys
            _sys.stderr.write("_loosen_basic_page_for_none 失败: %r" % (exc,))

    def _sync_pick_hint(self):
        """提示行：已设置几组**源点**（数据读 node.params —— 数值框在「运行参数」页）。

        ★ 第 4 次修改（用户 2026.12.5）：「点选对应点」**两档都写源点** ⇒ 文案不再随档位切换。
          用户原话：「现在把"选择"整图映射"是，"点选对应点"是选择目标点的"的功能去除，
          选择"整图映射"时，"点选对应点"按钮保存原本的选择源点的功能。」
        """
        label = getattr(self, "pick_hint", None)
        if label is None:
            return
        pick = self._pick_config() or {}
        count = self._pick_count(pick)
        base = self._pick_base("src")
        done = 0
        if self.node is not None:
            for index in range(1, count + 1):
                px = self._pick_param_int(self.node.params, "%s%dx" % (base, index))
                py = self._pick_param_int(self.node.params, "%s%dy" % (base, index))
                if px >= 0 and py >= 0:
                    done += 1
        label.setText("源点：默认 = 图像四角（可点选修改）· 已设置 %d / %d 组" % (done, count))

    @staticmethod
    def _pick_count(pick):
        try:
            return max(1, int((pick or {}).get("count", 3)))
        except (TypeError, ValueError):
            return 3

    @staticmethod
    def _pick_param_int(params, key):
        """读一个点坐标（缺 / 非数字 ⇒ -1，表示"未设置"）"""
        try:
            return int((params or {}).get(key, -1))
        except (TypeError, ValueError):
            return -1

    def _pick_prefix(self):
        """从 ui["pick"] 的 src/dst 基名里取公共前缀（`aff_src` → `aff`）。

        ★ 第 2 次修改：pick 的结构从 `{prefix, count}` 改成 `{count, src, dst}`。
          这里两种都认（老结构只有 prefix=xxx_dst），免得声明漏改一处就整行失灵。
        """
        pick = self._pick_config() or {}
        for group in ("src", "dst"):
            base = str(pick.get(group) or "")
            for suffix in ("_src", "_dst"):
                if base.endswith(suffix):
                    return base[: -len(suffix)]
        prefix = str(pick.get("prefix") or "")
        for suffix in ("_src", "_dst"):
            if prefix.endswith(suffix):
                return prefix[: -len(suffix)]
        return prefix

    def _pick_base(self, group):
        """`src` / `dst` ⇒ 参数基名（aff_src / aff_dst）"""
        pick = self._pick_config() or {}
        base = str(pick.get(group) or "")
        if base:
            return base
        return "%s_%s" % (self._pick_prefix(), group)

    def _pick_direction(self):
        """当前方向档：**优先读界面上的下拉框**（用户可能刚改还没保存），其次读 node.params。

        ★ 为什么先看控件：「点选对应点」按钮和提示行要在**切档的当下**就跟着变
          （用户 2026.12.5：点了「整图映射」就该点目标点，不用先关窗再开）；
          控件还没建出来（__init__ 早期）才退回参数 / 声明表里的 default。
        ★ 不钉死字符串：默认值从 param_specs 的 options["default"] 取（改文案不用改这里）。
        """
        prefix = self._pick_prefix()
        default = PICK_DIR_FIX
        for key, _label, _kind, options in list(getattr(getattr(self, "spec", None),
                                                       "param_specs", None) or []):
            if key == prefix + "_dir":
                default = str((options or {}).get("default") or PICK_DIR_FIX)
                break
        controls = getattr(self, "param_controls", None) or {}
        combo = controls.get(prefix + "_dir")
        if combo is not None and hasattr(combo, "currentText"):
            return str(combo.currentText() or default)
        if self.node is not None:
            return str(self.node.params.get(prefix + "_dir", default) or default)
        return default

    def _dst_is_auto(self):
        """摆正档 ⇒ **目标点由算子自动算**（忽略 `*_dst*`，保存时一律 pop）。

        ★ 第 4 次修改：本方法原来是 `_pick_writes_src()`（用来决定点选写哪组），
          现在「点选永远写源点」⇒ 它只剩这一个含义，改名免得后人误会。
          ★ 这个判断**不能少**：整图映射档手填的目标点必须留在参数里。
        """
        return self._pick_direction() == PICK_DIR_FIX

    def on_pick_points(self):
        """点「点选对应点」：在图上依次点 count 个点，回来后写进参数（并同步数值框）。

        ★ 第 4 次修改（用户 2026.12.5）：「点选对应点」**两档都写源点**、**永远按顺时针自动排序**。
          整图映射档的**目标点不再有"点选"入口**，只能手填（8 个数值行保留、语义不变）。
          用户原话：「现在把"选择"整图映射"是，"点选对应点"是选择目标点的"的功能去除……」
        """
        pick = self._pick_config()
        if not pick or self.node is None:
            return
        frame = _node_preview_frame(self.main_window, self.node)
        if frame is None:
            self._show_pick_issue("没有可用图像：请先导入图片 / 选中带图的上游")
            return
        count = self._pick_count(pick)
        # ★ 第 4 次修改：**永远**写源点、**永远**顺时针排序（不再按档位分流）
        base = self._pick_base("src")
        dialog = PointSelectDialog(frame, count=count, node_name=self.node.name,
                                   sort_clockwise=True, parent=self)
        if dialog.exec_() != QDialog.Accepted:
            return
        points = dialog.get_points()
        if len(points) != count:
            self._show_pick_issue("只点了 %d 个点（需要 %d 个）" % (len(points), count))
            return
        # ★ 第 3 次修改（用户 2026.12.5 报的 628）：回写前**再按输入图尺寸夹一次**
        #   （点选窗口已经夹过，这里是双保险 —— 628 就是「窗口没夹」漏进来的）。
        try:
            frame_h, frame_w = frame.shape[:2]
        except Exception:
            frame_h, frame_w = 0, 0
        max_x = max(0, int(frame_w) - 1)
        max_y = max(0, int(frame_h) - 1)
        controls = getattr(self, "param_controls", None) or {}
        for index, (px, py) in enumerate(points, start=1):
            px = max(0, min(max_x, int(px)))
            py = max(0, min(max_y, int(py)))
            for key, value in (("%s%dx" % (base, index), int(px)),
                               ("%s%dy" % (base, index), int(py))):
                self.node.params[key] = value
                widget = controls.get(key)
                if widget is not None:
                    widget.blockSignals(True)     # ★ 别让填值触发重排 / 联动（M1a 教训）
                    try:
                        widget.setValue(value)
                    finally:
                        widget.blockSignals(False)
        self._sync_pick_hint()

    def _show_pick_issue(self, text):
        """点选的短提示写在「点选」那一行（hint_basic 所在整块对 none 档是隐藏的）"""
        label = getattr(self, "pick_hint", None)
        if label is None:
            return
        label.setText(str(text))

    # ------------------------------------------------------------------
    # ★ 批次7 目标1-M1b 第 2 次修改：对应点的**默认角点**与**上下限**
    #
    # 用户原话（2026.12.5 拍板 ②）：「把"源点=图像四角"后面的选择框去除，并把文本改为
    #   "源点()："，下面的数值默认值为图像的尺寸……还需要为数值设置上限和下限值，
    #   现在源点的数值可以设置得远超过图像原本的尺寸。目标点的数值也同样需要数值上限和下限值。
    #   当数值为负值时自动填充为下限值……参考节点窗口的ROI参数的数值方式的代码。」
    # ⇒ 做法照 ROI 那套：写 `_soft_min` / `_soft_max` + 静默 `_clamp_soft_range`，**不出黄字**。
    # ------------------------------------------------------------------
    def _point_bases(self):
        """当前算子要摆的两组点基名：[(基名, 组名)]，如 [("aff_src","src"), ("aff_dst","dst")]"""
        if not self._pick_config():
            return []
        return [(self._pick_base(group), group) for group in ("src", "dst")]

    def _point_img_size(self, img_w=None, img_h=None):
        """输入图尺寸：显式传了就用，没传就用 `_roi_img_size`（父类 _load_params 记的同一份口径）"""
        if img_w is None or img_h is None:
            size = getattr(self, "_roi_img_size", None)
            if size is None:
                return None
            img_w, img_h = size
        try:
            iw, ih = int(img_w), int(img_h)
        except (TypeError, ValueError):
            return None
        if iw <= 0 or ih <= 0:
            return None
        return iw, ih

    def _point_input_size(self):
        """点框用的输入图尺寸 —— **判的是「有没有真图」**（不是 `_roi_img_size` 的 640×480 兜底）。

        ★ 第 3 次修改（用户 2026.12.5）：没图（刚建节点 / 没连线 / 上游没图）⇒ 点框显示 -1；
          有图 ⇒ 0 / W-1；上游是裁剪 / 缩放 ⇒ 用**逐级求值**后的尺寸（与裁剪下游的 ROI 同一套）。
        :return: (W, H) 或 None
        """
        if self.node is None:
            return None
        try:
            frame = _node_preview_frame(self.main_window, self.node)
        except Exception as exc:          # 别静默吞
            sys.stderr.write("_point_input_size 失败: %r\n" % (exc,))
            return None
        if frame is None:
            return None
        try:
            height, width = frame.shape[:2]
        except Exception:
            return None
        if int(width) <= 0 or int(height) <= 0:
            return None
        return int(width), int(height)

    def _reset_point_spins_to_unset(self):
        """没有输入图 ⇒ 所有点框显示 **-1**（= 自动），并把上下限放宽到能容纳 -1。

        ★ 用户 2026.12.5：「刚创建节点 / 连线或上游没有图片时默认值为 -1；上游有图时自动读尺寸」。
          必须先放软范围再 setValue，否则 -1 会被 `_clamp_soft_range` 夹成 0（下限本来是 0）。
        """
        controls = getattr(self, "param_controls", None) or {}
        blocked = []
        try:
            for key, box in list(controls.items()):
                if not is_point_key(key) or not isinstance(box, (QSpinBox, QDoubleSpinBox)):
                    continue
                if not box.property("_soft_ready"):
                    self._apply_soft_range(box)
                box.blockSignals(True)
                blocked.append(box)
                box.setRange(min(int(box.minimum()), -1), max(int(box.maximum()), 100000))
                box.setProperty("_soft_min", -1)
                box.setProperty("_soft_max", 100000)
                box.setValue(-1)
        except Exception as exc:
            sys.stderr.write("_reset_point_spins_to_unset 失败: %r\n" % (exc,))
        finally:
            for box in blocked:
                try:
                    box.blockSignals(False)
                except RuntimeError:
                    continue

    def _fill_point_spins(self, img_w=None, img_h=None):
        """把「自动」的点框填成**默认角点**（用户 2026.12.5：「一开始都不知道这里还可以调节尺寸」）。

        判据：键缺失 / 值 < 0（= UNSET 哨兵）⇒ 这一格用默认角点；其余照参数原值填。
        ★ 填值时 `blockSignals(True)`（M1a 教训：填值会触发重排 / 夹紧，框的位置会漂），
          填完只统一走一次布局固化（`_sync_scroll_min_width`）。
        """
        size = self._point_input_size()
        if img_w is not None and img_h is not None:
            size = self._point_img_size(img_w, img_h)
        if size is None or self.node is None:
            # ★ 第 3 次修改：没有真图 ⇒ 全部显示 -1（不再拿 640×480 兜底冒充图像尺寸）
            if self.node is not None:
                self._reset_point_spins_to_unset()
            return
        iw, ih = size
        controls = getattr(self, "param_controls", None) or {}
        count = self._pick_count(self._pick_config() or {})
        corners = default_point_corners(iw, ih, count)
        pending = []
        for base, _group in self._point_bases():
            for index in range(1, count + 1):
                corner_x, corner_y = corners[index - 1]
                for axis, fallback in (("x", corner_x), ("y", corner_y)):
                    key = "%s%d%s" % (base, index, axis)
                    widget = controls.get(key)
                    if widget is None:
                        continue
                    value = self._pick_param_int(self.node.params, key)
                    if value < 0:
                        value = int(fallback)
                    pending.append((widget, value))
        blocked = []
        try:
            for widget, _value in pending:
                widget.blockSignals(True)
                blocked.append(widget)
            for widget, value in pending:
                widget.setValue(int(value))
        finally:
            for widget in blocked:
                widget.blockSignals(False)
        if pending:
            # 填完只走一次布局固化（幂等；也能把滚动区最小宽同步给新内容）
            try:
                self._sync_scroll_min_width()
            except Exception as exc:
                sys.stderr.write("_fill_point_spins.sync_width 失败: %r\n" % (exc,))

    def _apply_point_soft_limits(self, img_w=None, img_h=None):
        """按输入图尺寸给所有对应点数值框设阈值（**静默**夹紧，不出任何提示）。

        · X ∈ [0, 图宽-1]、Y ∈ [0, 图高-1]；**负数自动变 0**（= 下限）
        · 写法照 `_apply_roi_soft_limits()`：① 先放宽控件自身硬范围（否则 setValue 会被截）
          ② 真范围写进 `_soft_min` / `_soft_max`（`_clamp_soft_range` 靠它生效）
          ③ 当前值越界就静默夹回
        """
        size = self._point_input_size()
        if img_w is not None and img_h is not None:
            size = self._point_img_size(img_w, img_h)
        if size is None:
            # ★ 第 3 次修改：没图 ⇒ 上下限放宽到能容纳 -1（否则 -1 会被夹成 0）
            self._reset_point_spins_to_unset()
            return
        iw, ih = size
        controls = getattr(self, "param_controls", None) or {}
        for key, box in list(controls.items()):
            if not is_point_key(key):
                continue
            if not isinstance(box, (QSpinBox, QDoubleSpinBox)):
                continue
            low = 0
            high = max(0, iw - 1) if key.endswith("x") else max(0, ih - 1)
            if not box.property("_soft_ready"):
                self._apply_soft_range(box)
            # ① 放宽控件自身硬范围，保证能装下新的上下限
            span = max(abs(high), 1) * 2
            try:
                hard_lo = min(int(box.minimum()), low - 1)
                hard_hi = max(int(box.maximum()), high + span)
                box.blockSignals(True)
                try:
                    box.setRange(hard_lo, hard_hi)
                finally:
                    box.blockSignals(False)
            except Exception as exc:
                sys.stderr.write("_apply_point_soft_limits.setRange 失败: %r\n" % (exc,))
            # ② 真范围 ⇒ `_clamp_soft_range` 生效
            box.setProperty("_soft_min", low)
            box.setProperty("_soft_max", high)
            # ③ 当前值越界就静默夹回（用户要求：不需要任何提示）
            try:
                cur = int(box.value())
                fixed = max(low, min(high, cur))
                if fixed != cur:
                    box.blockSignals(True)
                    try:
                        box.setValue(fixed)
                    finally:
                        box.blockSignals(False)
            except Exception as exc:
                sys.stderr.write("_apply_point_soft_limits.clamp 失败: %r\n" % (exc,))

    def _drop_default_point_keys(self):
        """点框的值仍等于**默认角点** ⇒ 从 node.params 里 pop 掉（保持"自动"）。

        ★ 为什么必须反着判断（用户 2026.12.5）：数值常显之后，"框里显示的是不是用户填的"
          已经看不出来了。如果把默认角点也写进参数，**换一张尺寸不同的图**时旧图尺寸就被
          写死（源点还按上一张图的四角走）。所以：等于默认角点 = 没改过 = 不写。
        """
        if self.node is None:
            return
        # ★ 第 5 次修改：缩放 / 镜像 / 平移 三档不碰点参数（不写也不删 ——
        #   用户切回「自定义」时原来填好的点还在）
        if not self._pick_mode_ok():
            return
        size = self._point_img_size()
        if size is None:
            return
        controls = getattr(self, "param_controls", None) or {}
        count = self._pick_count(self._pick_config() or {})
        corners = default_point_corners(size[0], size[1], count)
        dst_auto = self._dst_is_auto()
        for base, group in self._point_bases():
            # ★ 摆正档的目标点是**算子自动算**的（忽略 `*_dst*`）⇒ 一律不写进参数：
            #   否则会留下一对半残的 dst 值（只有 X 没有 Y），以后切到「整图映射」就变成
            #   "目标点未填全"的错误，用户会觉得莫名其妙。
            if dst_auto and group == "dst":
                for index in range(1, count + 1):
                    for axis in ("x", "y"):
                        self.node.params.pop("%s%d%s" % (base, index, axis), None)
                continue
            # ★★ 第 3 次修改（用户 2026.12.5 报「0 值 / 627 值 ⇒ 未填全」）：
            #   **整对**判断，绝不允许写出「半对」：
            #     · 这对点任何一个框是 -1（没图 / 没设置）⇒ 两键都 pop
            #     · X、Y **都**等于默认角点 ⇒ 两键都 pop（= 仍是「自动」，换图会跟着新图）
            #     · 否则 **两键都写**实际值（哪怕只有一轴跟默认不同）
            #   旧实现是**逐轴** pop ⇒ 「X 恰好等于默认 X、Y 不等于」时只 pop 了 X ⇒ 落库成半对
            #   ⇒ 引擎 `_read_points` 报「未填全」，用户看到就是「8 个框都填了却说没填全」。
            for index in range(1, count + 1):
                corner_x, corner_y = corners[index - 1]
                key_x = "%s%dx" % (base, index)
                key_y = "%s%dy" % (base, index)
                values = []
                for key in (key_x, key_y):
                    widget = controls.get(key)
                    if widget is None or not isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                        values.append(None)
                        continue
                    try:
                        values.append(int(widget.value()))
                    except (TypeError, ValueError):
                        values.append(None)
                if any(value is None or value < 0 for value in values):
                    self.node.params.pop(key_x, None)
                    self.node.params.pop(key_y, None)
                    continue
                if values[0] == int(corner_x) and values[1] == int(corner_y):
                    self.node.params.pop(key_x, None)
                    self.node.params.pop(key_y, None)
                else:
                    self.node.params[key_x] = values[0]
                    self.node.params[key_y] = values[1]

    # ------------------------------------------------------------------
    # ★ 批次7 目标1-M2：多输入节点（max_inputs>1）的「输入1 / 输入2」只读展示 + 交换
    # ------------------------------------------------------------------
    def _multi_input_spec(self):
        """这个节点是不是多输入节点（spec.max_inputs > 1）"""
        spec = getattr(self, "spec", None)
        if spec is None:
            return None
        return spec if int(getattr(spec, "max_inputs", 1) or 1) > 1 else None

    def _multi_input_row_count(self):
        """多输入节点要显示的输入源行数（= spec.max_inputs，1~8；单输入节点返回 1）。"""
        spec = self._multi_input_spec()
        if spec is None:
            return 1
        try:
            return max(1, min(int(getattr(spec, "max_inputs", 1) or 1), 8))
        except Exception:
            return 1

    def _install_multi_input_row(self):
        """多输入节点：把「图像输入」里那一行「图像源：」改成**N 行**输入源（幂等）。

        ★ M2 第 2 次修改（用户 2026.12.10 报"通道合并只显示两个输入源"）：
          · 行数 = `spec.max_inputs`（**按能力动态**，不再写死 2 行）；
          · 沿用原「图像源：」那一行的样式（左标签 + 右下拉，2:8）；
          · 第 k 行（k≥2）是新增的同款一行，属性名 `input_label_k` / `input_source_k`；
          · 「交换」按钮**只在 2 路时**出现（3 路及以上由连线顺序决定）。
        ★ 批次7 目标3-M1 修复（用户 2026.12.12 报「点点测量基本参数页错位」）：
          原来本函数**一进门就按"是不是多输入"早退**（`_multi_input_spec() is None`）⇒ 单输入
          节点永远走不到 `_pin_multi_input_group_height()` / `_ensure_multi_input_bottom_stretch()`。
          而「点点测量」原来是单输入 + `ui["roi"]="none"` ⇒ 页面上只剩「图像输入」一个组，
          该组 `stretch=2` 独吞整页高度（实测组高 550px / sizeHint 68px，行被摊开居中）。
          ★ 现在分两条路，**都不写节点名**：
            · 「点点测量」已改成 `max_inputs=2` ⇒ 走下面**原有的**贴顶调用（两行输入）；
            · 仍为单输入、且 `ui["roi"]="none"` 的节点 ⇒ 在早退**之前**补一次贴顶。
            ★ 贴顶只对"单输入"这一段提前做：多输入节点后面还要往组里 `addLayout()` 加行，
              先加弹簧会把新行排到弹簧之后（第 96 套 ㉕ 要求"有且只有一根弹簧"）。
        """
        layout = self.ui.findChild(QVBoxLayout, "verticalLayout_7")
        if layout is not None and self._multi_input_spec() is None \
                and self._roi_cap() == "none":
            self._pin_multi_input_group_height(layout)
            self._ensure_multi_input_bottom_stretch(layout)
        if self._multi_input_spec() is None:
            return
        n = self._multi_input_row_count()
        combo1 = getattr(self, "input_source", None)
        if layout is None or combo1 is None:
            return
        # ★ M3 第 3 次修改：组本身**不许被页面拉高**（垂直策略 Maximum = 最多长到 sizeHint），
        #   否则基本参数页只有一个组时，组的外框会被拉到 290px，里面留一大片空框。
        self._pin_multi_input_group_height(layout)
        label1 = self.ui.findChild(QWidget, "label")
        if label1 is not None:
            try:
                label1.setText("输入源1：")
            except Exception:
                pass
        # ★ 不要 setEnabled(False)：置灰后文字变浅、看不清是哪个上游（实测截图"节点：图片源"
        #   几乎看不清）。这里保持**正常颜色**，但下拉里只放一条 ⇒ 等价于只读展示。
        # 第 2..n 行：与第一行同款（QLabel + QComboBox，2:8 拉伸），**缺哪行补哪行**（幂等）
        for k in range(2, n + 1):
            if getattr(self, "input_source_%d" % k, None) is not None:
                continue
            label = QLabel("输入源{0}：".format(k))
            combo = QComboBox()
            combo.setObjectName("input_source_{0}".format(k))
            try:
                if label1 is not None:
                    label.setFont(label1.font())
                combo.setFont(combo1.font())
                # ★ 垂直策略钉 Fixed：组被拉高时不许把"标签 / 下拉"拉高（否则 125% 下看起来分两行）
                label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
                combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            except Exception:
                pass
            setattr(self, "input_label_{0}".format(k), label)
            setattr(self, "input_source_{0}".format(k), combo)
            row = QHBoxLayout()
            row.addWidget(label, 2)
            row.addWidget(combo, 8)
            layout.addLayout(row)
        # ★ v2.2.4（用户 2026.12.11 明确要求）：**删除「交换」按钮** ——
        #   输入顺序一律在每行的下拉里选（写 input_pickK），不再靠交换。
        # ★ M3 第 3 次修改（用户 2026.12.10 报"基本参数页错位"）：底部弹簧吸收多余高度
        self._ensure_multi_input_bottom_stretch(layout)
        # ★ v2.2.4：**所有多输入节点**的输入源行都可选（改选写 input_pickK；能力在引擎侧统一）
        if self._pick_inputs_enabled():
            for k in range(1, n + 1):
                combo = self._pick_row_combo(k)
                if combo is not None and not getattr(combo, "_pick_hooked", False):
                    try:
                        combo.currentIndexChanged.connect(
                            lambda _i, row=k: self._on_pick_input_changed(row))
                        combo._pick_hooked = True
                    except Exception:
                        pass
        self._refresh_multi_input_rows()

    def _ensure_multi_input_bottom_stretch(self, layout):
        """「图像输入」组底部放**一根**弹簧（幂等），吸收组被拉高时的多余高度。

        ★ 为什么需要：v1.3.2 去掉 `params_group` 后，基本参数页只剩「图像输入」一个组，
          `groupBox` 被页面拉到 290px，而这个组里三行 `stretch` 全是 0 ⇒ 多余高度被
          Qt **平摊到三行**（实测行距 46px、交换按钮被撑大）。加一根底部弹簧后，
          多余高度全归弹簧，三行保持 `sizeHint` 高度、内容贴顶。
        """
        try:
            count = layout.count()
            if count > 0 and layout.itemAt(count - 1).spacerItem() is not None:
                return
            layout.addStretch(1)
        except Exception:
            pass

    def _pin_multi_input_group_height(self, layout):
        """让「图像输入」组**贴顶、不再被页面拉高**（幂等）。

        ★ M3 第 3 次修改（用户 2026.12.10 报"基本参数页错位"）：去掉 `params_group` 后，
          基本参数页只剩这一个组，而 .ui 里这一列是
          `groupBox（stretch=2）+ groupBox_2（stretch=8）+ pick_row_widget`
          ⇒ 参数组消失后 `groupBox` 独吞全部高度（实测 129 → 290），里面三行被摊开
          （行距 46px、交换按钮被撑大）。
        ★ 处置：把本组 stretch 归 0，并在这一列末尾**加一根弹簧**（幂等）⇒ 组恒为
          `sizeHint` 高度、内容贴顶，多余高度归弹簧。**不写死像素、不动别的组**。
        """
        try:
            group = layout.parentWidget()
            if group is None:
                return
            container = group.parentWidget()
            vbox = None
            if container is not None and container.layout() is not None:
                outer = container.layout()
                for j in range(outer.count()):
                    it = outer.itemAt(j)
                    if it is not None and it.layout() is not None:
                        vbox = it.layout()
                        break
            if vbox is None:
                return
            for j in range(vbox.count()):
                it = vbox.itemAt(j)
                if it is not None and it.widget() is group:
                    vbox.setStretch(j, 0)
            count = vbox.count()
            if count == 0 or vbox.itemAt(count - 1).spacerItem() is None:
                vbox.addStretch(1)
        except Exception:
            pass

    def _pick_inputs_enabled(self):
        """所有多输入节点都允许选输入源（v2.2.4：从「通道合并」推广到全部）。

        ★ 用户 2026.12.11：图像拼接/图像折叠（叠加）等也必须是"选"的，不能只看接线顺序。
        """
        return self._multi_input_spec() is not None

    def _pick_row_combo(self, k):
        """第 k 行（k 从 1 起）的输入源下拉。"""
        return getattr(self, "input_source" if k == 1
                       else "input_source_{0}".format(k), None)

    def _on_pick_input_changed(self, k):
        """用户改了第 k 行的上游 ⇒ 写进 `input_pickK`（存**上游索引**，不存节点名）。"""
        if self.node is None:
            return
        combo = self._pick_row_combo(k)
        if combo is None:
            return
        index = combo.currentIndex()
        if index < 0:
            return
        self.node.params["input_pick{0}".format(k)] = int(index)
        try:
            self.main_window.flow_page_mgr.mark_dirty()
        except Exception:
            pass

    def _refresh_multi_input_rows(self):
        """刷新各行：每行都列出**全部上游**（`#k 节点：名字`），把 params 里的选择回填。

        ★ v2.2.4：所有多输入节点都是"可选"（不再是只读展示）；选择存 `input_pickK`。
        """
        n = self._multi_input_row_count()
        sources = multi_input_sources(self.main_window, self.node) \
            if self.main_window is not None else []
        for index in range(n):
            combo = getattr(self, "input_source" if index == 0
                            else "input_source_{0}".format(index + 1), None)
            if combo is None:
                continue
            combo.blockSignals(True)
            try:
                combo.clear()
                if not sources:
                    combo.addItem("（未接线）")
                    combo.setEnabled(False)
                    continue
                combo.setEnabled(True)
                for pos, upstream in enumerate(sources):
                    combo.addItem("#{0} 节点：{1}".format(
                        pos + 1, getattr(upstream, "name", "?")), pos)
                current = index
                if self.node is not None:
                    try:
                        current = int(self.node.params.get(
                            "input_pick{0}".format(index + 1), index))
                    except Exception:
                        current = index
                current = max(0, min(current, len(sources) - 1))
                combo.setCurrentIndex(current)
                if self.node is not None:
                    self.node.params["input_pick{0}".format(index + 1)] = current
            finally:
                combo.blockSignals(False)

    def _roi_cap(self):
        """读算子声明的 UI 能力：spec.ui["roi"]（缺省 = full）"""
        spec = getattr(self, "spec", None)
        ui = getattr(spec, "ui", None) or {}
        return ui.get("roi", "full") or "full"

    def _apply_roi_caps_on_show(self):
        """★ 窗口真正显示时再应用一次 UI 能力声明（由 `showEvent` 调用）。

        原因（2026.12.4 实测）：__init__ 期间调用 `_apply_roi_caps` 之后，
        `_load_params()` 里又把 `roi_inherit/roi_draw` 的勾选恢复了一遍 ⇒ 触发
        `_update_roi_params_visibility()`，把「外扩 / 继承自」两行又放了出来、
        「绘制」的勾选也被改回去。这里在 show 之后最后兜一次，保证用户看到的
        就是声明要求的样子（幂等，随便调）。

        ★ 第 8 次修改（2026.12.4）：**本方法原来是第二个 `showEvent`** ——
        同类里两个 `showEvent` 会让**后者覆盖前者**（前一个里的不顶宽/预留全失效 ✗）。
        现在改成普通方法，由唯一的 `showEvent` 调用（`_apply_roi_caps` 在那里调）。
        """
        try:
            self._apply_roi_caps()
        except Exception:
            pass
        # ★ 第 4 次修改：show 之后布局才定稿，这里再压一次两块的高度（幂等），
        #   否则 .ui 里写死的老高度会让「框选」按钮上方留一大片空白。

    def _apply_roi_caps(self):
        """★ 批次7 目标1-M1a 第 2 次修改：按算子声明的 ui["roi"] 调整「ROI 区域」的控件显隐。

        数据驱动（不在 dialog 里为某个节点写 if）：
            full      绘制 + 继承上游 + X/Y/W/H（缺省，老算子全是这个）
            draw_only 只显示「绘制」
            draw_sync 只显示「绘制 / 框选」（X/Y/W/H 与「继承上游」都藏起来 —— 图像裁剪用）
            none      整块「ROI 区域」都不显示
        ★ 非 full 的三种都**强制「绘制」**（因为「继承上游」被隐藏了；否则会继承上游的整图，
          让"画的框"白画）。
        """
        cap = self._roi_cap()
        if getattr(self, "roi_draw", None) is None:
            return
        # 防重入：_apply_roi_caps 里会 setChecked（触发 toggled → _update_roi_params_visibility）
        if getattr(self, "_in_apply_roi_caps", False):
            return
        self._in_apply_roi_caps = True
        try:
            self._apply_roi_caps_inner(cap)
            # ★ 批次7 目标1-M1b：「点选对应点」那一行也按能力声明摆显隐
            self._apply_pick_caps()
        finally:
            self._in_apply_roi_caps = False

    def _apply_roi_caps_inner(self, cap):
        if cap != "full" and not self.roi_draw.isChecked():
            self.roi_draw.setChecked(True)      # 触发 _update_roi_params_visibility，先摆好默认态
        self._update_roi_params_visibility()
        if cap == "full":
            return
        # 非 full：藏掉「继承上游」以及它专用的两行（外扩 / 继承自）
        if getattr(self, "roi_inherit", None) is not None:
            self.roi_inherit.setVisible(False)
        # ★ M1b：外扩 / 继承自 的孤儿 UI 已删，这里不再需要摆显隐
        if cap in ("draw_sync", "none"):
            # ★ 第 16 次修改（用户 2026.12.4）：「裁剪节点也要有 X/Y/W/H」——
            #   框选给初值、X/Y/W/H 精调（和「图像平移」等节点完全一样的位置）。
            #   ⇒ draw_sync **保留** roi_params_widget / btn_roi_toggle；
            #     只有 "none"（整块 ROI 都不用）才隐藏。
            if cap == "none":
                if getattr(self, "roi_params_widget", None) is not None:
                    self.roi_params_widget.setVisible(False)
                if getattr(self, "btn_roi_toggle", None) is not None:
                    self.btn_roi_toggle.setVisible(False)
            # ★ 第 4 次修改（用户 2026.12.4）：「ROI创建」这一整行也没意义 —— 裁剪只有
            #   「框了才裁」一种可能，留着单选反而让人以为能选。连它的 label 一起藏。
            for name in ("label_2", "roi_draw", "roi_inherit"):
                w = getattr(self, name, None) or self.ui.findChild(QWidget, name)
                if w is not None:
                    w.setVisible(False)
        if cap == "none":
            # ★★ 批次7 目标1-M1b（用户 2026.12.5：没用到的不该占位置）：
            #   **整块「ROI区域」都不显示**。原来只逐个藏了 roi_draw / btn_select
            #   —— 漏了「沿用上游」（甚至被强制切到绘制态时反而会被显示出来），
            #   也没藏 groupBox 本体与提示行 ⇒ 会剩一个孤零零的按钮占着位置。
            #   ★ 物理删不行：这份 .ui 是全部 20 个节点共用的（平移 / 滤波 / 阈值…
            #   都要「框选」）⇒ 只能按节点隐藏；隐藏后布局自动收掉，视觉上等同删除。
            # ★ M2 第 2 次修改：算子把参数搬进了这个组（ui["params_group"]="math"，
            #   组标题已改成「图像运算」）⇒ **整组不能藏**，只藏 ROI 的那几件东西。
            _params_here = str((getattr(getattr(self, "spec", None), "ui", None) or {})
                               .get("params_group") or "") == "math"
            if not _params_here and getattr(self, "roi_group_box", None) is not None:
                self.roi_group_box.setVisible(False)
            if _params_here:
                for _nm in ("roi_rows_widget", "roi_buttons_widget",
                            "roi_params_widget", "hint_basic"):
                    _w = getattr(self, _nm, None) or self.ui.findChild(QWidget, _nm)
                    if _w is not None:
                        _w.setVisible(False)
            for name in ("roi_draw", "btn_select", "btn_use_upstream", "hint_basic"):
                w = getattr(self, name, None) or self.ui.findChild(QWidget, name)
                if w is not None:
                    w.setVisible(False)

    def _update_roi_params_visibility(self):
        """根据“ROI创建”的单选框状态(绘制 / 继承上游)，控制"框选"按钮、展开按钮与参数区域的显示与隐藏"""
        # ★ M1a 第 5 次修改（2026.12.4）：两态**宽高一致** —— 隐藏时保留占位尺寸。
        #   放在本函数入口（每次切换都会调用）⇒ 不会被别处重设 sizePolicy 抹掉。
        for _nm in ("roi_params_widget", "roi_buttons_widget"):
            _w = self.ui.findChild(QWidget, _nm)
            if _w is not None:
                _sp = _w.sizePolicy()
                _sp.setRetainSizeWhenHidden(True)
                _w.setSizePolicy(_sp)
        # 选择的是 绘制roi_draw 时
        if self.roi_draw.isChecked():
            # 将"ROI参数"按钮展示出来
            self.btn_roi_toggle.setVisible(True)
            if not self.roi_params_widget.isVisible():
                # 把 XYWH 展示出来
                self.roi_params_widget.setVisible(True)
                # 改变 "ROI参数"的图标
                self.btn_roi_toggle.setText("ROI参数 ▲")
            # 只有手绘 ROI 才需要"框选"
            if self.btn_select:
                self.btn_select.setVisible(True)
            # ★ 第 4 次修改：「沿用上游」也只有手绘（绘制）时才用得上
            if getattr(self, "btn_use_upstream", None) is not None:
                self.btn_use_upstream.setVisible(True)
            # 手绘 ROI 用不到"外扩"和"继承自"
            # ★ M1b：外扩 / 继承自 的孤儿 UI 已删，这里不再需要摆显隐
        else:
            # 选中的是 继承（= 全图）时，隐藏下面的内容
            self.roi_params_widget.setVisible(False)
            self.btn_roi_toggle.setVisible(False)
            # 继承 = 全图，"框选"（手动画 ROI）没有意义，和 XYWH 一起藏起来；
            # 这一整行都空了之后，外层布局会自动把这段高度收掉。
            if self.btn_select:
                self.btn_select.setVisible(False)
            # ★ 第 4 次修改：继承时「沿用上游」也要一起藏（否则它孤零零留在下面，用户报过）
            if getattr(self, "btn_use_upstream", None) is not None:
                self.btn_use_upstream.setVisible(False)
            # ★ 批次7 目标1-M1a 第 3 次修改：「继承」= 全图 ⇒ 「外扩」「继承自」都不再有意义
            # ★ M1b：外扩 / 继承自 的孤儿 UI 已删，这里不再需要摆显隐
        # ★ 第 10 次修改：显隐会改整块 sizeHint ⇒ 切换「绘制/继承」后再固化一次
        if hasattr(self, "_pin_roi_layout"):
            self._pin_roi_layout()

    def _apply_roi_layout(self):
        """★★ 第 12 次修改（2026.12.4）：把 ROI 参数区排成 **DPI 无关** 的 2×4 网格（幂等）。

        用户 4 轮验收失败后定下的规矩（见方案 §4.11）：
          · UI 尺寸一律 `sizeHint()` / 字体度量派生，**不写死像素**；
          · 对齐靠 **QGridLayout 的列**（两行共享列宽），不靠"把标签宽度锁成某个数"；
          · 判据只断言**对齐关系**（X 与 W 同列），不断言数值。

        ★ 前几轮为什么失败（删除的旧做法，见日志「清理清单」）：
          · `setFixedWidth(17)` / `setFixedSize(87, 28)` 这类**写死像素** ⇒ 用户真机是 125% 缩放
            （DPI=120），字体与控件放大 25%，写死的值装不下 ⇒ 反而更乱；
          · 两个独立 QHBoxLayout ⇒ 两行列宽互不相干 ⇒ 天然会错位。
        """
        grid = getattr(self, "_roi_grid", None)
        if grid is None:
            grid = self.ui.findChild(QGridLayout, "gridLayout_roi")
            self._roi_grid = grid
        labels = [w for w in (getattr(self, _n, None) for _n in
                              ("label_x", "label_y", "label_w", "label_h")) if w is not None]
        spins = [w for w in (getattr(self, _n, None) for _n in
                             ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h")) if w is not None]
        # ① 标签：只设对齐方式（右对齐⇒冒号整齐）；
        #   ★ **不锁宽度** —— 列宽由网格统一决定，锁了反而在别的 DPI 下不对。
        for w in labels:
            w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w.setMinimumWidth(0)
            w.setMaximumWidth(16777215)      # Qt 默认上限（不是设计像素值）
        # ② 微调框：宽度上限取**自己的 sizeHint**（DPI 派生，不是写死像素）
        #   ⇒ 网格列不会被拉宽，框的左边缘也就不会漂；同时不会被压成 0（取消历史那套 Ignored）。
        for w in spins:
            _hint_w = max(w.sizeHint().width(), w.minimumSizeHint().width())
            if not w.property("_soft_ready"):
                # ★ 未被 `_apply_soft_range` 接管时才自己定宽（否则会把它那套 sizeHint+12 覆盖掉）
                w.setMinimumWidth(0)
                w.setMaximumWidth(_hint_w)
            _sp = w.sizePolicy()
            _sp.setHorizontalPolicy(QSizePolicy.Fixed)
            _sp.setVerticalPolicy(QSizePolicy.Fixed)
            w.setSizePolicy(_sp)
        # ③ 网格本身：列 4（spacer）吃掉所有多余宽度 ⇒ 列 0~3 始终贴左、宽度不变 ✓
        if grid is not None:
            for _c in range(4):
                grid.setColumnStretch(_c, 0)
            grid.setColumnStretch(4, 1)
            _fm = QFontMetrics(self.font())
            # 第 13 次修改（独立复审 P1）：原来 setSpacing(max(4, h // 5)) 实测被压成 4px
            #   => Y: 标签紧贴 X 的数值框、四道间隙全是 4px，视觉上极挤
            #   （用户很可能就是把这看成「错位」）。=> 改为列间距加大、行间距紧凑，
            #   两档都按字体度量派生（100% 约 9~10px / 125% 约 10px），不写死像素。
            grid.setHorizontalSpacing(max(10, _fm.height() // 3))
            grid.setVerticalSpacing(max(2, _fm.height() // 8))
            grid.setContentsMargins(0, 0, 0, 0)
        self._roi_aligned = True
    def _pin_roi_layout(self):
        """★ 第 12 次修改（2026.12.4）：在**任何可能引发重排的出口**统一对齐一次（幂等）。

        出口清单：`showEvent`（★「连线后再打开窗口」走这里）、`_fill_roi_spins`（填值）、
        `_show_info_hint`（提示显隐）、`_update_roi_params_visibility`（切继承/绘制）、
        `_update_shape_layout`（切形状）。
        → 内部已经不再写死像素（全部 sizeHint / 字体度量派生）。
        """
        try:
            self._apply_roi_layout()
        except Exception as exc:      # ★ 别静默吞（教训：except 吞 NameError 会伪装成"没生效"）
            import sys as _sys
            _sys.stderr.write("_pin_roi_layout 失败: %r\n" % (exc,))
    def _update_shape_layout(self, shape_text):
        """根据形状下拉框当前选中的文字，动态更新参数框的标签名与排布。

        ★ 第 8 次修改（用户 2026.12.4 实机报的两个 bug）：
          · 圆时提示文案只应有 **3 个参数（X/Y/R）** —— 那处文案在 `on_use_upstream()`
            里按形状拼（原来写死 4 个 ✗）。
          · 圆时 **X / Y / R 要排成一行（3 列）**：原来 R（= label_w / spin_roi_w）
            留在**第 2 行第 1 列**，而第 2 行第 2 列（H 那格）被隐藏 ⇒ 视觉上
            「R 标签在最左、数值框在半空」，用户实测截图报「R 和参数框离得远」✗
          ⇒ 做法：圆时把 label_w / spin_roi_w **移进第 1 行布局的末尾**
            （QBoxLayout.addWidget 会自动把它们从原布局里摘下）；
            矩形时**插回第 2 行的开头两位**（W / H）✓

        ★★ 第 12 次修改（2026.12.4）：布局已换成**单一 2×4 网格**（`gridLayout_roi`），
        —— 网格的列宽由**两行共享** ⇒ 圆态把 H 两格隐藏后，R（原 W）**仍在第 0 列**
        ⇒ 与 X **天然同列** ✓ 不需要再把控件在两个布局之间搬来搬去（那正是旧 bug 的来源）。
        """
        # ★★ 第 9 次修改（2026.12.4，用户实机报 3 个对齐 bug）——**推翻第 8 次的 removeWidget 做法**：
        #   第 8 次为了让第 2 行"只留 R + 框"而**把 H 那两格从布局里摘掉**（removeWidget）⇒
        #   副作用是**第 2 行的 sizeHint 变了**（少两个控件）⇒ 窗口宽度从 294 撑到 315，
        #   加上 `spin` 带 stretch ⇒ 整行位置漂移（实测 136→147）✗ 这就是"运行后 R 跳到 Y 位"。
        #   ⇒ 现在改成：**永远不增删控件**，圆态只把 H 两格 `setVisible(False)` 并
        #     `retainSizeWhenHidden(True)` **保留占位** ⇒ sizeHint 恒定 ⇒ 窗口不变宽 ⇒ 位置不漂 ✓
        #     （R 的框仍在第 2 行第 1 列 ⇒ 与 X 的框天然对齐 ✓，右侧空两格不影响观感）
        for _w in (getattr(self, "label_h", None), getattr(self, "spin_roi_h", None)):
            if _w is not None:
                _sp = _w.sizePolicy()
                _sp.setRetainSizeWhenHidden(True)
                _w.setSizePolicy(_sp)
        if shape_text == "圆":
            # 圆：W 那格改名 R；H 那两格**隐藏但保留占位**
            self.label_w.setText("R:")
            self.label_h.setVisible(False)
            self.spin_roi_h.setVisible(False)
        else:
            # 矩形：2×2 正常展示
            self.label_w.setText("W:")
            self.label_h.setVisible(True)
            self.spin_roi_h.setVisible(True)
        # ★★ 第 12 次修改：形状切换后**再对齐一次**。
        #   圆态把 H 两格隐藏后，网格第 2/3 列的最小宽会变，但 **X 与 W 共享第 0 列、Y 与 H 共享第 2 列**
        #   ⇒ 对齐关系天然成立；这里只是把"宽度上限"重新按 sizeHint 定一次。
        self._apply_roi_layout()
        # ★ 第 16 次修改：圆态的第三个框是半径 R（上限 = max(图宽, 图高)），
        #   与矩形的 W（上限 = 图宽）不同 ⇒ 换形状后按记住的输入图尺寸重算一次。
        _sz = getattr(self, "_roi_img_size", None)
        if _sz is not None:
            self._apply_roi_soft_limits(_sz[0], _sz[1])
        # ★ 这里**不要**调 layout().activate()：实测它会让窗口按新 sizeHint
        #   立刻 adjustSize（矩形态从 294 撑到 417 ✗）—— 换行由 Qt 在下一个事件循环
        #   自动重排即可，界面上看不出延迟；用例需要立即拿到 geometry 时自己 activate。

    def refresh_size(self):
        """允许外部主窗口在加载图片后，手动触发对话框重新计算尺寸"""
        if self.main_window:
            # 优先用"这个节点实际会收到的图"的尺寸（沿图像源绑定追到起点那张）——
            # 这样"图像源绑到图片源"的节点，ROI 尺寸跟着上游那张图，而不是主窗口当前图
            # ★ 2b（2026.12.4）：逐级求值（与 _load_params 里预览图同一份口径）
            frame = _node_preview_frame(self.main_window, self.node)

            # 如果拿到静态图片
            if frame is not None:
                h, w = frame.shape[:2]
                # 直接强制赋值，避免被 node.params 里可能存在的旧值覆盖
                # ★ 第 12 次修改：同样屏蔽信号 —— 否则这里也会触发 "提交 ⇒ 布局重算"。
                for _w2, _v2 in ((self.spin_roi_w, w), (self.spin_roi_h, h)):
                    _w2.blockSignals(True)
                    try:
                        _w2.setValue(_v2)
                    finally:
                        _w2.blockSignals(False)
                # ★ 第 16 次修改：换图后阈值跟着新图尺寸走
                self._apply_roi_soft_limits(w, h)

            # 如果当前是摄像头或视频流
            elif self.main_window.cap is not None and self.main_window.cap.isOpened():
                stream_w = self.main_window.cap.get(cv2.CAP_PROP_FRAME_WIDTH)
                stream_h = self.main_window.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
                if stream_w > 0 and stream_h > 0:
                    for _w2, _v2 in ((self.spin_roi_w, int(stream_w)),
                                     (self.spin_roi_h, int(stream_h))):
                        _w2.blockSignals(True)
                        try:
                            _w2.setValue(_v2)
                        finally:
                            _w2.blockSignals(False)
                    # ★ 第 16 次修改：视频/相机同样按流分辨率设阈值
                    self._apply_roi_soft_limits(int(stream_w), int(stream_h))
        # ★ 批次7 目标1-M1b 第 2 次修改：换图 / 换视频之后，对应点的"自动"框要按**新图尺寸**
        #   重填默认角点、上下限也跟着新图走（否则旧图尺寸会一直挂在那里）。
        # ★ 第 3 次修改：由 `_fill_point_spins()` 自己判「有没有真图」（没图 ⇒ 全部 -1）
        self._fill_point_spins()
        self._apply_point_soft_limits()

    # "框选"按钮触发的功能
    def on_select_click(self):
        """点击框选按钮：检查图片或视频/摄像头帧，调出框选窗口，回填坐标"""

        img_bgr = None # 用来存放最终要传给 ROISelectDialog 用于框选的BGR 格式图片数据的
        timer_paused = False # 视频刷新定时器，用来判断什么时候截取视频的一帧用来框选区域

        # 获取当前选中的形状类型
        shape_text = self.shape_combo.currentText()

        # 优先取"这个节点实际会收到的图"——沿它声明的"图像源"往上追到起点：
        # 绑了"图片源"就用图片源那张图，没绑就用主窗口当前那张图。
        # （这样图库里没有图片、只放了"图片源"节点时，框选也能用——用户实测报过这里弹提示。）
        if self.main_window is not None:
            # ★ 2b（2026.12.4）：框选底图也用逐级求值 —— 否则在裁剪/缩放的下游节点框选时，
            #   看到的是"原图"、框出来的坐标却要作用于"裁剪后的图"，框选位置必然对不上。
            img_bgr = _node_preview_frame(self.main_window, self.node)

        # 还是没有静态图，但有开启的摄像头/视频流
        if img_bgr is None and self.main_window is not None \
                and self.main_window.cap is not None and self.main_window.cap.isOpened():
            # 为了框选画面时画面不跳动，先暂定主窗口的视频刷新定时器
            timer = self.main_window.timer
            if timer is not None and timer.isActive():
                timer.stop()
                timer_paused = True

            # 捕获当前最新的一帧
            ret, frame = self.main_window.cap.read()
            if ret:
                img_bgr = frame
            else:
                # 如果读取失败，需要恢复定时器并给出提示
                if timer_paused:
                    timer.start(30)
                QMessageBox.warning(self, "提示", "视频/摄像头读取失败，无法获取当前画面！")
                return

            # 抓取完成，立刻恢复主窗口的视频刷新
            if timer_paused:
                timer.start(30)

        # 没有图片/视频，也没有打开摄像头
        if img_bgr is None:
            QMessageBox.warning(self, "提示", "请先导入图片或打开摄像头/视频！")
            return

        # 弹出框选窗口，将主窗口的 静态图片/视频帧 传进去
        select_dialog  = ROISelectDialog(img_bgr, self, shape_text)

        # 如果用户点击了“确定”，获取坐标并填入输入框
        if select_dialog .exec_() == QDialog.Accepted:
            x, y, w, h = select_dialog .get_roi()
            self.spin_roi_x.setValue(x)
            self.spin_roi_y.setValue(y)

            # 根据形状类型，正确回填 R (W) 和 H
            if shape_text == "矩形":
                self.spin_roi_x.setValue(x)
                self.spin_roi_y.setValue(y)
                self.spin_roi_w.setValue(w)
                self.spin_roi_h.setValue(h)
            elif shape_text == "圆":
                # 将圆心(x,y)和半径R(r)转换为外接矩形包围盒 =====
                # x,y是圆心，w是半径r
                cx, cy, r = x, y, w
                self.spin_roi_x.setValue(int(cx - r))  # 左上角 X
                self.spin_roi_y.setValue(int(cy - r))  # 左上角 Y
                self.spin_roi_w.setValue(int(2 * r))  # 宽度 = 2R
                self.spin_roi_h.setValue(int(2 * r))  # 高度 = 2R


    def update_result_count(self, data):
        """根据接收到的 data 数据更新直线数量显示"""
        if not self.label_result_count:
            # 检查 label 控件是否存在
            return
        # 只要当前节点是直线，就统计 data 里元组长度为 4 的数据（即直线数据）
        if self.node and self.node.name == "直线识别":
            # 节点存在 且 节点名字为"直线"
            if data is not None:
                # 如果 data 存在
                #           累加                         判断是否为元组                判断长度为4(起点(x,y),终点(x,y))
                line_count = sum(1 for item in data if isinstance(item, tuple) and len(item) == 4)
                self.label_result_count.setText(str(line_count)) # 设置 label 的内容，类型为str
            else:
                self.label_result_count.setText("0") # 如果 data 没有数值，则填 0
        else:
            self.label_result_count.setText("0") # 节点不存在，也填 0


if __name__ == '__main__':
    # 创建 Qt 应用
    app = QApplication(sys.argv)

    # 读取测试图片：读不到就用自动生成的测试图（黑图什么都测不出来）
    test_img_path  = 'image/lena.png'
    test_img  = cv2.imread(test_img_path )
    if test_img  is None:
        print(f"找不到图片，改用自动生成的测试图: {test_img_path }")
        from core.Detector import make_test_image
        test_img  = make_test_image()

    # 创建一个模拟的"主窗口"对象
    # 测试对话框需要访问 main_window.current_static_image，
    # 这里我们用 MockMainWindow 模拟这个属性
    class MockMainWindow:
        def __init__(self, img):
            self.current_static_image = img # 把图片赋给这个属性
            self.cap = None
            self.video_processing_mode = "continuous"
            self.video_step_node = None

        # 占位函数，防止调用时抛出 AttributeError
            # 添加 staticmethod 复制出现 "方法可能为 'static' 及未使用的形参" 的警告
        @staticmethod
        def update_frame():
            print("[Mock主窗口] 执行视频帧更新 (调用 update_frame)")

        @staticmethod
        def _display_image(img):
            print(f"[Mock主窗口] 显示图片，尺寸: {img.shape}")

        @staticmethod
        def _execute_static(frame, mode, node=None):
            # 配置窗口的"执行 / 连续执行"现在统一走主窗口的 _execute_static
            node_name = node.name if node is not None else "-"
            print(f"[Mock主窗口] _execute_static，模式: {mode}，节点: {node_name}")
            return []  # 模拟返回检测结果数据

        @staticmethod
        def _update_execution_log(exec_info):
            print(f"[Mock主窗口] 刷新执行日志，共 {len(exec_info)} 行")

        @staticmethod
        def _run_flow_pipeline_step(frame, node):
            # 单步执行现在返回 (图, 数据, 一行日志)，和主窗口保持一致
            print(f"[Mock主窗口] 执行单步检测，节点名: {node.name}")
            return frame, [], []

        @staticmethod
        def _run_flow_pipeline(frame):
            # 连续执行返回 (图, 数据, 日志列表)
            print("[Mock主窗口] 执行完整流程图检测")
            return frame, [], []

    mock_main_window = MockMainWindow(test_img )

    # 创建一个模拟的流程图节点
    class MockNode:
        def __init__(self):
            self.params = {}
            self.name = "模拟检测节点"

    mock_node = MockNode()

    # 实例化参数配置对话框，将模拟的主窗口和节点传进去
    dialog = LineParamsDialog(parent=None, node=mock_node, main_window=mock_main_window)
    dialog.setWindowTitle("直线查找 - 框选测试窗口")
    dialog.resize(390, 560)

    # 显示对话框
    dialog.show()

    sys.exit(app.exec_())