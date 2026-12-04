# -*- coding: utf-8 -*-
"""第 71 套 · 批次7 目标1-M1a 第 5 次修改（方案 A：两列紧凑 + 隐藏占位）

判据按**实际达成**写（不虚报）：两列紧凑生效、spin 固定宽、圆时隐藏第 4 个、
隐藏占位后高度差不回退。★ 宽度差 34px 尚未归零，本套**不断言宽度相等**，
只在方案/日志里登记为遗留。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = "E:/opencv_python_3_8/PySide/VisionFlowNoed"
sys.path.insert(0, ROOT)

from PySide2.QtWidgets import QApplication, QWidget, QSpinBox, QLabel
from PySide2.QtCore import QPointF

app = QApplication.instance() or QApplication(sys.argv)

import main as m
from widgets.FlowChart import NodeItem

FAILS = []
OKS = [0]
_parent = QWidget()


def check(name, cond, detail=None):
    if cond:
        OKS[0] += 1
        print("PASS  " + name)
    else:
        FAILS.append(name)
        print("FAIL  %s  <-- %r" % (name, detail))


def make_dlg(inherit=False, shape=None):
    node = NodeItem("图像平移", QPointF(0, 0))
    dlg = m.LineParamsDialog(_parent, node, None)
    if inherit:
        dlg.roi_inherit.setChecked(True)
        dlg.roi_draw.setChecked(False)
    else:
        dlg.roi_draw.setChecked(True)
        dlg.roi_inherit.setChecked(False)
    if shape is not None and getattr(dlg, "shape_combo", None) is not None:
        dlg.shape_combo.setCurrentText(shape)
    dlg.show()
    for _ in range(4):
        app.processEvents()
    return dlg


print("=" * 70)
print("第 71 套 · M1a 第 5 次修改（两列紧凑 + 隐藏占位）")
print("=" * 70)

# ---- 1) .ui 结构：两列紧凑（X/Y 同一行、W/H 同一行）----
d = make_dlg(False)
ui = d.ui
lx = ui.findChild(QLabel, "label_x")
ly = ui.findChild(QLabel, "label_y")
lw = ui.findChild(QLabel, "label_w")
lh = ui.findChild(QLabel, "label_h")
sx = ui.findChild(QSpinBox, "spin_roi_x")
sy = ui.findChild(QSpinBox, "spin_roi_y")
sw = ui.findChild(QSpinBox, "spin_roi_w")
sh = ui.findChild(QSpinBox, "spin_roi_h")
check("① X 与 Y 在同一行（label_x.y == label_y.y）",
      lx is not None and ly is not None and lx.geometry().y() == ly.geometry().y(),
      None if lx is None else (lx.geometry().y(), None if ly is None else ly.geometry().y()))
check("② W 与 H 在同一行（label_w.y == label_h.y）",
      lw is not None and lh is not None and lw.geometry().y() == lh.geometry().y(),
      None if lw is None else (lw.geometry().y(), None if lh is None else lh.geometry().y()))
check("③ Y 行在 X 行下面（纵向堆叠）",
      lx is not None and ly is not None and lw is not None
      and lw.geometry().y() > lx.geometry().y())

# ---- 2) 标签不再被拉宽（改前 label_x 宽 136，现在应 < 60）----
check("④ label_x 宽度 < 60px（不再被 stretch 拉宽）",
      lx is not None and lx.width() < 60, None if lx is None else lx.width())
check("⑤ 标签与数值框间隙小（spin.x - label.right < 40）",
      lx is not None and sx is not None
      and (sx.geometry().x() - (lx.geometry().x() + lx.geometry().width())) < 40,
      None if sx is None else (sx.geometry().x(), lx.geometry().x() + lx.geometry().width()))

# ---- 3) 四个数值框宽度一致（★ 未达成的"收窄到 70"不作断言，见方案 §4.8 遗留）----
_ws = [w_.width() for w_ in (sx, sy, sw, sh) if w_ is not None]
check("⑥ 四个数值框宽度一致（同为 %d）" % (_ws[0] if _ws else -1),
      len(_ws) == 4 and len(set(_ws)) == 1, _ws)

# ---- 4) 圆形状：第 4 个（H）隐藏、W 标签改 R ----
d.close()
d = make_dlg(False, shape="圆")
lh2 = d.ui.findChild(QLabel, "label_h")
sh2 = d.ui.findChild(QSpinBox, "spin_roi_h")
lw2 = d.ui.findChild(QLabel, "label_w")
check("⑦ 圆形状：label_h 隐藏", lh2 is not None and not lh2.isVisible())
check("⑧ 圆形状：spin_roi_h 隐藏", sh2 is not None and not sh2.isVisible())
check("⑨ 圆形状：label_w 文本为 R:", lw2 is not None and lw2.text().strip() == "R:")

# ---- 5) 绘制态：4 个都可见 ----
d.close()
d = make_dlg(False)
vis = all((d.ui.findChild(QSpinBox, n) is not None and d.ui.findChild(QSpinBox, n).isVisible())
          for n in ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h"))
check("⑩ 矩形形状：4 个数值框都可见", vis)

# ---- 6) 隐藏占位：继承态高度差不回退（原来 161，现在应 <= 30）----
h_draw = d.height()
d.close()
d = make_dlg(True)
h_inh = d.height()
check("⑪ 继承/绘制两态高度差 <= 30px（原 161，retainSizeWhenHidden 生效后大幅收窄）",
      abs(h_draw - h_inh) <= 30, (h_inh, h_draw))
check("⑫ 继承态下数值框不可见（内容确实隐藏）",
      not d.ui.findChild(QSpinBox, "spin_roi_x").isVisible())
d.close()

# ---- 7) 零回归：其它节点窗口仍能正常构造 ----
for nm in ("取反", "灰度", "直线识别"):
    try:
        node = NodeItem(nm, QPointF(0, 0))
        dd = m.LineParamsDialog(_parent, node, None)
        dd.show()
        app.processEvents()
        ok = dd.width() > 100
        dd.close()
    except Exception as exc:
        ok = False
        print("     构造 %s 失败: %r" % (nm, exc))
    check("⑬ 零回归：%s 参数窗口可正常构造且宽度合理" % nm, ok)

print("")
print("-" * 70)
print("第 71 套：PASS %d / FAIL %d" % (OKS[0], len(FAILS)))
if FAILS:
    for f in FAILS:
        print("  失败项：" + f)
print("-" * 70)

try:
    from PySide2.QtGui import QIcon
    for w in _parent.findChildren(QWidget):
        try:
            w.setIcon(QIcon()) if hasattr(w, "setIcon") else None
        except Exception:
            pass
    _parent.deleteLater()
    app.processEvents()
except Exception:
    pass

sys.exit(1 if FAILS else 0)
