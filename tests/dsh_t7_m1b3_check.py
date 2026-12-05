# -*- coding: utf-8 -*-
"""第 86 套：批次7 目标1-M1b **第 3 次修改**（v1.1.24）。

用户 2026.12.5 实机报的 4 个问题：
  ① 「数值为 0 时会出错」 —— 真因不是最小值，是 `_drop_default_point_keys` **逐键 pop**：
     X 恰好等于默认角点的 X 就 pop 这个键、Y 不删 ⇒ 落库成「半对」⇒ 引擎报「未填全」。
  ② 「限制逻辑有缺（左上 Y 要比左下 Y 小）」+「628 超过上限」 + 「出错原因写的是未填全」
     —— 628 来自**点选回写没夹紧**；语义校验（顺序 / 自交）缺失。
  ③ 「默认值 627 写死了吧？」 —— 没图时用了 `_roi_img_size` 的 640×480 兜底 ⇒ 应显示 -1。
  ④ 「源点/目标点语义之前理解错了」 —— 段标题改名 + 新增目标点段标题（跟随显隐）。

跑法： python tests\\dsh_t7_m1b3_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication, QLabel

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
print("第 86 套：M1b 第 3 次修改（0 值 / 顺序校验 / 628 / 没图 -1 / 段标题）")
print("=" * 74)

import main as m                                                   # noqa: E402
from core.NodeRegistry import get_spec                             # noqa: E402
import ui.LineParamsDialog as LPD                                  # noqa: E402
from ops.process.PerspectiveOps import resolve as per_resolve      # noqa: E402
from ops.process.AffineOps import resolve as aff_resolve           # noqa: E402
from ui.PointSelectDialog import PointSelectDialog                 # noqa: E402

QR_PATH = os.path.join(ROOT, "image", "noobcvqr.png")
QR = cv2.imdecode(np.fromfile(QR_PATH, dtype=np.uint8), cv2.IMREAD_COLOR)
QR_H, QR_W = QR.shape[:2]
FULL = (0, 0, QR_W, QR_H)

per = get_spec("透视变换")
aff = get_spec("仿射变换")


def pset(base, points):
    out = {}
    for index, (px, py) in enumerate(points, start=1):
        out["%s%dx" % (base, index)] = int(px)
        out["%s%dy" % (base, index)] = int(py)
    return out


# ======================================================================
# 一、问题 1/2 的根因：整对 pop（不再写出「半对」）
# ======================================================================
print("\n--- 一、整对 pop：0 值 / 等于默认的 X 都不再误报（5 项）---")
# 0 是合法坐标：第四点 (0, 619) —— X 恰好等于「左上默认 X=0」
zero_ok = pset("per_src", [(92, 367), (506, 372), (627, 623), (0, 619)])
src, dst, note, error = per_resolve(zero_ok, QR_W, QR_H)
check("① ★ 源点4 = (0, 619)（X 等于默认 X=0）⇒ **不报错**（0 是合法坐标）",
      error is None and src is not None and (0.0, 619.0) in [tuple(p) for p in src],
      (error, src))

# 两个点的 X 都恰好等于默认 X（0 / 627）、Y 都不同 ⇒ 旧实现会把这两个 X pop 掉
default_x_ok = pset("per_src", [(0, 367), (506, 372), (627, 623), (0, 619)])
src2, _dst2, _note2, error2 = per_resolve(default_x_ok, QR_W, QR_H)
check("② ★ 两点 X 恰好 = 默认角点 X（0 / 627）、Y 不同 ⇒ 也**不报「未填全」**",
      error2 is None, error2)

# 真·半对（只有 X 没有 Y）⇒ 「未填全」必须保留（防方案文件被手改坏）
half = dict(pset("per_src", [(92, 367), (506, 372), (627, 623)]))
half["per_src4x"] = 0
_s3, _d3, _n3, error3 = per_resolve(half, QR_W, QR_H)
check("③ ★ 真·半对（只有 per_src4x）⇒ 仍报「未填全」（这条防御没被删）",
      bool(error3) and "未填全" in error3, error3)

# 窗口层：8 框全填 ⇒ 落库 8 个键（旧实现只留 6 个）
w = m.MainWindow()
w.current_static_image = QR.copy()
w.current_image_key = "probe86"
ui = w.main_window
node = w.add_flow_node("透视变换", QPointF(100, 100))
dlg = m.GenericProcessDialog(ui, node=node, main_window=w)
dlg.resize(390, 620)
dlg.show()
app.processEvents()
dlg.ui.tabWidget.setCurrentIndex(1)
app.processEvents()
ctrl = getattr(dlg, "param_controls", None) or {}
USER_VALS = {"per_src1x": 92, "per_src1y": 367, "per_src2x": 506, "per_src2y": 372,
             "per_src3x": 627, "per_src3y": 623, "per_src4x": 0, "per_src4y": 619}
for key, value in USER_VALS.items():
    ctrl[key].blockSignals(True)
    ctrl[key].setValue(value)
    ctrl[key].blockSignals(False)
dlg._update_params()
src_keys = sorted(k for k in node.params if k.startswith("per_src"))
check("④ ★ 8 框全填（含 0 / 627）⇒ 落库**8 个**源点键（旧 bug 只剩 6 个）",
      src_keys == sorted(USER_VALS), src_keys)

pairs_ok = True
for index in range(1, 5):
    has_x = ("per_src%dx" % index) in node.params
    has_y = ("per_src%dy" % index) in node.params
    if has_x != has_y:
        pairs_ok = False
check("⑤ ★ 参数里**绝不允许出现半对**（X 和 Y 必须成对）", pairs_ok,
      {k: node.params.get(k) for k in src_keys})

# ======================================================================
# 二、问题 2：点选回写夹紧 + 语义校验（6 项）
# ======================================================================
print("\n--- 二、628 夹紧 / 顺序 / 自交（6 项）---")
d = PointSelectDialog(QR, count=4)
d.view.add_point(93.0, 366.0)
d.view.add_point(627.6, 627.4)
d.view.add_point(628.2, 625.0)
d.view.add_point(1.0, 621.0)
got = d.view.get_points()
check("⑥ ★ 点选 (627.6, 627.4) / (628.2, 625) ⇒ 夹成 (627, 627) / (627, 625)（W-1 = 627）",
      got == [(93, 366), (627, 627), (627, 625), (1, 621)], got)
try:
    d.close()
except Exception:
    pass

bad_order = pset("per_src", [(100, 100), (300, 600), (300, 300), (100, 600)])   # 右上比右下更低（顺序错）
_s, _d, _n, err_order = per_resolve(bad_order, QR_W, QR_H)
check("⑦ ★ 顺序错（右上/右下互换）⇒ 文案含「顺序」且**不再**是「未填全」",
      bool(err_order) and "顺序" in err_order and "未填全" not in err_order, err_order)

self_cross = pset("per_src", [(74, 217), (310, 125), (158, 374), (146, 259)])  # 真·凹四边形
_s, _d, _n, err_cross = per_resolve(self_cross, QR_W, QR_H)
check("⑧ ★ 四点自交（凹四边形）⇒ 文案含「自交」", bool(err_cross) and "自交" in err_cross,
      err_cross)

bad_aff = pset("aff_src", [(100, 100), (10, 10), (10, 200)])                 # 左上 x > 右上 x
_s, _d, _n, err_aff = aff_resolve(bad_aff, QR_W, QR_H)
check("⑨ ★ 仿射三点顺序错 ⇒ 文案含「顺序」（仿射也校验）",
      bool(err_aff) and "顺序" in err_aff, err_aff)

# 摆正档（目标点自动 = 图像四角）⇒ 自然通过语义校验，效果不变
out_fix, res_fix = per.run(None, QR.copy(), FULL,
                           pset("per_src", [(95, 374), (507, 379), (622, 623), (2, 620)]))
ref_src = np.float32([[95, 374], [507, 379], [622, 623], [2, 620]])
ref_dst = np.float32([[0, 0], [QR_W - 1, 0], [QR_W - 1, QR_H - 1], [0, QR_H - 1]])
ref = cv2.warpPerspective(QR, cv2.getPerspectiveTransform(ref_src, ref_dst), (QR_W, QR_H),
                          flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(0, 0, 0))
check("⑩ ★ 摆正效果零回归：与 cv2 参考逐像素差 0",
      int(np.abs(out_fix.astype(int) - ref.astype(int)).max()) == 0
      and not res_fix, (int(np.abs(out_fix.astype(int) - ref.astype(int)).max()), res_fix))

# ⑮⑯⑰ 用一个**干净**的对话框（前面那个已被 ①④ 手动改过值，不能混用）
w3 = m.MainWindow()
w3.current_static_image = QR.copy()
node3 = w3.add_flow_node("透视变换", QPointF(140, 140))
dlg3 = m.GenericProcessDialog(w3.main_window, node=node3, main_window=w3)
dlg3.resize(390, 620)
dlg3.show()
app.processEvents()
dlg3.ui.tabWidget.setCurrentIndex(1)
app.processEvents()
c3 = getattr(dlg3, "param_controls", None) or {}

# 手填越界 ⇒ 静默夹紧（0 / W-1）
ctrl["per_src1x"].setValue(3000)
ctrl["per_src1y"].setValue(-50)
app.processEvents()
check("⑪ ★ 手填 3000 / −50 ⇒ 夹成 627 / 0（静默，无提示）",
      ctrl["per_src1x"].value() == QR_W - 1 and ctrl["per_src1y"].value() == 0,
      (ctrl["per_src1x"].value(), ctrl["per_src1y"].value()))

# ======================================================================
# 三、问题 3：没图 ⇒ −1；有图 ⇒ 0 / W−1（5 项）
# ======================================================================
print("\n--- 三、没图 -1 / 有图按尺寸（5 项）---")
w2 = m.MainWindow()                      # 全新窗口：没有图、没有上游
node2 = w2.add_flow_node("透视变换", QPointF(120, 120))
dlg2 = m.GenericProcessDialog(w2.main_window, node=node2, main_window=w2)
dlg2.resize(390, 620)
dlg2.show()
app.processEvents()
dlg2.ui.tabWidget.setCurrentIndex(1)
app.processEvents()
c2 = getattr(dlg2, "param_controls", None) or {}
vals = [c2["per_src%dx" % i].value() for i in range(1, 5)] + \
       [c2["per_src%dy" % i].value() for i in range(1, 5)]
check("⑫ ★ 没有图（刚建节点 / 上游没图）⇒ 8 个框都是 **-1**",
      vals == [-1] * 8, vals)
check("⑬ ★ 没图时不把上限设成图像尺寸（_soft_max 不是 627）",
      c2["per_src1x"].property("_soft_max") != QR_W - 1,
      c2["per_src1x"].property("_soft_max"))
dlg2._update_params()
left = [k for k in node2.params if k.startswith("per_src")]
check("⑭ ★ 没图时点「确定」⇒ **不把 -1 写进参数**（键全空 = 自动）", left == [], left)
try:
    dlg2.close()
except Exception:
    pass

# 有 628 图 ⇒ 0 / 627
check("⑮ 有 628×628 的图 ⇒ 源点 = 0/0 · 627/0 · 627/627 · 0/627",
      [c3["per_src1x"].value(), c3["per_src1y"].value()] == [0, 0]
      and [c3["per_src3x"].value(), c3["per_src3y"].value()] == [627, 627],
      (c3["per_src3x"].value(), c3["per_src3y"].value()))

# 换成 1024×1024 ⇒ 0 / 1023（证明不是写死 627）
big = np.full((1024, 1024, 3), 80, np.uint8)
w3.current_static_image = big.copy()
dlg3.refresh_size()
app.processEvents()
check("⑯ ★ 换成 1024×1024 的图 ⇒ 源点 = 0 / **1023**（不是写死的 627）",
      c3["per_src1x"].value() == 0 and c3["per_src3x"].value() == 1023
      and c3["per_src3y"].value() == 1023,
      (c3["per_src1x"].value(), c3["per_src3x"].value(), c3["per_src3y"].value()))

# 上游是「裁剪 300×300」⇒ 用逐级求值后的 300×300（把 _node_preview_frame 换成 300×300 假图）
_saved = LPD._node_preview_frame
try:
    LPD._node_preview_frame = lambda main_window, node, _img=np.full((300, 300, 3), 70, np.uint8): _img
    dlg3._fill_point_spins()
    dlg3._apply_point_soft_limits()
    app.processEvents()
    check("⑰ ★ 上游是裁剪后的 300×300 ⇒ 点框按 **299** 算（走 `_node_preview_frame` 的逐级求值）",
          c3["per_src3x"].value() == 299 and c3["per_src3y"].value() == 299
          and c3["per_src3x"].property("_soft_max") == 299,
          (c3["per_src3x"].value(), c3["per_src3x"].property("_soft_max")))
finally:
    LPD._node_preview_frame = _saved
    w3.current_static_image = QR.copy()
    dlg3.refresh_size()
    app.processEvents()

# ======================================================================
# 四、问题 4：段标题改名 + 目标点段标题跟随显隐（4 项）
# ======================================================================
print("\n--- 四、段标题（4 项）---")
from PySide2.QtWidgets import QPushButton  # noqa: E402

t_src = dlg.findChild(QLabel, "param_per_title_src")
t_dst = dlg.findChild(QLabel, "param_per_title_dst")
check("⑱ ★ 源点段标题 = 「源点（需要透视的目标的坐标点）：」",
      t_src is not None and t_src.text() == "源点（需要透视的目标的坐标点）：",
      None if t_src is None else t_src.text())
check("⑲ ★ 新增目标点段标题 = 「目标点（默认 = 图像四角）：」",
      t_dst is not None and t_dst.text() == "目标点（默认 = 图像四角）：",
      None if t_dst is None else t_dst.text())
check("⑳ ★ 摆正档：目标点段标题**不可见**（跟随目标点行一起藏）",
      t_dst is not None and not t_dst.isVisibleTo(dlg), None if t_dst is None else t_dst.isVisibleTo(dlg))

ctrl["per_dir"].setCurrentIndex(1)          # 切「整图映射」
app.processEvents()
check("㉑ ★ 整图映射档：目标点段标题**可见**（label 也支持 visible_when）",
      t_dst.isVisibleTo(dlg) and ctrl["per_dst1x"].isVisibleTo(dlg),
      (t_dst.isVisibleTo(dlg), ctrl["per_dst1x"].isVisibleTo(dlg)))
ctrl["per_dir"].setCurrentIndex(0)
app.processEvents()

# ======================================================================
# 五、零回归（2 项）
# ======================================================================
print("\n--- 五、零回归（2 项）---")
out_ident, res_ident = per.run(None, QR.copy(), FULL, {})
check("㉒ 默认（什么都不填）⇒ 恒等 + note「对应点都是默认值」，不标红",
      int(np.abs(out_ident.astype(int) - QR.astype(int)).max()) <= 1
      and "对应点都是默认值" in str(res_ident), res_ident)
zoom = get_spec("图像缩放")
out_z, _ = zoom.run(None, QR.copy(), FULL, {"zoom_scale": 0.5})
check("㉓ 老算子「图像缩放」行为不变（0.5 ⇒ 314×314）", out_z.shape[:2] == (QR_H // 2, QR_W // 2),
      out_z.shape)

# ===================== 收尾清理（防 0xC0000409）=====================
try:
    for x in (dlg, dlg3):
        x.close()
    app.processEvents()
except Exception:
    pass

print()
print("=" * 74)
print("第 86 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
