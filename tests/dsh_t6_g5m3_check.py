# -*- coding: utf-8 -*-
"""批次6 目标5-M3：图库工具栏图标（第 62 套）。

判据（全部引用常量，不写死 16 / 不写死尺寸）：
 ① 5 个 QToolButton 图标非空且非空白
 ② 风格与 gallery_icons.BESIDE_TEXT 一致（True=图标+文字 / False=纯图标+tooltip）
 ③ gallery_auto_switch **文字恢复「自动切换」+ 已去图标 + 可勾选**
 ④ gallery_run_mode 没被加图标（按用户拍板"不加"）且 **tooltip 已清空**
 ⑤ 工具栏不溢出、图标没把工具栏撑高
 ⑥ toolbar_icons 的 6 张文件都存在
 ⑦ 9 个既有控件仍能被 findChild 取到（没改对象名）
 ⑧ ★ 按钮 **宽 == TOOLBAR_BTN_W** 且 **高 == TOOLBAR_BTN_H**（都引用常量，用户改数字不红）
 ⑧b ★ **图标像素 == 由 TOOLBAR_ICON_RATIO 算出的值**（自适应按钮尺寸）
 ⑧c ★ **去灰底**：autoRaise 为真 + 背景透明 + **保留 hover / pressed 反馈**
 ⑨ ★ tooltip 逐个 == **按钮短名**，且**不含长句**（"批量执行/执行范围/是否跟随"）
 ⑩ ★ 折叠按钮 **toggled 后图标真的换**（cacheKey 变化）⇒ 证明"翻转"生效
 ⑪ ★ 自动切换**仍是 QCheckBox**、indicator 已样式化（开/关两态）
 ⑪b ★ 勾选语义未变（True/False 往返正常）
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide2.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide2.QtTest import QTest  # noqa: E402
from PySide2.QtUiTools import QUiLoader  # noqa: E402
from PySide2.QtWidgets import (QApplication, QCheckBox, QComboBox, QLabel,  # noqa: E402
                               QSlider, QToolButton, QWidget)

import widgets.gallery_icons as GI  # noqa: E402
import widgets.node_visuals as NV  # noqa: E402

fails = []
passes = [0]


def check(title, cond, detail=None):
    if cond:
        passes[0] += 1
        print("PASS  %s" % title)
    else:
        fails.append(title)
        print("FAIL  %s   <- %r" % (title, detail))


app = QApplication.instance() or QApplication([])

loader = QUiLoader()
_holder = QWidget()          # ★ 必须保留引用：临时 parent 被 GC 会连带销毁加载出的窗口
ui = loader.load(os.path.join(ROOT, "main.ui"), _holder)
assert ui is not None, "main.ui 加载失败"
ui.resize(1400, 900)
ui.show()
app.processEvents()
app.processEvents()


class _Host(object):
    def __init__(self, win):
        self.main_window = win


BTNS_ALL = ["gallery_stop_button", "gallery_add_button", "gallery_add_folder_button",
            "gallery_delete_button", "gallery_collapse_button"]

GI.install_gallery_icons(_Host(ui))
for _ in range(4):
    app.processEvents()

BAR = ui.findChild(QWidget, "gallery_toolbar")
BTNS = ["gallery_stop_button", "gallery_add_button", "gallery_add_folder_button",
        "gallery_delete_button", "gallery_collapse_button"]
SIZE = GI.TOOLBAR_ICON_SIZE


def _opaque(icon, px=SIZE):
    if icon is None or icon.isNull():
        return 0
    pm = icon.pixmap(px, px)
    if pm.isNull():
        return 0
    img = pm.toImage()
    cnt = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixelColor(x, y).alpha() > 0:
                cnt += 1
    return cnt


# ① 5 个按钮图标非空
bad = []
for nm in BTNS:
    b = ui.findChild(QToolButton, nm)
    if b is None:
        bad.append(nm + ":missing")
        continue
    if _opaque(b.icon()) <= 0:
        bad.append(nm + ":blank")
check("① 5 个 QToolButton 都有非空非空白图标", not bad, bad)

# ② 风格与 BESIDE_TEXT 一致
want = Qt.ToolButtonTextBesideIcon if GI.BESIDE_TEXT else Qt.ToolButtonIconOnly
style_bad = []
for nm in BTNS:
    b = ui.findChild(QToolButton, nm)
    if b is None:
        style_bad.append(nm + ":missing")
        continue
    if b.toolButtonStyle() != want:
        style_bad.append("%s:%d!=%d" % (nm, b.toolButtonStyle(), want))
    if GI.BESIDE_TEXT:
        if not b.text():
            style_bad.append(nm + ":textLost")
    else:
        if not b.toolTip():
            style_bad.append(nm + ":tipLost")
check("② 按钮风格与 BESIDE_TEXT(%s) 一致，且文字/tooltip 未丢" % GI.BESIDE_TEXT,
      not style_bad, style_bad)

# ③ ★ 自动切换 = 真正的滑动开关（`5.3.4`）：QSlider(0/1) + QSS 画白色圆滑块
sw = ui.findChild(QSlider, "gallery_auto_switch")
check("③ 自动切换是 QSlider 且 range == (0, 1)",
      isinstance(sw, QSlider) and sw.minimum() == 0 and sw.maximum() == 1,
      (type(sw).__name__ if sw is not None else None,
       (sw.minimum(), sw.maximum()) if sw is not None else None))

# ③b ★ QSS 里必须同时有 ::handle 和 border-radius ⇒ 证明**真有圆滑块**（不是纯色药丸）
_sw_ss = (sw.styleSheet() or "") if sw is not None else ""
check("③b 开关 QSS 含 ::handle 与 border-radius（圆滑块而非纯色块）",
      "::handle" in _sw_ss and "border-radius" in _sw_ss,
      _sw_ss[:140])

# ③c ★ 取值/设置往返：开 = value 1 / 关 = value 0（`switch_checked` 兼容层随之正确）
_rt_bad = []
if sw is not None:
    GI.switch_set_checked(sw, True)
    for _ in range(2):
        app.processEvents()
    if not (sw.value() == 1 and GI.switch_checked(sw) is True):
        _rt_bad.append("on:%r/%r" % (sw.value(), GI.switch_checked(sw)))
    GI.switch_set_checked(sw, False)
    for _ in range(2):
        app.processEvents()
    if not (sw.value() == 0 and GI.switch_checked(sw) is False):
        _rt_bad.append("off:%r/%r" % (sw.value(), GI.switch_checked(sw)))
else:
    _rt_bad.append("switch is None")
check("③c 开关取值/设置往返正常（1↔开、0↔关）", not _rt_bad, _rt_bad)

# ③d ★ 顺序：文字「自动切换」在左、开关在右（用户 2026.11.30 要求，参考图 2）
lbl = ui.findChild(QLabel, "lbl_auto_switch")
_lay = None
try:
    _lay = sw.parentWidget().layout() if sw is not None else None
except Exception:
    _lay = None
_i_lbl = _lay.indexOf(lbl) if (_lay is not None and lbl is not None) else -1
_i_sw = _lay.indexOf(sw) if (_lay is not None and sw is not None) else -1
check("③d 文字「自动切换」在左、开关在右",
      lbl is not None and _i_lbl >= 0 and _i_sw >= 0 and _i_lbl < _i_sw,
      (lbl.text() if lbl is not None else None, _i_lbl, _i_sw))

# ③e ★ 滚轮不改值（★ 不派发真实 wheel 事件：那会把进程打崩）
#   改为核对两件事：① 生产代码**确实给这个控件装了**滚轮过滤器；② 过滤器对 Wheel 返回 True、
#   对其它事件返回 False（= 它真的在拦滚轮，而不是恒返回 True 的假拦截）
check("③e 开关已装滚轮保护，且过滤器只拦 Wheel（对其它事件放行）",
      sw is not None and id(sw) in GI._WHEEL_PROTECTED
      and GI._WHEEL_BLOCKER.eventFilter(sw, QEvent(QEvent.Wheel)) is True
      and GI._WHEEL_BLOCKER.eventFilter(sw, QEvent(QEvent.MouseMove)) is False,
      (sw is not None and id(sw) in GI._WHEEL_PROTECTED,
       GI._WHEEL_BLOCKER.eventFilter(sw, QEvent(QEvent.Wheel)) if sw is not None else None,
       GI._WHEEL_BLOCKER.eventFilter(sw, QEvent(QEvent.MouseMove)) if sw is not None else None))

# ③f ★ 接线语义未变：`connect_switch` 变化时发的是**布尔值**
_seen = []
if sw is not None:
    GI.connect_switch(sw, lambda b: _seen.append(b))
    sw.setValue(1)
    for _ in range(2):
        app.processEvents()
    sw.setValue(0)
    for _ in range(2):
        app.processEvents()
check("③f connect_switch 发的是布尔值（生产端信号语义未变）",
      _seen == [True, False], _seen)

# ④ 运行模式下拉不加图标（用户拍板）+ tooltip 清空
combo = ui.findChild(QComboBox, "gallery_run_mode")
check("④ gallery_run_mode 未加图标且 tooltip 已清空",
      combo is not None and combo.count() >= 2 and combo.itemIcon(0).isNull()
      and combo.toolTip() == "",
      (combo is None, combo.itemIcon(0).isNull() if combo else None,
       combo.toolTip() if combo else None))

# ⑤ 不溢出 / 不撑高
last = ui.findChild(QToolButton, "gallery_collapse_button")
over = (last.x() + last.width()) - BAR.width()
check("⑤ 工具栏不溢出（最后控件右缘 ≤ 工具栏宽）", over <= 1, over)
check("⑤b 图标没把工具栏撑高（高 ≤ TOOLBAR_BTN_H + 8）",
      BAR.height() <= GI.TOOLBAR_BTN_H + 8, BAR.height())

# ⑥ toolbar_icons 6 张文件都在
miss = [k for k, rel in NV.SVG_TOOLBAR.items()
        if not os.path.isfile(os.path.join(NV._SVG_ROOT, rel.replace("/", os.sep)))]
check("⑥ toolbar_icons 的 %d 张文件都存在" % len(NV.SVG_TOOLBAR), not miss, miss)

# ⑦ 既有控件未被改名
need = ["gallery_toolbar", "gallery_count_label", "gallery_auto_switch", "gallery_run_mode",
        "gallery_stop_button", "gallery_add_button", "gallery_add_folder_button",
        "gallery_delete_button", "gallery_collapse_button"]
gone = [n for n in need if ui.findChild(QWidget, n) is None]
check("⑦ 9 个既有控件仍可 findChild", not gone, gone)

# ⑧ ★ 宽 == TOOLBAR_BTN_W、高 == TOOLBAR_BTN_H（★ 都引用常量 ⇒ 用户改数字不红）
size_bad = []
for nm in BTNS_ALL:
    b = ui.findChild(QToolButton, nm)
    if b is None:
        size_bad.append(nm + ":missing")
        continue
    if b.width() != GI.TOOLBAR_BTN_W:
        size_bad.append("%s:w=%d!=%d" % (nm, b.width(), GI.TOOLBAR_BTN_W))
    if b.height() != GI.TOOLBAR_BTN_H:
        size_bad.append("%s:h=%d!=%d" % (nm, b.height(), GI.TOOLBAR_BTN_H))
check("⑧ 按钮宽 == TOOLBAR_BTN_W 且 高 == TOOLBAR_BTN_H（引用常量）", not size_bad, size_bad)

# ⑧b ★ 图标自适应：iconSize == clamp(round(min(W,H)×RATIO), MIN, MAX)
_want_ic = max(GI.TOOLBAR_ICON_MIN,
               min(GI.TOOLBAR_ICON_MAX,
                   int(round(min(GI.TOOLBAR_BTN_W, GI.TOOLBAR_BTN_H) * GI.TOOLBAR_ICON_RATIO))))
ic_bad = []
for nm in BTNS_ALL:
    b = ui.findChild(QToolButton, nm)
    if b is None:
        continue
    got = (b.iconSize().width(), b.iconSize().height())
    if got != (_want_ic, _want_ic):
        ic_bad.append("%s:%r!=%r" % (nm, got, (_want_ic, _want_ic)))
if GI.TOOLBAR_ICON_SIZE != _want_ic:
    ic_bad.append("常量TOOLBAR_ICON_SIZE=%d!=公式%d" % (GI.TOOLBAR_ICON_SIZE, _want_ic))
check("⑧b 图标像素 == 由比例算出的值（%d）" % _want_ic, not ic_bad, ic_bad)

# ⑧c ★ 去灰底：autoRaise 为真 + stylesheet 里带 hover / pressed 反馈
flat_bad = []
for nm in BTNS_ALL:
    b = ui.findChild(QToolButton, nm)
    if b is None:
        continue
    ss = b.styleSheet() or ""
    if not b.autoRaise():
        flat_bad.append(nm + ":autoRaise=False")
    if "hover" not in ss:
        flat_bad.append(nm + ":无hover")
    if "pressed" not in ss:
        flat_bad.append(nm + ":无pressed")
    if "transparent" not in ss:
        flat_bad.append(nm + ":背景不是透明")
check("⑧c 按钮已去灰底（autoRaise + 透明背景）且保留 hover/按下反馈", not flat_bad, flat_bad)

# ⑨ ★ tooltip 逐个 == 短名，且不含长句
LONG_WORDS = ["批量执行", "执行范围", "是否跟随", "整个图像列表"]
tip_bad = []
for nm, (_key, want_tip) in GI.TOOLBAR_BUTTONS.items():
    b = ui.findChild(QToolButton, nm)
    if b is None:
        tip_bad.append(nm + ":missing")
        continue
    got = b.toolTip()
    if got != want_tip:
        tip_bad.append("%s:%r!=%r" % (nm, got, want_tip))
    for w in LONG_WORDS:
        if w in got:
            tip_bad.append("%s:含长句%r" % (nm, w))
check("⑨ tooltip 逐个 == 按钮短名且不含长句", not tip_bad, tip_bad)

# ⑩ ★ 折叠按钮 toggled 后图标真的换（翻转生效）
cb = ui.findChild(QToolButton, "gallery_collapse_button")
k_open = cb.icon().cacheKey() if cb is not None else 0
f0 = cb.isChecked() if cb is not None else False
if cb is not None:
    cb.setChecked(not f0)
    for _ in range(3):
        app.processEvents()
k_closed = cb.icon().cacheKey() if cb is not None else 0
check("⑩ 折叠按钮两态图标不同（翻转生效）", k_open != k_closed, (k_open, k_closed))
if cb is not None:
    cb.setChecked(f0)
    for _ in range(3):
        app.processEvents()
    check("⑩b 折叠回去图标复原", cb.icon().cacheKey() == k_open, cb.icon().cacheKey())

# ⑪ ★ 自动切换的 tooltip 也必须是短名（不再被 ImageGalleryWidget 的长句覆盖）
_tip_sw = (sw.toolTip() or "") if sw is not None else ""
check("⑪ 开关 tooltip == 「自动切换」且不含长句（未被长解释覆盖）",
      _tip_sw == GI.AUTO_SWITCH_TIP
      and not any(w in _tip_sw for w in LONG_WORDS),
      _tip_sw)

# ⑪b ★ 开关尺寸由常量决定（用户改 SWITCH_W/H 不红）
check("⑪b 开关宽高 == SWITCH_W × SWITCH_H（引用常量）",
      sw is not None and sw.width() == GI.SWITCH_W and sw.height() == GI.SWITCH_H,
      ((sw.width(), sw.height()) if sw is not None else None,
       (GI.SWITCH_W, GI.SWITCH_H)))

# ⑫ ★ 文字与开关贴合：真因是"标签被拉宽"（不是 spacing）
#   —— 探针实测改前：spacing=8 正确，但 label.width()=106 而 sizeHint=53，右侧留一大片空白
_lbl = ui.findChild(QLabel, "lbl_auto_switch")
if _lbl is not None and sw is not None:
    _over = _lbl.width() - _lbl.sizeHint().width()
    check("⑫ 文字标签没被拉宽（宽 <= sizeHint+2，多余空间交还 spacer）", _over <= 2,
          (_lbl.width(), _lbl.sizeHint().width()))
    # 间距：同一父级下用相对坐标算（不写死绝对 x）
    if _lbl.parentWidget() is sw.parentWidget():
        _gap = sw.x() - (_lbl.x() + _lbl.width())
    else:
        _gap = sw.mapTo(ui, QPoint(0, 0)).x() - _lbl.mapTo(
            ui, QPoint(_lbl.width(), 0)).x()
    check("⑫b 文字与开关间距 ≈ SWITCH_GAP（±1px）", abs(_gap - GI.SWITCH_GAP) <= 1,
          (_gap, GI.SWITCH_GAP))
else:
    check("⑫ 文字标签存在", False, "lbl_auto_switch 缺失")

# ⑬ ★ 点开关**任何位置**都切换一次：左端（轨道/白色滑块区）与右端各点一次
#   ★ 用 QTest 真实点击（禁 sendEvent，工程实测投递 QWheelEvent 会把进程打崩）
def _click_toggle(ratio):
    """点开关某处，返回 (前, 后, 是否切换)。"""
    if sw is None:
        return (0, 0, False)
    GI.switch_set_checked(sw, False)
    for _ in range(2):
        app.processEvents()
    before = int(sw.value())
    pt = QPoint(max(1, int(sw.width() * ratio)), max(1, sw.height() // 2))
    QTest.mouseClick(sw, Qt.LeftButton, Qt.NoModifier, pt)
    for _ in range(2):
        app.processEvents()
    after = int(sw.value())
    return (before, after, after != before)


_b1, _a1, _ok1 = _click_toggle(0.10)     # 左端 = 关态白色滑块所在处
_b2, _a2, _ok2 = _click_toggle(0.90)     # 右端
check("⑬ 点左端（白色滑块区）也切换", _ok1, (_b1, _a1))
check("⑬b 点右端（轨道区）也切换", _ok2, (_b2, _a2))

# ⑭ 拖动只翻转一次（已放弃拖动：按下即翻转，移动/松开被吞）
if sw is not None:
    GI.switch_set_checked(sw, False)
    for _ in range(2):
        app.processEvents()
    _v0 = int(sw.value())
    QTest.mousePress(sw, Qt.LeftButton, Qt.NoModifier, QPoint(3, sw.height() // 2))
    QTest.mouseMove(sw, QPoint(sw.width() - 3, sw.height() // 2))
    QTest.mouseRelease(sw, Qt.LeftButton, Qt.NoModifier,
                       QPoint(sw.width() - 3, sw.height() // 2))
    for _ in range(2):
        app.processEvents()
    _v1 = int(sw.value())
    check("⑭ 按住拖动只切换一次（不再连续改值）", (_v0, _v1) in ((0, 1), (1, 0)),
          (_v0, _v1))
    # ⑮ 事件过滤器真的装上了（★ 实例挂 mousePressEvent 对虚函数无效，必须靠过滤器）
    check("⑮ 开关已装「点哪都切换」事件过滤器", id(sw) in GI._SWITCH_CLICK_PROTECTED,
          id(sw))

# ---- 清理（防退出期 0xC0000409）----
for nm in BTNS:
    b = ui.findChild(QToolButton, nm)
    if b is not None:
        b.setIcon(b.icon().__class__())
if sw is not None:
    for _f in (GI._WHEEL_BLOCKER, GI._SWITCH_CLICK_FILTER):
        try:
            sw.removeEventFilter(_f)                # ★ 放掉事件过滤器引用
        except Exception:
            pass
GI._SWITCH_CLICK_PROTECTED[:] = []
NV._ICON_CACHE.clear()
NV._SVG_PIX_CACHE.clear()
GI._collapse_icons.clear()
ui.deleteLater()
app.processEvents()

print("")
print("通过 %d 项，失败 %d 项" % (passes[0], len(fails)))
if fails:
    print("失败项：")
    for f in fails:
        print("  - " + f)
    sys.exit(1)
