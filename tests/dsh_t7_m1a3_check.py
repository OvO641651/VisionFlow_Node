# -*- coding: utf-8 -*-
"""第 69 套：批次7 目标1-M1a 第 3 次修改（ROI 语义重构 + 沿用上游按钮 + 局部型 ROI + 窗口宽度）

用户 2026.12.4 拍板：
  · 「继承」= 全图（不再复制上游框）·「绘制」= 自己画且自动带上游初值
  · 新增「沿用上游」按钮（框选与 ROI 参数之间）· 删 roi_source / 删 ROI 传播
  · 缩放/旋转 = 局部型（ROI 内变换 + 中心锚点贴回 + 输出尺寸不变）+「ROI 处理方式」就地/裁出
  · 裁剪 = 只留框选、不画黄框
  · 修「点绘制后窗口变宽」
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtWidgets import QApplication, QPushButton, QWidget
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
print("第 69 套：M1a 第 3 次修改（ROI 语义重构）")
print("=" * 74)

# ===================== 一、.ui 里的「沿用上游」按钮（4 项）=====================
print("\n--- 一、.ui 的「沿用上游」按钮（4 项）---")
from PySide2.QtUiTools import QUiLoader

UI = os.path.join(ROOT, "ui", "LineParamsDialog.ui")
w_ui = QUiLoader().load(UI)
check("① @1 LineParamsDialog.ui 能被 QUiLoader 正常加载（改 .ui 没把 XML 改坏）",
      w_ui is not None, w_ui)
btn_up = w_ui.findChild(QPushButton, "btn_use_upstream") if w_ui is not None else None
check("② @2 ui 里真的有 btn_use_upstream 控件（不是代码兜底建的）", btn_up is not None, btn_up)
if btn_up is not None:
    check("③ @3 按钮文字是「沿用上游」", btn_up.text() == "沿用上游", btn_up.text())
    bar = w_ui.findChild(QWidget, "roi_buttons_widget")
    order = [c.text() for c in bar.findChildren(QPushButton)] if bar is not None else []
    idx = order.index("沿用上游") if "沿用上游" in order else -1
    check("④ @4 ★ 按钮位置在「框选」与「ROI参数」之间（实测顺序 %r）" % (order,),
          0 < idx < len(order) - 1 and order[idx - 1] == "框选" and order[idx + 1] == "ROI参数", order)

# ===================== 二、UI 能力声明（3 项）=====================
print("\n--- 二、算子声明的 UI 能力（3 项）---")
from core.NodeRegistry import get_spec, NODE_SPECS

for name, want in (("图像缩放", "full"), ("图像旋转", "full"), ("图像裁剪", "draw_sync")):
    sp = get_spec(name)
    cap = (getattr(sp, "ui", None) or {}).get("roi", "full")
    check("⑤ @5 %s 声明 ui.roi = %s" % (name, want), cap == want, cap)

# ===================== 三、ROI 语义：继承=全图 / 绘制=用参数（4 项）=====================
print("\n--- 三、ROI 语义（继承=全图 / 绘制=用参数）（4 项）---")
import main as m

host = m.MainWindow()
IMG = np.zeros((120, 160, 3), np.uint8)
IMG[:40, :40] = (0, 0, 255)
IMG[80:, 120:] = (255, 0, 0)


def mk(name, params):
    from PySide2.QtCore import QPointF
    node = host.add_flow_node(name, QPointF(80, 80))
    node.params.update(params)
    return node


n_inh = mk("图像平移", {"roi_inherit": True, "roi_x": 0, "roi_y": 0, "roi_w": 30, "roi_h": 30,
                        "shift_dx": 0, "shift_dy": 0, "shift_border": "黑"})
_o, _r, roi_inh, _s = host._execute_node(n_inh, IMG, None, None)
check("⑥ @6 ★ 「继承」⇒ 全图（不受自己 params 里残留的 roi_x/w 影响）",
      roi_inh[:4] == (0, 0, 160, 120), roi_inh[:4])

n_draw = mk("图像平移", {"roi_inherit": False, "roi_x": 10, "roi_y": 10, "roi_w": 50, "roi_h": 40,
                         "shift_dx": 0, "shift_dy": 0, "shift_border": "黑"})
_o2, _r2, roi_draw, _s2 = host._execute_node(n_draw, IMG, None, None)
check("⑦ @7 ★ 「绘制」⇒ 用 params 里的框 (10,10,50,40)", roi_draw[:4] == (10, 10, 50, 40), roi_draw[:4])

# 上游给了一块 ROI，下游「继承」也不受影响（旧语义是"复制上游框"）
n_inh2 = mk("图像平移", {"roi_inherit": True, "shift_dx": 0, "shift_dy": 0, "shift_border": "黑"})
_o3, _r3, roi_inh2, _s3 = host._execute_node(n_inh2, IMG, None, (10, 10, 50, 40, False, "矩形", "roi"))
check("⑧ @8 ★★ 「继承」不再复制上游传进来的框（下游拿到的仍是全图）",
      roi_inh2[:4] == (0, 0, 160, 120), roi_inh2[:4])
check("⑨ @9 inherited 字段恒为空串（roi_source 两档已废弃）", roi_inh2[6] == "", roi_inh2[6])

# ===================== 四、「沿用上游」按钮行为（3 项）=====================
print("\n--- 四、「沿用上游」按钮（3 项）---")
from ui.GenericProcessDialog import GenericProcessDialog
from core.NodeRegistry import NODE_SPECS as _NS

up_node = mk("图像镜像", {"roi_inherit": False, "roi_x": 12, "roi_y": 34, "roi_w": 56, "roi_h": 78,
                          "flip_dir": "水平"})
down_node = host.add_flow_node("图像平移", QPointF(80, 200))
# 建一条连线：上游 → 下游（_candidate_sources 靠它找上游）
try:
    host.add_edge(up_node, down_node)
except Exception as exc:
    print("    [提示] add_edge 失败（不影响后续断言）：", exc)

dlg = GenericProcessDialog(parent=None, node=down_node, main_window=host)
try:
    box, _src = dlg._upstream_roi_box()   # 第 4 次修改：返回 (box, 来源节点名)
    check("⑩ @10 _upstream_roi_box() 读到上游「绘制」的框 (12,34,56,78)", box == (12, 34, 56, 78), box)
    dlg.on_use_upstream()
    got = (dlg.spin_roi_x.value(), dlg.spin_roi_y.value(), dlg.spin_roi_w.value(), dlg.spin_roi_h.value())
    check("⑪ @11 点「沿用上游」⇒ 四个框被填成上游的框", got == (12, 34, 56, 78), got)
    check("⑫ @12 点「沿用上游」后自动切到「绘制」", dlg.roi_draw.isChecked(), dlg.roi_draw.isChecked())
finally:
    dlg.close()

# ===================== 五、局部型 ROI（6 项）=====================
print("\n--- 五、局部型 ROI：缩放 / 旋转（6 项）---")
zs = get_spec("图像缩放")
rs = get_spec("图像旋转")
ROI = (10, 10, 100, 80)
ZP = {"zoom_scale": 2.0, "zoom_w": 0, "zoom_h": 0, "zoom_interp": "线性"}
out_local, _ = zs.run(None, IMG, ROI, dict(ZP))
check("⑬ @13 ★ 缩放「就地」⇒ 输出尺寸 = 原图（120×160，不变）", out_local.shape[:2] == IMG.shape[:2], out_local.shape)
same_top = out_local[:10, :].sum() == IMG[:10, :].sum()
same_left = out_local[:, :10].sum() == IMG[:, :10].sum()
check("⑭ @14 ★ 缩放「就地」⇒ ROI 外（上 10 行 / 左 10 列）一个像素都没变", same_top and same_left,
      (same_top, same_left))
# 中心锚点：ROI 内放一个偏心红块，放大后红块应围绕 ROI 中心分布而不是被切在左上
LOC = np.zeros((120, 160, 3), np.uint8)
LOC[40:60, 60:80] = (0, 0, 255)          # ROI(10,10,100,80) 的中心约 (60,50)
out_c = zs.run(None, LOC, ROI, dict(ZP))[0]
cx, cy = 10 + 50, 10 + 40                 # ROI 中心
near_center = out_c[cy - 5:cy + 5, cx - 5:cx + 5]
check("⑮ @15 ★ 中心锚点：ROI 中心附近仍是红（放大没把中心切掉）",
      near_center[..., 2].mean() > 100, float(near_center[..., 2].mean()))
out_cut, _ = zs.run(None, IMG, ROI, dict(ZP, zoom_roi_mode="裁出"))
check("⑯ @16 「裁出」⇒ 输出 = 那块 × 系数（100×80 → 200×160）", out_cut.shape[:2] == (160, 200), out_cut.shape)
RP = {"rot_angle": 90.0, "rot_keep_size": True, "rot_cx": -1, "rot_cy": -1, "rot_border": "黑"}
out_r, _ = rs.run(None, IMG, ROI, dict(RP))
check("⑰ @17 ★ 旋转「就地」⇒ 输出尺寸 = 原图（120×160）", out_r.shape[:2] == IMG.shape[:2], out_r.shape)
out_r_cut, _ = rs.run(None, IMG, ROI, dict(RP, rot_roi_mode="裁出"))
check("⑱ @18 旋转「裁出」⇒ 输出 = 那块旋转后（保持原尺寸 ⇒ 100×80）",
      out_r_cut.shape[:2] == (80, 100), out_r_cut.shape)

# ===================== 六、裁剪不画黄框 + 防腐化（4 项）=====================
print("\n--- 六、裁剪不画黄框 · 防腐化（4 项）---")
crop = mk("图像裁剪", {"roi_inherit": False, "roi_x": 5, "roi_y": 5, "roi_w": 50, "roi_h": 40})
_o4, _r4, roi_crop, _s4 = host._execute_node(crop, IMG, None, None)
check("⑲ @19 ★ 裁剪（draw_sync）自动置 hide_roi=True（不再把框画在结果上）",
      roi_crop[4] is True, roi_crop[4])
check("⑳ @20 裁剪的 param_specs 为空（X/Y/W/H 手填框已删）",
      list(NODE_SPECS["图像裁剪"]["param_specs"]) == [] if isinstance(NODE_SPECS.get("图像裁剪"), dict)
      else (get_spec("图像裁剪").param_specs or []) == [], get_spec("图像裁剪").param_specs)
import inspect
import core.flow_engine as fe
src = inspect.getsource(fe)
check("㉑ @21 ★ 防腐化：flow_engine 里已无 roi_of 传播（继承=全图后不需要）",
      "roi_of" not in src, "roi_of" in src)
check("㉒ @22 ★ 防腐化：flow_engine 不再读 roi_source（两档已废弃）",
      'params.get("roi_source"' not in src, 'params.get("roi_source"' in src)

# ===================== 七、窗口宽度不因显隐改变（2 项）=====================
print("\n--- 七、窗口宽度（2 项）---")
dlg2 = GenericProcessDialog(parent=None, node=mk("图像缩放", {}), main_window=host)
try:
    dlg2.show()
    app.processEvents()
    w1 = dlg2.width()
    dlg2.roi_draw.setChecked(True)
    app.processEvents()
    w2 = dlg2.width()
    dlg2.roi_inherit.setChecked(True)
    app.processEvents()
    w3 = dlg2.width()
    check("㉓ @23 ★★ 点「绘制」前后窗口宽度不变（%d → %d）" % (w1, w2), w1 == w2, (w1, w2))
    check("㉔ @24 ★★ 切回「继承」后宽度仍不变（%d → %d）" % (w2, w3), w2 == w3, (w2, w3))
finally:
    dlg2.close()

# ===================== 八、零回归（2 项）=====================
print("\n--- 八、零回归（2 项）---")
gs = get_spec("灰度")
g_out, _ = gs.run(None, IMG, (0, 0, 160, 120), {})
check("㉕ @25 老算子「灰度」ROI 覆盖整图时行为不变（3 通道、尺寸不变）",
      g_out.shape == (120, 160, 3), g_out.shape)
fl = get_spec("图像镜像")
f_out, _ = fl.run(None, IMG, (10, 10, 50, 40), {"flip_dir": "水平"})
check("㉖ @26 老算子「图像镜像」仍支持 ROI 局部处理（输出尺寸不变）",
      f_out.shape[:2] == IMG.shape[:2], f_out.shape)

print("\n" + "=" * 74)
print("合计：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
# ★ 退出前放掉 QIcon / 控件引用（防 0xC0000409）
try:
    for wgt in (w_ui, btn_up):
        if wgt is not None:
            wgt.setParent(None) if hasattr(wgt, "setParent") else None
    del dlg, dlg2
except Exception:
    pass
sys.exit(0 if FAIL[0] == 0 else 1)
