# -*- coding: utf-8 -*-
"""第 87 套：批次7 目标1-M1b 第 4 次修改 —— 「点选对应点」永远写**源点**。

用户 2026.12.5 原话：
  「现在的逻辑是选择"摆正"时，"点选对应点"是选择源点的。选择"整图映射"是，"点选对应点"是选择
    目标点的，但是选择源点的功能没了。现在把"选择"整图映射"是，"点选对应点"是选择目标点的"的
    功能去除，选择"整图映射"时，"点选对应点"按钮保存原本的选择源点的功能。」

覆盖（11 项）：
  ①~⑤ 两档点选**都写源点**、都按顺时针排序、都不动目标点
  ⑥ 提示行两档一致（都是「源点：…」，不再随档位切换）
  ⑦ 整图映射档**手填的目标点不会被 pop**（关键回归：别把 dst_auto 判断弄坏）
  ⑧ 摆正档目标点仍**自动**（保存时 pop）
  ⑨ 摆正效果与 cv2 参考逐像素差 0（零回归）
  ⑩ 死代码残留 0（`_pick_writes_src` / `_bind_pick_direction` / `_pick_dir_bound`）
  ⑪ 点选后数值框同步

跑法： python tests\dsh_t7_m1b4_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication, QDialog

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
print("第 87 套：M1b 第 4 次修改（点选对应点永远写源点）")
print("=" * 74)

import main as m                                    # noqa: E402
import ui.LineParamsDialog as LPD                   # noqa: E402
from core.NodeRegistry import get_spec              # noqa: E402

IMG = cv2.imdecode(np.fromfile(os.path.join(ROOT, "image", "noobcvqr.png"), np.uint8),
                   cv2.IMREAD_COLOR)
H, W = IMG.shape[:2]
QR = [(95, 374), (507, 379), (622, 623), (2, 620)]      # 二维码四角（顺时针）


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


def pt(base, params, count):
    out = []
    for index in range(1, count + 1):
        out.append((int(params.get("%s%dx" % (base, index), -1)),
                    int(params.get("%s%dy" % (base, index), -1))))
    return out


def make_dialog(direction, node_name="透视变换", prefix="per", count=4):
    w = m.MainWindow()
    w.current_static_image = IMG.copy()
    node = w.add_flow_node(node_name, QPointF(100, 100))
    node.params["%s_dir" % prefix] = direction
    dlg = m.GenericProcessDialog(w.main_window, node=node, main_window=w)
    dlg.resize(420, 700)
    dlg.show()
    app.processEvents()
    dlg.ui.tabWidget.setCurrentIndex(1)
    for _ in range(3):
        app.processEvents()
    combo = (getattr(dlg, "param_controls", None) or {}).get("%s_dir" % prefix)
    if combo is not None:
        combo.setCurrentText(direction)
        for _ in range(3):
            app.processEvents()
    return w, node, dlg


_saved_dialog = LPD.PointSelectDialog
_saved_frame = LPD._node_preview_frame
LPD.PointSelectDialog = _FakePick
LPD._node_preview_frame = lambda main_window, node: IMG.copy()
try:
    # ===================== 一、两档都写源点（5 项）=====================
    print("\n--- 一、两档点选都写源点、都顺时针（5 项）---")
    _FakePick.points = list(QR)

    w_fix, node_fix, dlg_fix = make_dialog("摆正")
    dlg_fix.on_pick_points()
    app.processEvents()
    src_fix = pt("per_src", node_fix.params, 4)
    dst_fix = pt("per_dst", node_fix.params, 4)
    check("① 摆正档点选 ⇒ 写 4 组源点", src_fix == [tuple(p) for p in QR], src_fix)
    check("② 摆正档点选 ⇒ sort_clockwise=True（顺时针自动排序）",
          _FakePick.last.get("sort_clockwise") is True, _FakePick.last)

    w_map, node_map, dlg_map = make_dialog("整图映射")
    before_dst = pt("per_dst", node_map.params, 4)
    dlg_map.on_pick_points()
    app.processEvents()
    src_map = pt("per_src", node_map.params, 4)
    check("③ ★ 整图映射档点选 ⇒ **也写源点**（4 组）", src_map == [tuple(p) for p in QR], src_map)
    check("④ ★ 整图映射档点选 ⇒ **不动目标点**（前后一致）",
          pt("per_dst", node_map.params, 4) == before_dst,
          (before_dst, pt("per_dst", node_map.params, 4)))
    check("⑤ ★ 整图映射档点选 ⇒ sort_clockwise 同样是 True",
          _FakePick.last.get("sort_clockwise") is True, _FakePick.last)

    # ===================== 二、提示行两档一致（1 项）=====================
    print("\n--- 二、提示行两档一致（1 项）---")
    hint_fix = dlg_fix.pick_hint.text() if getattr(dlg_fix, "pick_hint", None) else ""
    dlg_map.param_controls["per_dir"].setCurrentText("整图映射")
    for _ in range(3):
        app.processEvents()
    hint_map = dlg_map.pick_hint.text() if getattr(dlg_map, "pick_hint", None) else ""
    check("⑥ ★ 两档提示行都是「源点：…」且内容一致（不再随档位切换）",
          hint_fix.startswith("源点：") and hint_fix == hint_map, (hint_fix, hint_map))

    # ===================== 三、存写：目标点别被 pop（2 项）=====================
    print("\n--- 三、存写：映射档手填目标点保留 / 摆正档目标点仍自动（2 项）---")
    for index, (px, py) in enumerate([(10, 20), (30, 40), (50, 60), (70, 80)], start=1):
        for axis, value in (("x", px), ("y", py)):
            box = dlg_map.param_controls["per_dst%d%s" % (index, axis)]
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
    dlg_map._update_params()
    kept = sorted(k for k in node_map.params if k.startswith("per_dst"))
    check("⑦ ★ 整图映射档：手填的 4 组目标点**留在参数里**（没被 pop）",
          len(kept) == 8, kept)

    for index, (px, py) in enumerate([(10, 20), (30, 40), (50, 60), (70, 80)], start=1):
        for axis, value in (("x", px), ("y", py)):
            box = dlg_fix.param_controls["per_dst%d%s" % (index, axis)]
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
    dlg_fix._update_params()
    popped = sorted(k for k in node_fix.params if k.startswith("per_dst"))
    check("⑧ 摆正档：目标点仍**自动**（保存时一律 pop，参数里 0 个 dst 键）",
          popped == [], popped)

    # ===================== 四、算法零回归（1 项）=====================
    print("\n--- 四、摆正效果零回归（1 项）---")
    per = get_spec("透视变换")
    p_fix = {"per_src1x": QR[0][0], "per_src1y": QR[0][1],
             "per_src2x": QR[1][0], "per_src2y": QR[1][1],
             "per_src3x": QR[2][0], "per_src3y": QR[2][1],
             "per_src4x": QR[3][0], "per_src4y": QR[3][1]}
    out, _res = per.run(None, IMG.copy(), (0, 0, W, H), dict(p_fix))
    M = cv2.getPerspectiveTransform(np.float32(QR),
                                    np.float32([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]]))
    ref = cv2.warpPerspective(IMG, M, (W, H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    diff = int(np.abs(out.astype(int) - ref.astype(int)).max())
    check("⑨ 摆正输出与 cv2 参考逐像素差 0（零回归）", diff == 0, diff)

    # ===================== 五、死代码 + 数值框同步（2 项）=====================
    print("\n--- 五、死代码残留 / 数值框同步（2 项）---")
    src_text = open(os.path.join(ROOT, "ui", "LineParamsDialog.py"), encoding="utf-8").read()
    bad = [name for name in ("_pick_writes_src", "_bind_pick_direction", "_pick_dir_bound")
           if name in src_text.replace("`_pick_writes_src()`", "")]
    check("⑩ ★ 旧方法/旧标志残留 = 0（`_pick_writes_src` / `_bind_pick_direction` / `_pick_dir_bound`）",
          bad == [], bad)
    box_fix = dlg_fix.param_controls["per_src1x"]
    check("⑪ 点选后「运行参数」页源点数值框同步（第 1 点 X = %d）" % QR[0][0],
          box_fix.value() == QR[0][0], box_fix.value())
finally:
    LPD.PointSelectDialog = _saved_dialog
    LPD._node_preview_frame = _saved_frame

# ===================== 收尾清理（防 0xC0000409）=====================
try:
    for d in (dlg_fix, dlg_map):
        d.close()
    app.processEvents()
except Exception:
    pass

print()
print("=" * 74)
print("第 87 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
