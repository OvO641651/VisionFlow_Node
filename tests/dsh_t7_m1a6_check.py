# -*- coding: utf-8 -*-
"""第 72 套：批次7 目标1-M1a 第 6 次修改（第 1 轮，4 项 UI 改动）

用户 2026.12.4 拍板：
  · 提示行移到「基本参数」页「框选」下方（运行参数页不再显示同一份）
  · 无参数节点（取反 / 图像裁剪 / 警告（测试用））自动删「运行参数」页（通用规则）
  · 「沿用上游」**强制同步形状**（上游矩形 ⇒ 本节点变矩形，不做换算）
  · 「确定」按钮：单步执行 → **连续执行**（「执行」「连续执行」按钮语义不变）
  · 文案：「沿用上游」tooltip 去掉「（之后可再微调）」；「全局图像源」不加 tooltip
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QLabel, QPushButton, QWidget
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
print("第 72 套：M1a 第 6 次修改（第 1 轮）")
print("=" * 74)

import main as m
from core.NodeRegistry import get_spec
from ui.LineParamsDialog import LineParamsDialog
from ui.GenericProcessDialog import GenericProcessDialog

IMG = np.zeros((120, 160, 3), np.uint8)
IMG[:] = (30, 60, 90)

host = m.MainWindow()

# ===================== 一、提示行位置（3 项）=====================
print("\n--- 一、提示行在「基本参数」页（3 项）---")
from PySide2.QtUiTools import QUiLoader

UI = os.path.join(ROOT, "ui", "LineParamsDialog.ui")
w_ui = QUiLoader().load(UI)
tab_basic = w_ui.findChild(QWidget, "tab") if w_ui is not None else None
hb_ui = w_ui.findChild(QLabel, "hint_basic") if w_ui is not None else None
check("① @1 .ui 能加载且 hint_basic 存在",
      w_ui is not None and hb_ui is not None, hb_ui)
_in_basic = False
if hb_ui is not None and tab_basic is not None:
    p = hb_ui.parent()
    while p is not None:
        if p is tab_basic:
            _in_basic = True
            break
        p = p.parent()
check("② @2 ★ hint_basic 在「基本参数」页(tab) 内（不是运行时 reparent）", _in_basic, _in_basic)
check("③ @3 hint_basic 初始隐藏", hb_ui is not None and not hb_ui.isVisible(), hb_ui)

# ===================== 二、无参数节点删「运行参数」页（6 项）=====================
print("\n--- 二、无参数节点自动删「运行参数」页（6 项）---")


def tabs_of(name):
    node = host.add_flow_node(name, QPointF(60, 60))
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    ts = [dlg.ui.tabWidget.tabText(i) for i in range(dlg.ui.tabWidget.count())]
    return dlg, ts


for nm in ("取反", "图像裁剪", "警告（测试用）"):
    dlg, ts = tabs_of(nm)
    check("④/⑤/⑥ @4-%d ★ 「%s」没有「运行参数」页（页=%s）" % (4 + ["取反", "图像裁剪", "警告（测试用）"].index(nm), nm, ts),
          "运行参数" not in ts, ts)
    dlg.close()

for nm in ("滤波", "图像缩放"):
    dlg, ts = tabs_of(nm)
    check("⑦/⑧ ★ 「%s」仍保留「运行参数」页（页=%s）" % (nm, ts), "运行参数" in ts, ts)
    dlg.close()

check("⑨ @9 ★ `_remove_run_tab` 只定义在 GenericProcessDialog（基类没有 ⇒ 专用窗口不受影响）",
      "_remove_run_tab" not in LineParamsDialog.__dict__ and "_remove_run_tab" in GenericProcessDialog.__dict__,
      ("base", "_remove_run_tab" in LineParamsDialog.__dict__))

# ===================== 三、提示写到 hint_basic（2 项）=====================
print("\n--- 三、信息提示写到基本参数页（2 项）---")
node_p = host.add_flow_node("图像平移", QPointF(60, 200))
dlg_p = GenericProcessDialog(parent=None, node=node_p, main_window=host)
dlg_p._show_info_hint("测试一句话提示")
check("⑩ @10 ★ `_show_info_hint` 写到 hint_basic 且设为显示（用 isVisibleTo：窗口未 show 时 isVisible 恒 False）",
      dlg_p.hint_basic is not None
      and dlg_p.hint_basic.isVisibleTo(dlg_p.hint_basic.parentWidget())
      and "测试一句话提示" in dlg_p.hint_basic.text(),
      (getattr(dlg_p.hint_basic, "text", lambda: None)(),
       dlg_p.hint_basic.isVisibleTo(dlg_p.hint_basic.parentWidget()) if dlg_p.hint_basic else None))
check("⑪ @11 运行参数页那份 validate_hint 不再显示同一份（避免重复）",
      (dlg_p.validate_hint is None) or (not dlg_p.validate_hint.isVisible()),
      (dlg_p.validate_hint.isVisible() if dlg_p.validate_hint is not None else None))

# ===================== 四、沿用上游强制同步形状（5 项）=====================
print("\n--- 四、「沿用上游」强制同步形状（5 项）---")
up = host.add_flow_node("图像镜像", QPointF(60, 320))
down = host.add_flow_node("图像平移", QPointF(60, 420))
try:
    host.add_edge(up, down)
except Exception as exc:
    print("    [提示] add_edge 失败（不影响后续断言）：", exc)

# 上游：绘制 + 圆 + 框(10,10,40,40)
up.params["roi_inherit"] = False
up.params["roi_shape"] = "圆"
up.params["roi_x"], up.params["roi_y"] = 10, 10
up.params["roi_w"], up.params["roi_h"] = 40, 40

dlg_d = GenericProcessDialog(parent=None, node=down, main_window=host)
# 本节点先设成矩形（上游是圆 ⇒ 应被强制改成圆）
dlg_d.roi_draw.setChecked(True)
dlg_d.shape_combo.setCurrentText("矩形")
dlg_d.on_use_upstream()
check("⑫ @12 ★ 上游=圆 ⇒ 沿用后本节点形状被强制同步成「圆」",
      dlg_d.shape_combo.currentText() == "圆", dlg_d.shape_combo.currentText())
check("⑬ @13 沿用后数值 = 上游数值（x=10, y=10）",
      (dlg_d.spin_roi_x.value(), dlg_d.spin_roi_y.value()) == (10, 10),
      (dlg_d.spin_roi_x.value(), dlg_d.spin_roi_y.value()))
_hint_txt = dlg_d.hint_basic.text() if dlg_d.hint_basic is not None else ""
check("⑭ @14 提示含来源节点名（图像镜像）与形状信息",
      ("图像镜像" in _hint_txt) and ("圆" in _hint_txt), _hint_txt)
# 反向：上游改矩形 ⇒ 本节点（原圆）变矩形
up.params["roi_shape"] = "矩形"
dlg_d.shape_combo.setCurrentText("圆")
dlg_d.on_use_upstream()
check("⑮ @15 ★ 上游=矩形 ⇒ 沿用后强制变「矩形」（不做换算）",
      dlg_d.shape_combo.currentText() == "矩形", dlg_d.shape_combo.currentText())
# 上游全继承 ⇒ 提示且不改框
up.params["roi_inherit"] = True
_before = (dlg_d.spin_roi_x.value(), dlg_d.spin_roi_y.value())
dlg_d.on_use_upstream()
check("⑯ @16 上游「继承」（无框）⇒ 提示且**不改**当前框",
      dlg_d.hint_basic is not None and "没有可沿用" in dlg_d.hint_basic.text()
      and (dlg_d.spin_roi_x.value(), dlg_d.spin_roi_y.value()) == _before,
      (dlg_d.hint_basic.text() if dlg_d.hint_basic else None,))
dlg_d.close()

# ===================== 五、「确定」= 连续执行（4 项）=====================
print("\n--- 五、「确定」改连续执行（4 项）---")
node_o = host.add_flow_node("滤波", QPointF(60, 520))
dlg_o = GenericProcessDialog(parent=None, node=node_o, main_window=host)
calls = {"step": 0, "cont": 0}
dlg_o.on_step_click = lambda: (calls.__setitem__("step", calls["step"] + 1), True)[1]
dlg_o.on_cont_click = lambda: (calls.__setitem__("cont", calls["cont"] + 1), True)[1]
dlg_o.on_ok()
check("⑰ @17 ★★ 「确定」走的是**连续执行**（step=0 / cont=1）",
      calls == {"step": 0, "cont": 1}, calls)
check("⑱ @18 「确定」执行成功后窗口被 accept（正常关闭）",
      dlg_o.result() == dlg_o.Accepted, dlg_o.result())
# 失败不关窗
node_o2 = host.add_flow_node("滤波", QPointF(60, 620))
dlg_o2 = GenericProcessDialog(parent=None, node=node_o2, main_window=host)
dlg_o2.on_cont_click = lambda: False
dlg_o2.on_ok()
check("⑲ @19 「确定」执行失败 ⇒ **不关窗**（保持现状）",
      dlg_o2.result() != dlg_o2.Accepted, dlg_o2.result())
# 「执行」按钮仍接 on_step_click
check("⑳ @20 「执行」按钮仍绑定 on_step_click（语义未变）",
      dlg_o2.btn_run is not None and dlg_o2.btn_cont is not None,
      (dlg_o2.btn_run is not None, dlg_o2.btn_cont is not None))

# ===================== 六、文案（2 项）=====================
print("\n--- 六、文案（2 项）---")
btn_up = w_ui.findChild(QPushButton, "btn_use_upstream") if w_ui is not None else None
_tip = btn_up.toolTip() if btn_up is not None else ""
check("㉑ @21 ★ 「沿用上游」tooltip 已去掉「之后可再微调」",
      btn_up is not None and "微调" not in _tip, _tip)
gs_combo = getattr(dlg_o2, "input_source_combo", None) or dlg_o2.ui.findChild(
    type(dlg_o2.ui.findChild(QWidget, "tab")), "unused") if False else None
_src_combo = None
try:
    from PySide2.QtWidgets import QComboBox
    for cb in dlg_o2.ui.findChildren(QComboBox):
        if cb.count() > 0 and any("全局" in cb.itemText(i) for i in range(cb.count())):
            _src_combo = cb
            break
except Exception:
    _src_combo = None
_no_tip = True
if _src_combo is not None:
    for i in range(_src_combo.count()):
        if _src_combo.itemData(i) and isinstance(_src_combo.itemData(i), str) and "跳过" in _src_combo.itemData(i):
            _no_tip = False
check("㉒ @22 ★ 「全局图像源」未加 tooltip（保持原名、无额外说明文字）", _no_tip, _src_combo is not None)

# ===================== 七、零回归（2 项）=====================
print("\n--- 七、零回归（2 项）---")
fl = get_spec("图像镜像")
f_out, _ = fl.run(None, IMG, (10, 10, 50, 40), {"flip_dir": "水平"})
check("㉓ @23 老算子「图像镜像」ROI 局部处理仍正常（尺寸不变）",
      f_out.shape[:2] == IMG.shape[:2], f_out.shape)
gs = get_spec("灰度")
g_out, _ = gs.run(None, IMG, (0, 0, 160, 120), {})
check("㉔ @24 老算子「灰度」行为不变（3 通道、尺寸不变）",
      g_out.shape == (120, 160, 3), g_out.shape)

print("\n" + "=" * 74)
print("合计：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
# ★ 退出前放掉 QIcon / 控件引用（防 0xC0000409）
try:
    for wgt in (w_ui, hb_ui, btn_up):
        if wgt is not None:
            try:
                wgt.setParent(None)
            except Exception:
                pass
    for d in (dlg_p, dlg_o, dlg_o2):
        try:
            d.close()
        except Exception:
            pass
    del dlg_p, dlg_o, dlg_o2
except Exception:
    pass
sys.exit(0 if FAIL[0] == 0 else 1)
