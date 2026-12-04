# -*- coding: utf-8 -*-
"""第 70 套：批次7 目标1-M1a 第 4 次修改
（黄框彻底消失 · 裁剪布局 · 「继承」改名 · 沿用上游按钮显隐 · 提示文案 · 沿用上游向上遍历）

用户 2026.12.4 实机验收提的 5 个问题：
  ① 裁剪窗口「框选」上下有空白（上轮只做了一半）
  ② 黄框还在，且仍影响下游
  ③ 「继承上游」应改名「继承」；选「继承」时「沿用上游」按钮要一起隐藏
  ④ 提示黄字每个字后面多一个「；」
  ⑤ 「沿用上游」应沿用**上一个用过 ROI 的节点**，不是只看紧邻的上一个
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QPushButton, QWidget, QGroupBox, QRadioButton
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
print("第 70 套：M1a 第 4 次修改（黄框 / 裁剪布局 / 改名 / 沿用上游 / 提示文案）")
print("=" * 74)

import main as m
from core.NodeRegistry import get_spec

w = m.MainWindow()
ui = w.main_window

# ===================== 一、.ui 改名（2 项）=====================
print("\n--- 一、.ui 里「继承」改名（2 项）---")
from PySide2.QtUiTools import QUiLoader

UI = os.path.join(ROOT, "ui", "LineParamsDialog.ui")
w_ui = QUiLoader().load(UI)
check("① @1 LineParamsDialog.ui 能被 QUiLoader 加载（改 .ui 没把 XML 改坏）",
      w_ui is not None, w_ui)
rb_inh = w_ui.findChild(QRadioButton, "roi_inherit") if w_ui is not None else None
check("② @2 ★ 单选文字已改成「继承」（不再是「继承上游」）",
      rb_inh is not None and rb_inh.text() == "继承",
      rb_inh.text() if rb_inh else None)

# ===================== 二、黄框（③ 不再画）（4 项）=====================
print("\n--- 二、黄框：「继承」= 全图 ⇒ 不画框（4 项）---")
img = np.zeros((80, 100, 3), np.uint8)
img[:, :] = (30, 60, 90)

tr = w.add_flow_node("图像平移", QPointF(100, 100))
tr.params["roi_inherit"] = True
tr.params["roi_x"], tr.params["roi_y"] = 10, 10
tr.params["roi_w"], tr.params["roi_h"] = 50, 40
out_img, results, roi_info, spec = w._execute_node(tr, img.copy(), None)
check("③ ③a ★「继承」节点 hide_roi = True（全图不画黄框）",
      roi_info[4] is True, roi_info)
check("④ ③b 「继承」节点 ROI 仍是全图（处理范围没变）",
      roi_info[0] == 0 and roi_info[1] == 0 and roi_info[2] == 100 and roi_info[3] == 80, roi_info)

tr.params["roi_inherit"] = False
out_img2, results2, roi_info2, spec2 = w._execute_node(tr, img.copy(), None)
check("⑤ ③c 「绘制」节点仍画框（hide_roi = False）", roi_info2[4] is False, roi_info2)
check("⑥ ③d 「绘制」节点 ROI = 参数里的框",
      (roi_info2[0], roi_info2[1], roi_info2[2], roi_info2[3]) == (10, 10, 50, 40), roi_info2)

# ===================== 三、裁剪窗口布局（2 项）=====================
print("\n--- 三、裁剪窗口：上面没有多余空白（2 项）---")
crop = w.add_flow_node("图像裁剪", QPointF(300, 100))
dlg = m.GenericProcessDialog(ui, node=crop, main_window=w)
dlg.show()
app.processEvents()
g2 = dlg.findChild(QGroupBox, "groupBox_2")
bar = dlg.findChild(QWidget, "roi_buttons_widget")
rows = dlg.findChild(QWidget, "roi_rows_widget")
gap_above = bar.mapTo(g2, bar.rect().topLeft()).y() if (bar and g2) else -1
check("⑦ @3 ★ 按钮上方空白 ≤ 150px（实测 %d；改前 181~230）" % gap_above,
      0 <= gap_above <= 150, gap_above)
check("⑧ @4 行组高度已收缩到内容所需（rows.h ≤ rows.sizeHint + 8，实测 %s / %s）"
      % (rows.height() if rows else None, rows.sizeHint().height() if rows else None),
      rows is not None and rows.height() <= rows.sizeHint().height() + 8,
      (rows.height(), rows.sizeHint().height()) if rows else None)

# ===================== 四、「沿用上游」按钮显隐（3 项）=====================
print("\n--- 四、「沿用上游」按钮随「继承 / 绘制」显隐（3 项）---")
btn_up = dlg.findChild(QPushButton, "btn_use_upstream")
crop_draw = dlg.findChild(QRadioButton, "roi_draw")
crop_inh = dlg.findChild(QRadioButton, "roi_inherit")
check("⑨ @5 裁剪窗口里「沿用上游」按钮存在（在 .ui 里）", btn_up is not None, btn_up)
if crop_draw is not None and btn_up is not None:
    crop_draw.setChecked(True)
    app.processEvents()
    vis_draw = btn_up.isVisible()
    # 裁剪是 draw_sync：只有「绘制」一档 ⇒ 「沿用上游」在这里**仍然有用**
    # （沿用上一次框过的裁剪框），所以保持可见；用户要求的是"选「继承」时隐藏"，
    # 而 draw_sync 根本切不到「继承」，故这里只断言"绘制态可见"。
    check("⑩ @6 ★ 裁剪节点（draw_sync，只有绘制一档）「沿用上游」仍然可见（可沿用上次裁剪框）",
          vis_draw is True, vis_draw)

tr2 = w.add_flow_node("图像镜像", QPointF(300, 300))
d2 = m.GenericProcessDialog(ui, node=tr2, main_window=w)
d2.show()
app.processEvents()
b2 = d2.findChild(QPushButton, "btn_use_upstream")
r_draw = d2.findChild(QRadioButton, "roi_draw")
r_inh = d2.findChild(QRadioButton, "roi_inherit")
r_draw.setChecked(True)
app.processEvents()
v1 = b2.isVisible()
r_inh.setChecked(True)
app.processEvents()
v2 = b2.isVisible()
check("⑪ @7 ★ full 节点：绘制时可见 / 继承时隐藏（实测 %s / %s）" % (v1, v2),
      v1 is True and v2 is False, (v1, v2))

# ===================== 五、提示文案（2 项）=====================
print("\n--- 五、提示文案不再逐字加「；」（2 项）---")
d2.roi_draw.setChecked(True)
app.processEvents()
d2.on_use_upstream()          # 这条链上没有可沿用的框 ⇒ 走提示分支
app.processEvents()
lab = d2.findChild(QWidget, "hint_basic") or d2.findChild(QWidget, "validate_hint")
txt = lab.text() if (lab is not None and hasattr(lab, "text")) else ""
check("⑫ ④a ★ 提示文字里没有「逐字分号」（「；」出现 ≤ 2 次，实测 %d）" % txt.count("；"),
      txt.count("；") <= 2, txt)
check("⑬ ④b 提示是一整句可读文本（含「可沿用」或「已沿用」）",
      ("可沿用" in txt) or ("已沿用" in txt), txt)

# ===================== 六、「沿用上游」向上遍历（4 项）=====================
print("\n--- 六、「沿用上游」沿上游链找（4 项）---")
# 造链：图片源 → A(绘制 10,10,50,40) → B(继承) → C(当前)
src = w.add_flow_node("图片源", QPointF(500, 100))
nodeA = w.add_flow_node("图像平移", QPointF(500, 200))
nodeB = w.add_flow_node("图像镜像", QPointF(500, 300))
nodeC = w.add_flow_node("图像旋转", QPointF(500, 400))
for a, b in ((src, nodeA), (nodeA, nodeB), (nodeB, nodeC)):
    try:
        w.add_edge(a, b)
    except Exception as exc:
        print("  [warn] add_edge 失败: %r" % (exc,))
nodeA.params["roi_inherit"] = False
nodeA.params["roi_x"], nodeA.params["roi_y"] = 10, 10
nodeA.params["roi_w"], nodeA.params["roi_h"] = 50, 40
nodeB.params["roi_inherit"] = True
nodeC.params["roi_inherit"] = True
d3 = m.GenericProcessDialog(ui, node=nodeC, main_window=w)
d3.show()
app.processEvents()
box, srcname = d3._upstream_roi_box()
check("⑭ ⑤a ★ 紧邻上游是「继承」时，能沿链找到更上面的「绘制」框 (10,10,50,40)",
      box == (10, 10, 50, 40), (box, srcname))
check("⑮ ⑤b ★ 返回来源节点名（实测 %r）" % (srcname,), bool(srcname), srcname)
d3.roi_draw.setChecked(True)
app.processEvents()
d3.on_use_upstream()
app.processEvents()
got = (d3.spin_roi_x.value(), d3.spin_roi_y.value(),
       d3.spin_roi_w.value(), d3.spin_roi_h.value())
check("⑯ ⑤c 点「沿用上游」后 X/Y/W/H 变成那块", got == (10, 10, 50, 40), got)
lab3 = d3.findChild(QWidget, "hint_basic") or d3.findChild(QWidget, "validate_hint")
t3 = lab3.text() if (lab3 is not None and hasattr(lab3, "text")) else ""
check("⑰ ⑤d 提示里显示了来源节点名（实测 %r）" % (t3,), srcname in t3, t3)

# ===================== 七、零回归（2 项）=====================
print("\n--- 七、零回归（2 项）---")
from core.NodeRegistry import NODE_SPECS

gray = w.add_flow_node("灰度", QPointF(700, 100))
g_out, g_res, g_info, g_spec = w._execute_node(gray, img.copy(), None)
check("⑱ 灰度节点执行正常（老算子零回归）", g_out is not None and g_out.shape[0] > 0, None)
check("⑲ 灰度 spec.ui 缺省仍是 full（老算子零改动）",
      (getattr(get_spec("灰度"), "ui", None) or {}).get("roi", "full") == "full", None)

# ===================== 收尾清理（防 0xC0000409）=====================
try:
    for d in (dlg, d2, d3):
        d.close()
    app.processEvents()
except Exception:
    pass

print()
print("=" * 74)
print("第 70 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
