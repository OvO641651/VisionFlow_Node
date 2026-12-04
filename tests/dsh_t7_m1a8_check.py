# -*- coding: utf-8 -*-
"""第 74 套：批次7 目标1-M1a 第 8 次修改（第 1 轮补丁，2 个 UI 问题）

用户 2026.12.4 实机实测：
  ① 黄色提示文字一出现就把 X/Y/W/H **往下挤** ⇒ 要求「提示放到 ROI 参数**下方**」；
     并补充：「如果位置太长导致窗口会被拉长的话，可以把窗口的初始大小设置长一点，
     这样出现文字时就不会导致窗口变形」
  ② ROI 为**圆**时：提示里显示了 **4 个参数**（应为 X/Y/R 三个）✗；而且 `R:` 与它的
     数值框**离得很远**（R 标签留在第 2 行第 1 列、数值框在很右）✗

修法：
  · `hint_basic` 从布局 index=2（XYWH 之前）→ **index=3（XYWH 之后）** ⇒ 提示只往下长；
  · `showEvent` 里一次性把高度**预留**出「提示两行字」（44px），★ 不锁死尺寸；
  · `_update_shape_layout`：圆时把 `label_w` / `spin_roi_w` **移进第 1 行末尾**
    （X / Y / R 一行 3 列），矩形时插回第 2 行开头 ⇒ 2×2；
  · `on_use_upstream` 的提示文案**按形状拼**：圆 `(x, y, r)` / 矩形 `(x, y, w, h)`。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QLabel, QWidget, QHBoxLayout, QGridLayout
from PySide2.QtCore import QPointF

app = QApplication.instance() or QApplication(sys.argv)

PASS = [0]
FAIL = [0]


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  " + name)
    else:
        FAIL[0] += 1
        print("FAIL  " + name + "   <- %r" % (detail,))


print("=" * 74)
print("第 74 套：M1a 第 8 次修改（提示位置 + 圆形状排布/文案）")
print("=" * 74)

import main as m
from ui.GenericProcessDialog import GenericProcessDialog
import ui.LineParamsDialog as LPD
import ui.GenericProcessDialog as GPD


class FakeMB(object):
    """★ 无头下 QMessageBox 会崩（0xC0000005）⇒ 和别的用例一样挡掉（3 处都打）。"""
    warning = information = staticmethod(lambda *a, **k: None)
    question = staticmethod(lambda *a, **k: 0)


m.QMessageBox = FakeMB
LPD.QMessageBox = FakeMB
GPD.QMessageBox = FakeMB

IMG = np.zeros((80, 100, 3), np.uint8)

host = m.MainWindow()
host.current_static_image = IMG


def mk(node_name="图像平移"):
    node = host.add_flow_node(node_name, QPointF(60, 60))
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    return node, dlg


# ===================== 一、提示行位置（4 项）=====================
print("\n--- 一、提示行在 ROI 参数下方（4 项）---")
node1, dlg1 = mk()
dlg1.show()
app.processEvents()

hb = getattr(dlg1, "hint_basic", None)
check("① @1 hint_basic 存在", hb is not None, hb)

# ★ 期望顺序：rows → buttons → params → hint → spacer
names = []
lay = None
if hb is not None and hb.parent() is not None:
    lay = hb.parent().layout()
if lay is not None:
    for i in range(lay.count()):
        w = lay.itemAt(i).widget()
        names.append(w.objectName() if w is not None else "<spacer>")
order_ok = False
try:
    order_ok = (names.index("roi_params_widget") < names.index("hint_basic"))
except ValueError:
    order_ok = False
check("② @2 ★ 布局顺序 = ... → roi_params_widget → hint_basic（提示在 XYWH 下方）",
      order_ok, names)

sx = dlg1.ui.findChild(QWidget, "spin_roi_x")
sy = dlg1.ui.findChild(QWidget, "spin_roi_y")
y_before_x = sx.y() if sx is not None else -1
y_before_y = sy.y() if sy is not None else -1
h_before = dlg1.height()
dlg1._show_info_hint("测试提示：这一行用来观察它出现时会不会把参数挤下去")
app.processEvents()
y_after_x = sx.y() if sx is not None else -1
y_after_y = sy.y() if sy is not None else -1
check("③ @3 ★ 出现提示后 X 的 y 不变（参数不被往下挤）",
      y_before_x == y_after_x, (y_before_x, y_after_x))
check("④ @4 ★ 出现提示后 Y 的 y 也不变", y_before_y == y_after_y, (y_before_y, y_after_y))

# ★ 窗口高度预留：showEvent 里一次性 +44，之后出提示不再撑高
check("⑤ @5 窗口高度已预留提示位置（出提示前后高度不变）",
      dlg1.height() == h_before, (h_before, dlg1.height()))
check("⑥ @6 预留标记已置位（_hint_height_reserved）",
      bool(getattr(dlg1, "_hint_height_reserved", False)), None)

# ===================== 二、圆形状：文案 3 参（2 项）=====================
print("\n--- 二、圆形状的提示文案（2 项）---")
node2, dlg2 = mk()
dlg2.show()
app.processEvents()
hb2 = getattr(dlg2, "hint_basic", None)

# 圆形状下点「沿用上游」：上游框用打补丁造（不依赖真实连线，专测"按形状拼文案"这一支）
dlg2.shape_combo.setCurrentText("圆")
app.processEvents()
dlg2._last_upstream_shape = "圆"
dlg2._upstream_roi_box = lambda: ((128, 146, 340, 340), "图像镜像")
dlg2.on_use_upstream()
app.processEvents()
txt2 = hb2.text() if hb2 is not None else ""
check("⑦ @7 ★ 圆形状的提示只有 3 个参数（X / Y / R）",
      ("(128, 146, 340)" in txt2), txt2)
check("⑧ @8 圆形状提示里没有 4 个参数的旧格式",
      "(128, 146, 340, 340)" not in txt2, txt2)

# ===================== 三、圆形状：3 列一行（4 项）=====================
print("\n--- 三、圆形状 3 列一行（4 项）---")
node4, dlg4 = mk()
dlg4.show()
app.processEvents()
# ★ 第 12 次修改（2026.12.4）：ROI 参数区已从"两个独立 QHBoxLayout"
#   换成**单一 QGridLayout**（gridLayout_roi）—— 只有共享列宽才能保证 X/W、Y/H 同列对齐。
#   因此下面改成"按网格的行取控件名"。
g4 = dlg4.ui.findChild(QGridLayout, "gridLayout_roi")


def grid_row(dlg, row):
    """按 QGridLayout 的行取控件名（从左到右）"""
    g = dlg.ui.findChild(QGridLayout, "gridLayout_roi")
    out = []
    if g is None:
        return out
    for i in range(g.count()):
        r, c, _rs, _cs = g.getItemPosition(i)
        w = g.itemAt(i).widget()
        if r == row and w is not None:
            out.append((c, w.objectName()))
    out.sort()
    return [n for _c, n in out]


top = None
bot = None


dlg4.shape_combo.setCurrentText("圆")
app.processEvents()
n_top = grid_row(dlg4, 0)
n_bot = grid_row(dlg4, 1)
check("⑨ @9 ★ 圆时第 1 行仍是 X / Y 两个（网格第 0 行 4 项）",
      n_top == ["label_x", "spin_roi_x", "label_y", "spin_roi_y"], n_top)
lh4 = dlg4.ui.findChild(QLabel, "label_h")
sh4 = dlg4.ui.findChild(QWidget, "spin_roi_h")
hidden_ok = (lh4 is not None and not lh4.isVisibleTo(lh4.parentWidget())
             and sh4 is not None and not sh4.isVisibleTo(sh4.parentWidget()))
# ★ 网格行里**控件仍在**（不增不删），只是 H 那两格不可见 ⇒ 要按"可见性"过滤后再比
vis_bot = [n for n in n_bot
           if (dlg4.ui.findChild(QWidget, n) is not None
               and dlg4.ui.findChild(QWidget, n).isVisibleTo(
                   dlg4.ui.findChild(QWidget, n).parentWidget()))]
check("⑩ @10 ★ 圆时网格第 1 行**可见的**只剩 W(改名 R) 那两格，H 两格雪藏",
      vis_bot == ["label_w", "spin_roi_w"] and hidden_ok,
      (n_bot, vis_bot, hidden_ok))

# 几何：手动 activate 让布局立刻重排（★ 产品代码里刻意不 activate，见注释）
# ★ 第 12 次修改：网格布局由 Qt 自己排，不需要手动 activate
if g4 is not None:
    g4.activate()
app.processEvents()
s_x = dlg4.ui.findChild(QWidget, "spin_roi_x")
s_y = dlg4.ui.findChild(QWidget, "spin_roi_y")
s_w = dlg4.ui.findChild(QWidget, "spin_roi_w")
ys = [w.y() for w in (s_x, s_y) if w is not None]
check("⑪ @11 圆时 X / Y 两个框仍在同一行（y 相同）",
      len(set(ys)) == 1, ys)

lw = dlg4.ui.findChild(QLabel, "label_w")
gap = (s_w.x() - (lw.x() + lw.width())) if (lw is not None and s_w is not None) else 999
check("⑫ @12 ★ R 标签与它的数值框间距很小（< 40px，不再分居两端）",
      0 <= gap < 40, gap)
right_edge = s_w.x() + s_w.width() if s_w is not None else 9999
check("⑬ @13 ★ R 的数值框没有超出窗口可视宽度（不被挤出可视区）",
      right_edge < (dlg4.width() - 6), (right_edge, dlg4.width()))

# ===================== 四、矩形回到 2×2（1 项）=====================
print("\n--- 四、切回矩形（1 项）---")
dlg4.shape_combo.setCurrentText("矩形")
app.processEvents()
n_top2 = grid_row(dlg4, 0)
n_bot2 = grid_row(dlg4, 1)
lh4b = dlg4.ui.findChild(QLabel, "label_h")
sh4b = dlg4.ui.findChild(QWidget, "spin_roi_h")
shown_ok = (lh4b is not None and lh4b.isVisibleTo(lh4b.parentWidget())
            and sh4b is not None and sh4b.isVisibleTo(sh4b.parentWidget()))
check("⑭ @14 切回矩形：第 1 行 4 项、第 2 行前 4 项恢复 2×2、H 那两格重新可见",
      n_top2 == ["label_x", "spin_roi_x", "label_y", "spin_roi_y"]
      and n_bot2[:4] == ["label_w", "spin_roi_w", "label_h", "spin_roi_h"]
      and shown_ok,
      (n_top2, n_bot2, shown_ok))

# ===================== 五、零回归（3 项）=====================
print("\n--- 五、零回归（3 项）---")
node5, dlg5 = mk("取反")
tabs5 = [dlg5.ui.tabWidget.tabText(i) for i in range(dlg5.ui.tabWidget.count())]
check("⑮ @15 无参数节点（取反）仍只有一个页", tabs5 == ["基本参数"], tabs5)

txt_hint = ""
if hb2 is not None:
    txt_hint = hb2.text()
check("⑯ @16 提示是一整句（没有逐字加「；」）",
      ("上；游" not in txt_hint) and ("沿；用" not in txt_hint), txt_hint)

node6, dlg6 = mk("图像缩放")
tabs6 = [dlg6.ui.tabWidget.tabText(i) for i in range(dlg6.ui.tabWidget.count())]
check("⑰ @17 有参数节点（图像缩放）仍有两个页", len(tabs6) == 2, tabs6)

# ===================== 清理（防 0xC0000409）=====================
for _d in (dlg1, dlg2, dlg4, dlg5, dlg6):
    try:
        _d.hint_basic.setVisible(False)
    except Exception:
        pass
    try:
        _d.deleteLater()
    except Exception:
        pass
app.processEvents()

print("\n" + "=" * 74)
print("合计：PASS %d，FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(1 if FAIL[0] else 0)
