from PySide2 import QtWidgets
from PySide2.QtWidgets import (
    QApplication, QMessageBox, QDialog, QFileDialog
)
# 打开主窗口，显示小窗口，模体ui窗口，设置流程图画布，导入文件
from PySide2.QtUiTools import QUiLoader # 导入ui
from PySide2.QtGui import QIcon    # QIcon 设置图标、QImage 显示图像（QBrush/QColor 随"日志红字"搬去 core/flow_engine.py）
from PySide2.QtCore import QTimer, Qt, QPointF, QObject, QSize # 图像显示需要设置线程，不然打开摄像头后ui界面会卡死（QObject：批次6 目标2-M1 信号宿主用）

import cv2
import os

from core.Detector import DetectorShape
from widgets.FlowChart import NodeItem, EdgeItem, FlowchartView, node_topleft_for_center
from widgets.FlowPages import FlowPageManager, block_group_drag
# ★ 批次6 目标5-M2：顶部按钮图标（SVG 优先，缺文件自动回退 QPainter 图案）
from widgets.node_visuals import make_icon
# ★ 批次6 目标3-M2：帮助页（逻辑全在 widgets\help_panel.py，这里只 import 两个入口）
from widgets.help_panel import install_help_panel, refresh_help
from ui.LineParamsDialog import LineParamsDialog
from ui.CircleParamsDialog import CircleParamsDialog
from ui.GrayParamsDialog import GrayParamsDialog
from ui.GenericProcessDialog import GenericProcessDialog
from widgets.ImageGraphicsView import ImageGraphicsView
from widgets.ImageGalleryWidget import ImageGalleryWidget
# ★ 再导出（别当"废 import"删）：用例把 main 当**聚合入口**读 `m.KIND_SOURCE` 与 `m.result_bbox`
#   —— `dsh_m3_video_check.py` / `dsh_m4_camera_check.py` / `dsh_source_check.py`（2026.10.15 收尾时踩过：
#   我按"没人 import 了"把它们删掉 ⇒ 3 套用例直接 AttributeError，门禁当场抓出来）。
from core.NodeRegistry import KIND_SINK, KIND_SOURCE, get_spec, result_bbox
# ★ 批次5 目标2 收尾（2026.10.15）：`deque` / `json` / `time` / `read_image` / `QBrush` / `QColor` /
#   `KIND_SOURCE` / `SOURCE_KEY` / `result_bbox` / `run_validation` / `node_level_param_keys` /
#   `SAVE_OVERLAY` / `SOURCE_*` / `close_all_recordings` / `set_*_provider` 这些名字**只被搬进 Mixin 的方法用过**，
#   已随各自的方法搬到 `core/flow_engine.py` · `core/project_store.py` · `services/*_service.py`，这里不再重复导入。
from ops.sink.OutputOps import close_recording
# ★ 批次5 目标2：下面三行 import 里的 `VIDEO_ROI_KEY` / `LOG_ERROR_MARK` 是**故意的再导出** ——
#   用例里有 `m.VIDEO_ROI_KEY`（dsh_m4_camera_check.py），而且 main 一直是"聚合入口"；
#   搬进 Mixin / core 的模块级常量仍然从 main 读得到 ⇒ **别当成"没用的 import"删掉**。
from core.param_store import ParamStoreMixin, VIDEO_ROI_KEY
from core.project_store import ProjectStoreMixin
from core.flow_engine import FlowEngineMixin, LOG_ERROR_MARK, chain_has_multi_input
from services.camera_service import CameraMixin
from services.video_service import VideoMixin
from services.gallery_service import GalleryMixin
from services.undo_service import UndoMixin    # ★ 批次5 目标4：撤销 / 重做（第 7 个 Mixin）


# ★ 批次6 目标5-M2b：顶部按钮**只显示图标**（文字进 tooltip）
#   ⇒ 尺寸再收一档：80x52 → **55x55**（用户 2026.10.27 拍板）
TOP_BUTTON_W, TOP_BUTTON_H = 50, 50

# ★ 批次6 目标5-M2：顶部 8 个按钮 → 图标 key（用户 2026.10.27 提供的 icons/button_icons/）
TOP_BUTTON_ICONS = {
    "menu_button": "menu",
    "open_button": "import_image",
    "btn_step_execute": "step_run",
    "btn_continuous_execute": "run_all",
    "save_project_button": "save_project",
    "open_project_button": "load_project",
    "btn_undo": "undo",
    "btn_redo": "redo",
}
TOP_ICON_SIZE = 45   # 按钮图标 30×30（方案 §8.2 的两档之一）

# ★ 批次6 目标7-M3（2026.12.2 用户要求）：顶部按钮**去灰底**，观感与图库工具栏一致
#   ★ `QPushButton` **没有 `autoRaise`**（那是 QToolButton 的）⇒ 只能走 QSS；
#   配色与 `widgets/gallery_icons.py::BTN_QSS` 保持同一套（hover #e6e6e6 / pressed #d8d8d8）。
TOP_BTN_QSS = (
    "QPushButton{background:transparent;border:none;}"
    "QPushButton:hover{background:#e6e6e6;border-radius:4px;}"
    "QPushButton:pressed{background:#d8d8d8;border-radius:4px;}"
    "QPushButton:disabled{background:transparent;border:none;}"
)

# ★ 批次6 目标5-M2b：按钮**只显示图标**，原文字挪到 **tooltip**
TOP_BUTTON_TEXTS = {
    "menu_button": "菜单",
    "open_button": "导入图片",
    "btn_step_execute": "单步执行",
    "btn_continuous_execute": "连续执行",
    "save_project_button": "保存项目",
    "open_project_button": "导入项目",
    "btn_undo": "撤销",
    "btn_redo": "重做",
}


def _apply_top_button_size(host):
    """顶部按钮：统一尺寸 + 装图标 + **只显示图标（文字进 tooltip）**；找不到的跳过。

    ★ 目标5-M1：尺寸 100x90 → 80x52；
    ★ 目标5-M2：图标 24×24（SVG 优先、缺文件回退灰方块；失败只是没图标，不崩）；
    ★ 目标5-M2b：**只显示图标**（`setText("")`）+ **tooltip = 原文字**；尺寸 80x52 → **44x44**。
      （`.ui` 里的 text 保留不动，只在运行时清空 ⇒ 想看原文字改这里即可）
    """
    names = ("menu_button", "open_button", "btn_step_execute", "btn_continuous_execute",
             "save_project_button", "open_project_button", "btn_undo", "btn_redo")
    for nm in names:
        btn = host.main_window.findChild(QtWidgets.QPushButton, nm)
        if btn is not None:
            btn.setStyleSheet(TOP_BTN_QSS)                     # ★ 目标7-M3：去灰底（保 hover/pressed）
            btn.setFixedSize(TOP_BUTTON_W, TOP_BUTTON_H)
            btn.setText("")                                    # ★ 只显示图标
            _tip = TOP_BUTTON_TEXTS.get(nm)
            if _tip:
                btn.setToolTip(_tip)                           # ★ 原文字进 tooltip
            try:
                key = TOP_BUTTON_ICONS.get(nm)
                if key:
                    btn.setIcon(make_icon(key, size=TOP_ICON_SIZE))
                    btn.setIconSize(QSize(TOP_ICON_SIZE, TOP_ICON_SIZE))
            except Exception:
                pass   # 图标失败不影响按钮功能


uiloader = QUiLoader()


class MainWindow(CameraMixin, VideoMixin, GalleryMixin, FlowEngineMixin, ParamStoreMixin, ProjectStoreMixin,
                 UndoMixin):
    # 视频 / 摄像头也当成一个"图片槽"，参数单独存一份，与图片的运行参数分开
    VIDEO_ROI_KEY = "video"

    # ==================================================================
    # 对话框出口（批次5 目标2 加）：凡"要弹窗"的地方都从这里走。
    # 为什么要收口：目标2 把一批方法搬进 Mixin（新模块），方法体里的全局名
    # 会在**新模块**里解析 —— 如果里面直接写 QMessageBox / QFileDialog，
    # 用例对 main 模块打的补丁（m.QMessageBox = FakeMB / m.QFileDialog = FakeFD）
    # 就失效了；收口到这几个薄壳之后，补丁照旧生效、行为一字不变。
    # ==================================================================
    def _warn(self, title, text):
        """统一"警告"出口（父窗口固定是主窗口）"""
        QMessageBox.warning(self.main_window, title, text)

    def _info(self, title, text):
        """统一"提示"出口（父窗口固定是主窗口）"""
        QMessageBox.information(self.main_window, title, text)

    def _ask_open_path(self):
        """选一个方案文件来打开（取消返回空串）"""
        path, _ = QFileDialog.getOpenFileName(
            self.main_window, "打开方案", "",
            "VisionFlowNode 方案 (*.vfproj);;所有文件 (*.*)")
        return path

    def _ask_save_path(self, default_name):
        """选一个方案保存路径（取消返回空串）"""
        path, _ = QFileDialog.getSaveFileName(
            self.main_window, "保存方案", default_name,
            "VisionFlowNode 方案 (*.vfproj);;所有文件 (*.*)")
        return path

    def _ask_dir(self):
        """选一个文件夹（取消返回空串）"""
        return QFileDialog.getExistingDirectory(self.main_window, "选择文件夹")

    def __init__(self):
        # 设置主窗口
        self.main_window = QUiLoader().load('main.ui')
        self.detector = DetectorShape()

        # 摄像头相关参数
        self.cap = None # 视频捕获对象
        self.timer = None # 刷新定时器
        self.camera_id = 0  # 默认摄像头ID，可通过设置菜单修改
        self._is_video_file = False  # 标记当前打开的是否为视频文件
        # 用于视频 / 摄像头的单步执行状态
        self.video_processing_mode = "continuous"  # "continuous" 表示连续执行，"step" 表示单步执行
        self.video_step_node = None  # 当前单步执行的节点对象

        # 存储当前加载的静态图片，用于删除方框后恢复原图
        self.current_static_image = None

        # 当前图片的标识，用于"参数和检测结果按图片分别保存"
        # 静态图片用 id(原图)；视频/摄像头统一用 VIDEO_ROI_KEY；None 表示还没有显示过任何图片/视频
        self.current_image_key = None
        # {id(原图): 文件路径}：把"图片标识"从内存 id 换成文件路径（跨会话稳定、可进方案文件）
        self._frame_paths = {}
        # "运行全部"执行期间为 True：此时执行日志**逐张累积**而不是每张覆盖
        self._log_accumulate = False
        # 用户在图库里**主动删掉**过的图片路径：以后执行时不要再自动加回图库（删了又回来是 bug）
        self._removed_paths = set()
        # 批量执行的"停止"标志：菜单里的"停止"把它置 True，分片循环每片之前检查一次
        self._batch_stop = False
        # ★ 批次5 目标3："运行全部"的**分片上下文**（None = 当前没有批量在跑）——
        #   一条记录装住这一批的进度 + "开始时的画面 / 选中项"（跑完要还原）。
        #   为什么必须是 self 上的字段：分片之间要过一遍事件循环，函数里的局部变量活不过去。
        self._batch_state = None
        # 视频"自动播放"（勾了"自动切换"时点执行就按原帧率连续播）：定时器 + 两个状态标志
        self._video_timer = None
        self._video_playing = False
        self._video_tick_running = False

        # 相机源（目标3-M4，2026.10.7）——相机是**无界流**：没有帧游标、没有末尾、不循环，
        # 所以单独一个"正在出相机画面"的标志；_video_timer 与视频播放共用（同一时刻只播一种）。
        self._camera_playing = False
        # 一轮执行**只读一次**相机：读到的这一帧既当流程起点、又给"相机源"节点当输入
        # （否则一次执行会从设备里抠走两帧，画面和实际算的不是同一张）。
        self._camera_round = 0
        self._camera_frame_round = -1
        self._camera_round_frame = None
        # 当前 self.cap 对应的相机编号（换编号时才知道要不要重开设备）
        self._camera_device_id = None
        # 方案 A（用户 2026.10.7 拍板）：相机源节点**复用主窗口相机** —— 主窗口注入一个
        # "取最新一帧"的取帧器，节点自己不碰设备（局部导入，避免与"注册表 ← 分类模块"的顺序纠缠）。
        from ops.source.CameraSourceOps import set_camera_frame_provider
        set_camera_frame_provider(self._latest_camera_frame)
        # 输出类节点（M5「输出图像」）的"文件名默认值"要跟着"输入图片的文件名"走：
        # 节点自己拿不到图片路径（run() 只收到图像数组），所以由主窗口在每一轮执行前准备好，
        # 这里注入一个"取这一轮来源图片名"的取名字器（做法与上面那套一致）。
        self._current_input_name = ""
        # "带检测叠加"那张图（只有"输出图像"节点、而且保存内容选了叠加时才会有值）
        self._current_overlay_frame = None
        # "这一轮的执行上下文"：哪个节点、来源是图片/视频/相机、源帧率多少
        # （输出节点要靠它决定"自动"档存图片还是存视频、录制文件的标称帧率）
        self._round_info = {}
        self._bind_output_providers()

        # 每张图片上一次的执行结果缓存
        # 结构：{图片标识: {"frame": 画好检测结果的图, "data": 检测数据, "exec_info": 执行日志}}
        # 切换回某张图片时，如果这里存着它上一次的结果，就直接显示出来，不用再点执行按钮
        self.result_cache = {}

        # ★ 参数校验（批次4 目标4）：这一轮里"哪些节点的参数被自动纠正过什么"。
        #   键 = id(节点)、值 = 说明列表；每轮 _run_nodes 开头清空，
        #   执行日志的"结果数据"列末尾会把说明追上去 —— 值被改了必须让用户看见。
        self._param_corrections = {}

        # 执行日志表格的"节流"状态：
        # 视频模式下 update_frame 每 30ms 跑一次，而真刷一次表格要清空行、再为每个
        # 单元格 new 一个 QTableWidgetItem，每帧重建会明显拖慢画面。
        # 这里记住"上一次真正刷进表格的内容"和刷新时刻。
        self._exec_log_signature = None
        self._exec_log_flush_time = 0.0

        # 初始化选中节点变量，用来显示当前单击选中的节点
        self.selected_node = None

        # 保存主窗口最后一次的检测结果，用来显示直线检测的结果
        self.last_detected_data = None

        # 通过 findChild 找到被 tab 包裹的 graphicsView_video 控件
        # self.videoLabel = self.main_window.findChild(QtWidgets.QLabel, "video")
        # 原本使用的是 QLable 控件，现在改成使用graphicsView控件，方便对图片进行缩放，绘制ROI区域等
        view_video = self.main_window.findChild(QtWidgets.QGraphicsView, "graphicsView_video")
        if view_video:
            parent_layout = view_video.parentWidget().layout()
            if parent_layout:
                # 实例化自定义视图 ImageGraphicsView 类
                new_view = ImageGraphicsView(view_video.parentWidget())
                # 原地替换，保留布局拉伸比例
                parent_layout.replaceWidget(view_video, new_view)
                view_video.deleteLater()
                # 保存新控件的引用
                self.image_view = new_view

        # ★ 批次6 目标4-M1：图片信息条（尺寸 | 坐标 | RGB），挂在图片视图的鼠标/换图回调上
        try:
            from widgets.image_info_bar import install_image_info_bar
            # ★ 4.1.2：左键解放（拖动改中键）+ 开鼠标跟踪 —— ★ 只在这个主界面实例上启用，
            #   ImageGraphicsView 的类默认行为不变（参数窗口的 ROI 左键画框照旧）。
            if getattr(self, "image_view", None) is not None:
                self.image_view.enable_main_interaction()
            install_image_info_bar(self)
        except Exception:
            pass


        # 通过 findChild 获取文本 label 控件
        # 显示当前选中的流程图节点文本 lbl_current_node
        self.current_node_label = self.main_window.findChild(QtWidgets.QLabel, "lbl_current_node")

        # 通过 findChild 获取按钮控件名字Name
        # 打开摄像头
        # 关闭摄像头 或者 关闭图片
        # 打开图片
        self.open_button = self.main_window.findChild(QtWidgets.QPushButton, "open_button")
        # 顶部"菜单"按钮（main.ui 里一直有这个按钮，但从来没接过槽）
        self.menu_button = self.main_window.findChild(QtWidgets.QPushButton, "menu_button")
        # 单步执行按钮 btn_step_execute
        self.btn_step = self.main_window.findChild(QtWidgets.QPushButton, "btn_step_execute")
        # 连续执行按钮 btn_continuous_execute
        self.btn_continuous = self.main_window.findChild(QtWidgets.QPushButton, "btn_continuous_execute")


        # 设置按钮的点击 clicked 槽事件
        self.open_button.clicked.connect(self.open_file) # 导入图片或者视频
        _apply_top_button_size(self)  # ★ 目标5-M1/M2b：顶部按钮统一 44x44 + 只图标 + tooltip
        self.btn_step.clicked.connect(self.on_step_execute) # 单步执行
        self.btn_continuous.clicked.connect(self.on_continuous_execute) # 连续执行
        if self.menu_button:
            # 点"菜单"按钮 = 把菜单栏里的菜单弹出来（效果和点菜单栏一样）
            self.menu_button.clicked.connect(self._show_menubar_menu)

        # 顶部那两个显眼的按钮（main.ui 里新加的：保存项目 / 导入项目）：
        # 功能和菜单栏"方案 → 保存方案 / 打开方案"完全一样，只是位置更显眼
        self.save_project_button = self.main_window.findChild(
            QtWidgets.QPushButton, "save_project_button")
        self.open_project_button = self.main_window.findChild(
            QtWidgets.QPushButton, "open_project_button")
        if self.save_project_button:
            self.save_project_button.clicked.connect(self.save_project)
        if self.open_project_button:
            self.open_project_button.clicked.connect(self.open_project)


        # 主窗口关闭后清空摄像头内存
        self.main_window.closeEvent = self.close_event

        # 点击设置->摄像头设置后 弹出 新窗口
        self.main_window.action.triggered.connect(self.set_camera_id)

        # 方案（.vfproj）的保存 / 加载：菜单"方案"下的三个动作
        # 注意：方案文件路径是**按页面**记的（page["project_path"]），不是窗口级别的——
        # 新建的页面没有对应文件，"保存方案"会弹窗让用户选路径，绝不会覆盖别的页面的文件。
        self.last_source = None     # 最近打开的图片来源 {"kind": "image"/"video", "path": ...}
        self.action_open_project = self.main_window.findChild(QtWidgets.QAction, "action_open_project")
        self.action_save_project = self.main_window.findChild(QtWidgets.QAction, "action_save_project")
        self.action_save_project_as = self.main_window.findChild(QtWidgets.QAction, "action_save_project_as")
        if self.action_open_project:
            self.action_open_project.triggered.connect(self.open_project)
        if self.action_save_project:
            self.action_save_project.triggered.connect(self.save_project)
        if self.action_save_project_as:
            self.action_save_project_as.triggered.connect(self.save_project_as)

        # 创建树控件
        self.tree = self.main_window.tree
        # ★ 批次6 目标2-M1c：树按**像素平滑滚动**（与执行日志表格一致）
        try:
            self.tree.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
            self.tree.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        except Exception:
            pass
        # ★ 批次6 目标2-M2：树里的节点 / 分组 / 测试 / 「新建项目」都装 16×16 图标
        #   （实现放 widgets\node_visuals.py：绘制与 QIcon 都在那一层；★ 画布右键菜单**不加**图标）
        try:
            from widgets import node_visuals as _node_visuals
            self._tree_icon_count = _node_visuals.install_tree_icons(self.tree)
        except Exception:
            self._tree_icon_count = 0
        # 树控件 tree 绑定双击事件，双击实现在画布view中创建方框流程图
        self.main_window.tree.itemDoubleClicked.connect(self._on_tree_double_click)

        # ★ 批次6 目标2-M1：树上方「展开/折叠 + 搜索框」（★ 控件**在 main.ui 的「工具箱」Tab 页里**，此处只接线；
        #   过滤/折叠逻辑都写成**模块级函数**，不新增 MainWindow 方法 ⇒ 不碰 dsh_t5g2_api_check 白名单）
        # ★ M1c：「无匹配节点」提示控件**已删除**（用户：无匹配时下方不显示节点即可，不需提示，避免挤变形）
        _install_tree_search(self.main_window, self.tree)

        # ★ 批次6 目标2-M3：左面板折叠把手（逻辑在 widgets\FlowPages.py，这里只挂一行）
        try:
            from widgets.FlowPages import install_toolbox_collapse
            install_toolbox_collapse(self.main_window)
        except Exception:
            pass

        # ★ 批次6 目标5-M3：图库工具栏图标（逻辑在 widgets/gallery_icons.py，这里只挂一行）
        try:
            from widgets.gallery_icons import install_gallery_icons
            install_gallery_icons(self)
        except Exception:
            pass

        # ★ 批次6 目标3-M2：帮助页（「当前结果」Tab 的第 2 页；逻辑在 widgets\help_panel.py）
        try:
            install_help_panel(self)
        except Exception:
            pass

        # ★ 批次6 目标3-M3：可拖分界线（左树 | 画布 | 右侧两个 QSplitter；逻辑在 widgets\FlowPages.py）
        try:
            from widgets.FlowPages import install_main_splitter
            install_main_splitter(self.main_window)
        except Exception:
            pass


        # 流程图初始化，按照 FlowChart 中的 TestWindow 类的内容进行初始化和编写具体内容
        # 初始化节点和连线列表
        self.flow_nodes = []  # 存放所有方框
        self.flow_edges = []  # 存放所有连线

        self.current_dialog = None  # 用于记录当前是否打开了配置窗口

        # 启用左侧树控件的拖拽功能
        self.main_window.tree.setDragEnabled(True) # 拖动使能，可以拖动里面树枝控件
        self.main_window.tree.setDefaultDropAction(Qt.CopyAction) # 拖拽时的行为是“复制”，而不是“剪切”
        block_group_drag(self.main_window.tree) # ★ 目标2-M3c：树干(顶层项)不许拖到画布（逻辑在 widgets\FlowPages.py）

        # 改为"浏览器式"多页面流程图
        """页面管理（标签页、添加/删除页面、每页自己的方框和连线）都封装在 FlowPages.py 的FlowPageManager 类里，
        这里只把控件和两个回调交给它。"""
        self.flow_page_mgr = FlowPageManager(
            self.main_window.findChild(QtWidgets.QTabWidget, "flowWidget"),
            view_factory=lambda parent: FlowchartView(parent, main_window=self),
            on_page_switched=self._on_flow_page_switched,
            on_page_close_requested=self._confirm_close_flow_page,
        )
        # ★ 批次5 目标4：撤销 / 重做（**必须在 setup() 之前** —— 建页时会回调换页，
        #   而换页要清空撤销栈；另外这一步也会把 .ui 里的四项控件接上线并置灰）
        self._init_undo()
        self.flow_page_mgr.setup()
        # "当前页"的引用：换页时由 _on_flow_page_switched 整体替换，
        self._bind_current_flow_page()
        # ★ 目标4：撤销栈也是"每页一条" ⇒ 这里把当前栈绑到第一页那个（setup 期间换页回调里也会绑）
        self._bind_undo_stack_for_page()


        # 使用 QTableWidget 表格控件来显示运行日志，控件名字 Name 为 execution_log
        self.execution_log = self.main_window.findChild(QtWidgets.QTableWidget, "execution_log")
        if self.execution_log:
            # ★ 批次6 目标3-M1（2026.10.18）：日志表**显示 4 列**（序号 / 时间 / 模块 / 结果数据）
            #   「图像源」列按用户要求**不再显示**（"删除日志列表中图像源这个内容…节省空间"）；
            #   ★ 实现上保留第 4 列的数据、只是**隐藏**（setColumnHidden）——
            #     因为十几套老用例直接读 item(r, 3) / item(r, 4) 做断言，真删列会让它们全部失明；
            #     视觉上与"删掉"完全一致（表头不显示、不占宽度）。
            self.execution_log.setColumnCount(5)
            self.execution_log.setHorizontalHeaderLabels(
                ["序号", "时间", "模块", "图像源", "结果数据"])
            self.execution_log.setColumnHidden(3, True)
            # ★ 批次6 目标3-M1 第 2 次修改（3.1.2，2026.10.18）：列宽 —— 用户
            #   「结果数据的宽度能否大一点，现在的字体很多被隐藏了」。
            #   序号 / 时间 / 模块 固定宽（够放下表头与内容），**结果数据列拉伸填满剩余宽度**，
            #   这样窗口变大时它跟着变宽，不再到处省略号。隐藏的「图像源」列不参与分配。
            _hdr = self.execution_log.horizontalHeader()
            for _col, _wpx in ((0, 52), (1, 142), (2, 84)):
                _hdr.setSectionResizeMode(_col, QtWidgets.QHeaderView.Fixed)
                self.execution_log.setColumnWidth(_col, _wpx)
            _hdr.setSectionResizeMode(3, QtWidgets.QHeaderView.Fixed)     # 图像源（隐藏列）
            _hdr.setSectionResizeMode(4, QtWidgets.QHeaderView.Stretch)   # 结果数据（自适应填充）
            # ★ 表内**全部居中**（表头 + 单元格；单元格在 _update_execution_log 里逐项设）
            self.execution_log.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
            # 设置只读，不能修改内容
            self.execution_log.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            # 隐藏最左侧的垂直表头（行号）
            self.execution_log.verticalHeader().setVisible(False)
            # ★ 批次5目标5-M2（2026.10.16）：日志表格**按像素滚动**。默认是 `ScrollPerItem`（一滚一行），
            #   用户实测："日志表格的滚动条不能连续滚动，每一只能移动固定的距离。"
            self.execution_log.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
            self.execution_log.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)


        # 初始化 图像预览进度条 QListWidget 控件，控件名字 Name 为 image_gallery
        self.image_gallery = self.main_window.findChild(QtWidgets.QListWidget, "image_gallery")
        if self.image_gallery:
            # 实例化逻辑类，传入 UI 控件自身
            self.gallery_widget = ImageGalleryWidget(self.image_gallery)
            # 连接图库点击信号到主窗口的显示函数
            self.gallery_widget.image_selected.connect(self._on_gallery_image_selected)
            # 点图库时顺便知道"这张图来自哪个文件"，用来同步"图片源"节点的路径
            self.gallery_widget.image_path_selected.connect(self._on_gallery_path_selected)
            # 工具栏（main.ui 里摆好、由 ImageGalleryWidget 收编）的几个信号
            self.gallery_widget.add_requested.connect(self.open_file)
            self.gallery_widget.add_folder_requested.connect(self.add_folder_to_gallery)
            self.gallery_widget.delete_requested.connect(self.delete_gallery_item)
            self.gallery_widget.run_all_requested.connect(self.run_all_images)
            # 菜单"停止"（急停）；"运行选中"在 v1.17 改成"范围模式"的选择（工具栏下拉框），不再直接执行，
            # 所以这里只接 stop。
            self.gallery_widget.stop_requested.connect(self.stop_batch)
            # ★ 批次5 目标3 修正：「自动切换」在**批量开始时定格**，所以批量跑着的时候拨它不影响
            #   正在跑的这一批（否则会"半途开始吐画面、最后停在最后一张"，用户 2026.10.15 报的就是这个）。
            #   这里只接一个薄处理器：批量进行中 + 与定格值不一致时，写一行短提示。
            self.gallery_widget.auto_switch_changed.connect(self._on_auto_switch_changed)


    def open_file(self):
        """点击打开按钮后弹出文件选择框，可以选择图片或者视频进行导入"""
        '''
        QFileDialog.getOpenFileNames()函数（注意结尾有 s，表示可以多选）:
        parent:main_window, 
        caption:打卡的界面的名字, 
        dir:默认选择的文件目录(默认不选择), 
        filter:文件类型过滤器, 中间用;;隔开
        option:对话框选项标注
        返回 file_path, _ :选中文件的绝对路径；选择的文件的名称(_表示忽略)
        '''
        file_paths, _ = QFileDialog.getOpenFileNames(
            self.main_window,
            "选择图片或视频",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff);;视频文件 (*.mp4 *.avi *.mkv);;所有文件(*.*)"
        )
        if not file_paths:
            # 用户点了取消，或者一个文件都没有选中
            return

        # 无论当前是播放摄像头还是视频，先关闭释放资源
        self.close_camera()

        # 把选中的文件按后缀分成 图片 / 视频 两类（"打开文件"只负责选图片和视频，不管文件夹）
        image_exts = ('.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff')
        video_exts = ('.mp4', '.avi', '.mkv')
        image_paths = [p for p in file_paths
                       if os.path.isfile(p) and p.lower().endswith(image_exts)]
        video_paths = [p for p in file_paths
                       if os.path.isfile(p) and p.lower().endswith(video_exts)]

        # 1、选中了视频：只播放视频（视频和静态图片不能混着处理）
        if video_paths:
            if image_paths:
                # 同时选了图片和视频时只播放视频，避免静态图片和视频状态互相干扰
                QMessageBox.information(
                    self.main_window, "提示",
                    "选中的文件里既有图片又有视频，这里只播放视频，图片已忽略。"
                )
            if len(video_paths) > 1:
                # 一次只能播放一个视频，多选的只打开第一个
                QMessageBox.information(
                    self.main_window, "提示",
                    "一次只能播放一个视频，将打开第一个：\n" + os.path.basename(video_paths[0])
                )
            video_path = video_paths[0]
            # 处理视频文件
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                # 如果读取视频失败，则弹出小窗口警告
                QMessageBox.warning(self.main_window, "错误", "无法打开视频文件")
                return
            self.cap = cap
            self._is_video_file = True
            # 记下最近打开的来源（方案文件里会记它，便于知道参数属于哪张图/哪个视频）
            self.last_source = {"kind": "video", "path": video_path}

            # 视频是独立的一个"图片槽"，把各节点的运行参数切到它自己那一份
            self._switch_image_params(self.VIDEO_ROI_KEY)

            # 启动定时器循环读取视频帧，每隔 30ms 自动执行一次 update_frame
            if self.timer is not None:
                # 清除旧的定时器
                self.timer.stop()
                self.timer = None
            self.timer = QTimer()  # 创建新的定时器
            # 绑定处理函数
            self.timer.timeout.connect(self.update_frame)  # type:ignore
            self.timer.start(30)  # 30帧fps
            return

        # 2、选中了图片：批量导入（一张也可以）
        #    用户要求：读不出来的图片直接跳过，不弹任何提示
        if image_paths:
            loaded = []
            for image_path in image_paths:
                loaded.extend(self.import_image_path(image_path))

            if not loaded:
                # 一张都没读进来：静默结束（不弹提示）
                return

            # 记下最近打开的来源（方案文件里会记它）
            self.last_source = {"kind": "image", "path": loaded[0][1]}

            # 批量导入时主画面默认显示第一张，其余的点击图库缩略图切换
            # 新导入的图片还没有执行过，所以这里只显示原图
            self._show_static_image(loaded[0][0])
            if hasattr(self, "gallery_widget"):
                # 顺便把第一张点亮，让"图像源 (n/N)"标签显示正确
                self.gallery_widget.select_frame(loaded[0][0])

            # 如果此时刚好有配置窗口开着，通知它刷新尺寸为图片的实际大小
            if self.current_dialog and self.current_dialog.isVisible():
                self.current_dialog.refresh_size()
            return

        # 3、剩下的都是不支持的类型
        QMessageBox.warning(self.main_window, "错误", "不支持的文件格式")


    # ------------------------------------------------------------------
    # 方案（.vfproj）保存 / 加载
    # ------------------------------------------------------------------
    PROJECT_FORMAT = "VisionFlowNode.project"
    PROJECT_VERSION = 1

    def _add_node_to_page(self, page, name, pos, mark_dirty=True):
        """
        在指定页里建一个节点（拖拽添加与加载方案共用）。
        :param mark_dirty: 加载方案时传 False —— 从文件读进来的内容不算"未保存的改动"
        """
        node = NodeItem(name, pos)
        page["view"].flow_scene.addItem(node)
        # 方框被拖动时：刷新连线 + 把这一页标记成"有改动"
        node.positionChanged.connect(lambda *_, n=node: self._on_node_moved(page, n))  # type:ignore
        page["nodes"].append(node)
        # ★ 目标4：记下它的初始坐标（拖动撤销要知道"拖动前在哪"）
        self._undo_remember_node(node)
        if mark_dirty:
            self.flow_page_mgr.mark_dirty(page)
        return node

    def _add_edge_to_page(self, page, start_node, end_node, start_port=None, mark_dirty=True):
        """在指定页里连一条线（同一对起终点不重复连；★ M2a：一个节点只接受**一个输入**）"""
        for edge in page["edges"]:
            if edge.start_node == start_node and edge.end_node == end_node:
                return None
        # ★ 批次6 目标1-M2a「输入点唯一防线」（用户 2026.10.17 实测："图片源和相机源同时接到
        #   灰度节点上，运行后执行的是相机源"）：一个节点的输入点只能接一条线 —— 第二条直接拒绝，
        #   并提示用户改用"参数 → 图像源绑定"（执行/渲染路径**不弹 QMessageBox**）。
        # ★ 批次7 目标1-M2：改成**按节点的能力声明**放行 —— 只有声明了 max_inputs>1 的多输入节点
        #   才允许接第 2 条；单输入节点的拒绝文案**一字未改**（老用例 dsh_t6_m2_check ㉑ 仍认它）。
        spec_end = get_spec(getattr(end_node, "name", ""))
        max_in = max(1, int(getattr(spec_end, "max_inputs", 1) or 1))
        inbound = [e for e in page["edges"] if e.end_node == end_node]
        if len(inbound) >= max_in:
            if max_in <= 1:
                self._append_log_hint(
                    "节点「{0}」只接受一个输入；如需第二路数据请用『参数 → 图像源绑定』".format(
                        getattr(end_node, "name", "")))
            else:
                self._append_log_hint(
                    "节点「{0}」最多接受 {1} 路输入".format(
                        getattr(end_node, "name", ""), max_in))
            return None
        edge = EdgeItem(start_node, end_node, start_port)
        page["view"].flow_scene.addItem(edge)
        page["edges"].append(edge)
        if mark_dirty:
            self.flow_page_mgr.mark_dirty(page)
        return edge

    def _on_node_moved(self, page=None, node=None):
        """方框被拖动：刷新连线，并把所在页面标记成"有改动" """
        self.flow_page_mgr.mark_dirty(page or self.flow_page_mgr.current_page)
        self.update_all_edges()
        if node is not None:
            # ★ 目标4：拖动也进撤销栈 —— 拖动期间这个信号连发很多次，`_undo_note` 会攒成
            #   "一次拖动 = 一条命令"（停下 0.4 秒后提交），所以这里每帧调用不会把栈撑爆。
            self._undo_note("move_pending", node)


    # ==================================================================================
    # 数据流引擎（数据层 / 渲染层分离）
    #
    # 和以前"每个节点都从最初那份 clean_img 切一块"相比，这里改了两件事：
    #
    #   1、数据层与渲染层彻底分开
    #      · 数据层：out_images —— 每个节点执行完都留下一份"图像输出"，下游按
    #        "图像源"绑定去取；只有处理类算子（灰度）会产出和输入不同的图像；
    #      · 渲染层：_render_display() 最后统一把结果和 ROI 框画在一份副本上，
    #        画出来的绿线 / 红圆永远不会回流，所以"直线→圆"时圆看不见直线画的线。
    #
    #   2、影响必须由算子声明
    #      · 检测类算子的输出图像 = 输入图像（原样透传，连副本都不建）；
    #      · 检测类想影响下游，唯一合法通道是"ROI 继承"：下游把 ROI创建 选成继承，
    #        引擎用 NodeRegistry.result_bbox() 把上游结果算成包围盒，当作下游的 ROI。
    # ==================================================================================


    def close_event(self,event):
        """窗口关闭时释放摄像头 + **收尾正在录制的视频文件**（否则文件没 release、打不开）"""
        self._close_recordings("关闭程序")
        self.close_camera()
        event.accept() # 允许窗口关闭

    def _show_menubar_menu(self):
        """点击顶部"菜单"按钮：把菜单栏里的菜单弹出来（效果和点菜单栏一样）"""
        # 优先用 .ui 里那个 menubar 控件；万一 QUiLoader 没把它设成菜单栏，再退回 menuBar()
        menubar = self.main_window.findChild(QtWidgets.QMenuBar, "menubar")
        if menubar is None:
            menubar = self.main_window.menuBar()
        actions = menubar.actions() if menubar is not None else []
        if not actions:
            return
        menu = actions[0].menu()
        if menu is None:
            return
        menu.exec_(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def set_camera_id(self):
        """设置摄像头ID(数字)"""
        loader = QUiLoader()
        widget = loader.load('SetCameraID.ui')
        '''
        # 直接使用widget打开窗口，这样显示的窗口是非模态的，同时可以操作main_window
        widget.show()
        widget.exec()
        '''
        if widget is None:
            return

        dialog = QDialog(self.main_window)
        # 使用QDialog相对于新创了一个新窗口，不是设计的ui窗口，所以窗口名Title需要重新设置，大小可以继承widget
        dialog.setWindowTitle("设置摄像头ID")
        dialog.setModal(True)  # 模态，SetCameraID窗口显示后main窗口不能使用
        dialog.setAttribute(Qt.WA_DeleteOnClose)  # 关闭后自动销毁

        # 将 widget 嵌入 dialog，不使用布局；相对于继承SetCameraID的布局，move()表示新窗口在原窗口的位置
        widget.setParent(dialog)
        widget.move(0, 0)

        # 禁止用户缩放对话框（保持固定大小）
        dialog.setFixedSize(widget.size())

        # 获取输入框和确定按钮
        line_edit = widget.findChild(QtWidgets.QLineEdit, "ID")
        ok_button = widget.findChild(QtWidgets.QPushButton, "SetID")
        if line_edit and ok_button:
            # 预填当前摄像头ID
            line_edit.setText(str(self.camera_id))

            def on_ok():
                """确定按钮槽函数：验证并保存摄像头ID"""
                id_str = line_edit.text().strip()
                if not id_str:
                    QMessageBox.warning(dialog, "输入错误", "摄像头ID不能为空")
                    return
                try:
                    new_id = int(id_str)
                    if new_id < 0:
                        raise ValueError
                    self.camera_id = new_id
                    dialog.accept()  # 关闭对话框
                except ValueError:
                    QMessageBox.warning(dialog, "输入错误", "请输入一个有效的非负整数")

            ok_button.clicked.connect(on_ok)
        else:
            # 如果UI中找不到对应控件，给出提示
            QMessageBox.warning(dialog, "界面错误", "未找到输入框或确定按钮，请检查SetCameraID.ui")

        # 模态显示（窗口打开后不能在动其他窗口），直到用户关闭
        dialog.exec_()

    def add_flow_node(self, name, pos):
        """拖拽 / 双击添加节点：加到"当前页"（真正建节点在 _add_node_to_page）

        ★ 本方法是**底层 API**（用例会用它造任意名字的节点来量尺寸）⇒ **此处不校验名字**；
          "树干 / 非节点项不许建节点"的闸门设在**用户入口**（树双击 / 右键菜单 / `dropEvent`）。
        """
        node = self._add_node_to_page(self.flow_page_mgr.current_page, name, pos)
        # ★ 2026.12.13 用户问题①/②：新建节点**物化默认参数**（直线查找需要，否则运行与编辑层各用一套缺省）
        try:
            from core.node_defaults import apply_new_node_defaults
            apply_new_node_defaults(self, node)
        except Exception:
            pass
        self._undo_note("add_node", node)   # ★ 目标4：记一条"新建节点"命令
        # ★ 批次6 目标1-M1：画布 = 固定大画布；这一页**还没"跟过内容"**且已经有节点
        #   （= 新建页首次出现内容 / 刚导入的方案）⇒ 视口**跟到内容**；否则只做
        #   "向右下兜底增长"（原点恒 (0,0) ⇒ 其它节点的视口坐标不变、画面不跳）
        view = self.flow_page_mgr.current_page.get("view")
        if view is not None and hasattr(view, "_apply_canvas_rect"):
            if not getattr(view, "_content_positioned", True) and self.flow_nodes:
                view.goto_content_or_topleft()
                view._content_positioned = True
            else:
                view._apply_canvas_rect()
        return node

    def add_edge(self, start_node, end_node, start_port=None):
        """从蓝点开始生成一条曲线（同一对起终点不重复连）"""
        edge = self._add_edge_to_page(self.flow_page_mgr.current_page, start_node, end_node, start_port=start_port)
        self.update_all_edges()  # 刷新一次画面，刷新出曲线
        # ★ 批次6 目标1-M1：连线增删不影响画布矩形（两端都挂在节点上），这里只是兜底重算一次
        view = self.flow_page_mgr.current_page.get("view")
        if view is not None and hasattr(view, "_apply_canvas_rect"):
            view._apply_canvas_rect()
        if edge is not None:
            # ★ 目标4：记一条"新建连线"命令（`None` = 这对起终点已经连过了 ⇒ 什么都没发生，不记）
            self._undo_note("add_edge", edge)
        return edge

    def delete_flow_node(self, node_to_delete):
        """实现删除与需要删除的节点相连接的曲线"""
        if node_to_delete not in self.flow_nodes:
            # 检测节点是否存在
            return
        # ★ 目标4：**先**记命令（`_undo_note` 要在删之前把节点状态与相关连线采集下来），再删
        self._undo_note("remove_node", node_to_delete)
        # 删掉的如果是"输出图像"节点，它正在录制的文件要先收尾（否则是一个打不开的半个文件）
        spec = get_spec(getattr(node_to_delete, "name", ""))
        if spec is not None and spec.kind == KIND_SINK:
            message = close_recording(id(node_to_delete), "节点已删除")
            if message:
                self._append_log_hint(message)
        edges_to_remove = []
        for edge in self.flow_edges:
            # 找出任何起点或终点是当前要删除节点的连线
            if edge.start_node == node_to_delete or edge.end_node == node_to_delete:
                edges_to_remove.append(edge)
        for edge in edges_to_remove:
            # 遍历刚才找出来的待删除连线列表
            self.main_window.graphicsView.flow_scene.removeItem(edge) # 从画布上擦除这条线的图像
            self.flow_edges.remove(edge) # 从数据列表里清空这条线的记录
        self.main_window.graphicsView.flow_scene.removeItem(node_to_delete) # 把这个方块本身从画布上彻底抹去
        self.flow_nodes.remove(node_to_delete) # 从列表中移除节点记录
        # ★ 2026.12.12 复审修正轮：删的是「顶点查找」这类带卡尺编辑的节点时，
        #   主画布上的旧卡尺手柄必须立刻消失（否则会留在画布上被当成当前节点参数）。
        try:
            from widgets.caliper_edit import clear_caliper_editor, sync_caliper_editor
            if getattr(self, "selected_node", None) is node_to_delete:
                self.selected_node = None
            clear_caliper_editor(self)
            sync_caliper_editor(self)
        except Exception:
            pass
        self.flow_page_mgr.mark_dirty()  # 删了东西，这一页就算"有改动"
        self.update_all_edges() # 刷新画面
        # ★ 批次6 目标1-M1：删节点只会让内容变小（画面不会跳），顺手兜底重算一次画布矩形
        _view = self.flow_page_mgr.current_page.get("view")
        if _view is not None and hasattr(_view, "_apply_canvas_rect"):
            _view._apply_canvas_rect()
        # ★ 批次6 目标6-P1：删掉的是**活源节点**（相机源/视频源）时，
        #   设备不能漏着——停播 +（确认本页没有别的活源才）释放 + 清画布。
        #   撤销删除也走这里（命令 undo 后同样会调），一处覆盖两个入口。
        try:
            from services import live_source_service as _lss
            _lss.on_node_removed(self, node_to_delete)
        except Exception:
            import traceback
            traceback.print_exc()

    def update_all_edges(self):
        """可更新的边缘连接曲线，移动方框后曲线会跟着移动"""
        for edge in self.flow_edges:
            # 遍历所有已存在的连线
            try:
                edge.update_positions()  # 命令这条连线执行自身的刷新方法
            except RuntimeError:
                # 这条连线（或它两端的方框）已经被 Qt 销毁了——典型场景是"打开方案"时
                # 把旧页面的场景 clear() 掉。这里跳过就行，不然一次刷新就会把程序崩掉。
                continue


    def _on_tree_double_click(self, _item, _column):
        """双击左侧树节点时触发（数据抓取阶段）。

        ★ 批次6 目标2-M3：加**两层判据**，树干 / 非节点项（如「新建项目」）**不许建节点**：
          ① 顶层项（树干）= 交给 Qt 默认的展开 / 折叠；
          ② 名字不在注册表里 ⇒ 直接返回（兜住测试树干、以后任何非节点项）。
        ★ 名称**当场拷成 Python 字符串**再延迟传给创建函数（QTreeWidgetItem 只是 C++ 指针，
          槽函数执行前可能已被销毁 ⇒ 不能长期持有，见 2026.10.2 的教训）。
        """
        if _item is None:
            return
        # ① 顶层 = 树干 ⇒ 不建节点（双击行为 = Qt 的展开 / 折叠）
        try:
            if _item.parent() is None:
                return
            node_name = str(_item.text(0) or "")
        except RuntimeError:
            return                      # 项已被销毁
        if not node_name:
            return
        # ② 不在注册表里 ⇒ 不是节点（树干 / 「新建项目」/ 未知项）
        if get_spec(node_name) is None:
            return
        # 延迟 1 毫秒的，把“文本数据”而不是“C++对象”传给创建函数，然后触发创建方框的功能
        QTimer.singleShot(1, lambda: self._create_node_from_name(node_name))

    def _create_node_from_name(self, name, pos=None):
        """
        建一个节点 —— ★ **两个入口共用**：左侧树双击 / 右键画布空白处（批次6 目标1-M4）。

        :param name: 节点名
        :param pos: `None` = **树双击的老行为**（第一个在 (80,80)，之后沿上一节点往下 180，
                    ★ M1 把起始点从 20,20 改到 80,80；这条逻辑本次**一字未改**）；
                    给了坐标 = **右键画布建节点**：用户拍板"**节点中心对齐鼠标点击处**"，
                    建完还要**自动选中 + 滚动到可见**。
        """
        # ★ 批次6 目标2-M3：**未注册的名字一律不建节点**（树干 / 「新建项目」/ 拼错的名字）
        #   —— 与 `_on_tree_double_click` 的第 ② 层判据同源；右键菜单的清单本来就来自注册表 ✓
        if get_spec(name) is None:
            return None
        if pos is not None:
            node = self.add_flow_node(name, node_topleft_for_center(name, pos))
            # ★ M4：自动选中（`setSelected` 会触发 selectionChanged → `on_node_selected`，
            #   底部"当前选中的节点"文字也随之更新）+ 滚动到可见（`ensureVisible` 自带画布边界夹取）
            try:
                view = self.flow_page_mgr.current_page.get("view")
                if view is not None:
                    # ★ 先取消其它节点的选中：`setSelected(True)` **不会**自动取消别人
                    #   （那是鼠标点击的行为）⇒ 不先清，场景里会同时选中多个，
                    #   而 `on_selection_changed` 取的是 `selectedItems()[0]` ⇒
                    #   "自动选中新节点"就会选中到别人身上去。
                    for other in list(view.flow_scene.selectedItems()):
                        other.setSelected(False)
                node.setSelected(True)          # 选中（触发 selectionChanged → on_node_selected）
                if view is not None:
                    view.ensureVisible(node, 24, 24)   # 滚动到可见（自带画布边界夹取）
                    view.update()
            except RuntimeError:
                pass                      # 节点/视图已销毁（换页瞬间）⇒ 忽略
            return node

        '''计算新方框的摆放坐标'''
        if self.flow_nodes:
            # 第二个或者之后方框的位置
            last_node = self.flow_nodes[-1]
            new_x = last_node.pos().x()  # + 180 # x方向距离增加180
            new_y = last_node.pos().y() + 180  # y方向距离不变
        else:
            new_x, new_y = 80, 80  # 第一个方框的位置（★ 批次6 目标1-M1：20,20 → 80,80，不贴边）

        self.add_flow_node(name, QPointF(new_x, new_y))

    def delete_edge(self, edge_to_delete):
        """删除连接曲线"""
        if edge_to_delete not in self.flow_edges:
            # 判断要删除的曲线线是否还在当前的连线列表中
            return
        self._undo_note("remove_edge", edge_to_delete)   # ★ 目标4：同样先记命令再删
        self.main_window.graphicsView.flow_scene.removeItem(edge_to_delete) # 在画布上删除
        self.flow_edges.remove(edge_to_delete) # 在列表中删除
        self.flow_page_mgr.mark_dirty()  # 删了连线，这一页也算"有改动"
        self.update_all_edges() # 刷新画面

    def on_node_double_clicked(self, node):
        """
        双击流程图方框时触发：弹出这个算子自己的参数窗口。

        路由顺序（批次4 决策 b）：**专用窗口优先，通用窗口兜底**——
        · 直线 / 圆 / 灰度各有专用窗口（灰度那个带"作用于整图"这种特殊开关）；
        · 其余算子只要在注册表里声明了 param_specs（含空表），就走通用窗口
          GenericProcessDialog，界面按参数表自动生成 ⇒ **新增算子不用改这里**。
        """
        spec = get_spec(node.name)
        if node.name == "直线识别":
            self._open_node_dialog(node, LineParamsDialog)
        elif node.name == "圆识别":
            self._open_node_dialog(node, CircleParamsDialog)
        elif node.name == "灰度":
            self._open_node_dialog(node, GrayParamsDialog)
        elif spec is not None and spec.param_specs is not None:
            self._open_node_dialog(node, GenericProcessDialog)
        else:
            # 人脸/颜色这些还没实现的模块：双击保持"无反应"、不弹提示
            pass

    def _open_node_dialog(self, node, dialog_class):
        """
        双击节点时统一的开窗流程。
        顺手记下打开之前的参数：窗口关掉之后如果参数真的变了，就把当前页标记成"有改动"，
        这样关闭这一页时才能提醒用户保存。
        """
        before = dict(node.params)
        # ★ 目标4：参数是**按图片存档**的 ⇒ 记命令时要带上"这是哪张图的参数"
        #   （否则"在 A 图改完 → 切到 B 图 → 撤销 → 切回 A 图"时 A 的参数撤不回来）
        before_key = self.current_image_key
        dialog = dialog_class(self.main_window, node=node, main_window=self)
        # ★ 批次6 目标2-M2 第 2 次修改（2.2.2）：参数窗口的标题栏左上角用**节点自己的图标**
        #   （图案复用 widgets/node_visuals.py 的 SVG（make_icon）⇒ 与画布/树同一图案源；
        #    窗口图标取画布节点绿块同色 #2E9D57、32×32 —— 嫌艳只改这一处颜色即可）
        try:
            from widgets import node_visuals as _nv
            dialog.setWindowIcon(_nv.make_icon(node.name, color="#2E9D57", size=32))
        except Exception:
            pass
        dialog.resize(390, 560)
        self.current_dialog = dialog
        dialog.finished.connect(lambda *_: self._clear_current_dialog())
        dialog.finished.connect(lambda *_: self._mark_dirty_if_params_changed(node, before, before_key))
        dialog.exec_()  # 模态显示

    def _mark_dirty_if_params_changed(self, node, before, image_key=None):
        """参数窗口关掉之后：只有参数确实变了，才把当前页标记成"有改动" """
        if before != dict(node.params):
            self.flow_page_mgr.mark_dirty()
            # ★ 目标4：参数真的变了 ⇒ 记一条"改参数"命令（`before` 是开窗前那份快照；
            #   `image_key` 是"这张图"——参数按图片存档，撤销要按同一张图恢复）
            self._undo_note("set_params", (node, before, image_key))

    def _confirm_close_flow_page(self, page):
        """
        关闭某一页之前的检查（FlowPageManager 的回调）：
        这一页有未保存的改动，就先问"要不要保存方案"；用户点"取消"就放弃关闭。
        :return: True = 可以关；False = 别关
        """
        if not page.get("dirty"):
            # 没有未保存的改动，直接放行，不用打扰用户
            return True
        title = self._page_title(page) or "这一页"

        # 用带中文按钮的对话框（标准按钮在没装 Qt 中文翻译时会显示英文）
        box = QMessageBox(self.main_window)
        box.setWindowTitle("未保存的改动")
        box.setIcon(QMessageBox.Question)
        box.setText("流程图页面“{0}”有改动，关闭前要保存方案吗？".format(title))
        button_save = box.addButton("保存", QMessageBox.AcceptRole)
        box.addButton("不保存", QMessageBox.DestructiveRole)
        button_cancel = box.addButton("取消", QMessageBox.RejectRole)
        box.exec_()

        clicked = box.clickedButton()
        if clicked is button_cancel:
            return False
        if clicked is button_save:
            # 方案文件是"一个文件一页"，所以先把要关的这一页切成当前页再存，
            # 否则会把"当前那一页"存进去、真正要关的这一页反而没保存
            try:
                index = self.flow_page_mgr.tab_widget.indexOf(page["widget"])
                if index >= 0:
                    self.flow_page_mgr.tab_widget.setCurrentIndex(index)
            except RuntimeError:
                pass
            # 保存方案（还没有路径时会弹"另存为"）；保存失败或用户取消 → 不关这一页
            return bool(self.save_project())
        return True

    def _clear_current_dialog(self):
        """对话框关闭时，清除内部持有的引用"""
        self.current_dialog = None


    def on_node_selected(self, node):
        """处理节点选中，当流程图中的节点被单击选中时调用"""
        # 先看流程图页面管理器的状态，别被"别的页面"发出的信号干扰
        mgr = getattr(self, 'flow_page_mgr', None)
        if mgr is not None:
            if mgr.switching:
                # 正在添加 / 删除流程图页面：被删页面的 scene 也会发出选中变化信号，
                # 直接忽略，别让它把"当前页"的选中状态和底部提示文字清掉
                return
            if node is not None and mgr.current_page is not None:
                # 只处理"当前页"画布上选中的节点
                if node.scene() is not mgr.current_page["view"].flow_scene:
                    return

        self.selected_node = node
        if node:
            # 设置文本控件 label 的文本内容，文本控件的 Name 为 current_node_label
            self.current_node_label.setText(f"当前选中的节点为：{node.name}")
        else:
            self.current_node_label.setText("未选中节点")
        # ★ 批次6 目标3-M2：帮助页跟着选中节点走（逻辑在 widgets\help_panel.py）
        refresh_help(self)
        # ★ 批次7 目标3-M1 修复第 2 阶段：主画布卡尺编辑模式跟着选中节点走
        #   （逻辑全在 widgets\caliper_edit.py 的模块级函数里，这里只接线；异常不影响选中）
        try:
            from widgets.caliper_edit import sync_caliper_editor
            sync_caliper_editor(self)
        except Exception:
            pass

    def run_flow_step(self, target_node):
        """
        UI 的"单步执行"统一入口：主界面的"单步执行"按钮、参数窗口的"执行 / 确定"都调它。
        :return: True = 真的执行了；False = 没有可用的图（已经弹过提示）
        """
        # 相机源（M4）：本轮开始（这一轮只读一次相机）+ 真用到相机就先把它打开（没开才开、开着就复用）
        self._begin_camera_round()
        self._ensure_camera_open_for_run(target_node, "step")
        frame, reason, from_source = self._flow_source_frame()
        if frame is None:
            QMessageBox.warning(self.main_window, "提示", reason)
            return False
        # 执行"target_node + 它声明的上游链"；计算、显示、写缓存、刷新日志都在 _execute_static 里完成。
        # 帧来自"图片源兜底"时不把它记成"当前图片"，否则换了图片源的文件还会拿旧图跑。
        self._execute_static(frame, "step", target_node, adopt_frame=not from_source)
        return True

    def run_flow_continuous(self, node=None):
        """
        UI 的"连续执行"统一入口：主界面的"连续执行"按钮、参数窗口的"连续执行"都调它。

        :param node: ★ 2026.12.13（用户问题②）：参数窗口进来的调用传**它自己的节点**，
                     表示"这一轮至少跑到我为止"；主界面按钮不传 ⇒ 沿用老语义
                     （跑到当前选中节点为止）。
        :return: True = 真的执行了；False = 没有可用的图（已经弹过提示）
        """
        # 相机源（M4）：同上（连续执行这一轮也可能只有相机这一个来源）
        self._begin_camera_round()
        self._ensure_camera_open_for_run(None, "continuous")
        frame, reason, from_source = self._flow_source_frame()
        if frame is None:
            QMessageBox.warning(self.main_window, "提示", reason)
            return False
        # 跑完整个流程图；计算、显示、刷新日志表格都在 _execute_static 里完成
        self._execute_static(frame, "continuous", adopt_frame=not from_source, stop_at=node)
        return True

    def on_step_execute(self):
        """点击单步执行按钮时触发：只执行当前选中的节点"""
        # 视频 / 摄像头模式：老行为不变（切单步 + 立刻刷一帧，让用户马上看到效果）
        if self._legacy_camera_preview_active():
            if self.selected_node is None:
                QMessageBox.warning(self.main_window, "提示", "请先在流程图中单击选择一个节点！")
                return
            self.video_processing_mode = "step"
            self.video_step_node = self.selected_node
            self.update_frame()
            return

        if self.selected_node is None:
            # 检测是否选中节点
            QMessageBox.warning(self.main_window, "提示", "请先在流程图中单击选择一个节点！")
            return

        # 静态图：有当前图就用当前图；图库为空但流程里有"图片源"就用它那张（内部判定）
        self.run_flow_step(self.selected_node)

    def _uses_live_source(self):
        """
        这一轮的"取图来源"是不是**活源**（视频 / 相机）—— 批次5目标5-M2（2026.10.16 用户拍板"甲"）。

        判据（任一成立即为活源）：
          · 视频 / 相机**正在播**（`_is_playing()`）；
          · 当前页流程里有**视频源节点**（★ §8.2.7 甲：**只看"节点在不在"，不看它有没有配视频**）；
          · 当前页流程里有**相机源节点、且这一轮真会用到它**（`_camera_used_by`，与执行路径同一个判据）。
        活源流程的"连续执行"语义 = 按视频 / 相机跑（或按帧率播），**不该展开成"跑图库每一张"**。
        """
        if self._is_playing():
            return True
        # ★ §8.2.7 甲（2026.10.16）：**只要流程里有视频源节点就算活源流程**（不看它现在有没有配视频）——
        #   删除视频后 `video_path` 被清空，若这里仍按"有没有配视频"判 ⇒ 判据变假 ⇒ "连续执行"会落进
        #   "跑图库每张"的批量分支（用户实测报的 §8.2.7："点击删除把视频删除了，这时候如果图像列表中有图片，
        #   那么会把这些图片作为检测对象进行执行"）。改成看"节点在不在"之后，删掉视频再点连续执行会走
        #   `run_flow_continuous()`，由 `_flow_source_frame()` **如实提示**"请先导入图片/视频…"，不会偷跑图库。
        if self._video_source_node() is not None:
            return True
        camera = self._camera_source_node()
        if camera is not None and self._camera_used_by(camera, "continuous"):
            return True
        return False

    def on_continuous_execute(self):
        """点击连续执行按钮时触发：按整个流程图顺序执行"""
        # 视频 / 摄像头模式：老行为不变
        if self._legacy_camera_preview_active():
            self.video_processing_mode = "continuous"
            self.video_step_node = None
            self.update_frame()
            return

        # 方案 B（用户 2026.10.6 拍板）：**范围只看下拉框**（运行全部 / 运行选中）——
        # "自动切换"不参与范围判定，它只管"执行时是否跟随选中项"（见 run_all_images）。
        # ★ 批次5目标5-M2（2026.10.16 用户拍板"甲"）：**这一轮真用到视频 / 相机源 ⇒ 不展开成批量**。
        #   批量（逐张跑图库）只对**纯静态图流程**生效；否则"批量逐张刷画布"会和"视频/相机按帧率出画面"
        #   抢同一个画布 —— 用户实测："画布上会同时播放图像列表的图片和视频，可能是每个一帧得进行。
        #   图片播放完成后会继续播放视频"；同时修 ⑦(1)"图像列表中存在图片时，点击连续执行按钮，
        #   不能打开摄像头，而是对图像列表中的图片进行了处理"（**单步本来就不展开批量 ⇒ 两条入口终于一致**）。
        if self._uses_live_source():
            self.run_flow_continuous()
            return
        gallery = getattr(self, "gallery_widget", None)
        # ★ M2 第 6 轮（用户 2026.12.6）：选中链里含**多输入节点**（按 spec.max_inputs >= 2 判，
        #   不认节点名）⇒ 这条链的取图来自它自己的几个输入、与图库无关：
        #   只跑一次、不逐张覆盖源（"运行选中 / 运行全部"对这条链都不生效）。
        if chain_has_multi_input(self, self.selected_node):
            self.run_flow_continuous()
            self._append_log_hint(
                "当前链含多输入节点：按各输入自己的图执行一次（不逐张跑图像列表）")
            return
        if gallery is not None and gallery.count() > 0 and gallery.scope_all():
            self.run_all_images("continuous")
            return

        # 范围 = "运行选中"（或图库为空）→ 走单张。先把"图片源"节点同步到图库里当前选中的那一张，
        # 否则流程会按图片源节点里上次留下的路径去跑（范围说"当前"，跑的却是上一张）。
        if gallery is not None and gallery.count() > 0:
            entries = gallery.items()
            idx = gallery.current_index()
            if 0 <= idx < len(entries) and entries[idx][2]:
                self._sync_source_nodes_to_path(entries[idx][2])

        # 静态图 / "图片源"兜底
        self.run_flow_continuous()


    # （原 `run_selected_image()` 已于 2026.10.7 删除 —— 决策 f / 目标5-M1：
    #   "运行选中"的范围早就改由工具栏下拉框决定（下拉框只做选择、执行只由单步/连续执行触发），
    #   这个函数既没有任何 UI 入口、也没有任何用例引用，留着只会让"范围到底谁说了算"变含糊。）


    # 流程图多页面（页面管理在 FlowPages.py）
    def _bind_current_flow_page(self):
        """把 FlowPageManager 里"当前页"的视图 / 方框 / 连线 / 提示 label 绑到主窗口上"""
        page = self.flow_page_mgr.current_page
        if page is None:
            return
        self.main_window.graphicsView = page["view"]
        self.flow_nodes = page["nodes"]
        self.flow_edges = page["edges"]
        self.current_node_label = page["label"]
        # ★ 目标4：把这一页所有节点的坐标记成"基准"（从方案读进来的节点也能撤回到原位置）
        for node in page["nodes"]:
            self._undo_remember_node(node)

    def _on_flow_page_switched(self, new_page, old_page):
        """
        流程图换页时被 FlowPageManager 回调：
        存旧页节点参数 → 绑定新页 → 取新页节点参数 → 刷新当前图片。
        （标签页本身的增删、右键菜单都在 FlowPages.py 里）
        """
        # ★ 批次5 目标4（2026.10.15 修正）：撤销栈**按页面各一条**，换页**不清空**历史 ——
        #   用户实测口径："在一个页面画好流程图 → 切到另一页画 → 回到第一页后撤销按钮失去了作用"。
        #   绑定放在 `_bind_current_flow_page()` 之后（那时"当前页"已经换好了），
        #   顺带把已删页面的栈丢掉。导入 / 新建的页面第一页用到时栈是空的 = 以导入那一刻为基准。
        # ★ 2026.12.12 复审修正轮：先强制退出卡尺编辑（旧页面的手柄绝不能留在新页面上）
        try:
            from widgets.caliper_edit import clear_caliper_editor
            clear_caliper_editor(self)
        except Exception:
            pass
        self._bind_undo_stack_for_page()
        # 1、离开上一页之前：记下它的选中节点，并把它每个节点的参数存到"当前图片"名下
        if old_page is not None:
            old_page["selected_node"] = self.selected_node
            self._save_node_params(old_page["nodes"], self.current_image_key)
            # 换页了：上一页那个"输出图像"节点正在录的视频必须收尾（不然文件没写完、打不开）
            self._close_recordings("切换页面")

        # 2、把"当前页"的引用换成新页面的
        self._bind_current_flow_page()
        self.selected_node = new_page["selected_node"]

        # 3、新页面里每个节点，按"当前图片"取回它自己的参数
        #    （同一张图片在不同流程图页面上的 ROI / 算法参数也是各自独立的）
        #    同样地：还没关联任何图片/视频时不取参数，免得把刚设好的参数清掉
        if self.current_image_key is not None:
            self._load_node_params(new_page["nodes"], self.current_image_key)

        # 4、刷新底部"当前选中节点"的文字，再重新显示当前图片：
        #    会取"这一页 × 这张图片"缓存的结果，没有缓存就显示原图
        self.on_node_selected(self.selected_node)
        if self.current_static_image is not None:
            self._show_static_image(self.current_static_image)

        # 5、窗口标题跟着"当前页对应的方案文件"走（每页各有自己的方案文件）
        self._update_project_title()


def main():
    # 开启高DPI缩放支持（必须在 QApplication 创建之前设置）
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication([])

    # 主窗口图标：工程里没有 image/lena.png 也能正常启动（有就用它）
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'image', 'lena.png')
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()

    # 窗口启动时直接最大化
    window.main_window.showMaximized()
    # window.main_window.show() # 只显示，不最大化

    app.exec_()

# ==================== 批次6 目标2-M1：树状图搜索 + 展开/折叠（模块级，不新增 MainWindow 方法） ====================
def _layout_directly_containing(widget):
    """找到**直接**装着该控件的那个 QLayout（会递归进子 layout）。找不到返回 None。"""
    parent = widget.parentWidget()
    if parent is None:
        return None
    root = parent.layout()
    if root is None:
        return None

    def walk(lay):
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item is None:
                continue
            if item.widget() is widget:
                return lay
            sub = item.layout()
            if sub is not None:
                found = walk(sub)
                if found is not None:
                    return found
        return None

    return walk(root)


def _tree_group_items(tree):
    return [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]


def _sync_tree_expand_button(tree, button):
    groups = _tree_group_items(tree)
    all_expanded = bool(groups) and all(g.isExpanded() for g in groups)
    button.setText("展开" if all_expanded else "折叠")


def _toggle_tree_expand(tree, button=None):
    """一键展开 / 折叠**全部**分组（一个按钮切换，文字随状态变）。"""
    groups = _tree_group_items(tree)
    all_expanded = bool(groups) and all(g.isExpanded() for g in groups)
    for g in groups:
        g.setExpanded(not all_expanded)
    if button is not None:
        _sync_tree_expand_button(tree, button)


def _filter_node_tree(tree, text):
    """按「**子串**」过滤树：匹配**节点名 + 分组名**，**不区分大小写**。

    · 命中**分组名** ⇒ 该组全部节点显示；
    · 命中**节点名** ⇒ 显示该节点，并让其分组**可见且自动展开**；
    · **清空** ⇒ 全部恢复，且**折叠状态回到搜索前**（搜索开始那一刻记下的快照）；
    · **无匹配** ⇒ **全部隐藏即可**（★ M1c：**不显示任何提示**、不弹窗，避免把窗口挤变形）。
    返回当前可见的节点名列表（供用例断言）。
    """
    kw = (text or "").strip().lower()
    groups = _tree_group_items(tree)

    if not kw:                                     # 清空 ⇒ 恢复
        states = getattr(tree, "_search_pre_expanded", None)
        for i, g in enumerate(groups):
            g.setHidden(False)
            for j in range(g.childCount()):
                g.child(j).setHidden(False)
            if states is not None and i < len(states):
                g.setExpanded(bool(states[i]))
        tree._search_pre_expanded = None
        return []

    if getattr(tree, "_search_pre_expanded", None) is None:   # 首次输入 ⇒ 记下折叠态快照
        tree._search_pre_expanded = [g.isExpanded() for g in groups]

    visible = []
    for g in groups:
        group_hit = kw in (g.text(0) or "").lower()
        child_hit = False
        for j in range(g.childCount()):
            child = g.child(j)
            hit = group_hit or (kw in (child.text(0) or "").lower())
            child.setHidden(not hit)
            if hit:
                child_hit = True
                visible.append(child.text(0))
        g.setHidden(not (group_hit or child_hit))
        if child_hit and not group_hit:
            g.setExpanded(True)                    # 命中节点 ⇒ 自动展开其分组（★ 当场用 item，不缓存）
    return visible


class _TreeSearchHost(QObject):
    """树搜索/展开折叠的**信号宿主**：以树为 parent，Qt 父子关系保证析构顺序确定。

    ★ 为什么不用 lambda/闭包直接 connect：纯 Python 可调用挂在 C++ 信号上时，
    窗口/解释器析构阶段会偶发 0xC0000409（实测 lambda 6 次崩 1、weakref 闭包 16 次崩 3；
    把连接去掉 16 次全零）。用 QObject 子对象 + 绑定方法后稳定 ✓
    """

    def __init__(self, tree, button, search):
        QObject.__init__(self, tree)
        self._tree = tree
        self._button = button
        self._search = search

    def on_expand_clicked(self, *_args):
        _toggle_tree_expand(self._tree, self._button)

    def on_search_changed(self, text):
        _filter_node_tree(self._tree, text)


def _install_tree_search(host, tree):
    """接线：[展开/折叠] + [搜索框] 两个控件**来自 main.ui 的「工具箱」Tab 页**（★ M1c 已删除「无匹配提示」）。

    ★★ 为什么不用「把树包一层 QWidget」的做法（更"正上方"，但**必须放弃**）：
       嵌套/搬动树会让 Qt 在窗口或解释器析构阶段**偶发 0xC0000409**（实测 16 次崩 3 次；
       而不动树结构时 16 次全零）。现在只往**已有的顶部按钮行**里 `insertWidget`，
       **不改任何现有控件的父子关系、不改 main.ui** ⇒ 稳定 ✓
       视觉上这一行本来就在树的**正上方那一带**（`verticalLayout_4` 的第一行）✓
    """
    from PySide2.QtWidgets import QToolButton, QLineEdit

    def _child(name, cls):
        """优先在树所在页里找，其次在主窗口里找（★ 控件现在来自 main.ui）。"""
        try:
            w = tree.findChild(cls, name)
        except Exception:
            w = None
        if w is None:
            try:
                w = host.findChild(cls, name)
            except Exception:
                w = None
        return w

    button = _child("btn_tree_expand", QToolButton)
    search = _child("edit_tree_search", QLineEdit)
    hint = None                                  # ★ M1c：提示控件已删除
    if button is None or search is None:              # .ui 里没有 ⇒ 不装（不崩）
        return None

    tree._search_pre_expanded = None

    # ★ 接线：宿主是 QObject 子对象（parent=tree）⇒ 析构顺序确定
    search_host = _TreeSearchHost(tree, button, search)
    button.clicked.connect(search_host.on_expand_clicked)
    search.textChanged.connect(search_host.on_search_changed)
    _sync_tree_expand_button(tree, button)
    return button


if __name__ == '__main__':
    main()