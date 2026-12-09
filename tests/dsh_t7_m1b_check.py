# -*- coding: utf-8 -*-
"""第 84 套：批次7 目标1-M1b —— 仿射变换 / 透视变换（含点选交互）。

用户 2026.12.5 拍板：
  ① 点集 = 12 / 16 个 int 参数（点选回写）
  ② 不做 ROI（ui["roi"]="none" ⇒ 整块「ROI区域」不显示，没用的按钮不占位置）
  ③ 源点默认 = 图像角点，用户只点目标点
  ④ keep_size 默认 True + 可选「按目标点外接框」
  ⑥ 名字不带「图像」前缀（树里按去前缀首字拼音排）
  ⑦ 点选窗口：加点 / 拖点 / 删点都要
  ⑧ 顺带清掉 roi_source / roi_margin 孤儿 UI

★ 2026.12.5 第 2 次修改（v1.1.23）后**事实型更新**了本套 11 条断言（③⑦⑧⑩⑪⑫⑭⑮⑯㉒㉓）：
  方向默认改成「摆正」⇒ 点选 / 手填写的是**源点**、目标点自动算；`*_dst*` 只在「整图映射」档生效
  （用户原话：「……我点击参数窗口的"点选对应点"按钮后自动填充的就是目标点，并不是我输入的，
   源点才是我输入的……我决定是你代码的逻辑反了。」）。
  ⇒ 凡是用 `aff_dst* / per_dst*` 走"老语义"的断言，都显式加上 `*_dir = 整图映射`（保留原判据）；
    错误通道的断言从 `text` 改成 `__note__`（错误结果现在两个键都带，`_result_note` 只认后者）。

跑法： python tests\dsh_t7_m1b_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication, QDialog, QGroupBox, QPushButton, QWidget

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
print("第 84 套：批次7 目标1-M1b（仿射 / 透视 + 点选对应点）")
print("=" * 74)

import main as m
from core import node_catalog
from core.NodeRegistry import NODE_SPECS, get_spec

# 200×150 合成图：左上 60×60 纯红，其余深灰 —— 变换后一眼能看出像素搬没搬
IMG = np.full((150, 200, 3), 60, np.uint8)
IMG[0:60, 0:60] = (0, 0, 255)

# ===================== 一、注册 / 树 / 图标 / 说明（6 项）=====================
print("\n--- 一、注册 / 树 / 图标 / 说明（6 项）---")
aff = get_spec("仿射变换")
per = get_spec("透视变换")
check("① 「仿射变换」已注册且 kind = process（改图、改尺寸）",
      aff is not None and aff.kind == "process", getattr(aff, "kind", None))
check("② 「透视变换」已注册且 kind = process",
      per is not None and per.kind == "process", getattr(per, "kind", None))
check("③ 两者都声明 ui[\"roi\"]=\"none\" + ui[\"pick\"]（count / src / dst）正确",
      (aff.ui.get("roi") == "none" and per.ui.get("roi") == "none"
       and aff.ui.get("pick", {}).get("count") == 3
       and aff.ui.get("pick", {}).get("src") == "aff_src"
       and aff.ui.get("pick", {}).get("dst") == "aff_dst"
       and per.ui.get("pick", {}).get("count") == 4
       and per.ui.get("pick", {}).get("src") == "per_src"
       and per.ui.get("pick", {}).get("dst") == "per_dst"),
      (aff.ui, per.ui))
EXPECT_PROC = ["边缘提取", "图像裁剪", "图像叠加", "二值化", "仿射变换", "图像归一化", "灰度", "图像镜像", "滤波",
               "图像拼接", "图像平移", "取反", "图像缩放", "透视变换", "形态学", "图像旋转",
               "图像运算", "图像增强"]
groups = dict(node_catalog.groups())
check("④ ★ 树清单顺序 = 去「图像」前缀后的首字拼音（fang < hui，tou < xing < yun）",
      list(groups.get("图像处理", ())) == EXPECT_PROC, groups.get("图像处理"))
from core import icon_keys
from core import help_texts
check("⑤ 两个图标键与两段帮助文本都在（缺 svg 走灰方块兜底）",
      icon_keys.icon_key_for("仿射变换") == "affine"
      and icon_keys.icon_key_for("透视变换") == "perspective"
      and set(("仿射变换", "透视变换")) <= set(help_texts.HELP),
      (icon_keys.icon_key_for("仿射变换"), icon_keys.icon_key_for("透视变换")))
from PySide2.QtWidgets import QTreeWidget
from PySide2.QtUiTools import QUiLoader
main_ui = QUiLoader().load(os.path.join(ROOT, "main.ui"))
tree = main_ui.findChild(QTreeWidget, "tree") if main_ui is not None else None
tree_texts = []
if tree is not None:
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        if top.text(0) == "图像处理":
            tree_texts = [top.child(j).text(0) for j in range(top.childCount())]
check("⑥ main.ui 的树里两项已加、且顺序与清单一致（QUiLoader 能加载 ⇒ XML 没坏）",
      tree_texts == EXPECT_PROC, tree_texts)

# ===================== 二、仿射算法（5 项）=====================
print("\n--- 二、仿射算法（5 项）---")
# ⑦ 什么点都不填 ⇒ 源点 / 目标点都用缺省角点 ⇒ 恒等，日志写一句 note（不标红）
out, res = aff.run(None, IMG.copy(), (0, 0, 200, 150), {})
notes = [str(it.get("__note__", "")) for it in res if isinstance(it, dict)]
check("⑦ ★ 什么点都不填 ⇒ 源点/目标点都取默认角点 ⇒ 原图透传 + note「对应点都是默认值」",
      out.shape == IMG.shape and any("对应点都是默认值" in n for n in notes), (out.shape, res))
# ⑧ 源点只填一半 ⇒ 报错（填漏了不许猜）
half = {"aff_src1x": 10, "aff_src1y": 10, "aff_src2x": 20}
out_h, res_h = aff.run(None, IMG.copy(), (0, 0, 200, 150), half)
errs = [it for it in res_h if isinstance(it, dict) and it.get("__error__")]
check("⑧ ★ 源点只填了一半 ⇒ __note__ 含「未填全」+ __error__（引擎据此标红），图像原样透传",
      bool(errs) and "未填全" in str(errs[0].get("__note__", "")) and out_h.shape == IMG.shape, res_h)
# ⑨ 源点默认 = 图像三角（自动），目标点 = 源点 ⇒ 恒等
ident = {"aff_dst1x": 0, "aff_dst1y": 0, "aff_dst2x": 200, "aff_dst2y": 0,
         "aff_dst3x": 0, "aff_dst3y": 150}
out_i, res_i = aff.run(None, IMG.copy(), (0, 0, 200, 150), ident)
same = out_i.shape == IMG.shape and int(np.abs(out_i.astype(int) - IMG.astype(int)).max()) <= 1
check("⑨ ★ 目标点 = 源点（图像三角）⇒ 恒等变换（输出与原图几乎逐像素相同）",
      bool(same), (out_i.shape, int(np.abs(out_i.astype(int) - IMG.astype(int)).max())))
# ⑩ 源点三点共线 ⇒ 退化报错（OpenCV 自己不报错，会输出黑图）
degen = {"aff_src1x": 0, "aff_src1y": 0, "aff_src2x": 50, "aff_src2y": 50,
         "aff_src3x": 100, "aff_src3y": 100}
out_d, res_d = aff.run(None, IMG.copy(), (0, 0, 200, 150), degen)
errs_d = [it for it in res_d if isinstance(it, dict) and it.get("__error__")]
check("⑩ ★ 源点三点共线 ⇒ __note__ 含「退化」且不崩",
      bool(errs_d) and "退化" in str(errs_d[0].get("__note__", "")), res_d)
# ⑪ 目标点整体右移 20 ⇒ 红色块搬到 x∈[20,80)（走「整图映射」档，老语义）
shift = {"aff_dir": "整图映射",
         "aff_dst1x": 20, "aff_dst1y": 0, "aff_dst2x": 220, "aff_dst2y": 0,
         "aff_dst3x": 20, "aff_dst3y": 150}
out_s, _ = aff.run(None, IMG.copy(), (0, 0, 200, 150), shift)
px_new = out_s[10, 30]      # 移过来以后这里应当是红的
px_old = out_s[10, 5]       # 原来红的地方现在是左边界填充（黑）
check("⑪ 目标点右移 20px ⇒ 红色块跟着搬（(30,10) 变红、(5,10) 变黑）",
      int(px_new[2]) > 200 and int(px_new[0]) < 60 and int(px_old.max()) == 0,
      (px_new.tolist(), px_old.tolist()))

# ===================== 三、透视算法（5 项）=====================
print("\n--- 三、透视算法（5 项）---")
out_p, res_p = per.run(None, IMG.copy(), (0, 0, 200, 150), {})
notes_p = [str(it.get("__note__", "")) for it in res_p if isinstance(it, dict)]
check("⑫ 什么点都不填 ⇒ 原图透传 + note「对应点都是默认值」（需要 4 组）",
      out_p.shape == IMG.shape and any("对应点都是默认值" in n for n in notes_p), res_p)
ident4 = {"per_dst1x": 0, "per_dst1y": 0, "per_dst2x": 200, "per_dst2y": 0,
          "per_dst3x": 200, "per_dst3y": 150, "per_dst4x": 0, "per_dst4y": 150}
out_pi, _ = per.run(None, IMG.copy(), (0, 0, 200, 150), ident4)
same_p = int(np.abs(out_pi.astype(int) - IMG.astype(int)).max()) <= 1
check("⑬ ★ 目标点 = 图像四角 ⇒ 恒等变换（逐像素几乎相同）",
      out_pi.shape == IMG.shape and bool(same_p),
      (out_pi.shape, int(np.abs(out_pi.astype(int) - IMG.astype(int)).max())))
# ⑭ 把整图压到左上半（透视缩放）：右下应当是填充黑（走「整图映射」档，老语义）
half4 = {"per_dir": "整图映射",
         "per_dst1x": 0, "per_dst1y": 0, "per_dst2x": 100, "per_dst2y": 0,
         "per_dst3x": 100, "per_dst3y": 75, "per_dst4x": 0, "per_dst4y": 75}
out_ph, _ = per.run(None, IMG.copy(), (0, 0, 200, 150), half4)
check("⑭ 四点缩到左上 100×75 ⇒ 输出尺寸不变、右下角变黑（填充生效）",
      out_ph.shape == IMG.shape and int(out_ph[140, 190].max()) == 0,
      (out_ph.shape, out_ph[140, 190].tolist()))
# ⑮ keep_size=False ⇒ 按目标点外接框（走「整图映射」档，老语义）
bbox_params = {"aff_dir": "整图映射",
               "aff_dst1x": 10, "aff_dst1y": 10, "aff_dst2x": 110, "aff_dst2y": 10,
               "aff_dst3x": 10, "aff_dst3y": 85, "aff_keep_size": False}
out_bbox, _ = aff.run(None, IMG.copy(), (0, 0, 200, 150), bbox_params)
check("⑮ ★ keep_size=False ⇒ 输出尺寸 = 目标点外接框（110-10 = 100 宽 × 75 高）",
      out_bbox.shape[:2] == (75, 100), out_bbox.shape)
# ⑯ 三点共线 ⇒ 退化（走「整图映射」档：目标点里三点共线）
degen4 = dict(ident4)
degen4.update({"per_dir": "整图映射",
               "per_dst2x": 50, "per_dst2y": 50, "per_dst3x": 100, "per_dst3y": 100})
out_d4, res_d4 = per.run(None, IMG.copy(), (0, 0, 200, 150), degen4)
errs4 = [it for it in res_d4 if isinstance(it, dict) and it.get("__error__")]
check("⑯ ★ 透视三点共线 ⇒ __note__（含「退化」）且不崩",
      bool(errs4) and "退化" in str(errs4[0].get("__note__", "")), res_d4)

# ===================== 四、参数窗口：没用到的按钮不占位置（6 项）=====================
print("\n--- 四、参数窗口：整块 ROI 区不显示（6 项）---")
w = m.MainWindow()
ui = w.main_window
node_a = w.add_flow_node("仿射变换", QPointF(100, 100))
node_p = w.add_flow_node("透视变换", QPointF(300, 100))
node_t = w.add_flow_node("图像平移", QPointF(500, 100))
# 「绘制」态才看得见「框选」（继承态本来就把按钮收起来 —— M1a 的既有行为）
node_t.params.update({"roi_inherit": False, "roi_x": 0, "roi_y": 0, "roi_w": 100, "roi_h": 80})
dlg_a = m.GenericProcessDialog(ui, node=node_a, main_window=w)
dlg_a.show()
app.processEvents()
box_a = dlg_a.findChild(QGroupBox, "roi_group_box") or dlg_a.findChild(QGroupBox, "groupBox_2")
check("⑰ ★ 仿射窗口：整块「ROI区域」不显示（框选 / 沿用上游 / XYWH 全不见）",
      box_a is not None and not box_a.isVisible(), None if box_a is None else box_a.isVisible())
btn_pick = dlg_a.findChild(QPushButton, "btn_pick_points")
check("⑱ ★ 仿射窗口：「点选对应点」按钮可见（唯一的一个操作按钮）",
      btn_pick is not None and btn_pick.isVisible(), None if btn_pick is None else btn_pick.isVisible())
btn_select = dlg_a.findChild(QPushButton, "pushButton")
check("⑲ ★ 「框选」不可见（用户：没用到的按钮不该占位置）",
      btn_select is None or not btn_select.isVisible(),
      None if btn_select is None else btn_select.isVisible())
dlg_p = m.GenericProcessDialog(ui, node=node_p, main_window=w)
dlg_p.show()
app.processEvents()
box_p = dlg_p.findChild(QGroupBox, "groupBox_2")
check("⑳ 透视窗口：同样整块 ROI 区隐藏 + 点选按钮可见",
      (box_p is not None and not box_p.isVisible()
       and dlg_p.findChild(QPushButton, "btn_pick_points").isVisible()), None)
dlg_t = m.GenericProcessDialog(ui, node=node_t, main_window=w)
dlg_t.show()
app.processEvents()
box_t = dlg_t.findChild(QGroupBox, "groupBox_2")
pick_row_t = dlg_t.findChild(QWidget, "pick_row_widget")
check("㉑ ★ 零回归：图像平移窗口仍是原样（ROI 区可见 + 框选可见 + 没有点选行）",
      (box_t is not None and box_t.isVisible()
       and dlg_t.findChild(QPushButton, "pushButton").isVisible()
       and (pick_row_t is None or not pick_row_t.isVisible())), None)
# 点选回写：把对话框类换成假的（不弹真窗口、不需要真实图片）
import ui.LineParamsDialog as LPD


class _FakePick(object):
    points = [(10, 20), (30, 40), (50, 60)]
    last_kwargs = {}

    def __init__(self, img, count=3, node_name="", parent=None, sort_clockwise=False):
        self.count = count
        _FakePick.last_kwargs = {"count": count, "sort_clockwise": sort_clockwise}

    def exec_(self):
        return QDialog.Accepted

    def get_points(self):
        return list(_FakePick.points)


_saved_dialog = LPD.PointSelectDialog
_saved_frame = LPD._node_preview_frame
LPD.PointSelectDialog = _FakePick
LPD._node_preview_frame = lambda main_window, node: IMG.copy()
try:
    dlg_a.on_pick_points()
    app.processEvents()
    got = tuple(node_a.params.get("aff_src%dx" % i, -1) for i in (1, 2, 3)) + \
          tuple(node_a.params.get("aff_src%dy" % i, -1) for i in (1, 2, 3))
    check("㉒ ★ 摆正档点选 3 个点 ⇒ 写进「源点」aff_src1..3（(10,20)/(30,40)/(50,60)），"
          "且不写 aff_dst",
          got == (10, 30, 50, 20, 40, 60)
          and not any(k.startswith("aff_dst") for k in node_a.params), got)
    check("㉓ ★ 点选窗口是按顺时针排序开的（sort_clockwise=True）"
          " + 「运行参数」页数值框同步更新（不用关窗重开）",
          _FakePick.last_kwargs.get("sort_clockwise") is True
          and (getattr(dlg_a, "param_controls", None) or {}).get("aff_src3y") is not None
          and dlg_a.param_controls["aff_src3y"].value() == 60,
          (_FakePick.last_kwargs,
           None if (getattr(dlg_a, "param_controls", None) or {}).get("aff_src3y") is None
           else dlg_a.param_controls["aff_src3y"].value()))
finally:
    LPD.PointSelectDialog = _saved_dialog
    LPD._node_preview_frame = _saved_frame

# ===================== 五、点选窗口本体（4 项）=====================
print("\n--- 五、点选窗口本体（4 项）---")
from ui.PointSelectDialog import PointSelectDialog, PointSelectGraphicsView

dlg_pt = PointSelectDialog(IMG.copy(), count=3, node_name="仿射变换")
view = dlg_pt.view
check("㉔ 点选窗口能构造（纯代码，不占 .ui）+ 场景矩形 = 原图尺寸（坐标语义不变）",
      abs(view.sceneRect().width() - 200) < 0.5 and abs(view.sceneRect().height() - 150) < 0.5,
      (view.sceneRect().width(), view.sceneRect().height()))
view.add_point(10.4, 20.6)
view.add_point(30, 40)
view.add_point(50, 60)
check("㉕ 加点 ⇒ get_points() 按原图像素返回，越界点也能点（取整）",
      view.get_points() == [(10, 21), (30, 40), (50, 60)], view.get_points())
extra = view.add_point(70, 80)
check("㉖ 满 count 个后不再加点（add_point 返回 False，防止多出第 4 个）",
      extra is False and len(view.get_points()) == 3, view.get_points())
view.set_point(0, 11, 22)
removed = view.remove_nearest(50, 60)
check("㉗ 拖点 set_point 生效、右键删最近点 remove_nearest 生效",
      view.get_points() == [(11, 22), (30, 40)] and removed is True, view.get_points())

# ===================== 六、引擎层：声明 none ⇒ 整图、不画框（3 项）=====================
print("\n--- 六、引擎层：none ⇒ 整图、不画 ROI 框（3 项）---")
stale = {"roi_inherit": False, "roi_x": 10, "roi_y": 10, "roi_w": 20, "roi_h": 20}
node_a.params.update(stale)
roi = w._resolve_roi(node_a, IMG.shape, [], None)
check("㉘ ★ 声明 none ⇒ _resolve_roi 一律整图（方案里留着的旧 roi_x/y/w/h 不生效）",
      roi[:4] == (0, 0, 200, 150), roi)
out_e, res_e, info_e, spec_e = w._execute_node(node_a, IMG.copy(), None)
check("㉙ ★ 声明 none ⇒ _execute_node 的 hide_roi = True（输出图不叠黄框）",
      info_e[4] is True, info_e)
check("㉚ 参数非法 / 未设置点时的日志文案走同一通道（format_result 不炸）",
      isinstance(w._format_result_text(node_a, res_e, info_e, spec_e), str), None)

# ===================== 七、⑧ 孤儿 UI 清理（2 项）=====================
print("\n--- 七、⑧ roi_source / roi_margin 孤儿 UI 已清（2 项）---")
bad = []
KEYS = ("roi_source", "roi_margin", "spin_roi_margin", "combo_roi_source")
for rel in (os.path.join("ui", "LineParamsDialog.py"),
            os.path.join("ui", "CircleParamsDialog.py")):
    for lineno, line in enumerate(open(os.path.join(ROOT, rel), "r", encoding="utf-8"), 1):
        if line.strip().startswith("#"):
            continue                      # 注释里提到「已删」不算残留
        for key in KEYS:
            if key in line:
                bad.append((rel, lineno, key))
ui_text = open(os.path.join(ROOT, "ui", "LineParamsDialog.ui"), "r", encoding="utf-8").read()
for key in KEYS:
    if key in ui_text:
        bad.append(("ui/LineParamsDialog.ui", 0, key))
check("㉛ ★ 两个 .py 的可执行代码 + .ui 里 roi_source / roi_margin 残留 = 0 处", not bad, bad)
gen = open(os.path.join(ROOT, "ui", "GenericProcessDialog.py"), "r", encoding="utf-8").read()
check("㉜ GenericProcessDialog 的清理清单里也不再带这两个键",
      '"roi_margin"' not in gen and '"roi_source"' not in gen, None)

# ===================== 八、零回归（2 项）=====================
print("\n--- 八、零回归（2 项）---")
zoom = get_spec("图像缩放")
out_z, _ = zoom.run(None, IMG.copy(), (0, 0, 200, 150), {"zoom_scale": 2.0})
check("㉝ 老算子「图像缩放」行为不变（2 倍 ⇒ 400×300）", out_z.shape[:2] == (300, 400), out_z.shape)
rot = get_spec("图像旋转")
out_r, _ = rot.run(None, IMG.copy(), (0, 0, 200, 150), {"rot_angle": 0.0, "rot_keep_size": True})
check("㉞ 老算子「图像旋转」行为不变（0° ⇒ 尺寸不变、非全黑）",
      out_r.shape == IMG.shape and int(out_r.max()) > 0, out_r.shape)

# ===================== 收尾清理（防 0xC0000409）=====================
try:
    for d in (dlg_a, dlg_p, dlg_t, dlg_pt):
        d.close()
    app.processEvents()
except Exception:
    pass

print()
print("=" * 74)
print("第 84 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
