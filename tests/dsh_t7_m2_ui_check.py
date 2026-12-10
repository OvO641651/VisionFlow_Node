# -*- coding: utf-8 -*-
"""第 90 套：批次7 目标1-M2 第 2 次修改 —— 「图像运算」参数窗口（单页 / 两行输入源 / 运行类型同页）。

用户 2026.12.5 的窗口要求（原话）：
  「直接采用原有的格式，只需要在图像输入中添加一个"图像源："，下方的"ROI创建"改名为
   "图像运算"，原本"ROI创建"里面的内容全部删除，换成"运行类型"即可，
   这样原本的整体布局也不需要改变。」
并确认：是把「ROI区域」这个**组框标题**改成「图像运算」。

另外验两条回归：
  · 「跟随图库」已整体回退（点图库 ⇒ 本页所有图片源都被同步）；
  · 只接 1 条线时日志必须写「当前只有 **1** 路」（不再写 0 路）。

跑法： python tests\dsh_t7_m2_ui_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication, QGroupBox, QLabel, QWidget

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
print("第 90 套：批次7 目标1-M2 第 2 次修改（图像运算参数窗口重做）")
print("=" * 74)

import main as m                                     # noqa: E402
from core.NodeRegistry import get_spec                # noqa: E402


def new_window():
    host = m.MainWindow()
    return host, host.main_window


def pump(n=4):
    for _ in range(n):
        app.processEvents()


def log_texts(w, module):
    """从执行日志表格里取出某模块的行（"结果数据"那一列）"""
    out = []
    table = getattr(w, "execution_log", None)
    if table is None:
        return out
    for row in range(table.rowCount()):
        cell = table.item(row, 2)
        if cell is not None and cell.text() == module:
            value = table.item(row, 4)
            out.append(value.text() if value is not None else "")
    return out


def make_img(value, size=(40, 50)):
    return np.full((size[1], size[0], 3), value, np.uint8)


# ===================== 一、窗口：只有 1 页 + 两行输入源（6 条）=====================
print("\n--- 一、窗口：只有 1 页 + 两行输入源（6 条）---")
w1, ui1 = new_window()
src = w1.add_flow_node("图片源", QPointF(60, 40))
gray = w1.add_flow_node("灰度", QPointF(300, 40))
node = w1.add_flow_node("图像运算", QPointF(560, 220))
w1.add_edge(src, node)
w1.add_edge(gray, node)
dlg = m.GenericProcessDialog(ui1, node=node, main_window=w1)
dlg.resize(440, 660)
dlg.show()
pump(6)

titles = [dlg.ui.tabWidget.tabText(i) for i in range(dlg.ui.tabWidget.count())]
check("① 图像运算窗口只有 1 个页签，且是「基本参数」", titles == ["基本参数"], titles)

combo1 = getattr(dlg, "input_source", None)
combo2 = getattr(dlg, "input_source_2", None)
label1 = dlg.ui.findChild(QLabel, "label")
check("② 「图像输入」里是两行：输入源1（原下拉位）+ 输入源2（新增），两行都可见",
      combo1 is not None and combo2 is not None
      and label1 is not None and label1.text().startswith("输入源1")
      and dlg.input_label_2.text().startswith("输入源2")
      and combo1.isVisible() and combo2.isVisible(), None)

check("③ v2.2.4：两行都列出全部上游（选项带 #k，可点选）",
      combo1.count() >= 2 and combo1.itemText(0).startswith("#1 ")
      and combo2.count() >= 2 and combo2.itemText(0).startswith("#1 ")
      and combo1.isEnabled() and combo2.isEnabled(),
      ([combo1.itemText(i) for i in range(combo1.count())],
       [combo2.itemText(i) for i in range(combo2.count())]))

swap = getattr(dlg, "multi_input_swap", None)
check("④ v2.2.4：**没有「交换」按钮**（输入顺序改成下拉里选）",
      swap is None or not swap.isVisible(), None if swap is None else swap.text())

combo1.setCurrentIndex(1)
pump(4)
check("⑤ 改选第 1 行的上游 ⇒ 写进 node.params['input_pick1']",
      int(dlg.node.params.get("input_pick1", -1)) == 1
      and combo1.currentText() == combo2.currentText(),
      (dlg.node.params.get("input_pick1"), combo1.currentText(), combo2.currentText()))

group = dlg.ui.findChild(QGroupBox, "groupBox_2")
check("⑥ 组框标题改成「图像运算」（原「ROI区域」）",
      group is not None and group.title() == "图像运算" and group.isVisible(),
      None if group is None else group.title())

# ===================== 二、运行类型搬到同页（3 条）=====================
print("\n--- 二、运行类型在同页 + 加权三项按需显示（3 条）---")
op = dlg.param_controls.get("math_op")
check("⑦ 运行类型下拉可见、默认「图像加」",
      op is not None and op.isVisible() and op.currentText() == "图像加",
      None if op is None else op.currentText())
k1 = dlg.param_controls.get("k1")
k2 = dlg.param_controls.get("k2")
c = dlg.param_controls.get("c")
check("⑧ 默认（图像加）时 权重1 / 权重2 / 补偿 三行都不可见",
      all(w is not None and not w.isVisible() for w in (k1, k2, c)),
      [None if w is None else w.isVisible() for w in (k1, k2, c)])
op.setCurrentText("加权混合")
pump(4)
check("⑨ 选「加权混合」⇒ 三行出现",
      all(w is not None and w.isVisible() for w in (k1, k2, c)),
      [None if w is None else w.isVisible() for w in (k1, k2, c)])

# ===================== 三、ROI 那一套全部不显示（1 条）=====================
print("\n--- 三、ROI 控件全部不显示（1 条）---")
roi_widgets = []
for name in ("roi_draw", "btn_select", "btn_roi_toggle",
             "roi_params_widget", "hint_basic", "label_2"):
    widget = getattr(dlg, name, None) or dlg.ui.findChild(QWidget, name)
    roi_widgets.append((name, None if widget is None else widget.isVisible()))
check("⑩ ROI 那一套（ROI创建 / 框选 / ROI参数 / XYWH / 提示行 / 段标题）全不可见",
      all(visible is not True for _n, visible in roi_widgets), roi_widgets)
try:
    dlg.close()
except Exception:
    pass

# ===================== 四、单输入节点零回归（1 条）=====================
print("\n--- 四、单输入节点窗口零变化（1 条）---")
w2, ui2 = new_window()
edge = w2.add_flow_node("边缘提取", QPointF(100, 100))
dlg2 = m.GenericProcessDialog(ui2, node=edge, main_window=w2)
dlg2.resize(440, 660)
dlg2.show()
pump(4)
titles2 = [dlg2.ui.tabWidget.tabText(i) for i in range(dlg2.ui.tabWidget.count())]
check("⑪ 边缘提取：仍是 2 个页签 + 图像源下拉可见 + ROI 组可见",
      titles2 == ["基本参数", "运行参数"]
      and dlg2.input_source.isVisible()
      and dlg2.roi_group_box.isVisible()
      and not hasattr(dlg2, "input_source_2"), titles2)
try:
    dlg2.close()
except Exception:
    pass

# ===================== 五、路数文案（2 条，引擎全流程）=====================
print("\n--- 五、路数文案：1 条线必须写 1 路（2 条）---")
w3, ui3 = new_window()
s3 = w3.add_flow_node("图片源", QPointF(60, 40))
s3.params["source_type"] = "图片"
s3.params["source_path"] = os.path.join(ROOT, "image", "noobcvqr.png")
n3 = w3.add_flow_node("图像运算", QPointF(320, 220))
w3.add_edge(s3, n3)
frame3 = make_img(120)
w3.current_static_image = frame3
w3._execute_static(frame3, "continuous")
texts3 = log_texts(w3, "图像运算")
check("⑫ ★ 只接 1 条线 ⇒ 日志写「当前只有 1 路」（不再是 0 路）",
      bool(texts3) and any("当前只有 1 路" in t for t in texts3)
      and not any("当前只有 0 路" in t for t in texts3), texts3)

w4, ui4 = new_window()
s4 = w4.add_flow_node("图片源", QPointF(60, 40))
s4.params["source_type"] = "图片"
s4.params["source_path"] = os.path.join(ROOT, "image", "noobcvqr.png")
g4 = w4.add_flow_node("灰度", QPointF(320, 40))
n4 = w4.add_flow_node("图像运算", QPointF(600, 220))
w4.add_edge(s4, g4)
w4.add_edge(g4, n4)
w4.add_edge(s4, n4)
frame4 = make_img(120)
w4.current_static_image = frame4
w4._execute_static(frame4, "continuous")
texts4 = log_texts(w4, "图像运算")
check("⑬ 接满 2 条线 ⇒ 正常执行（不再是红）",
      bool(texts4) and any(t.startswith("执行成功") for t in texts4), texts4)

# ===================== 六、跟随图库（第 3 次修改已恢复：2 条）=====================
print("\n--- 六、「跟随图库」（第 3 次修改恢复：2 条）---")
spec_src = get_spec("图片源")
check("⑭ 图片源参数表里有 follow_gallery（第 3 次修改已恢复）",
      "follow_gallery" in [p[0] for p in (spec_src.param_specs or [])],
      [p[0] for p in (spec_src.param_specs or [])])
w5, ui5 = new_window()
f5a = w5.add_flow_node("图片源", QPointF(60, 40))
f5b = w5.add_flow_node("图片源", QPointF(320, 40))
w5._sync_source_nodes_to_path(r"C:\fake\b.png")
check("⑮ 点图库 ⇒ 本页两个图片源都被同步（原行为回归）",
      f5a.params.get("source_path") == r"C:\fake\b.png"
      and f5b.params.get("source_path") == r"C:\fake\b.png",
      (f5a.params.get("source_path"), f5b.params.get("source_path")))

print()
print("=" * 74)
print("第 90 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
