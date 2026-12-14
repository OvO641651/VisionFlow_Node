# -*- coding: utf-8 -*-
"""
通用参数窗口：按算子的"参数声明（param_specs）"自动生成"运行参数"页。

为什么要它（批次4 决策 b）：
    处理类算子会一批批加（取反 / 滤波 / 二值化 / 形态学 / 边缘提取 …）。
    按老办法"一个算子一份 .ui + 一套读写代码"，加第 6 个算子就得把第 1 个的活儿
    再干一遍；改成"参数变成声明、界面由声明生成"之后，新增一个算子只需要：
        写一个算法方法 + 在 各节点文件的 *_SPECS（如 ops/process/GrayOps.py） 里加一张参数表
        （+ main.ui 树里加一项），**不用再动界面代码**。

它继承 LineParamsDialog，所以"基本参数"页整套行为原样复用：
图像源、ROI 创建（绘制 / 继承上游）、继承自、外扩、框选、XYWH ——
那一页装的是**引擎级通用能力**，每个算子都要用，不该各写一遍。

本项目参数窗口的"三页语义"（新加算子时照这个判断该改哪页）：
    基本参数 —— 共用 LineParamsDialog.ui（引擎级，算子一律不改）
    运行参数 —— 本窗口按 param_specs 动态生成（算子私有参数）
    显示结果 —— 按算子类型：处理类没有结构化结果 → 直接 removeTab 去掉

控件类型（和 各节点文件的 *_SPECS（如 ops/process/GrayOps.py） 里的声明一一对应）：
    int   -> QSpinBox（odd=True 时步长 2、并把偶数纠正成奇数）
    float -> QDoubleSpinBox
    combo -> QComboBox
    bool  -> QCheckBox
    file  -> QLineEdit + "浏览…" 按钮（options["plain"]=True 时只选文件、**不导入图库**，给级联文件用）
    text  -> QLineEdit（纯文本，不弹任何对话框）
    dir   -> QLineEdit + "选择目录…" 按钮
    slider_int -> **QSlider + QSpinBox 双向联动**（2026.10.12 目标5-M2，用户要求）：
                  界面上就是"参数名 ──进度条── 数值"；滑块用真范围（拖不出界），
                  微调框沿用"软范围"（越界值可以先打完、提交时才夹回）。
    label -> **只读文本行**（批次7 目标1-M1b 第 2 次修改）：占一整行、只显示 options["text"]，
              **不参与参数存写**（不进 self.param_controls、不写 node.params、不参与行联动）。
              用途：「源点（默认 = 图像四角）：」这种段标题 —— 用户 2026.12.5 要求把勾选框去掉、
              把标题当一行说明文字常显。
控件名字统一是 param_<参数名>，方便 findChild / 排查问题。

行联动（2026.10.12 目标5-M2 加的通用能力）：
    param_specs 的 options 里可以写 `"visible_when": (另一个参数的键, [允许的值…])`，
    于是"选 HSV 只显示 HSV 那一套阈值、选 RGB 只显示 RGB 那一套"不用各写一份界面。
    顺带也把《批次4 技术方案》§6.5 里"参数联动置灰（选 Otsu 灰掉阈值）"那条的地基打好了。
"""

import os

from PySide2.QtCore import Qt
from PySide2.QtGui import QColor
from PySide2.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QBoxLayout, QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from ui.LineParamsDialog import LineParamsDialog
from core.NodeRegistry import KIND_SINK, KIND_SOURCE, get_spec

# 直线专用、但要被通用窗口藏起来的控件（它们的值对处理类算子没有意义）
LINE_ONLY_WIDGETS = ("canny_low", "canny_high", "spin_canny_low", "spin_canny_high",
                     "spin_hough_threshold", "spin_min_line_length", "spin_max_line_gap")

# ★ 批次7 目标1-M2 第 2 次修改：算子可以声明「参数行放到**基本参数页**的某个组里」
#   （ui["params_group"] = "math" ⇒ 用「图像运算」组，并把「运行参数」页删掉）。
#   为什么：图像运算只有一套参数，用户要求「运行类型放同一页、外观沿用原窗口」。
PARAMS_GROUP_MATH = "math"

# ★ 批次7 目标3-M1 第 3 阶段：参数可以单独声明「放到**显示结果页**（tab_3）」——
#   写 `options["group"] = "display"`（**按参数**声明，不是整节点，因为一个节点既有运行参数
#   又有结果显示项）。窗口按声明把行建到 tab_3 的 `result_layout` 里，**不认节点名**。
PARAMS_GROUP_DISPLAY = "display"


# 「显示结果」页里属于第二个组「图像显示」的参数键（其余进「结果判断」）
_SHOW_KEYS = frozenset((
    "vf_show_vertex", "vf_vertex_radius", "vf_show_edges", "vf_show_fit", "vf_show_roi",
    "vf_ok_color", "vf_ng_color", "vf_alpha",
))


class GenericProcessDialog(LineParamsDialog):
    """按 param_specs 生成"运行参数"页的通用参数窗口（处理类算子用）"""

    def __init__(self, parent=None, node=None, main_window=None):
        # 动态控件的注册表要先建好：父类 __init__ 末尾会调一次 _load_params()，
        # 那时候动态控件还没生成，靠这个空表跳过动态部分，之后再手动加载一次。
        self.param_controls = {}
        self.param_layout = None
        # 行联动表：[(行布局, 依赖的参数键, 允许的值列表)]，见 _build_param_rows / _apply_param_visibility
        self._linked_rows = []
        # ★ 批次7 目标1-M1b 第 5 次修改：`enabled_when`（行**可编辑性**联动）
        #   例：仿射「自定义 + 摆正」时目标点由算子自动算 ⇒ 行仍显示但灰掉，
        #   避免「改了却不生效」的误导（visible_when 只能控显隐，控不了可编辑性）。
        self._enabled_rows = []
        super().__init__(parent, node, main_window)

        self.spec = get_spec(node.name) if node is not None else None
        # ★ 批次7 目标1-M1a 第 2 次修改：spec 拿到之后再按 UI 能力声明摆一次 ROI 区域
        #   （父类 __init__ 里触发 _update_roi_params_visibility 时 self.spec 还不存在）
        if hasattr(self, "_apply_roi_caps"):
            try:
                self._apply_roi_caps()
            except Exception as exc:   # 兜底但**不静默**（漏 import 会伪装成"没生效"）
                import sys as _sys
                _sys.stderr.write("[UI能力声明] 应用失败: %r\n" % (exc,))
        title = getattr(self.spec, "name", None) or (node.name if node is not None else "运行参数")
        self.setWindowTitle(title)

        self._build_param_rows()      # 生成"运行参数"页（内部会先藏掉直线专用那几行）
        # ★ 参数校验（批次4 目标4 轮2）：把动态生成的控件也登记进"参数名 → 控件"，
        #   窗口层纠正完才能把新值写回控件（否则用户看到的还是自己填的那个非法值）
        self._validate_widgets.update(self.param_controls)
        self._tighten_param_rows()    # 微调框挪到紧挨标签（用户 2026.10.7 要求）
        # ★ 第 3 阶段：声明了「结果显示页」参数（options.group = "display"）的节点**保留** tab_3；
        #   其余处理类没有结构化结果 ⇒ 照旧去掉"显示结果"页（零回归）。
        if not self._has_display_params():
            self._remove_result_tab()     # 处理类没有结构化结果 → 去掉"显示结果"页
        # ★ 第 6 次修改（用户 2026.12.4）：**没有可调参数**的节点 ⇒ 去掉"运行参数"页
        #   （实测受影响：取反 / 图像裁剪 / 警告（测试用）；三个都走本通用窗口）
        if not getattr(self.spec, "param_specs", None):
            self._remove_run_tab()
        # ★ M2 第 2 次修改：参数已搬到基本参数页 ⇒ 删掉「运行参数」页（用户要求只留一页）
        if self._params_to_basic():
            self._remove_run_tab()
        if getattr(self.spec, "kind", None) == KIND_SOURCE:
            # 图像源这类"流程起点"没有上游：基本参数页里那些"图像源绑定 / ROI 继承"对它没意义，
            # 所以只留"运行参数"页；同时去掉"执行 / 连续执行"两个按钮（见 _remove_run_buttons）。
            self._remove_basic_tab()
            self._remove_run_buttons()
        elif getattr(self.spec, "kind", None) == KIND_SINK:
            # 输出类节点（"输出图像"，M5，用户 2026.10.7 要求"参考图像源节点，只保留运行参数页面"）：
            # 它的输入是"上游给什么就存什么"，ROI / 继承那套在它身上没有意义，所以基本参数页也去掉。
            # 注意**保留**"执行 / 连续执行"按钮 —— 它能用来单独存一张，用户没让去掉。
            self._remove_basic_tab()
        self._load_params()           # 再加载一次：这回把动态控件也灌上值
        self._apply_dynamic_defaults()   # 最后补"动态默认值"（必须在 _load_params() 之后，否则被空默认值冲掉）

    # ------------------------------------------------------------------
    # 生成界面
    # ------------------------------------------------------------------
    def _params_to_basic(self):
        """这个节点的参数行是不是要建到**基本参数页**（ui["params_group"] = "math"）"""
        ui = getattr(getattr(self, "spec", None), "ui", None) or {}
        return str(ui.get("params_group") or "") == PARAMS_GROUP_MATH

    def _param_group_layout(self):
        """"运行参数"页里放行的那个垂直布局（.ui 里叫 verticalLayout_8）

        ★ M2 第 2 次修改：声明了 ui["params_group"] = "math" 的节点 ⇒ 返回**基本参数页**
          「图像运算」组（原「ROI区域」那个组，标题在这里改）的布局，参数行就建在那儿。
        """
        if self._params_to_basic():
            group = self.ui.findChild(QGroupBox, "groupBox_2")
            if group is not None:
                # ★ M3：组标题 = 节点名（拼接/叠加/运算都用 params_group=math 的单页）
                group.setTitle(str(getattr(getattr(self, "node", None), "name", None) or "图像运算"))
                layout = group.layout()
                if layout is None:
                    layout = QVBoxLayout(group)
                return layout
        layout = self.ui.findChild(QVBoxLayout, "verticalLayout_8")
        if layout is not None:
            return layout
        # 兜底：万一 .ui 里布局改名了，就在"运行参数"分组框里自己加一个竖排布局
        group = self.ui.findChild(QGroupBox, "groupBox_3")
        if group is not None and group.layout() is not None:
            layout = QVBoxLayout()
            group.layout().addLayout(layout)
            return layout
        return None

    def _detach_roi_widgets(self, layout):
        """把「ROI 区域」那几件东西从布局里**摘出来**（不只是隐藏）。

        ★ M2 第 2 次修改实测：`roi_params_widget` / `roi_buttons_widget` 被设了
          `setRetainSizeWhenHidden(True)`（为了「绘制/继承」两态宽高一致）⇒ 只 setVisible(False)
          **仍然占着高度**，于是参数行被顶到组框最底部（实测：「运算类型」跑到下面、上面一片空白）。
          这里直接 removeWidget（控件仍活着，只是不参与布局）。
        """
        for name in ("roi_rows_widget", "roi_buttons_widget", "roi_params_widget", "hint_basic"):
            widget = getattr(self, name, None) or self.ui.findChild(QWidget, name)
            if widget is None:
                continue
            layout.removeWidget(widget)
            widget.setVisible(False)

    @staticmethod
    def _drop_stretches(layout):
        """摘掉布局里已有的弹簧（QSpacerItem）——参数搬到基本参数页时要用"""
        for index in range(layout.count() - 1, -1, -1):
            item = layout.itemAt(index)
            if item is not None and item.spacerItem() is not None:
                layout.takeAt(index)

    @staticmethod
    def _hide_item(item):
        """把一个布局项（控件或嵌套布局）里的所有控件都藏起来"""
        widget = item.widget()
        if widget is not None:
            widget.setVisible(False)
            return
        child = item.layout()
        if child is not None:
            for index in range(child.count()):
                GenericProcessDialog._hide_item(child.itemAt(index))

    def _hide_line_rows(self, layout):
        """
        把"运行参数"页里**已有的行**藏起来——那些是直线专用控件
        （Canny 阈值 / Hough 阈值 / 最小线长 / 最大线间隙），处理类用不上。
        按布局项遍历，不依赖控件名，所以 .ui 里改个名字也不会失效。
        """
        for index in range(layout.count()):
            self._hide_item(layout.itemAt(index))

    def _hint_to_bottom(self, layout):
        """
        把参数校验提示行挪到**参数行的下面**（2026.10.7 用户要求：提示不许挤在上面把布局弄乱）。

        `.ui` 里它本来就摆在那一列的末尾，但本类是**动态 addLayout 追加**行的 ⇒ 新行会插到它前面，
        于是提示跑到上面去了（实测：提示 y=87、参数行被顶到 132 以下）。这里把它挪回末尾。
        调用时机：必须在 `layout.addStretch(1)` **之前**，否则提示会被弹簧顶到分组框最底下。
        """
        hint = getattr(self, "validate_hint", None)
        if hint is None:
            return
        layout.removeWidget(hint)
        layout.addWidget(hint)

    @staticmethod
    def _is_display_spec(entry):
        """这一项参数是不是要建在「显示结果」页（options["group"] == "display"）。

        ★ 按**参数**声明而不是按节点：一个节点既有运行参数（卡尺 / 找边），
          又有结果显示项（结果判断 / 图像显示开关）。
        """
        try:
            options = entry[3] or {}
        except Exception:
            return False
        return str(options.get("group") or "") == PARAMS_GROUP_DISPLAY

    def _has_display_params(self):
        """本节点有没有「显示结果」页的参数（有 ⇒ 保留 tab_3，没有 ⇒ 照旧删掉）。"""
        return any(self._is_display_spec(e)
                   for e in (getattr(self.spec, "param_specs", None) or []))

    def _display_params_layout(self):
        """「显示结果」页（tab_3）里装参数行的布局 —— `.ui` 里**静态**建好的 `result_layout`。

        ★ 为什么必须静态：运行时给已有页面 setLayout / reparent 控件改层级，
          项目里踩过 `0xC0000409`（批次6/批次7 都记录在案）。代码只往既有布局里追加行。
        ★ 批次4 遗留的「检测结果（直线数量）」组（`groupBox_4`）与本类参数无关 ⇒ 藏掉。
        """
        legacy = self.ui.findChild(QGroupBox, "groupBox_4")
        if legacy is not None:
            legacy.setVisible(False)      # 批次4 遗留的「检测结果（直线数量）」组
        old = self.ui.findChild(QScrollArea, "result_scroll")
        if old is not None:
            old.setVisible(False)         # 老的单滚动区不再用（改两个分组）
        judge, _show = self._ensure_display_groups()
        return judge

    def _display_show_layout(self):
        """「显示结果」页第二个组「图像显示」（开关 / 颜色 / 透明度 / 顶点半径）的布局。"""
        _judge, show = self._ensure_display_groups()
        return show

    def _ensure_display_groups(self):
        """在 tab_3 里**新建**「结果判断」「图像显示」两个分组（各带滚动区）。

        ★ 只往既有 `verticalLayout_result` 里 **append 新控件**，不改 `.ui` 里任何控件的
          父子关系（运行时 reparent 会 `0xC0000409`）。重复调用幂等。
        """
        layout = self.ui.findChild(QVBoxLayout, "verticalLayout_result")
        if layout is None:
            return None, None
        store = getattr(self, "_display_group_layouts", None)
        if store is None:
            store = {}
            self._display_group_layouts = store
            self._display_scrolls = []
        for name, title in (("groupBox_judge", "结果判断"), ("groupBox_show", "图像显示")):
            if name in store:
                continue
            box = QGroupBox(title)
            box.setObjectName(name)
            # ★ 2026.12.13 用户问题②：新建分组的标题字体要和其它 groupBox 一致
            ref = self.ui.findChild(QGroupBox, "groupBox_2")
            if ref is not None:
                try:
                    box.setFont(ref.font())
                except Exception:
                    pass
            vbox = QVBoxLayout(box)
            scroll = QScrollArea()
            scroll.setObjectName(name + "_scroll")
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            body = QWidget()
            body.setObjectName(name + "_body")
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            scroll.setWidget(body)
            vbox.addWidget(scroll)
            layout.addWidget(box)
            store[name] = body_layout
            self._display_scrolls.append((scroll, body))
        return store.get("groupBox_judge"), store.get("groupBox_show")

    def _build_param_rows(self):
        """按 param_specs 生成参数行：「运行参数」页 + 「显示结果」页（后者按 options.group 声明）"""
        # ★ 2026.12.12（用户要求「参数太多影响观感」）：按 ui["fold"] 把一组参数收进折叠区
        fold = dict((getattr(self.spec, "ui", None) or {}).get("fold") or {})
        self._fold_keys = set(fold.get("keys") or ())
        self._folded = bool(fold.get("collapsed", False))
        self._fold_rows = []
        self._fold_btn = None
        specs = list(getattr(self.spec, "param_specs", None) or [])
        run_specs = [entry for entry in specs if not self._is_display_spec(entry)]
        display_specs = [entry for entry in specs if self._is_display_spec(entry)]

        # ★ 2026.12.13（用户拍板）：`ui["params_group"] = "basic"` = **整体搬运** ——
        #   把「运行参数」页的全部参数搬进**基本参数页**的一个独立 groupBox（保留原「图像输入」组），
        #   建完删掉「运行参数」页。之前的"起点/终点两组"方案用户已否决。
        ui_cfg = dict(getattr(self.spec, "ui", None) or {})
        if str(ui_cfg.get("params_group") or "") == "basic":
            self._build_basic_page(run_specs, ui_cfg)
            layout = None
        else:
            layout = self._param_group_layout()
        if layout is not None:
            # ★ M2 第 2 次修改：参数搬到基本参数页时，那个组里**原本就有一个弹簧**
            #   （LineParamsDialog.__init__ 给「ROI区域」布局收尾用的）⇒ 新加的参数行会排到
            #   弹簧后面、被顶到组框最底下（实测「运算类型」跑到底部、上面一片空白）。
            #   先把旧弹簧摘掉，本函数末尾会重新补一个。
            if self._params_to_basic():
                self._drop_stretches(layout)
                self._detach_roi_widgets(layout)
            self._hide_line_rows(layout)
            self.param_layout = layout
            if not specs:
                # 这一页没有任何可调参数：给一行灰字提示。
                # 注意文案要短 + 允许换行：QLabel 的 sizeHint 是按**整行文字**宽度算的，
                # 长句子会把整个对话框顶宽（实测反馈："取反的窗口比别的宽一大截"就是这句长提示造成的）。
                hint = QLabel("该模块没有可调参数")
                hint.setStyleSheet("color: #888888;")
                hint.setWordWrap(True)
                hint.setToolTip("该模块没有可调参数，只按“基本参数”页里的 ROI / 继承设置处理")
                layout.addWidget(hint)
                self._hint_to_bottom(layout)
                layout.addStretch(1)
            else:
                self._build_rows_into(layout, run_specs)
                self._install_fold_button(layout, fold.get("label") or "参数折叠")
                self._hint_to_bottom(layout)
                layout.addStretch(1)

        if display_specs:
            # ★ 2026.12.13 用户问题①：拆成「结果判断」与「图像显示」两个组（按 key 分）
            judge_specs = [e for e in display_specs if e[0] not in _SHOW_KEYS]
            show_specs = [e for e in display_specs if e[0] in _SHOW_KEYS]
            dlayout = self._display_params_layout()
            if dlayout is not None and judge_specs:
                self._build_rows_into(dlayout, judge_specs)
            slayout = self._display_show_layout()
            if slayout is not None and show_specs:
                self._build_rows_into(slayout, show_specs)
                slayout.addStretch(1)
            # ★ 用户 2026.12.13：没有"图像显示"参数时**不显示这个空组**；标题可按节点配置。
            show_group = self.ui.findChild(QGroupBox, "groupBox_show")
            if show_group is not None:
                show_group.setVisible(bool(show_specs))
            judge_group = self.ui.findChild(QGroupBox, "groupBox_judge")
            title = str((getattr(self.spec, "ui", None) or {}).get("display_judge_title") or "")
            if judge_group is not None and title:
                judge_group.setTitle(title)
            # ★ 2026.12.13 用户问题②：显示结果页要有**只读数值**（照直线/圆识别的做法），
            #   每次执行后由 `update_result_count(data)` 刷新一次。
            self._build_result_view(dlayout, (getattr(self.spec, "ui", None) or {}))
            # ★ 2026.12.13 用户问题①：弹簧必须放在**结果块之后**，否则勾选框与
            #   「测量结果」之间会被撑出一大段空白。
            if dlayout is not None:
                dlayout.addStretch(1)
            self._unify_editor_heights()
            self._fit_display_scroll()
        # ★ 2026.12.13 用户问题④：提示行 `validate_hint` 的 minimumSizeHint 是 200px，
        #   在 274px 窄窗口下会把内容顶宽（控件右缘超出视口、滚动条遮住下拉箭头）⇒ 允许压缩 + 换行。
        try:
            hint = self.ui.findChild(QLabel, "validate_hint")
            if hint is not None:
                hint.setMinimumWidth(0)
                hint.setWordWrap(True)
        except Exception:
            pass
        # 行联动只绑一次（两个页的依赖关系可能跨页：显示结果页的 visible_when 依赖运行参数页的开关）
        self._bind_linked_rows()

    def _build_basic_page(self, run_specs, ui_cfg):
        """**整体搬运**：把运行参数全部建到「基本参数」页的一个 groupBox 里。

        用户 2026.12.13 拍板：「基本参数页面不用（起点/终点两组）这个方案了，改回整体搬运的方案」。
        ★ 只往既有 `horizontalLayout_21` **append 新控件**，不改 `.ui` 里任何控件的父子关系；
          原「图像输入」组保留；建完删除「运行参数」页。
        """
        parent = self.ui.findChild(QHBoxLayout, "horizontalLayout_21")
        if parent is None:
            return
        box = self.ui.findChild(QWidget, "basic_params_box")
        if box is None:
            box = QWidget()
            box.setObjectName("basic_params_box")
            vbox = QVBoxLayout(box)
            vbox.setContentsMargins(0, 0, 0, 0)
            group = QGroupBox(str(ui_cfg.get("basic_title") or
                                  getattr(getattr(self, "node", None), "name", None) or "运行参数"))
            group.setObjectName("basic_params_group")
            group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            ref = self.ui.findChild(QGroupBox, "groupBox_2")
            if ref is not None:
                try:
                    group.setFont(ref.font())
                except Exception:
                    pass
            gl = QVBoxLayout(group)
            gl.setContentsMargins(6, 4, 6, 4)
            vbox.addWidget(group)
            # ★ 2026.12.13 用户问题①：基本参数页原本是**横向**（图像输入 | 运行参数）
            #   ⇒ 改成**上下**（图像输入在上、运行参数在下）。只改本对话框实例的布局方向，
            #   不动共享 `.ui` 文件。
            try:
                parent.setDirection(QBoxLayout.TopToBottom)
            except Exception:
                pass
            parent.addWidget(box)
            # ★ 2026.12.13 用户问题①：多余空间全交给**末尾弹簧** ⇒ 两组之间不再留大间隙
            parent.addStretch(1)
            self._remove_run_tab()
        group = box.findChild(QGroupBox, "basic_params_group")
        layout = group.layout() if group is not None else None
        if layout is None:
            return
        if run_specs:
            self._build_rows_into(layout, run_specs)

    def _build_result_view(self, layout, ui_cfg):
        """在「显示结果」页建**只读数值区**（距离/角度/中点/两点坐标）。

        ★ 2026.12.13 用户问题②：**不要单独的 groupBox** —— 直接用一行小标题 + 若干只读行，
          接在「显示距离与角度」勾选框下方。
        ★ 用户问题③：数值 = **上次执行的快照**，存在 `node.params["_last_result"]` 里
          ⇒ 关掉窗口再打开仍然显示；卡尺移动不会改它，只有再次执行才更新。
        """
        fields = list(ui_cfg.get("result_fields") or ())
        if layout is None or not fields or getattr(self, "_result_view_built", False):
            return
        self._result_view_built = True
        # ★ 用户 2026.12.13：文案改「测量结果：」；**字号必须与「显示距离与角度：」一致**。
        #   ★ 不要用 setStyleSheet 设颜色 —— 实测它会把 QLabel 字号打回应用默认（看起来变小）；
        #     改用调色板设灰。
        title = QLabel("测量结果：")
        _pal = title.palette()
        _pal.setColor(title.foregroundRole(), QColor(85, 85, 85))
        title.setPalette(_pal)
        layout.addWidget(title)
        grid = QVBoxLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        labels = {}
        for field in fields:
            key = str(field[0])
            text = str(field[1]) if len(field) > 1 else key
            row = QHBoxLayout()
            row.addWidget(QLabel("{0}:".format(text)))
            value = QLabel("未执行")
            value.setObjectName("result_view_" + key)
            row.addWidget(value, 1)
            grid.addLayout(row)
            labels[key] = value
        layout.addLayout(grid)
        self.result_value_labels = labels
        # 字体统一：以「显示距离与角度：」那行标签为准（整块结果区同字号）
        ref_font = None
        for _w in self.ui.findChildren(QLabel):
            if _w.text().startswith("显示距离与角度"):
                ref_font = _w.font()
                break
        if ref_font is not None:
            title.setFont(ref_font)
            for _lbl in labels.values():
                _lbl.setFont(ref_font)
        self._apply_result_info((getattr(self.node, "params", None) or {}).get("_last_result") or {})

    def _apply_result_info(self, info):
        """把一份结果字典填进只读标签（空 ⇒ 全部显示「未执行」）。"""
        labels = getattr(self, "result_value_labels", None) or {}
        info = dict(info or {})
        if not info:
            for lbl in labels.values():
                lbl.setText("未执行")
            return
        for key, lbl in labels.items():
            value = info.get(key)
            if isinstance(value, float):
                lbl.setText("{0:.2f}".format(value))
            elif value is None:
                lbl.setText("—")
            else:
                lbl.setText(str(value))

    def update_result_count(self, data):
        """执行完刷新「测量结果」只读区，并把快照写进 `node.params["_last_result"]`。

        与「直线识别 / 圆识别」同名的回调：引擎每轮执行完会调它（顶部按钮也走这条）。
        ★ `data` 是**本轮所有节点结果汇总**（不含节点身份）⇒ 先读本节点 `_last_results`；
          两者都没有（例如只是切图/打开窗口）⇒ **保留上次快照，不清空**。
        """
        labels = getattr(self, "result_value_labels", None)
        if not labels:
            try:
                return super(GenericProcessDialog, self).update_result_count(data)
            except Exception:
                return
        info = None
        own = getattr(self.node, "_last_results", None)
        if isinstance(own, (list, tuple)):
            for item in own:
                if isinstance(item, dict) and not item.get("__error__") and "测量点1X" in item:
                    info = item
                    break
        if info is None and isinstance(data, dict) and "测量点1X" in data:
            info = data
        if info is None and isinstance(data, (list, tuple)):
            for item in data:
                if isinstance(item, dict) and not item.get("__error__") \
                        and "测量点1X" in item:
                    info = item
                    break
        if info is None:
            # 没有"本轮新结果" ⇒ 用上次快照（不跟随、不清空）
            self._apply_result_info((getattr(self.node, "params", None) or {}).get("_last_result") or {})
            return
        if getattr(self, "node", None) is not None:
            try:
                self.node.params["_last_result"] = dict(info)
            except Exception:
                pass
        self._apply_result_info(info)


    def _unify_editor_heights(self):
        """把同一窗口里的参数编辑控件**统一高度**（由 sizeHint 派生，不写死像素）。

        ★ 为什么需要（2026.12.12）：显示结果页新增「OK 颜色 / NG 颜色」两个下拉后，
          QComboBox 的 sizeHint 比 QSpinBox 高 8px ⇒ 相邻行行距 23px / 31px 不一致。
          统一成最大 sizeHint 后行距一致，且 100% / 125% 都成立。
        """
        widgets = [w for w in (getattr(self, "param_controls", None) or {}).values()
                   if w is not None]
        heights = []
        for w in widgets:
            try:
                heights.append(int(w.sizeHint().height()))
            except Exception:
                continue
        if not heights:
            return
        target = max(heights)
        for w in widgets:
            try:
                w.setMinimumHeight(target)
                w.setMaximumHeight(target)
            except Exception:
                pass

    def _fit_display_scroll(self):
        """让「显示结果」页的滚动区**不小于内容**（窗口再窄就出竖条，不裁内容）。

        ★ 为什么需要：`QScrollArea` 自己的 sizeHint 只有视口的默认值（实测 98×28），
          不撑开的话 12 行参数被塞进一个小框里、只能靠滚动条一个个看。
        ★ 为什么用 `sizeHint()` 而不是写死像素：行高/行宽随字体（100%/125%）变，
          sizeHint 天然跟字体走（项目 DPI 规矩：尺寸一律 sizeHint / 字体度量派生）。
        """
        for scroll, body in list(getattr(self, "_display_scrolls", None) or []):
            if scroll is None or body is None:
                continue
            try:
                hint = body.sizeHint()
                if hint.width() > 0:
                    # ★ 2026.12.13：**只保宽、不保高** —— 否则显示页内容高会把整个
                    #   参数窗口顶长（用户问题①）；高度交给 Expanding 铺满。
                    scroll.setMinimumWidth(hint.width() + 2)
                    scroll.setMinimumHeight(0)
                    scroll.setMaximumHeight(16777215)
            except Exception as exc:
                import sys as _sys
                _sys.stderr.write("[显示结果页] 计算最小尺寸失败: %r\n" % (exc,))

    def _build_rows_into(self, layout, specs):
        """把一组 `param_specs` 建成"标签 + 控件"行追加到 layout（运行参数 / 显示结果两页共用）。"""
        for key, label, kind, options in specs:
            widget = self._make_widget(key, kind, options)
            if widget is None:
                continue
            if kind == "label":
                # ★ 批次7 目标1-M1b 第 2 次修改：只读文本行（段标题）。
                #   占**一整行**、不配对「标签 + 控件」两列；也不进 param_controls
                #   ⇒ 不参与参数存写、不会被 _load_params / _update_params 碰。
                # ★ 第 3 次修改（用户 2026.12.5）：段标题也要能**跟随显隐**（例：目标点标题
                #   只在「整图映射」档出现）⇒ 有 visible_when 时包一层行登记进 _linked_rows
                #   （`_apply_param_visibility` 会把行里的控件一起 hide / show）。
                condition = (options or {}).get("visible_when")
                enabled = (options or {}).get("enabled_when")
                if condition or enabled:
                    label_row = QHBoxLayout()
                    label_row.addWidget(widget)
                    layout.addLayout(label_row)
                    if condition:
                        self._linked_rows.append(
                            (label_row, condition[0], [str(value) for value in condition[1]]))
                    if enabled:
                        self._enabled_rows.append(
                            (label_row, enabled[0], [str(value) for value in enabled[1]]))
                else:
                    layout.addWidget(widget)
                continue
            self.param_controls[key] = widget
            row = QHBoxLayout()
            # ★ 2026.12.13 用户问题④：长标签**允许换行**（"卡尺高(扫描长度，0=自动)" 这类
            #   否则会把行撑得很宽、文字被裁）；下拉框**限宽**，剩余宽度留给标签。
            lab = QLabel("{0}:".format(label))
            row.addWidget(lab)
            try:
                if isinstance(widget, QComboBox):
                    widget.setMaximumWidth(190)
                    widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLength)
                    widget.setMinimumContentsLength(4)
            except Exception:
                pass
            row.addWidget(widget, 1)
            layout.addLayout(row)
            # ★ 2026.12.12：属于折叠组的行登记起来（折叠时整行隐藏）
            if key in getattr(self, "_fold_keys", ()):
                self._fold_rows.append(row)
            # ★ 行联动（目标5-M2）：options["visible_when"] = (依赖的参数键, [允许的值…])
            #   只有"依赖参数"取到这些值时，这一行才显示（选 HSV 就只显示 HSV 那一套阈值）。
            condition = (options or {}).get("visible_when")
            if condition:
                self._linked_rows.append(
                    (row, condition[0], [str(value) for value in condition[1]]))
            # ★ 第 5 次修改：可编辑性联动（行仍在、但灰掉）
            enabled = (options or {}).get("enabled_when")
            if enabled:
                self._enabled_rows.append(
                    (row, enabled[0], [str(value) for value in enabled[1]]))

    # ------------------------------------------------------------------
    # 行联动（目标5-M2）：按"被依赖参数的当前值"显示 / 隐藏某些行
    # ------------------------------------------------------------------
    def _bind_linked_rows(self):
        """给"被依赖的控件"接上信号，并先按当前值算一次显隐 + 可编辑性"""
        rows = list(getattr(self, "_linked_rows", None) or []) + \
            list(getattr(self, "_enabled_rows", None) or [])
        if not rows:
            return
        for _row, dep_key, _allowed in rows:
            widget = self.param_controls.get(dep_key)
            if widget is None:
                continue
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._apply_param_visibility)
            elif isinstance(widget, QCheckBox):
                widget.stateChanged.connect(self._apply_param_visibility)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self._apply_param_visibility)
        self._apply_param_visibility()

    @staticmethod
    def _set_item_visible(item, visible):
        """把布局项（控件或嵌套布局）里的所有控件显示 / 隐藏（`_hide_item` 的反向版本）"""
        if item is None:
            return
        widget = item.widget()
        if widget is not None:
            widget.setVisible(visible)
            return
        child = item.layout()
        if child is not None:
            for index in range(child.count()):
                GenericProcessDialog._set_item_visible(child.itemAt(index), visible)

    @staticmethod
    def _set_item_enabled(item, enabled):
        """把布局项（控件或嵌套布局）里的所有控件启用 / 灰掉（`_set_item_visible` 的同构版）"""
        if item is None:
            return
        widget = item.widget()
        if widget is not None:
            widget.setEnabled(enabled)
            return
        child = item.layout()
        if child is not None:
            for index in range(child.count()):
                GenericProcessDialog._set_item_enabled(child.itemAt(index), enabled)

    @staticmethod
    def _dep_value(controls, dep_key):
        """读"被依赖参数"的当前值（统一成字符串，和 allowed 列表比）"""
        widget = controls.get(dep_key)
        if widget is None:
            return ""
        if isinstance(widget, QComboBox):
            return widget.currentText()
        if isinstance(widget, QCheckBox):
            return "True" if widget.isChecked() else "False"
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            return str(widget.value())
        return ""

    def _apply_param_visibility(self, *_args):
        """
        按被依赖参数的当前值显示 / 隐藏联动行，并按 `enabled_when` 启用 / 灰掉。

        为什么必须 `setVisible(False)` 而不是"清空文字"：隐藏才会退出布局计算；
        只清空文字的话那一行还占着位置、标签还挂在那里（项目里踩过这个坑）。
        ★ 2026.12.15：显隐切换会改内容最小宽/高 ⇒ 记录并恢复窗口尺寸，避免切换模式时窗口跳动。
        """
        _old_size = self.size() if self.isVisible() else None
        controls = getattr(self, "param_controls", None) or {}
        for row, dep_key, allowed in getattr(self, "_linked_rows", None) or []:
            if self.param_controls.get(dep_key) is None:
                continue
            visible = self._dep_value(controls, dep_key) in allowed
            for index in range(row.count()):
                self._set_item_visible(row.itemAt(index), visible)
        for row, dep_key, allowed in getattr(self, "_enabled_rows", None) or []:
            if self.param_controls.get(dep_key) is None:
                continue
            enabled = self._dep_value(controls, dep_key) in allowed
            for index in range(row.count()):
                self._set_item_enabled(row.itemAt(index), enabled)
        # ★ 折叠：把折叠组的行整行藏掉（展开时由上面的联动逻辑恢复）
        self._apply_fold_visibility()
        # 行显隐会改变内容最小宽 ⇒ 同步一次滚动区最小宽（窗口不允许被缩到裁掉控件）
        self._sync_scroll_min_width()
        if _old_size is not None:
            self.resize(_old_size)      # ★ 2026.12.15：切换联动项时窗口尺寸保持不变

    def _install_fold_button(self, layout, label):
        """在参数行**最上面**插一个折叠按钮（用户 2026.12.12：参数太多，要能折叠）。

        ★ 只隐藏/显示我们自己建的参数行（不碰 `.ui` 里的控件、不 reparent）⇒ 无崩溃风险。
        """
        if not getattr(self, "_fold_keys", None) or layout is None:
            return
        btn = QToolButton()
        btn.setObjectName("param_fold_button")
        btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        btn.setAutoRaise(True)
        btn.setChecked(not self._folded)
        btn.setText(self._fold_text(label))
        btn.clicked.connect(self._toggle_fold)
        try:
            layout.insertWidget(0, btn)
        except Exception:
            return
        self._fold_btn = btn
        self._fold_label = label
        self._apply_fold_visibility()

    def _fold_text(self, label=None):
        text = label or getattr(self, "_fold_label", None) or "参数折叠"
        return ("▾ " if not self._folded else "▸ ") + text

    def _toggle_fold(self, *_args):
        self._folded = not bool(getattr(self, "_folded", False))
        btn = getattr(self, "_fold_btn", None)
        if btn is not None:
            try:
                btn.setChecked(not self._folded)
                btn.setText(self._fold_text())
            except Exception:
                pass
        # ★ 2026.12.13 用户问题④：必须重跑**联动**（visible_when），否则展开时
        #   带 visible_when 的行（矩形/直线参数）会一直是"折叠时被隐藏"的状态。
        self._apply_param_visibility()
        self._sync_scroll_min_width()

    def _apply_fold_visibility(self):
        """折叠时把折叠组的行**整行**隐藏；展开时只恢复"没被 visible_when 管"的行。"""
        rows = list(getattr(self, "_fold_rows", None) or [])
        if not rows:
            return
        linked = set(id(row) for row, _k, _v in (getattr(self, "_linked_rows", None) or []))
        for row in rows:
            show = (not getattr(self, "_folded", False))
            if show and id(row) in linked:
                continue          # 由行联动决定显隐（上面刚算过）
            for index in range(row.count()):
                self._set_item_visible(row.itemAt(index), show)

    def _apply_dynamic_defaults(self):
        """
        给 `default_from` 声明的参数补"动态默认值"（**必须在 `_load_params()` 之后跑**）。

        为什么不能放在建控件那一步：`_load_params()` 会拿 `options["default"]`（空串）再去
        `setText("")`，把这里填好的默认值又冲掉（实测踩到）。
        也已经存过值的参数一律不动 —— 用户改过的名字不能被默认值覆盖。
        """
        controls = getattr(self, "param_controls", None) or {}
        for key, _label, kind, options in list(getattr(self.spec, "param_specs", None) or []):
            widget = controls.get(key)
            if widget is None or self.node is None:
                continue
            if self.node.params.get(key):
                continue                      # 这个节点存过值了，别覆盖用户的选择
            self._apply_source_default(widget, kind, options)

    def _apply_source_default(self, widget, kind, options):
        """
        把 param_specs 里 `default_from` 声明的"动态默认值"填进控件。

        目前只有一种：`default_from = "input_image_name"`
        —— "输出图像"节点的"输出文件名"默认就是**这一轮输入图片的文件名**（用户 2026.10.7 要求）。
        主窗口拿不到名字（没开图 / 相机帧 / 测试图）时就保持空，界面上会显示 placeholder 说明留空的含义。
        """
        if (options or {}).get("default_from") != "input_image_name":
            return
        win = self.main_window
        if win is None or self.node is None or not hasattr(win, "input_image_name_of_node"):
            return
        name = win.input_image_name_of_node(self.node) or ""
        if not name:
            return
        if kind == "text":
            if not widget.text():             # 控件里已经有内容就别动
                widget.setText(str(name))
        elif kind == "dir":
            if not widget.edit.text():
                widget.edit.setText(str(name))

    def _make_widget(self, key, kind, options):
        """按控件类型造控件；造不出来返回 None（该参数就当不存在，界面不崩）"""
        options = options or {}
        if kind == "combo":
            widget = QComboBox()
            entries = [str(item) for item in options.get("options", [])]
            widget.addItems(entries)
            # ★ 让下拉框**可以被压窄**（用户 2026.10.12 实测："输出图像节点窗口被遮挡" ——
            #   "选择目录…"按钮、下拉框右侧都被切掉）：
            #   `QComboBox` 的 minimumSizeHint 默认按**最长那一项**算，像
            #   "MP4（mp4v，体积小，推荐）" 这种长项会把整行顶到视口之外；而**横向滚动条是被禁用的**
            #   （用户 2026.10.7 定的"横向条永不出现"）⇒ 超出的部分被**静默裁掉**。
            #   改成"按 N 个字符算最小宽"之后：窗口够宽时照样撑满（行里有 stretch），
            #   窗口窄了就把文字省略号显示 —— 无论用户机器上字体多宽，都不会再越界。
            widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(int(options.get("min_contents", 10)))
            # "预留"选项：在下拉框里**占位置灰**（看得见、但选不了）。
            # 声明方式：param_specs 的 options 里加 "disabled": ["网络相机（预留）", ...]。
            for index, text in enumerate(entries):
                if text in [str(item) for item in options.get("disabled", [])]:
                    model_item = widget.model().item(index)
                    if model_item is not None:
                        model_item.setEnabled(False)
            default = options.get("default")
            if default is not None:
                widget.setCurrentText(str(default))
        elif kind == "int":
            widget = QSpinBox()
            widget.setRange(int(options.get("min", 0)), int(options.get("max", 9999)))
            widget.setValue(int(options.get("default", 0)))
            if options.get("odd"):
                # 卷积核尺寸必须是奇数：步长 2，再把手动输入 / 默认值里的偶数纠正过来
                widget.setSingleStep(2)
                widget.valueChanged.connect(
                    lambda value, box=widget: box.setValue(self._to_odd(value)))
        elif kind == "float":
            widget = QDoubleSpinBox()
            widget.setDecimals(int(options.get("decimals", 2)))
            widget.setRange(float(options.get("min", 0.0)), float(options.get("max", 9999.0)))
            widget.setSingleStep(float(options.get("step", 1.0)))
            widget.setValue(float(options.get("default", 0.0)))
        elif kind == "bool":
            widget = QCheckBox()
            widget.setChecked(bool(options.get("default", False)))
        elif kind == "file":
            widget = QWidget()
            row = QHBoxLayout(widget)
            row.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(str(options.get("default", "")))
            browse = QPushButton("浏览…")
            if options.get("plain"):
                # ★ plain = "只选文件"（目标5-M2 的级联文件用）：
                #   通用 file 控件在**非起点节点**上点"浏览…"弹的是"选图片"，
                #   还会顺手 `import_image_path()` 把选中的图导进图库 —— 对"级联文件"这种参数
                #   是彻头彻尾的副作用（2026.10.7 给"输出文件名"找控件时踩过同类坑）。
                browse.clicked.connect(
                    lambda _checked=False, target=edit,
                    filters=options.get("filter", "所有文件 (*.*)"):
                    self._browse_plain(target, filters))
            else:
                browse.clicked.connect(
                    lambda _checked=False, target=edit,
                    filters=options.get("filter", "所有文件 (*.*)"):
                    self._browse_file(target, filters))
            row.addWidget(edit)
            row.addWidget(browse)
            widget.edit = edit          # 取值时用它（见 _widget_value）
        elif kind == "slider_int":
            # ★ "进度条 + 微调框"（用户 2026.10.12 要求，界面格式 = 参数名 ──进度条── 数值）：
            #   · 滑块用**真范围**（拖不出界），微调框沿用"**软范围**"（越界值可以先打完、
            #     提交时才夹回上下限 —— 与其它数值框同一套手感）；两者**双向联动**；
            #   · 值相同时 setValue 不发信号，所以两条连接不会来回死循环。
            widget = QWidget()
            row = QHBoxLayout(widget)
            row.setContentsMargins(0, 0, 0, 0)
            low = int(options.get("min", 0))
            high = int(options.get("max", 255))
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, high)
            # 滑块最小宽度 60（不是 Qt 默认的 84、也不是我一开始写的 90）：
            # 实测"标签(52) + 滑块 + 微调框(70) + 边距"一旦超过滚动区视口宽度（226px），
            # 因为**横向滚动条被禁用**（用户 2026.10.7 定的"横向条永不出现"），
            # 多出来的部分会被**静默裁掉** —— 微调框右侧的上下箭头正好被切掉（截图里能看到）。
            # 给 60 之后整行最小宽 218 < 226，留 8px 余量；滑块本身有 stretch，富余时照样撑满。
            slider.setMinimumWidth(int(options.get("slider_width", 60)))
            spin = QSpinBox()
            spin.setRange(low, high)
            row.addWidget(slider, 1)
            row.addWidget(spin)
            widget.slider = slider
            widget.spin = spin
            widget.setProperty("_slider_row", True)   # 给 _tighten_param_rows() 认（标签对齐用）
            self._apply_soft_range(spin)              # 微调框照样是"软范围"
            default = int(options.get("default", low))
            spin.setValue(max(low, min(high, default)))
            slider.setValue(spin.value())
            slider.valueChanged.connect(spin.setValue)
            spin.valueChanged.connect(slider.setValue)
        elif kind == "text":
            # 纯文本输入（M5「输出图像」的"输出文件名"用它）。
            # **不能用 file 顶替**：file 的"浏览…"在非起点节点上弹的是"选图片"，
            # 还会顺手把选中的图导进图库（副作用完全不对）。
            widget = QLineEdit(str(options.get("default", "")))
            if options.get("placeholder"):
                widget.setPlaceholderText(str(options["placeholder"]))
        elif kind == "dir":
            # 选目录（M5「输出图像」的"输出目录"用它）：和 file 同形，只是弹"选择文件夹"
            widget = QWidget()
            row = QHBoxLayout(widget)
            row.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(str(options.get("default", "")))
            browse = QPushButton("选择目录…")
            browse.clicked.connect(
                lambda _checked=False, target=edit: self._browse_dir(target))
            row.addWidget(edit)
            row.addWidget(browse)
            widget.edit = edit
        elif kind == "label":
            # ★ 批次7 目标1-M1b 第 2 次修改：只读文本行（段标题）。
            #   单独一个 QLabel、**不包成"标签 + 控件"两列**（_build_param_rows 直接 addWidget 占整行）；
            #   灰字 + 允许换行：长句子不会把窗口顶宽（教训见下面"该模块没有可调参数"那行）。
            widget = QLabel(str(options.get("text", "")))
            widget.setWordWrap(True)
            widget.setStyleSheet("color:#555555;")
        else:
            return None

        widget.setObjectName("param_{0}".format(key))
        # ★ 数值输入改成"软范围"（用户 2026.10.7 要求）：越界值可以先打进去，提交时才夹回上下限
        self._apply_soft_range(widget)
        return widget

    @staticmethod
    def _to_odd(value):
        """偶数 → 最近的奇数（卷积核 / 自适应阈值块都要求奇数）"""
        value = int(value)
        return value + 1 if value % 2 == 0 else value

    def _browse_wants_folder(self):
        """
        这次点"浏览…"该弹"选文件夹"还是"选图片"？

        用户 2026.10.5 要求：图片和文件夹**分开**、对话框回到系统原生——
        图片源节点的来源选成"文件夹"时，这里就弹"选择文件夹"；否则弹"选择图片"。
        看的是下拉框**当前**选中的值（用户可能刚改过还没保存）。
        """
        if getattr(self.spec, "kind", None) != KIND_SOURCE:
            return False
        controls = getattr(self, "param_controls", None) or {}
        combo = controls.get("source_type")
        if combo is not None:
            return combo.currentText() == "文件夹"
        if self.node is None:
            return False
        return self.node.params.get("source_type") == "文件夹"

    def _browse_file(self, edit, filters):
        """file 类型参数右边那个"浏览…"按钮

        用**系统原生**对话框（用户要求：图片和文件夹分开，界面回到原生）：
          · 图片源节点的来源 = "文件夹" → 弹"选择文件夹"，选完路径就是这个文件夹
            （里面的图片会静默导入图库，方便点缩略图切换）；
          · 其它情况 → 弹"选择图片"，选完路径就是这张图。
        导入全程不弹任何提示，坏的图片自动跳过。
        """
        if self._browse_wants_folder():
            folder = QFileDialog.getExistingDirectory(self, "选择文件夹", edit.text())
            if not folder:
                return
            if self.main_window is not None and hasattr(self.main_window, "import_folder_path"):
                self.main_window.import_folder_path(folder)     # 静默导入，坏文件跳过
            edit.setText(folder)
            return

        path, _selected = QFileDialog.getOpenFileName(self, "选择图片", edit.text(), filters)
        if not path:
            return
        if self.main_window is not None and hasattr(self.main_window, "import_image_path"):
            self.main_window.import_image_path(path)            # 静默导入，读不出来就跳过
        edit.setText(path)

    def _browse_plain(self, edit, filters):
        """
        "只选文件"的浏览按钮（目标5-M2 的级联文件用）。

        与 `_browse_file()` 的区别：弹通用文件选择、选完**只把路径填进输入框** ——
        不判断"要不要选文件夹"、也不把选中的文件导进图库（那是图片源节点才需要的副作用）。
        """
        path, _selected = QFileDialog.getOpenFileName(self, "选择文件", edit.text(), filters)
        if not path:
            return
        edit.setText(path)

    def _browse_dir(self, edit):
        """dir 类型参数右边那个"选择目录…"按钮（M5「输出图像」的输出目录用）

        用**系统原生**的选文件夹对话框；选完只把路径填进输入框，**不做任何别的动作**
        （不导入、不建目录、不弹提示）——建目录留到真正保存那一刻。
        """
        folder = QFileDialog.getExistingDirectory(self, "选择输出目录", edit.text())
        if not folder:
            return
        edit.setText(folder)

    def _remove_result_tab(self):
        """处理类没有结构化结果 → 去掉"显示结果"页（那页是结果计数）"""
        result_page = self.ui.findChild(QWidget, "tab_3")
        if result_page is None:
            return
        index = self.ui.tabWidget.indexOf(result_page)
        if index >= 0:
            self.ui.tabWidget.removeTab(index)

    def _remove_run_tab(self):
        """"没有可调参数"的节点：去掉"运行参数"页（用户 2026.12.4 要求）。

        ★ 为什么放在本类（GenericProcessDialog）而不是基类 LineParamsDialog：
          专用窗口 CircleParamsDialog / GrayParamsDialog 虽然也继承 LineParamsDialog，
          但它们有自己写死的参数控件（param_specs 是 None）⇒ **绝不能**被这条规则删页。
          本类只被"通用窗口"路径使用 ⇒ 在这里做，天然不影响专用窗口。
        """
        run_page = self.ui.findChild(QWidget, "tab_2")
        if run_page is None:
            return
        index = self.ui.tabWidget.indexOf(run_page)
        if index >= 0:
            self.ui.tabWidget.removeTab(index)

    def _remove_basic_tab(self):
        """"流程起点"类节点（图片源）：去掉"基本参数"页——它没有上游，图像源绑定无从谈起"""
        basic_page = self.ui.findChild(QWidget, "tab")
        if basic_page is None:
            return
        index = self.ui.tabWidget.indexOf(basic_page)
        if index >= 0:
            self.ui.tabWidget.removeTab(index)

    def _remove_run_buttons(self):
        """
        "流程起点"类节点的窗口去掉"执行 / 连续执行"两个按钮，只留"确定"（用户 2026.10.5 要求）。

        理由：它的参数只是"从哪儿拿图"，没有可以单独预览的算法效果；
        留着那两个按钮只会让人以为"在这里执行的是这个节点"。
        点"确定" = 保存参数并关闭（见下面重写的 on_ok）。
        """
        for name in ("btn_run", "btn_cont"):
            btn = self.ui.findChild(QWidget, name)
            if btn is not None:
                btn.hide()

    def on_ok(self):
        """点"确定"：起点节点只保存参数并关窗；其它算子沿用父类行为（先执行一次单步再关）"""
        if getattr(self.spec, "kind", None) == KIND_SOURCE:
            self._update_params()
            # ★ 与其它窗口保持一致（批次4 目标4 轮2）：起点节点目前没有校验规则，属"有备无患"
            self._validate_params()
            # 用户 2026.10.5 要求：在图片源窗口点"确定"时，就把这张图加进图像列表里
            if self.main_window is not None and hasattr(self.main_window, "_ensure_source_images_in_gallery"):
                self.main_window._ensure_source_images_in_gallery()
            self.accept()
            return
        super().on_ok()

    # ------------------------------------------------------------------
    # 参数读写：基本参数交给父类，动态控件由本类处理
    # ------------------------------------------------------------------
    def _load_params(self):
        super()._load_params()          # 图像源 / ROI / 继承 / 外扩 / 框选（父类那套）
        controls = getattr(self, "param_controls", None) or {}
        if not controls or self.node is None:
            return
        for key, _label, kind, options in list(getattr(self.spec, "param_specs", None) or []):
            if kind == "label":
                continue                # 只读文本行：不当参数读（M1b 第 2 次修改）
            widget = controls.get(key)
            if widget is None:
                continue
            value = self.node.params.get(key, (options or {}).get("default"))
            self._set_widget_value(kind, widget, value)
        # ★ 批次7 目标1-M1b 第 2 次修改：点选数值框按**输入图尺寸**做事
        #   ① 仍是"自动"（键缺失 / -1）的框填成默认角点 —— 用户一开窗就看得见、能直接改；
        #   ② 全部按图尺寸设上下限（静默夹紧，不出黄字，用户 2026.12.5 拍板 ②）。
        #   ★ 第 3 次修改（用户 2026.12.5）：改由 `_fill_point_spins()` **自己判有没有真图**
        #     —— 有图 ⇒ 0 / W-1；没图（刚建节点 / 没连线 / 上游没图）⇒ 全部显示 -1。
        #     不再用 `_roi_img_size` 的 640×480 兜底判（那会让没图时显示 0 / 639）。
        self._fill_point_spins()
        self._apply_point_soft_limits()

    def _update_params(self):
        super()._update_params()        # 基本参数照旧存
        if self.node is None:
            return

        # 父类会把直线专用的 5 个参数也写进 node.params（那些控件只是被藏起来了，
        # 值还在）——通用窗口的算子用不上，这里**先**删掉。
        # 注意这一步必须放在下面"没有动态控件就返回"之前：取反这类没有参数的算子
        # 也得把直线参数清掉，否则会混进节点参数和方案文件里。
        for key in ("canny_low", "canny_high", "hough_threshold",
                    "min_line_length", "max_line_gap"):
            self.node.params.pop(key, None)

        if getattr(self.spec, "kind", None) in (KIND_SOURCE, KIND_SINK):
            # 起点节点（图片源）和输出类节点（输出图像）都没有"处理区域"这个概念：
            # 把父类写进来的 ROI 参数一并清掉，免得方案文件里留一堆没用的 roi_x / roi_w
            # —— 画面上那个莫名其妙的黄框就是这么来的
            # （对话框曾经把"主窗口当前图的尺寸"当成 ROI 默认值写了进去，用户实测看到 512×512 的怪框）。
            for key in ("roi_x", "roi_y", "roi_w", "roi_h", "roi_shape", "roi_inherit",
                        "hide_roi"):
                self.node.params.pop(key, None)

        controls = getattr(self, "param_controls", None) or {}
        for key, _label, kind, _options in list(getattr(self.spec, "param_specs", None) or []):
            if kind == "label":
                continue                # 只读文本行：不当参数存（M1b 第 2 次修改）
            widget = controls.get(key)
            if widget is None:
                continue
            self.node.params[key] = self._widget_value(kind, widget)

        # ★ 批次7 目标1-M1b 第 2 次修改：点框的值仍等于「默认角点」⇒ 不写进参数（保持"自动"）。
        #   否则换一张尺寸不同的图，上一张图的尺寸就被写死了（用户 2026.12.5 的诉求）。
        if hasattr(self, "_drop_default_point_keys"):
            self._drop_default_point_keys()

    def _set_widget_value(self, kind, widget, value):
        if value is None:
            return
        if kind == "label":
            return                      # 只读文本行：没有值可写（M1b 第 2 次修改）
        if kind == "combo":
            widget.setCurrentText(str(value))
        elif kind == "int":
            widget.setValue(int(value))
        elif kind == "float":
            widget.setValue(float(value))
        elif kind == "bool":
            widget.setChecked(bool(value))
        elif kind == "file":
            widget.edit.setText(str(value))
        elif kind == "text":
            widget.setText(str(value))
        elif kind == "dir":
            widget.edit.setText(str(value))
        elif kind == "slider_int":
            widget.spin.setValue(int(value))

    def _widget_value(self, kind, widget):
        if kind == "label":
            return None                 # 只读文本行：不参与参数存写（M1b 第 2 次修改）
        if kind == "combo":
            return widget.currentText()
        if kind == "int":
            return widget.value()
        if kind == "slider_int":
            return widget.spin.value()
        if kind == "float":
            return widget.value()
        if kind == "bool":
            return widget.isChecked()
        if kind == "file":
            return widget.edit.text()
        if kind == "text":
            return widget.text()
        if kind == "dir":
            return widget.edit.text()
        return None
