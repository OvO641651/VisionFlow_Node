# -*- coding: utf-8 -*-
"""第 85 套：批次7 目标1-M1b **第 2 次修改**（v1.1.23）—— 摆正 / 源点 UI 改造 / 点边界值 / 日志丢原因。

用户 2026.12.5 拍板（原话见方案 §4.17 与本节）：
  ① 「摆正，也就是我上面说的源点和目标点反了的问题。」
     ⇒ 方向默认「摆正」= **点选 / 手填的是源点**，目标点自动算（图像四角 / 源点相邻边长）；
       「整图映射」档才是老语义（源点缺省 = 图四角，目标点来自 `*_dst*`）。
  ② 「把"源点=图像四角"后面的选择框去除，并把文本改为"源点()："，下面的数值默认值为图像的尺寸……
     还需要为数值设置上限和下限值……当数值为负值时自动填充为下限值。参考节点窗口的ROI参数的数值方式的代码。」
     ⇒ 去掉 `*_src_auto` 勾选框、源点数值常显 = 默认角点；X ∈ [0,W-1]、Y ∈ [0,H-1]，负数变 0，静默夹紧。
  ③ 「其他按照建议即可。」⇒ 摆正档点选**自动按顺时针排序**、错误结果的日志真的写原因（不再是「执行成功」）。

本套覆盖（29 项）：声明结构 / 摆正算法 / 整图映射零回归 / 顺序无关 / 边界值 / 日志原因 / 窗口显隐 / 零回归。

跑法： python tests\dsh_t7_m1b2_check.py
"""
import math
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication, QDialog, QLabel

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
print("第 85 套：批次7 目标1-M1b 第 2 次修改（摆正 / 源点 UI / 边界值 / 日志原因）")
print("=" * 74)

import main as m
from core.flow_engine import LOG_ERROR_MARK, _result_error, _result_note
from core.NodeRegistry import get_spec
from ops.process import AffineOps as AO
from ops.process import PerspectiveOps as PO
from ui.PointSelectDialog import PointSelectDialog, clockwise_order

aff = get_spec("仿射变换")
per = get_spec("透视变换")

# 200×150 合成图（非方图：X 上限 199 / Y 上限 149 一眼能分开）
IMG = np.full((150, 200, 3), 60, np.uint8)
IMG[0:60, 0:60] = (0, 0, 255)

# 真图：二维码（四条边是斜的）—— "方向反了"就是在这张图上被用户看出来的
QR = cv2.imread(os.path.join(ROOT, "image", "noobcvqr.png"))
QR_H, QR_W = QR.shape[:2]
# 二维码四个角（左上 → 右上 → 右下 → 左下，用户实拍这张图上的像素坐标）
QR_CORNERS = [(95, 374), (507, 379), (622, 623), (2, 620)]
FULL_QR = (0, 0, QR_W, QR_H)
FULL = (0, 0, 200, 150)


def pset(base, points):
    """[(x, y)] → {"<base>1x": x, ...}"""
    out = {}
    for index, (px, py) in enumerate(points, start=1):
        out["%s%dx" % (base, index)] = int(px)
        out["%s%dy" % (base, index)] = int(py)
    return out


def pt(base, params, count):
    """从参数里取回点（缺的当 -1）"""
    return [(params.get("%s%dx" % (base, i), -1), params.get("%s%dy" % (base, i), -1))
            for i in range(1, count + 1)]


def max_diff(left, right):
    return int(np.abs(left.astype(int) - right.astype(int)).max())


def patch(img, x, y, size):
    part = img[y:y + size, x:x + size]
    return int(part.min()), int(part.max()), float(part.mean())


# ===================== 一、声明结构（4 项）=====================
print("\n--- 一、声明结构（4 项）---")
aff_pick = (aff.ui or {}).get("pick") or {}
per_pick = (per.ui or {}).get("pick") or {}
check("① ★ ui[\"pick\"] 改成 {count, src, dst}（仿射：3 组 / aff_src / aff_dst；老的 prefix 已删）",
      aff_pick.get("count") == 3 and aff_pick.get("src") == "aff_src"
      and aff_pick.get("dst") == "aff_dst" and "prefix" not in aff_pick, aff_pick)
check("② ★ ui[\"pick\"]（透视：4 组 / per_src / per_dst）",
      per_pick.get("count") == 4 and per_pick.get("src") == "per_src"
      and per_pick.get("dst") == "per_dst", per_pick)

aff_real = [s for s in aff.param_specs if s[2] != "label"]
aff_label = [s for s in aff.param_specs if s[2] == "label"]
aff_keys = [s[0] for s in aff_real]
# ★ M1b 第 3 次修改（v1.1.24）：段标题变 2 行（源点 / 目标点），文案也改了
check("③ ★ 仿射声明：22 个真参数 + 2 行只读 label；首项是 aff_mode（默认「自定义」= 老行为）",
      len(aff_real) == 22 and len(aff_label) == 2
      and aff_keys[0] == "aff_mode"
      and aff.param_specs[0][3].get("default") == "自定义"
      and "aff_src_auto" not in aff_keys
      and aff_label[0][0] == "aff_title_src"
      and aff_label[0][3].get("text") == "源点（需要仿射变换的目标的坐标点）："
      and aff_label[1][0] == "aff_title_dst"
      and aff_label[1][3].get("text") == "目标点（默认 = 图像四角）："
      # ★ 第 5 次修改：段标题跟随「变换类型」（自定义档才显示）；摆正/映射改为控"可编辑性"
      and aff_label[1][3].get("visible_when") == ("aff_mode", ["自定义"])
      and aff_label[1][3].get("enabled_when") == ("aff_dir", ["整图映射"]),
      (len(aff_real), len(aff_label), aff_keys[:4],
       [s[3].get("text") for s in aff_label]))

per_real = [s for s in per.param_specs if s[2] != "label"]
per_label = [s for s in per.param_specs if s[2] == "label"]
per_keys = [s[0] for s in per_real]
dst_rows = [s for s in per_real if "_dst" in s[0]]
check("④ ★ 透视声明：20 个真参数 + 2 行 label；per_src_auto 已删；"
      "目标点 8 行都带 visible_when=(per_dir, [整图映射])；默认角点用 W-1 / H-1",
      len(per_real) == 20 and len(per_label) == 2 and "per_src_auto" not in per_keys
      and per_label[0][3].get("text") == "源点（需要透视的目标的坐标点）："
      and per_label[1][3].get("text") == "目标点（默认 = 图像四角）："
      and len(dst_rows) == 8
      and all((s[3] or {}).get("visible_when") == ("per_dir", ["整图映射"]) for s in dst_rows)
      and PO.default_corners(200, 150) == [(0, 0), (199, 0), (199, 149), (0, 149)]
      and AO.default_corners(200, 150) == [(0, 0), (199, 0), (0, 149)],
      ([s[0] for s in dst_rows], PO.default_corners(200, 150), AO.default_corners(200, 150)))

# ===================== 二、摆正算法（8 项）=====================
print("\n--- 二、摆正算法（8 项）---")
out_default, res_default = per.run(None, IMG.copy(), FULL, {})
check("⑤ ★ 摆正默认（什么点都不填）⇒ 源点/目标点都是图像四角 ⇒ 恒等（逐像素差 ≤ 1）+ 不标红",
      out_default.shape == IMG.shape and max_diff(out_default, IMG) <= 1
      and _result_error(res_default) is False
      and "对应点都是默认值" in (_result_note(res_default) or ""),
      (out_default.shape, max_diff(out_default, IMG), res_default))

qr_src = pset("per_src", QR_CORNERS)
out_qr, res_qr = per.run(None, QR.copy(), FULL_QR, dict(qr_src))
# 四角方块（各 90×90）应当是**定位块**：既有很暗的模块、也有很亮的模块（相对比较，不钉 RGB）
corner_stats = [patch(out_qr, 5, 5, 90), patch(out_qr, QR_W - 95, 5, 90),
                patch(out_qr, 5, QR_H - 95, 90), patch(out_qr, QR_W - 95, QR_H - 95, 90)]
center_stat = patch(out_qr, QR_W // 2 - 45, QR_H // 2 - 45, 90)
check("⑥ ★ 摆正 + 源点 = 二维码四角 ⇒ 输出四角是二维码定位块（黑白模块都在）、"
      "中央不是边界填充色",
      all(lo <= 20 and hi >= 170 for (lo, hi, _mean) in corner_stats)
      and 30.0 < center_stat[2] < 220.0,
      (corner_stats, center_stat))

matrix_ref = cv2.getPerspectiveTransform(
    np.float32(QR_CORNERS),
    np.float32([(0, 0), (QR_W - 1, 0), (QR_W - 1, QR_H - 1), (0, QR_H - 1)]))
ref_qr = cv2.warpPerspective(QR, matrix_ref, (QR_W, QR_H))
check("⑦ ★ 摆正结果与「cv2 直接按同一组对应点算」的参考图逐像素一致（差 ≤ 1）",
      out_qr.shape == ref_qr.shape and max_diff(out_qr, ref_qr) <= 1,
      (out_qr.shape, max_diff(out_qr, ref_qr)))

wide = int(round(math.hypot(QR_CORNERS[1][0] - QR_CORNERS[0][0],
                            QR_CORNERS[1][1] - QR_CORNERS[0][1])))
high = int(round(math.hypot(QR_CORNERS[2][0] - QR_CORNERS[1][0],
                            QR_CORNERS[2][1] - QR_CORNERS[1][1])))
qr_small = dict(qr_src)
qr_small["per_keep_size"] = False
out_small, _ = per.run(None, QR.copy(), FULL_QR, qr_small)
check("⑧ ★ 摆正 + keep_size=False（透视 4 点）⇒ 输出尺寸 = 源点相邻两边实际边长（取整）",
      out_small.shape[:2] == (high, wide),
      (out_small.shape, (high, wide)))

a_src = [(95, 374), (507, 379), (2, 620)]
a_wide = int(round(math.hypot(a_src[1][0] - a_src[0][0], a_src[1][1] - a_src[0][1])))
a_high = int(round(math.hypot(a_src[2][0] - a_src[0][0], a_src[2][1] - a_src[0][1])))
a_params = pset("aff_src", a_src)
a_params["aff_keep_size"] = False
out_a, _ = AO.affine(QR.copy(), FULL_QR, a_params)
check("⑨ ★ 摆正 + keep_size=False（仿射 3 点）⇒ 尺寸 = 第1↔2 / 第1↔3 两条相邻边的长度",
      out_a.shape[:2] == (a_high, a_wide), (out_a.shape, (a_high, a_wide)))

noisy = dict(qr_src)
noisy.update(pset("per_dst", [(10, 10), (20, 20), (30, 30), (40, 40)]))
out_noisy, _ = per.run(None, QR.copy(), FULL_QR, noisy)
check("⑩ ★ 摆正档**忽略** `*_dst*`（塞一堆乱目标点，结果与不塞逐像素一致）",
      max_diff(out_noisy, out_qr) == 0, max_diff(out_noisy, out_qr))

map_dst = [(10, 10), (500, 20), (480, 400), (30, 380)]
map_params = {"per_dir": "整图映射"}
map_params.update(pset("per_dst", map_dst))
out_map, res_map = per.run(None, QR.copy(), FULL_QR, map_params)
src_corners = [(0, 0), (QR_W - 1, 0), (QR_W - 1, QR_H - 1), (0, QR_H - 1)]
ref_map = cv2.warpPerspective(
    QR, cv2.getPerspectiveTransform(np.float32(src_corners), np.float32(map_dst)),
    (QR_W, QR_H))
check("⑪ ★ 整图映射档零回归：源点缺省（= 图四角）+ per_dst ⇒ 与 cv2 按老语义算的参考图逐像素一致",
      out_map.shape == ref_map.shape and max_diff(out_map, ref_map) <= 1,
      (out_map.shape, max_diff(out_map, ref_map)))

shuffled = [QR_CORNERS[2], QR_CORNERS[0], QR_CORNERS[3], QR_CORNERS[1]]
ordered = clockwise_order(shuffled)
out_shuffled, _ = per.run(None, QR.copy(), FULL_QR, pset("per_src", ordered))
check("⑫ ★ 顺序无关：乱序点先过 clockwise_order 再喂算子 ⇒ 与顺时针输入逐像素一致",
      [tuple(p) for p in ordered] == [tuple(p) for p in QR_CORNERS]
      and max_diff(out_shuffled, out_qr) == 0,
      (ordered, max_diff(out_shuffled, out_qr)))

# ===================== 三、日志原因（4 项）=====================
print("\n--- 三、日志原因（4 项）---")
half = {"per_src1x": 95, "per_src1y": 374, "per_src2x": 507}
out_half, res_half = per.run(None, QR.copy(), FULL_QR, half)
check("⑬ ★ 源点半对缺失（X 有 / Y 缺）⇒ `__error__` + `__note__` 含「未填全」，图像原样透传",
      _result_error(res_half) and "未填全" in (_result_note(res_half) or "")
      and out_half.shape == QR.shape, res_half)

w = m.MainWindow()
ui = w.main_window
node_a = w.add_flow_node("仿射变换", QPointF(100, 100))
text_half = w._format_result_text(None, res_half, (0, 0, QR_W, QR_H, True, "矩形", ""), per)
check("⑭ ★ 日志**不再丢原因**：错误结果经 _format_result_text ≠「执行成功」，"
      "含「未填全」且带错误标记",
      text_half != "执行成功" and "未填全" in text_half
      and text_half.startswith(LOG_ERROR_MARK),
      text_half)

check("⑮ 恒等情形**不标红**：只有 `__note__`、没有 `__error__`；"
      "算子的 format_result 也把这句话当结果返回",
      _result_error(res_default) is False
      and (_result_note(res_default) or "").startswith("对应点都是默认值")
      and per.format_result(res_default) == _result_note(res_default)
      and aff.format_result(res_default) == _result_note(res_default),
      (res_default, per.format_result(res_default)))

deg = {"per_src1x": 0, "per_src1y": 0, "per_src2x": 50, "per_src2y": 50,
       "per_src3x": 100, "per_src3y": 100, "per_src4x": 0, "per_src4y": 149}
out_deg, res_deg = per.run(None, IMG.copy(), FULL, deg)
check("⑯ 退化（有三点共线）⇒ `__note__` 含「退化」+ `__error__`（节点标红但日志写原因）",
      _result_error(res_deg) and "退化" in (_result_note(res_deg) or ""), res_deg)

# ===================== 四、参数窗口（5 项）=====================
print("\n--- 四、参数窗口：源点常显 / 目标点按方向显隐（5 项）---")
w.main_window.show()
w.current_static_image = IMG.copy()          # 200×150 ⇒ X 上限 199 / Y 上限 149

import ui.LineParamsDialog as LPD

node_a.params.update({"aff_dir": "摆正"})
dlg_a = m.GenericProcessDialog(ui, node=node_a, main_window=w)
pages = [dlg_a.ui.tabWidget.tabText(i) for i in range(dlg_a.ui.tabWidget.count())]
if "运行参数" in pages:
    dlg_a.ui.tabWidget.setCurrentIndex(pages.index("运行参数"))
dlg_a.show()
app.processEvents()
ctrl = getattr(dlg_a, "param_controls", None) or {}
title_label = dlg_a.findChild(QLabel, "param_aff_title_src")
check("⑰ ★ 摆正档：段标题可见 + 源点数值可见 + 目标点数值**可见但灰掉不可编辑** + label 不进参数表",
      title_label is not None and title_label.isVisibleTo(dlg_a)
      and title_label.text() == "源点（需要仿射变换的目标的坐标点）："
      and "aff_title_src" not in ctrl
      and ctrl["aff_src1x"].isVisibleTo(dlg_a)
      and ctrl["aff_dst1x"].isVisibleTo(dlg_a)
      and ctrl["aff_dst1x"].isEnabled() is False,
      (None if title_label is None else title_label.text(),
       ctrl["aff_src1x"].isVisibleTo(dlg_a) if "aff_src1x" in ctrl else None,
       (ctrl["aff_dst1x"].isVisibleTo(dlg_a) if "aff_dst1x" in ctrl else None,
        ctrl["aff_dst1x"].isEnabled() if "aff_dst1x" in ctrl else None)))
ctrl["aff_dir"].setCurrentIndex(1)            # 切到「整图映射」
app.processEvents()
hint_map = dlg_a.pick_hint.text() if getattr(dlg_a, "pick_hint", None) else ""
# ★ 第 4 次修改（用户 2026.12.5）：「点选对应点」两档都写源点 ⇒ 提示行**不再随档位切换**
check("⑱ ★ 切到整图映射档 ⇒ 目标点数值行出现、提示行**仍是「源点：…」**（点选永远写源点）",
      ctrl["aff_dst1x"].isVisibleTo(dlg_a) and hint_map.startswith("源点："), hint_map)
ctrl["aff_dir"].setCurrentIndex(0)            # 切回「摆正」
app.processEvents()
hint_fix = dlg_a.pick_hint.text() if getattr(dlg_a, "pick_hint", None) else ""
check("⑲ 切回摆正档 ⇒ 目标点行仍显示但**灰掉**（摆正档目标点由算子自动算）、提示行仍是「源点：…」",
      ctrl["aff_dst1x"].isVisibleTo(dlg_a) and ctrl["aff_dst1x"].isEnabled() is False
      and hint_fix.startswith("源点"), hint_fix)


class _FakePick(object):
    points = []
    last = {}

    def __init__(self, img, count=3, node_name="", parent=None, sort_clockwise=False):
        self.count = count
        _FakePick.last = {"count": count, "sort_clockwise": sort_clockwise}

    def exec_(self):
        return QDialog.Accepted

    def get_points(self):
        return [tuple(p) for p in _FakePick.points][: self.count]


_saved_dialog = LPD.PointSelectDialog
_saved_frame = LPD._node_preview_frame
LPD.PointSelectDialog = _FakePick
LPD._node_preview_frame = lambda main_window, node: QR.copy()
try:
    # 摆正档：点选写**源点**、按顺时针排序开窗
    _FakePick.points = [(507, 379), (95, 374), (622, 623)]
    node_a.params.pop("aff_src1x", None)
    dlg_a.on_pick_points()
    app.processEvents()
    wrote_src = pt("aff_src", node_a.params, 3)
    wrote_dst = pt("aff_dst", node_a.params, 3)
    check("⑳ ★ 摆正档点选 ⇒ 写 aff_src（源点）且 sort_clockwise=True；不写 aff_dst",
          wrote_src == [(507, 379), (95, 374), (622, 623)]
          and all(x == -1 and y == -1 for x, y in wrote_dst)
          and _FakePick.last.get("sort_clockwise") is True,
          (wrote_src, wrote_dst, _FakePick.last))
    check("㉑ ★ 点选后「运行参数」页的数值框同步（源点 3 格 = 点选值）、提示行 N / N",
          ctrl["aff_src1x"].value() == 507 and ctrl["aff_src2x"].value() == 95
          and ctrl["aff_src3x"].value() == 622
          and "3 / 3" in (dlg_a.pick_hint.text() if getattr(dlg_a, "pick_hint", None) else ""),
          (ctrl["aff_src1x"].value(), dlg_a.pick_hint.text() if getattr(dlg_a, "pick_hint", None) else None))

    # ★ 第 4 次修改（用户 2026.12.5）：整图映射档点选**也写源点**（目标点只能手填）
    ctrl["aff_dir"].setCurrentIndex(1)
    app.processEvents()
    before_dst = pt("aff_dst", node_a.params, 3)
    _FakePick.points = [(10, 20), (30, 40), (50, 60)]
    dlg_a.on_pick_points()
    app.processEvents()
    wrote_src2 = pt("aff_src", node_a.params, 3)
    check("㉒ ★ 整图映射档点选 ⇒ **也写 aff_src（源点）**、不写 aff_dst、sort_clockwise=True",
          wrote_src2 == [(10, 20), (30, 40), (50, 60)]
          and pt("aff_dst", node_a.params, 3) == before_dst
          and _FakePick.last.get("sort_clockwise") is True,
          (wrote_src2, pt("aff_dst", node_a.params, 3), _FakePick.last))
finally:
    LPD.PointSelectDialog = _saved_dialog
    LPD._node_preview_frame = _saved_frame

# ===================== 五、边界值（3 项）=====================
print("\n--- 五、边界值：X/Y 上下限 + 负数变 0（3 项）---")
ctrl["aff_dir"].setCurrentIndex(0)
app.processEvents()
box_x = ctrl["aff_src1x"]
box_y = ctrl["aff_src1y"]
box_x.setValue(3000)
box_y.setValue(3000)
app.processEvents()
hi_ok = (box_x.value() == 199 and box_y.value() == 149
         and box_x.property("_soft_max") == 199 and box_y.property("_soft_max") == 149)
box_x.setValue(-50)
box_y.setValue(-50)
app.processEvents()
lo_ok = (box_x.value() == 0 and box_y.value() == 0
         and box_x.property("_soft_min") == 0 and box_y.property("_soft_min") == 0)
check("㉓ ★ 源点 X 填 3000 ⇒ 静默夹到 W-1(199)；Y 填 3000 ⇒ 夹到 H-1(149)（看 _soft_max，不看 minimum()）",
      hi_ok, (box_x.value(), box_y.value(), box_x.property("_soft_max"), box_y.property("_soft_max")))
check("㉔ ★ 源点填负数 ⇒ 静默变 0（下限；_soft_min = 0，没弹任何提示）",
      lo_ok, (box_x.value(), box_y.value(), box_x.property("_soft_min")))

ctrl["aff_dir"].setCurrentIndex(1)
app.processEvents()
dbox_x = ctrl["aff_dst1x"]
dbox_y = ctrl["aff_dst1y"]
dbox_x.setValue(9999)
dbox_y.setValue(-9)
app.processEvents()
check("㉕ ★ 目标点数值框同样有上下限（X 夹到 199、Y 负数变 0）",
      dbox_x.value() == 199 and dbox_y.value() == 0
      and dbox_x.property("_soft_max") == 199 and dbox_y.property("_soft_min") == 0,
      (dbox_x.value(), dbox_y.value(), dbox_x.property("_soft_max"),
       dbox_y.property("_soft_min")))

# ===================== 六、默认角点常显 + 保存不写死（2 项）=====================
print("\n--- 六、源点常显默认角点 / 保存时保持「自动」（2 项）---")
node_new = w.add_flow_node("仿射变换", QPointF(400, 100))
# 刚拖出来的节点：干干净净，没有 aff_dir / 没有点键
for key in [k for k in list(node_new.params) if k.startswith("aff_")]:
    node_new.params.pop(key, None)
dlg_new = m.GenericProcessDialog(ui, node=node_new, main_window=w)
pages_new = [dlg_new.ui.tabWidget.tabText(i) for i in range(dlg_new.ui.tabWidget.count())]
if "运行参数" in pages_new:
    dlg_new.ui.tabWidget.setCurrentIndex(pages_new.index("运行参数"))
dlg_new.show()
app.processEvents()
ctrl_new = getattr(dlg_new, "param_controls", None) or {}
filled = [ctrl_new["aff_src%dx" % i].value() if "aff_src%dx" % i in ctrl_new else None
          for i in (1, 2, 3)] + \
         [ctrl_new["aff_src%dy" % i].value() if "aff_src%dy" % i in ctrl_new else None
          for i in (1, 2, 3)]
check("㉖ ★ 新节点一开窗 ⇒ 源点数值**常显**默认角点（0,0 / W-1,0 / 0,H-1），不用勾任何框",
      filled == [0, 199, 0, 0, 0, 149], filled)
dlg_new._update_params()
leftover = {k: v for k, v in node_new.params.items() if "_src" in k or "_dst" in k}
check("㉗ ★ 值仍 = 默认角点 ⇒ 保存时**不写进参数**（保持「自动」，换图不会被旧尺寸写死）",
      leftover == {} and node_new.params.get("aff_dir") == "摆正", leftover)

# ===================== 七、点选窗口：顺时针排序（2 项）=====================
print("\n--- 七、点选窗口：顺时针自动排序（2 项）---")
dlg_pt = PointSelectDialog(QR.copy(), count=4, node_name="透视变换", sort_clockwise=True)
for px, py in [QR_CORNERS[3], QR_CORNERS[2], QR_CORNERS[1], QR_CORNERS[0]]:
    dlg_pt.view.add_point(px, py)
ordered_pts = dlg_pt.get_points()
check("㉘ ★ 乱序点进点选窗口（sort_clockwise=True）⇒ get_points() = 左上→右上→右下→左下",
      ordered_pts == [tuple(p) for p in QR_CORNERS], ordered_pts)
dlg_pt_keep = PointSelectDialog(QR.copy(), count=4, node_name="透视变换")
for px, py in [QR_CORNERS[3], QR_CORNERS[2]]:
    dlg_pt_keep.view.add_point(px, py)
tip_sorted = dlg_pt.tip.text()
tip_keep = dlg_pt_keep.tip.text()
# ★ 第 4 次修改：两档现在都传 sort_clockwise=True ⇒ 这条只测**点选窗口自身**的两种能力，
#   不再声称"整图映射档会传 False"。
check("㉙ ★ 点选窗口自身能力：sort_clockwise=True 时提示语写明「自动排序」、"
      "sort_clockwise=False 时保留点击顺序且不说自动排序",
      "自动排序" in tip_sorted
      and dlg_pt_keep.get_points() == [QR_CORNERS[3], QR_CORNERS[2]]
      and "自动排序" not in tip_keep, (tip_sorted, tip_keep))

# ===================== 八、零回归（3 项）=====================
print("\n--- 八、零回归（3 项）---")
shift = get_spec("图像平移")
out_shift, _ = shift.run(None, IMG.copy(), FULL, {"shift_dx": 20, "shift_dy": 0})
zoom = get_spec("图像缩放")
out_zoom, _ = zoom.run(None, IMG.copy(), FULL, {"zoom_scale": 2.0})
crop = get_spec("图像裁剪")
out_crop, _ = crop.run(None, IMG.copy(), (10, 10, 50, 40), {"roi_inherit": False})
check("㉚ ★ 老算子行为不变（平移 20 ⇒ 红块移到 (20,0) 起；缩放 2 倍 ⇒ 400×300；裁剪 ⇒ 50×40）",
      int(out_shift[10, 40][2]) > 200 and out_zoom.shape[:2] == (300, 400)
      and out_crop.shape[:2] == (40, 50),
      (out_shift[10, 40].tolist(), out_zoom.shape, out_crop.shape))

stale = {"roi_inherit": False, "roi_x": 10, "roi_y": 10, "roi_w": 20, "roi_h": 20}
node_a.params.update(stale)
roi_a = w._resolve_roi(node_a, IMG.shape, [], None)
node_t = w.add_flow_node("图像平移", QPointF(600, 100))
node_t.params.update({"roi_inherit": False, "roi_x": 0, "roi_y": 0, "roi_w": 100, "roi_h": 80})
roi_t = w._resolve_roi(node_t, IMG.shape, [], None)
check("㉛ ★ M1a 的 ui[\"roi\"] 行为不变（仿射 none ⇒ 整图；图像平移 full ⇒ 用它自己的框）",
      roi_a[:4] == (0, 0, 200, 150) and roi_t[:4] == (0, 0, 100, 80),
      (roi_a[:4], roi_t[:4]))

env = dict(os.environ)
env["QT_QPA_PLATFORM"] = "offscreen"
env["PYTHONIOENCODING"] = "utf-8"
_fontdir = r"C:\Windows\Fonts"
if os.path.isdir(_fontdir):
    env["QT_QPA_FONTDIR"] = _fontdir
_r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "dsh_t7_m1b_check.py")],
                    cwd=ROOT, env=env, capture_output=True, timeout=600)
_text = (_r.stdout or b"").decode("utf-8", "replace") + (_r.stderr or b"").decode("utf-8", "replace")
check("㉜ ★ 第 84 套（M1b 第 1 次修改那套）仍全绿（被新语义影响的断言已按新语义事实型更新）",
      _r.returncode == 0 and "FAIL 0" in _text,
      (_r.returncode, [ln for ln in _text.splitlines() if ln.startswith("FAIL")][:5]))

# ===================== 收尾清理（防 0xC0000409）=====================
try:
    for dlg in (dlg_a, dlg_new, dlg_pt, dlg_pt_keep):
        dlg.close()
    app.processEvents()
    from PySide2.QtGui import QIcon
    QIcon.setThemeName("")
except Exception:
    pass

print()
print("=" * 74)
print("第 85 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
