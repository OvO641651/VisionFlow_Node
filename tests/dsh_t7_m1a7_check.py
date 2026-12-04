# -*- coding: utf-8 -*-
"""第 73 套：批次7 目标1-M1a 第 7 次修改（2 个 bug）

用户 2026.12.4 实机实测：
  · bug①：点「确定」能连续执行了，但**窗口不再关闭** ✗
    根因 = `on_cont_click()` 原来**没有返回值**（return None）⇒
    `on_ok()` 里 `if self.on_cont_click(): self.accept()` 永远 falsy ⇒ 不关窗。
    修法 = `on_cont_click()` 改成返回 True/False（与 `on_step_click` 对齐）；
    ★ `on_ok()` 不动（它本来就是"成功才 accept"）。
  · bug②：提示文字跑到「ROI区域」GroupBox **外面**（与两个 GroupBox 平级）✗
    根因 = `hint_basic` 在 `.ui` 里是「基本参数」页的顶层子控件。
    修法 = ① `.ui` 里改成 **groupBox_2 的子控件**；② 代码 `insertWidget(2)` 进
    `roi_group_layout`（顺序 rows / buttons / **hint** / params / 弹簧）。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QLabel, QWidget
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
print("第 73 套：M1a 第 7 次修改（2 个 bug）")
print("=" * 74)

import main as m
from ui.GenericProcessDialog import GenericProcessDialog
import ui.LineParamsDialog as LPD
import ui.GenericProcessDialog as GPD


class FakeMB(object):
    """★ 无头下 QMessageBox 会崩（0xC0000005）⇒ 和别的用例一样挡掉。"""
    warning = information = staticmethod(lambda *a, **k: None)
    question = staticmethod(lambda *a, **k: 0)


m.QMessageBox = FakeMB
LPD.QMessageBox = FakeMB
GPD.QMessageBox = FakeMB

IMG = np.zeros((80, 100, 3), np.uint8)
IMG[:] = (30, 60, 90)

host = m.MainWindow()


def mk(node_name="图像平移"):
    node = host.add_flow_node(node_name, QPointF(60, 60))
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    return node, dlg


# ===================== 一、bug① 「确定」关窗（4 项）=====================
print("\n--- 一、bug① 确定关窗（4 项）---")

node, dlg = mk()
host.current_static_image = IMG.copy()
called = {"cont": 0}
_orig = dlg.on_cont_click


def spy_cont():
    called["cont"] += 1
    return _orig()


dlg.on_cont_click = spy_cont
accepted = {"n": 0}
dlg.accepted.connect(lambda: accepted.__setitem__("n", accepted["n"] + 1))
dlg.on_ok()
check("① @1 点「确定」确实调用了连续执行（spy 计数 == 1）", called["cont"] == 1, called["cont"])
check("② @2 ★ 点「确定」⇒ 窗口 Accepted（result() == 1）", dlg.result() == 1, dlg.result())
check("③ @3 点「确定」⇒ accepted 信号触发过", accepted["n"] >= 1, accepted["n"])

node2, dlg2 = mk()
host.current_static_image = IMG.copy()
dlg2.on_cont_click()
check("④ @4 点「连续执行」按钮 ⇒ 不关窗（result() == 0）", dlg2.result() == 0, dlg2.result())

# ===================== 二、bug① 失败不关窗（2 项）=====================
print("\n--- 二、bug① 执行失败不关窗（2 项）---")
node3, dlg3 = mk()
# 让主窗口"没有图、也没有可用图片源" ⇒ 连续执行失败
host.current_static_image = None
host.cap = None
node3.params["roi_w"] = 50
node3.params["roi_h"] = 50
ok3 = dlg3.on_cont_click()
check("⑤ @5 无可执行图 ⇒ on_cont_click() 返回 False", ok3 is False, ok3)

node4, dlg4 = mk()
host.current_static_image = None
host.cap = None
dlg4.on_ok()
check("⑥ @6 ★ 执行失败 ⇒ 点「确定」不关窗（result() == 0）", dlg4.result() == 0, dlg4.result())

# ===================== 三、bug② 提示位置（3 项）=====================
print("\n--- 三、bug② 提示在「ROI区域」GroupBox 内部（3 项）---")
node5, dlg5 = mk()
hb = getattr(dlg5, "hint_basic", None)
check("⑦ @7 真实窗口里 hint_basic 存在", hb is not None, hb)

chains = []
if hb is not None:
    x = hb
    while x is not None:
        chains.append(x.objectName() or type(x).__name__)
        x = x.parent()
check("⑧ @8 ★ hint_basic 祖先链含 groupBox_2（不再与 GroupBox 平级）",
      any(c == "groupBox_2" for c in chains), chains)

lay_ok = False
lay_names = []
if hb is not None and hb.parent() is not None and hb.parent().layout() is not None:
    lay = hb.parent().layout()
    for i in range(lay.count()):
        w = lay.itemAt(i).widget()
        lay_names.append(w.objectName() if w is not None else "<spacer>")
    # ★ 第 8 次修改（2026.12.4，用户要求「提示放到 XYWH 下方」）⇒ 期望顺序变成：
    #   rows → buttons → **params** → **hint** → spacer（提示在 XYWH 之后）
    try:
        i_rows = lay_names.index("roi_rows_widget")
        i_btn = lay_names.index("roi_buttons_widget")
        i_hint = lay_names.index("hint_basic")
        i_par = lay_names.index("roi_params_widget")
        lay_ok = i_rows < i_btn < i_par < i_hint
    except ValueError:
        lay_ok = False
check("⑨ @9 ★ 布局顺序 = rows → buttons → params → hint（提示在 XYWH 下方，不挤参数）",
      lay_ok, lay_names)

# ===================== 四、零回归（2 项）=====================
print("\n--- 四、零回归（2 项）---")
node6, dlg6 = mk("图像缩放")
tabs6 = [dlg6.ui.tabWidget.tabText(i) for i in range(dlg6.ui.tabWidget.count())]
check("⑩ @10 有参数的节点（图像缩放）仍有两个页", len(tabs6) == 2, tabs6)

node7, dlg7 = mk("取反")
tabs7 = [dlg7.ui.tabWidget.tabText(i) for i in range(dlg7.ui.tabWidget.count())]
check("⑪ @11 无参数的节点（取反）仍只有一个页（第 6 次修改的成果没被破坏）",
      tabs7 == ["基本参数"], tabs7)

# ===================== 五、其它（1 项）=====================
print("\n--- 五、其它（1 项）---")
node8, dlg8 = mk()
dlg8._show_info_hint("上游链上没有可沿用的 ROI 框")
txt = (dlg8.hint_basic.text() if getattr(dlg8, "hint_basic", None) is not None else "")
check("⑫ @12 信息提示是**一整句**（不再被逐字加「；」）",
      "上游链上没有可沿用的 ROI 框" in txt and "上；游" not in txt, txt)

print("\n" + "=" * 74)
print("合计：PASS %d，FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(1 if FAIL[0] else 0)
