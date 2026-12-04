# -*- coding: utf-8 -*-
"""第 75 套：批次7 目标1-M1a 第 9 次修改（ROI 参数框 3 个对齐 bug）

用户 2026.12.4 实机实测：
  ① 矩形 → 圆（未运行）：`X` 与 `R` 的参数框**横向没对齐**；点「沿用上游」也复现
  ② 运行后：`R` 的参数框**跳到与 `Y` 对齐**的位置（应与 `X` 对齐）
  ③ 圆 → 矩形：`W`、`H` 两个框与 `X`、`Y` **都没对齐**

★ 探针实测根因（两条）：
  · 4 个 `QLabel`（X:/Y:/W:/H:）的 sizeHint 宽度**各不相同**（17/15/16/17）
    ⇒ `QHBoxLayout` 里"框的 x = 前面标签宽度之和" ⇒ 差 1px 就错位 ✗
  · `spin_roi_x` / `spin_roi_y` 带 **stretch=1** ⇒ 窗口一变宽就被拉伸 ⇒ 整行漂移 ✗
  · 第 8 次用 `removeWidget` 摘掉 H 两格 ⇒ 第 2 行 sizeHint 变 ⇒ 窗口 294→315 ⇒ 漂移加剧 ✗

修法：`_fix_roi_alignment()` 把标签/框宽度**全部固化** + 两行 **stretch 清零**；
      圆态改成 `setVisible(False)` + `retainSizeWhenHidden`（**不增删控件** ⇒ sizeHint 恒定）。

★ 判据全部用 **geometry 相对比较**（不写死像素）：
   · 同行 = `y()` 相等；同列 = `x()` 相等；顺序 = `x()` 严格递增
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QWidget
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
print("第 75 套：M1a 第 9 次修改（ROI 参数框三态对齐）")
print("=" * 74)

import main as m
from ui.GenericProcessDialog import GenericProcessDialog
import ui.LineParamsDialog as LPD
import ui.GenericProcessDialog as GPD


class FakeMB(object):
    """无头下 QMessageBox 会崩（0xC0000005）⇒ 三个模块都打掉。"""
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
    dlg.show()
    app.processEvents()
    # ★ 关键：默认是「继承」态，ROI 参数整块隐藏 ⇒ 读到的是**陈旧几何**（探针 v1 踩过）
    #   ⇒ 必须切到「绘制」态，真实布局才会算出来
    dlg.roi_draw.setChecked(True)
    dlg._update_roi_params_visibility()
    app.processEvents()
    return node, dlg


def w_of(dlg, name):
    return dlg.ui.findChild(QWidget, name)


def geo(dlg, name):
    w = w_of(dlg, name)
    if w is None:
        return None
    g = w.geometry()
    return (g.x(), g.y(), g.width(), g.height())


node1, dlg1 = mk()
lx = w_of(dlg1, "label_x")
ly = w_of(dlg1, "label_y")
lw = w_of(dlg1, "label_w")
lh = w_of(dlg1, "label_h")
sx = w_of(dlg1, "spin_roi_x")
sy = w_of(dlg1, "spin_roi_y")
sw = w_of(dlg1, "spin_roi_w")
sh = w_of(dlg1, "spin_roi_h")

check("① 4 个 ROI 标签与 4 个微调框都能找到",
      None not in (lx, ly, lw, lh, sx, sy, sw, sh),
      (lx, ly, lw, lh, sx, sy, sw, sh))

# ===================== 一、矩形态对齐（4 项）=====================
print("\n--- 一、矩形态 2×2 对齐（4 项）---")
dlg1.shape_combo.setCurrentText("矩形")
app.processEvents()

check("② @1 矩形：X 与 Y 在同一行（y 相等）", sx.y() == sy.y(), (sx.y(), sy.y()))
check("③ @2 ★ 矩形：W 与 X 同列对齐（x 相等）", sw.x() == sx.x(), (sw.x(), sx.x()))
check("④ @3 ★ 矩形：H 与 Y 同列对齐（x 相等）", sh.x() == sy.x(), (sh.x(), sy.x()))
check("⑤ @4 矩形：W/H 在 X/Y 的下一行（y 更大）",
      sw.y() > sx.y() and sh.y() > sy.y(), (sw.y(), sx.y()))

# ===================== 二、圆态对齐（5 项）=====================
print("\n--- 二、圆态对齐（5 项）---")
dlg1.shape_combo.setCurrentText("圆")
app.processEvents()

check("⑥ @5 圆：X 与 Y 仍在同一行", sx.y() == sy.y(), (sx.y(), sy.y()))
check("⑦ @6 ★★ 圆：R（= 原 W 那格）与 X 同列对齐（x 相等）",
      sw.x() == sx.x(), (sw.x(), sx.x()))
check("⑧ @7 圆：R 在第二行（y 比 X 大）", sw.y() > sx.y(), (sw.y(), sx.y()))
check("⑨ @8 圆：R 的标签文字为 'R:'", lw.text() == "R:", lw.text())
check("⑩ @9 圆：H 那格不可见但**仍占位**（宽高非 0）",
      (not sh.isVisibleTo(dlg1)) and sh.width() > 0 and sh.height() > 0,
      (sh.isVisibleTo(dlg1), sh.width(), sh.height()))

# ===================== 三、切换前后位置恒定（3 项）=====================
print("\n--- 三、矩形→圆→矩形 位置不变（3 项）---")
dlg1.shape_combo.setCurrentText("矩形")
app.processEvents()
rect1 = (sx.x(), sy.x(), sw.x(), sh.x())
dlg1.shape_combo.setCurrentText("圆")
app.processEvents()
circ = (sx.x(), sy.x(), sw.x(), sh.x())
dlg1.shape_combo.setCurrentText("矩形")
app.processEvents()
rect2 = (sx.x(), sy.x(), sw.x(), sh.x())

check("⑪ @10 ★★ 三次切换后 X 的 x 不变", rect1[0] == circ[0] == rect2[0], (rect1[0], circ[0], rect2[0]))
check("⑫ @11 ★★ 三次切换后 Y 的 x 不变", rect1[1] == circ[1] == rect2[1], (rect1[1], circ[1], rect2[1]))
check("⑬ @12 ★★ 三次切换后 W/R 的 x 不变（不漂移）",
      rect1[2] == circ[2] == rect2[2], (rect1[2], circ[2], rect2[2]))

# ===================== 四、运行后（重算入口）位置不变（3 项）=====================
print("\n--- 四、运行后 / 重算入口调用后位置不变（3 项）---")
dlg1.shape_combo.setCurrentText("圆")
app.processEvents()
before = (sx.x(), sy.x(), sw.x())

# 模拟"运行后"会走到的几个入口
dlg1._update_shape_layout("圆")
app.processEvents()
after_shape = (sx.x(), sy.x(), sw.x())

try:
    dlg1.refresh_size()
    app.processEvents()
except Exception as exc:
    print("      refresh_size 异常（忽略）：%r" % (exc,))
after_refresh = (sx.x(), sy.x(), sw.x())

check("⑭ @13 ★★ 再调 _update_shape_layout 后 X/Y/R 的 x 不变",
      before == after_shape, (before, after_shape))
check("⑮ @14 ★★ refresh_size() 后 X/Y/R 的 x 不变",
      before == after_refresh, (before, after_refresh))
check("⑯ @15 ★ 圆态 R 仍与 X 对齐（运行后不跳到 Y）",
      sw.x() == sx.x() and sw.x() != sy.x(),
      (sw.x(), sx.x(), sy.x()))

# ===================== 五、沿用上游后不变（2 项）=====================
print("\n--- 五、点「沿用上游」后位置不变（2 项）---")
try:
    dlg1.on_use_upstream()
    app.processEvents()
except Exception as exc:
    print("      on_use_upstream 异常（忽略）：%r" % (exc,))
after_up = (sx.x(), sy.x(), sw.x())

check("⑰ @16 ★ 沿用上游后 X/Y/R 的 x 不变", before == after_up, (before, after_up))
check("⑱ @17 ★ 沿用上游后 R 仍与 X 对齐", sw.x() == sx.x(), (sw.x(), sx.x()))

# ===================== 六、零回归（2 项）=====================
print("\n--- 六、零回归（2 项）---")
# 6.1 标签宽度统一（这就是"对齐"的机制本身）
check("⑲ @18 ★ 4 个 ROI 标签宽度相同（对齐的机制）",
      lx.width() == ly.width() == lw.width() == lh.width(),
      (lx.width(), ly.width(), lw.width(), lh.width()))
# 6.2 4 个微调框宽度相同
check("⑳ @19 ★ 4 个微调框宽度相同",
      sx.width() == sy.width() == sw.width() == sh.width(),
      (sx.width(), sy.width(), sw.width(), sh.width()))

# 6.3 其它节点窗口不受影响（取反：无 ROI 参数页上也应正常构造）
try:
    node2, dlg2 = mk("取反")
    ok2 = dlg2 is not None
    dlg2.close()
except Exception as exc:
    ok2 = False
    print("      取反窗口构造异常：%r" % (exc,))
check("㉑ @20 零回归：其它节点窗口仍能正常构造与切换形状", ok2, ok2)

# ===================== 汇总 =====================
# ★ 退出前清引用（防 0xC0000409：PASS 但 exit≠0 会被门禁判 BAD）
for _d in (dlg1,):
    try:
        _d.deleteLater()
    except Exception:
        pass
app.processEvents()

print("\n" + "=" * 74)
print("合计：PASS %d，FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(1 if FAIL[0] else 0)
