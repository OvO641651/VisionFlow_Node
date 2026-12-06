# -*- coding: utf-8 -*-
"""第 95 套：多输入链切图不读缓存（防吞图）。

用户 2026.12.7：两源固定（1.png / 2.png）+ 图像运算，运行后点图库的 1.png / 2.png
    还是显示运行结果 ⇒ 原图被"吞"。
期望：执行后画布=结果；之后点图库**任何**一张（含输入那两张）都显示该图原图。

另含回归：单输入链（关跟随，固定源）执行后切回仍能看到结果 · 点别的图显示原图 ·
多输入链无视运行模式只跑一次 · 死代码 `chain_frame_is_input` 残留 0。
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = r"E:\opencv_python_3_8\PySide\VisionFlowNoed"
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)
import main as m                                        # noqa: E402
from widgets.gallery_icons import switch_set_checked     # noqa: E402

PASS, FAIL = [0], [0]


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  " + name)
    else:
        FAIL[0] += 1
        print("FAIL  " + name + "   <- %r" % (detail,))


TMP = os.path.join(PROJ, "temp", "_noeat_imgs")
os.makedirs(TMP, exist_ok=True)
PATHS = {}
for key, val in (("A", 40), ("B", 100), ("C", 160)):
    p = os.path.join(TMP, key + ".png")
    cv2.imwrite(p, np.full((64, 64, 3), val, np.uint8))
    PATHS[key] = p


def make_window(gallery=("A", "B", "C")):
    w = m.MainWindow()
    w._shown = []
    orig = w._display_image

    def traced(img, image_key=None):
        w._shown.append(round(float(np.mean(img)), 1))
        return orig(img, image_key)

    w._display_image = traced
    gw = w.gallery_widget
    # ★ 走真实导入路径（会登记 _frame_paths[id(frame)]=path，键才是路径而不是 id）
    for k in gallery:
        w.import_image_path(PATHS[k])
    switch_set_checked(gw.auto_switch_box, False)
    w.current_static_image = gw.items()[0][1]
    return w


def run_continuous(w, node, scope_all):
    w.gallery_widget.set_scope_all(bool(scope_all))
    w.on_node_selected(node)
    w._shown.clear()
    calls = [0]
    orig = w._execute_static

    def counted(*a, **kw):
        calls[0] += 1
        return orig(*a, **kw)

    w._execute_static = counted
    w.on_continuous_execute()
    t0 = time.time()
    while time.time() - t0 < 5 and w._batch_state is not None:
        app.processEvents()
        time.sleep(0.004)
    app.processEvents()
    return (w._shown[-1] if w._shown else None), calls[0]


def click_gallery(w, idx):
    """走**图库真实点击路径**（用图库条目里存的那份帧，别新造数组）。"""
    gw = w.gallery_widget
    gw.set_current_index(idx)
    item, frame, path = gw.items()[idx]
    gw.image_selected.emit(frame)
    gw.image_path_selected.emit(path)
    app.processEvents()
    return w._shown[-1] if w._shown else None


# ============ 一、多输入链：执行后点输入图 = 原图（本套核心） ============
print("\n--- 一、多输入链（两源固定 → 图像运算）---")
w = make_window()
s1 = w.add_flow_node("图片源", QPointF(40, 40))
s1.params["source_type"] = "图片"; s1.params["source_path"] = PATHS["A"]
s1.params["follow_gallery"] = False
s2 = w.add_flow_node("图片源", QPointF(320, 40))
s2.params["source_type"] = "图片"; s2.params["source_path"] = PATHS["B"]
s2.params["follow_gallery"] = False
mn = w.add_flow_node("图像运算", QPointF(180, 200))
mn.params["math_op"] = "图像加"
w.add_edge(s1, mn); w.add_edge(s2, mn)

last, calls = run_continuous(w, mn, False)
check("① 多输入链执行 ⇒ 画布 = 结果 140（40+100）", last == 140.0, last)
check("② 多输入链 + 运行选中 ⇒ 只执行 1 次", calls == 1, calls)

w._shown.clear()
v = click_gallery(w, 0)     # A
check("③ ★ 点 1.png(A=40) ⇒ 画布 = 原图 40（修前应红 = 140）", v == 40.0, v)
w._shown.clear()
v = click_gallery(w, 1)     # B
check("④ ★ 点 2.png(B=100) ⇒ 画布 = 原图 100（修前应红 = 140）", v == 100.0, v)
w._shown.clear()
v = click_gallery(w, 2)     # C
check("⑤ 点 3.png(C=160) ⇒ 画布 = 原图 160", v == 160.0, v)

last, calls = run_continuous(w, mn, True)
check("⑥ 多输入链 + 运行全部 ⇒ 仍只执行 1 次", calls == 1, calls)

# ============ 二、单输入链（关跟随，固定 A）零回归 ============
print("\n--- 二、单输入链（关跟随，固定 A）---")
w2 = make_window()
s = w2.add_flow_node("图片源", QPointF(40, 40))
s.params["source_type"] = "图片"; s.params["source_path"] = PATHS["A"]
s.params["follow_gallery"] = False
inv = w2.add_flow_node("取反", QPointF(40, 160))
w2.add_edge(s, inv)
last, calls = run_continuous(w2, inv, False)
check("⑦ 单输入链执行 ⇒ 画布 = 取反 215", last == 215.0, last)
w2._shown.clear()
v = click_gallery(w2, 0)    # A（是它的取图处）
check("⑧ 单输入链切回 A ⇒ 仍显示结果 215（零回归）", v == 215.0, v)
w2._shown.clear()
v = click_gallery(w2, 1)    # B（不是它的取图处）
check("⑨ 单输入链点 B ⇒ 显示 B 原图 100（不显示别人的结果）", v == 100.0, v)

# ============ 三、死代码残留 ============
print("\n--- 三、死代码残留 ---")
code = open(os.path.join(PROJ, "core", "flow_engine.py"), encoding="utf-8").read()
check("⑩ chain_frame_is_input 残留 0 处（含注释）", "chain_frame_is_input" not in code,
      code.count("chain_frame_is_input"))

print("\n第 95 套：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
sys.exit(0 if FAIL[0] == 0 else 1)
