# -*- coding: utf-8 -*-
"""图库工具栏图标（批次6 目标5-M3，`5.3.2` 重做）。

★ 上一轮（`5.3.2` 首版）四条改动**一条都没生效**，本轮 A 步探针查明的**真因**：
1. ★★ **调用顺序反了**：`main.py` 里 `install_gallery_icons()` 在 **L348** 跑，而
   `ImageGalleryWidget(...)` 在 **L436** 才创建，它的 `__init__`（`ImageGalleryWidget.py`
   L271~277）会 **`setToolTip(长解释)`** ⇒ 把本次设的短 tooltip **覆盖回去** ✗
   （探针实验：手动再调一次 `install_gallery_icons()` ⇒ 「停止」的 tip 立刻从长句变成「停止」）
   ⇒ 修法：**本模块改成 `QTimer.singleShot(0, …)` 延迟执行**，保证在 `ImageGalleryWidget`
   构造之后、布局定稿之后再改 ✓（`main.py` 调用点不用动）
2. ★★ **高度变矮 26 → 23**：`ToolButtonTextOnly → ToolButtonIconOnly` 会让高度从 26 压到 23
   ⇒ 探针实测"复原成 TextOnly 后 = 52×26" ⇒ **基准高度 26 必须在改 style 之前取**，
   改完再 `setFixedHeight(26)` 锁回来 ✓
3. ★★ **折叠按钮根本没换过图标**：探针里 `setChecked(True/False)` 后 `icon().cacheKey()`
   **完全一样** ⇒ 上一轮压根没接翻转逻辑（回档后连代码都没了）⇒ 本轮接 `toggled` 信号，
   用 `QTransform().rotate(180)` 生成"朝上"图标 ✓
4. `gallery_run_mode` / `gallery_auto_switch` 的长 tooltip 同样来自 `ImageGalleryWidget`
   ⇒ 延迟执行后覆盖：下拉框**清空** tooltip，自动切换**去文字** + tooltip「自动切换」✓

★ 另：`QToolButton` 默认 `ToolButtonIconOnly`，而 `.ui` 里这 5 个是 `ToolButtonTextOnly`；
  纯图标模式要显式 `setToolButtonStyle(ToolButtonIconOnly)`，但 **text() 保留**（老用例按文字断言）。
"""
from PySide2.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide2.QtGui import QIcon, QTransform
from PySide2.QtWidgets import (QCheckBox, QComboBox, QLabel, QSlider, QToolButton, QWidget, QSizePolicy)

from widgets.node_visuals import make_icon

TOOLBAR_BTN_W = 40              # ★ 按钮宽度（用户自己调，改完重启生效）
TOOLBAR_BTN_H = 30              # ★ 按钮高度（同上；宽高都由常量直接固定，程序不再自己算）
TOOLBAR_ICON_RATIO = 0.8        # ★ 图标 = "按钮较窄边" × 该比例 ⇒ 改宽高图标自动跟着变
TOOLBAR_ICON_MIN = 8            # 图标像素下限（防极端值）
TOOLBAR_ICON_MAX = 48           # 图标像素上限
# ★ 图标像素 = clamp(round(min(W,H) × RATIO), MIN, MAX)；判据引用同一常量、不写死
TOOLBAR_ICON_SIZE = max(
    TOOLBAR_ICON_MIN,
    min(TOOLBAR_ICON_MAX,
        int(round(min(TOOLBAR_BTN_W, TOOLBAR_BTN_H) * TOOLBAR_ICON_RATIO))))
BESIDE_TEXT = False             # True = 图标+文字；False = 纯图标 + tooltip

# ★ 去灰底：`autoRaise` 让按钮扁平；QSS 显式透明，并**保留 hover / 按下反馈**
#   （★ 点击判定区仍是整个按钮矩形 —— `QToolButton` 天然如此，与是否画背景无关）
BTN_QSS = ("QToolButton{background:transparent;border:none;}"
           "QToolButton:hover{background:#e6e6e6;border-radius:3px;}"
           "QToolButton:pressed{background:#d8d8d8;border-radius:3px;}")

# ★★ 自动切换（`5.3.4` 起）：**改成真正的滑动开关** —— `main.ui` 里是
#   「QLabel「自动切换」（左） + QSlider（右，对象名仍叫 gallery_auto_switch）」的横排；
#   轨道/填充/滑块由 QSS 画，**`::handle` 支持 border-radius ⇒ 能画出白色圆滑块** ✓
#   （上一版用 QCheckBox 只能做"药丸色块"，用户实测不接受 ✗）
#   · 关 = 灰轨道 + 滑块在左；开 = 橙色轨道 + 滑块在右
SWITCH_W = 40                   # ★ 开关宽度（用户可调，重启生效）
SWITCH_H = 20                   # ★ 开关高度（同上）
SWITCH_KNOB = 18                # ★ 圆滑块直径（≈ 开关高 - 2）
SWITCH_GAP = 8                  # ★ 文字与开关的间距（.ui 里的 layout spacing，同步值）
_AUTO_SWITCH_RANGE = (0, 1)     # 0=关 / 1=开
_SWITCH_TRACK = (
    "QSlider{background:transparent;}"
    "QSlider::groove:horizontal{height:%dpx;border-radius:%dpx;"
    "background:#c8c8c8;border:1px solid #b0b0b0;}"
    % (SWITCH_H - 2, (SWITCH_H - 2) // 2))
_SWITCH_KNOB = (
    "QSlider::handle:horizontal{width:%dpx;height:%dpx;margin:0 0;"
    "border-radius:%dpx;background:#ffffff;border:1px solid #b0b0b0;}"
    % (SWITCH_KNOB, SWITCH_KNOB, SWITCH_KNOB // 2))
# ★ 按状态切换两套样式：**关态把 sub-page 设成透明** ——
#   否则 0..handle 中心那段会露出一个 9px 的橙色小圆角（实测截图能看到，像 bug ✗）
SWITCH_QSS_OFF = _SWITCH_TRACK + \
    "QSlider::sub-page:horizontal{background:transparent;border:none;}" + _SWITCH_KNOB
SWITCH_QSS_ON = _SWITCH_TRACK + \
    ("QSlider::sub-page:horizontal{background:#e8892b;border-radius:%dpx;}"
     % ((SWITCH_H - 2) // 2)) + _SWITCH_KNOB
SWITCH_QSS = SWITCH_QSS_ON      # 兼容旧名（方案/判据里引用的就是"开态"那套）


def apply_switch_style(sw):
    """按当前值贴"开/关"两套样式（★ 关态不画橙色，避免左侧露小橙块）。"""
    if sw is None:
        return
    try:
        sw.setStyleSheet(SWITCH_QSS_ON if int(sw.value()) == _AUTO_SWITCH_RANGE[1]
                         else SWITCH_QSS_OFF)
    except Exception:
        pass


def _switch_press(self, event):
    """★ 点开关的**任何位置**（白色滑块 / 灰橙轨道 / 边角）都只做一次"翻转"。

    真因：`QSlider` 默认行为是"点 handle = 开始拖动、点 groove = page-step"，
    所以**关态点左侧白色滑块时 0 → 0 不变**（用户实测"点白色区域不能切换"）。
    这里改成整体当开关用：左键按下即 0↔1，不再支持按住拖动（用户拍板放弃拖动）。
    """
    try:
        if event.button() == Qt.LeftButton:
            cur = int(self.value())
            self.setValue(_AUTO_SWITCH_RANGE[0] if cur == _AUTO_SWITCH_RANGE[1]
                          else _AUTO_SWITCH_RANGE[1])
            event.accept()
            return
    except Exception:
        pass
    QSlider.mousePressEvent(self, event)


def _switch_move(self, event):
    """★ 接管移动：开关不做拖动（否则按住一移就把状态改了）。"""
    event.accept()


def _switch_release(self, event):
    """★ 接管松开：**不能交回 QSlider** —— 它默认会按鼠标位置重算 value，
    把按下时刚翻转好的值又算回去（实测：点左侧 0→1，松开又变回 0 ✗）。"""
    event.accept()


class _SwitchClickFilter(QObject):
    """★ 把开关当"整体按钮"用：左键按下即翻转 0↔1，并吞掉按下/移动/松开。

    ★★ 为什么用事件过滤器，而不是覆盖 `mousePressEvent`：
      本工程实测 —— 用 `types.MethodType` 把 `mousePressEvent` 挂到**实例**上，
      对 Qt 的**虚函数**事件分发**无效**（PySide2 只看类级覆盖），点左端仍 0→0；
      而 `isChecked` / `setChecked` 这类**普通 Python 方法**用 MethodType 挂是有效的
      （所以 `install_switch_compat` 那套兼容层没问题）。
      事件过滤器走 `QObject.eventFilter`，能真正拦住 ⇒ 用它。
      ★ 另外必须一起吞掉 Release / Move：否则松开时 QSlider 会**按鼠标位置重算 value**，
        把刚翻转的值又改回去（实测 0→1 松手又变 0）。
    """

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t == QEvent.MouseButtonPress:
                if ev.button() == Qt.LeftButton:
                    cur = int(obj.value())
                    obj.setValue(_AUTO_SWITCH_RANGE[0] if cur == _AUTO_SWITCH_RANGE[1]
                                 else _AUTO_SWITCH_RANGE[1])
                    return True                      # 吞掉按下
            if t in (QEvent.MouseButtonRelease, QEvent.MouseMove):
                return True                          # 吞掉，别让滑块按位置重算
        except Exception:
            pass
        return False


_SWITCH_CLICK_FILTER = _SwitchClickFilter()   # ★ 模块级持有，防 GC
_SWITCH_CLICK_PROTECTED = []                  # 已装的开关 id（供判据核对"真的装了"）


def install_switch_press(widget):
    """给开关挂"点哪都切换"的事件过滤器（只挂一次）。"""
    if widget is None:
        return widget
    if getattr(widget, "_switch_press_installed", False):
        return widget
    try:
        widget.installEventFilter(_SWITCH_CLICK_FILTER)
        widget._switch_press_installed = True
        _SWITCH_CLICK_PROTECTED.append(id(widget))
    except Exception:
        pass
    return widget


class _WheelBlocker(QObject):
    """★ 吞掉滚轮事件：用户滚日志/图库时别把开关滚着改了。"""

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Wheel:
                return True
        except Exception:
            pass
        return False


_WHEEL_BLOCKER = _WheelBlocker()    # ★ 模块级持有引用（否则被 GC）
_WHEEL_PROTECTED = []               # 已装滚轮保护的控件 id（供判据核对"真的装了"）


def switch_checked(widget):
    """统一取"开关是否打开"：兼容 QSlider（0/1）与 QCheckBox（旧兜底）。"""
    if widget is None:
        return False
    try:
        if isinstance(widget, QCheckBox):
            return bool(widget.isChecked())
        return int(widget.value()) == _AUTO_SWITCH_RANGE[1]
    except Exception:
        return False


def switch_set_checked(widget, on):
    """统一设置开关状态（兼容两种控件）。"""
    if widget is None:
        return
    try:
        if isinstance(widget, QCheckBox):
            widget.setChecked(bool(on))
        else:
            widget.setValue(_AUTO_SWITCH_RANGE[1] if on else _AUTO_SWITCH_RANGE[0])
    except Exception:
        pass


def connect_switch(widget, slot):
    """统一接线：变化时把**布尔值**送给 slot（兼容 QSlider / QCheckBox）。"""
    if widget is None:
        return
    try:
        if isinstance(widget, QCheckBox):
            widget.toggled.connect(slot)
        else:
            widget.valueChanged.connect(
                lambda v: slot(int(v) == _AUTO_SWITCH_RANGE[1]))
    except Exception:
        pass


def install_switch_compat(widget):
    """★ 给 QSlider 补上 **QCheckBox 的常用接口** ⇒ 老代码 / 老用例（26 处 `setChecked`）零改动。

    只补"读写状态"这几个方法（`isChecked` / `setChecked` / `checkState` / `toggle`），
    不伪造 `toggled` 信号（需要信号的请走 `connect_switch`）。
    """
    if widget is None or isinstance(widget, QCheckBox):
        return widget
    if getattr(widget, "_switch_compat", False):
        return widget
    try:
        import types
        widget.isChecked = types.MethodType(lambda self: switch_checked(self), widget)
        widget.setChecked = types.MethodType(
            lambda self, on=False: switch_set_checked(self, bool(on)), widget)
        widget.checkState = types.MethodType(
            lambda self: (Qt.Checked if switch_checked(self) else Qt.Unchecked), widget)
        widget.toggle = types.MethodType(
            lambda self: switch_set_checked(self, not switch_checked(self)), widget)
        widget._switch_compat = True
    except Exception:
        pass
    return widget

NAMES = [
    "gallery_stop_button", "gallery_add_button", "gallery_add_folder_button",
    "gallery_delete_button", "gallery_collapse_button",
]

# 控件对象名 → (图标 key, tooltip 文案)  ★ tooltip 只写按钮名（用户 2026.11.29 要求）
TOOLBAR_BUTTONS = {
    "gallery_stop_button": ("toolbar_stop", "停止"),
    "gallery_add_button": ("toolbar_add_image", "导入图片"),
    "gallery_add_folder_button": ("toolbar_add_folder", "导入文件夹"),
    "gallery_delete_button": ("toolbar_delete", "删除"),
    "gallery_collapse_button": ("toolbar_dropdown", "折叠"),
}
AUTO_SWITCH_KEY = "toolbar_auto_switch"
AUTO_SWITCH_NAME = "gallery_auto_switch"
AUTO_SWITCH_TIP = "自动切换"
RUN_MODE_NAME = "gallery_run_mode"
BAR_NAME = "gallery_toolbar"

# 折叠按钮的两态图标（展开 = 朝上"收起" / 折叠 = 朝下"展开"）
_collapse_icons = {}


def flip_icon(icon):
    """把图标旋转 180°（同一张 svg，不需要新素材）。"""
    pm = icon.pixmap(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE)
    if pm.isNull():
        return icon
    return QIcon(pm.transformed(QTransform().rotate(180)))


def _apply(ui, beside_text=False):
    """给工具栏控件装图标 + 短 tooltip + 固定宽高 + 去灰底；返回成功条数。"""
    ok = 0
    for name, (key, tip) in TOOLBAR_BUTTONS.items():
        btn = ui.findChild(QToolButton, name)
        if btn is None:
            continue
        try:
            btn.setIcon(make_icon(key, size=TOOLBAR_ICON_SIZE))
            btn.setIconSize(QSize(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE))
            if beside_text:
                btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            else:
                btn.setToolButtonStyle(Qt.ToolButtonIconOnly)   # ★ text() 保留
            btn.setAutoRaise(True)                  # ★ 去灰底（扁平；点击区仍是整块）
            btn.setStyleSheet(BTN_QSS)              # ★ 保留 hover / 按下反馈
            btn.setFixedWidth(TOOLBAR_BTN_W)        # ★ 宽高都由常量直接固定
            btn.setFixedHeight(TOOLBAR_BTN_H)
            btn.setToolTip(tip)                     # ★ 覆盖 ImageGalleryWidget 里的长解释
            ok += 1
        except Exception:
            pass
    return ok


def _apply_auto_switch(ui):
    """自动切换：★ `5.3.4` 起是 QSlider（文字在左边的 QLabel 里），这里统一样式与尺寸。"""
    sw = ui.findChild(QSlider, AUTO_SWITCH_NAME)
    if sw is None:
        # 兜底：如果 .ui 还是旧的 QCheckBox，就按旧方式处理（兼容老文件）
        box = ui.findChild(QCheckBox, AUTO_SWITCH_NAME)
        if box is None:
            return 0
        try:
            box.setIcon(QIcon())
            box.setText(AUTO_SWITCH_TIP)
            box.setToolTip(AUTO_SWITCH_TIP)
            return 1
        except Exception:
            return 0
    try:
        sw.setRange(_AUTO_SWITCH_RANGE[0], _AUTO_SWITCH_RANGE[1])
        sw.setSingleStep(1)
        sw.setPageStep(1)
        sw.setOrientation(Qt.Horizontal)
        sw.setFocusPolicy(Qt.NoFocus)               # ★ 键盘别抢焦点
        apply_switch_style(sw)                      # ★ 轨道 / 橙填充 / 白色圆滑块（按当前值选样式）
        sw.setFixedSize(SWITCH_W, SWITCH_H)         # ★ 尺寸由常量决定（用户可调）
        sw.setToolTip(AUTO_SWITCH_TIP)              # ★ 覆盖 ImageGalleryWidget 的长解释
        install_switch_press(sw)                    # ★ 点任何位置都切换（5.3.5）
        sw.installEventFilter(_WHEEL_BLOCKER)       # ★ 滚轮不改值
        _WHEEL_PROTECTED.append(id(sw))             # 供判据核对"真的装了"
        sw.valueChanged.connect(lambda *_: apply_switch_style(sw))   # ★ 状态变化时换样式
        _tighten_auto_switch_label(ui)              # ★ 文字与开关贴合（5.3.5 真因修复）
        return 1
    except Exception:
        return 0


def _tighten_auto_switch_label(ui):
    """★ `5.3.5` 真因修复：文字与开关"看起来距离远"，**不是 spacing 的问题**。

    探针实测（改前）：`layout.spacing()` 与实测间距都 = 8px（正确），
    但 **`lbl_auto_switch.width()` = 106，而它的 `sizeHint().width()` 只有 53**
    ⇒ 标签被 `QHBoxLayout` 拉伸占掉多余宽度，文字左对齐、右侧留出一大片空白，
    视觉上就变成"文字和开关隔得很远"。

    修法：把标签与外层容器的尺寸策略都收紧成 **Maximum**
    ⇒ 标签只占文字宽，多余空间交还给工具栏的 spacer，两者自然贴合 8px。
    """
    lbl = ui.findChild(QLabel, "lbl_auto_switch")
    if lbl is not None:
        try:
            lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            if lbl.minimumWidth() > 0:
                lbl.setMinimumWidth(0)
        except Exception:
            pass
    wrap = ui.findChild(QWidget, "auto_switch_wrap")
    if wrap is not None:
        try:
            wrap.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        except Exception:
            pass


def _apply_run_mode(ui):
    """下拉框按用户拍板**不加图标**，只把长 tooltip 清掉。"""
    combo = ui.findChild(QComboBox, RUN_MODE_NAME)
    if combo is None:
        return
    try:
        combo.setToolTip("")
    except Exception:
        pass


def _subscribe_collapse(ui):
    """折叠按钮 toggled ⇒ 换图标（展开=朝上 / 折叠=朝下）。"""
    btn = ui.findChild(QToolButton, "gallery_collapse_button")
    if btn is None:
        return
    base = btn.icon()
    _collapse_icons["closed"] = base                # 朝下 = 已折叠（可展开）
    _collapse_icons["open"] = flip_icon(base)       # 朝上 = 展开中（可收起）

    def _sync(checked):
        try:
            btn.setIcon(_collapse_icons["closed"] if checked else _collapse_icons["open"])
        except Exception:
            pass

    try:
        btn.toggled.connect(_sync)
        _sync(btn.isChecked())                      # 按当前状态设一次初值
    except Exception:
        pass


def _fits(ui):
    bar = ui.findChild(QWidget, BAR_NAME)
    if bar is None:
        return True
    need = 0
    for child in bar.findChildren(QWidget):
        if child.parent() is bar and child.isVisible():
            need = max(need, child.x() + child.width())
    return need <= bar.width() + 1


def _run(host, beside_text):
    """真正干活（★ 延迟到事件循环里执行，见模块头"真因 1"）。"""
    win = getattr(host, "main_window", host)
    ui = win
    _apply(ui, beside_text=beside_text)
    _apply_auto_switch(ui)
    _apply_run_mode(ui)
    _subscribe_collapse(ui)


def install_gallery_icons(host):
    """装配入口：★ 延迟到事件循环之后执行，保证覆盖 `ImageGalleryWidget` 设的长 tooltip。"""
    def _later():
        try:
            _run(host, BESIDE_TEXT)
            from PySide2.QtWidgets import QApplication
            QApplication.processEvents()
            if not _fits(getattr(host, "main_window", host)):
                _run(host, False)                   # 放不下 ⇒ 退回纯图标 + tooltip
                QApplication.processEvents()
        except Exception:
            pass

    QTimer.singleShot(0, _later)
