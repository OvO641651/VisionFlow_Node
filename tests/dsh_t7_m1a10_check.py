# -*- coding: utf-8 -*-
"""第 76 套：批次7 目标1-M1a 第 10 次修改（ROI 参数框在"连线后 / 沿用上游后"仍错位）

用户 2026.12.4 实机实测：
  · 刚创建节点时布局**正常**
  · ★ **连线后（再打开窗口）** ⇒ 错位 ✗
  · ★ **点「沿用上游」后** ⇒ 也错位 ✗
  · 形状切换 / 运行后 ⇒ 第 9 次修改已修 ✓（本套一并守住，不许回归）

★ 探针结论（如实记）：
  无头环境下 **四时机的 geometry 完全一致**（32/148/32/148，w=87）⇒ **复现不出用户的现象**。
  推断真机差异来自 DPI 缩放 / 真实 parent / 字体度量；因此本轮做的是**机制层加固**：
    ① `_fix_roi_alignment()` 从 `setFixedWidth` 升级为 **`setFixedSize`（宽 + 高都锁死）**；
    ② 新增 `_pin_roi_layout()`（幂等包装），在**所有会引发重排的出口**统一调用：
       `showEvent`（连线后再打开）/ `_fill_roi_spins`（填值）/ `_show_info_hint`（提示显隐）/
       `_update_roi_params_visibility`（切换绘制·继承）/ `_update_shape_layout`（切形状）。

★ 判据全部用 **geometry 相对比较**（不写死像素）。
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
print("第 76 套：M1a 第 10 次修改（四时机 ROI 框位置恒定）")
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

SPINS = ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h")


def mk(node_name="图像平移"):
    node = host.add_flow_node(node_name, QPointF(60, 60))
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    dlg.show()
    app.processEvents()
    # ★ 默认是「继承」态 ⇒ ROI 参数整块隐藏 ⇒ 读到陈旧几何（探针 v1 踩过）
    dlg.roi_draw.setChecked(True)
    dlg._update_roi_params_visibility()
    app.processEvents()
    return node, dlg


def w_of(dlg, name):
    return dlg.ui.findChild(QWidget, name)


def geo(dlg):
    """返回 {name: (x, y, w, h)}"""
    out = {}
    for nm in SPINS:
        w = w_of(dlg, nm)
        if w is None:
            out[nm] = None
        else:
            g = w.geometry()
            out[nm] = (g.x(), g.y(), g.width(), g.height())
    return out


def snap(tag, dlg):
    g = geo(dlg)
    print("  [%s] %r" % (tag, g))
    return g


# ================= 1) 四时机 geometry 一致 =================
node, dlg = mk()
A = snap("A 刚创建", dlg)

# 「连线后」= hide + show ⇒ 走 showEvent（用户报错位的第一条入口）
dlg.hide()
app.processEvents()
dlg.show()
app.processEvents()
B = snap("B 连线后(hide+show)", dlg)

# 「沿用上游」后（第二条入口）
dlg.on_use_upstream()
app.processEvents()
C = snap("C 沿用上游后", dlg)

# 「提示出现」后
dlg._show_info_hint("测试提示一句话")
app.processEvents()
D = snap("D 提示出现后", dlg)

for tag, other in (("B 连线后", B), ("C 沿用上游后", C), ("D 提示出现后", D)):
    same = (A == other)
    check("四时机一致：A 刚创建 == %s（4 个框的 x/y/w/h 全等）" % tag, same, (A, other))

# ================= 2) 矩形态：同列对齐 =================
check("矩形态：W 与 X 同列（x 相等）", A["spin_roi_w"][0] == A["spin_roi_x"][0],
      (A["spin_roi_w"], A["spin_roi_x"]))
check("矩形态：H 与 Y 同列（x 相等）", A["spin_roi_h"][0] == A["spin_roi_y"][0],
      (A["spin_roi_h"], A["spin_roi_y"]))
check("矩形态：X 与 Y 同行（y 相等）", A["spin_roi_x"][1] == A["spin_roi_y"][1],
      (A["spin_roi_x"], A["spin_roi_y"]))
check("矩形态：W 与 H 同行（y 相等）", A["spin_roi_w"][1] == A["spin_roi_h"][1],
      (A["spin_roi_w"], A["spin_roi_h"]))

# ================= 3) 标签/框宽度统一 =================
lws = []
for nm in ("label_x", "label_y", "label_w", "label_h"):
    w = w_of(dlg, nm)
    lws.append(w.width() if w is not None else -1)
check("4 个标签宽度统一（不再 17/15/16/17）", len(set(lws)) == 1, lws)
sws = [A[nm][2] for nm in SPINS if A[nm]]
check("4 个微调框宽度统一", len(set(sws)) == 1, sws)

# ================= 4) 圆态：R 与 X 同列（第 9 次成果不许回归）=================
dlg.shape_combo.setCurrentText("圆")
app.processEvents()
E = snap("E 圆", dlg)
check("圆态：R（spin_roi_w）与 X 同列", E["spin_roi_w"][0] == E["spin_roi_x"][0],
      (E["spin_roi_w"], E["spin_roi_x"]))
check("圆态：R 仍在第二行（y > X 的 y）", E["spin_roi_w"][1] > E["spin_roi_x"][1],
      (E["spin_roi_w"], E["spin_roi_x"]))
check("圆态：第 4 个框隐藏但仍占位（宽高非 0）",
      E["spin_roi_h"] is not None and E["spin_roi_h"][2] > 0 and E["spin_roi_h"][3] > 0,
      E["spin_roi_h"])

# 圆态再走一次「连线后」+「沿用上游」，也要一致
dlg.hide()
app.processEvents()
dlg.show()
app.processEvents()
E2 = snap("E2 圆 + hide/show", dlg)
check("圆态：hide/show 后 R 位置不变", E["spin_roi_w"] == E2["spin_roi_w"], (E["spin_roi_w"], E2["spin_roi_w"]))

# ================= 5) 圆 → 矩形：W/H 与 X/Y 仍对齐 =================
dlg.shape_combo.setCurrentText("矩形")
app.processEvents()
F = snap("F 回矩形", dlg)
check("圆→矩形：W 与 X 同列", F["spin_roi_w"][0] == F["spin_roi_x"][0], (F["spin_roi_w"], F["spin_roi_x"]))
check("圆→矩形：H 与 Y 同列", F["spin_roi_h"][0] == F["spin_roi_y"][0], (F["spin_roi_h"], F["spin_roi_y"]))
check("圆→矩形：回到与刚创建时相同的几何", F == A, (F, A))

# ================= 6) _pin_roi_layout 幂等 =================
before = geo(dlg)
for _ in range(3):
    dlg._pin_roi_layout()
app.processEvents()
after = geo(dlg)
check("_pin_roi_layout 幂等（连调 3 次几何不变）", before == after, (before, after))

# ================= 7) 零回归 =================
for other_name in ("滤波", "图像缩放"):
    _n2, d2 = mk(other_name)
    g2 = geo(d2)
    ok = all(g2[nm] is not None for nm in SPINS)
    check("零回归：%s 窗口的 ROI 四框都在且坐标正常" % other_name, ok, g2)
    d2.close()

dlg.close()

print("=" * 74)
print("合计：PASS %d / FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.stdout.flush()
