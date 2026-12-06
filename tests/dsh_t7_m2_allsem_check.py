# -*- coding: utf-8 -*-
"""批次7 目标1-M2 第 4 轮修复 —— **用户语义保护判据**（第 92 套）。

这 12 条测的是"用户看得见的行为"，不是实现细节：
  · 「运行全部」必须逐张跑（图库 N 张 ⇒ 执行 N 次），**多源页面也不例外**；
  · 批量跑完 / 切图后，画布必须显示**该图的结果**（不是原图、不是别人的结果）；
  · 选中「没有连线」的节点 ⇒ 只执行它自己；
  · 缓存键读写同口径（单源 / 多源都成立）。
★ 传进临时图的路径在 `temp\\` 下（不许往 image\\ 里写测试图）。
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = dirpath = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

import main as m                                        # noqa: E402
from widgets.gallery_icons import switch_set_checked     # noqa: E402
from core import flow_engine                             # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)

PASS, FAIL = 0, 0
FAILED = []


def check(name, ok, detail=None):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("PASS  " + name)
    else:
        FAIL += 1
        FAILED.append(name)
        print("FAIL  " + name + ("   <- %r" % (detail,) if detail is not None else ""))


TMP = os.path.join(PROJ, "temp")
os.makedirs(TMP, exist_ok=True)


def solid_image(value, name):
    path = os.path.join(TMP, "_sem_" + name + ".png")
    img = np.full((120, 160, 3), value, np.uint8)
    cv2.imwrite(path, img)
    return path, img


PA, IA = solid_image(40, "a40")
PB, IB = solid_image(210, "b210")
PC, IC = solid_image(120, "c120")
GALLERY = [(PA, IA), (PB, IB), (PC, IC)]


def pump(seconds=6.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.003)


def pump_batch(w, seconds=8.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.003)
        if w._batch_state is None:
            break
    pump(0.3)


class Traced(object):
    """记 _display_image 的调用（只关心"画布最后画的是哪张"）。"""

    def __init__(self, w):
        self.disp = []
        self.calls = 0
        orig = w._display_image

        def traced(img, image_key=None):
            self.disp.append(round(float(np.mean(img)), 1))
            return orig(img, image_key)

        w._display_image = traced
        self.exec_orig = w._execute_static
        self.exec_calls = 0

        def traced_exec(frame, mode, node=None, **kw):
            self.exec_calls += 1
            return self.exec_orig(frame, mode, node, **kw)

        w._execute_static = traced_exec


def make_window(two_sources, isolated_source=True, with_gallery=True, scope_all=True):
    """two_sources: 建两条源；isolated_source: 其中一个源不连线。"""
    w = m.MainWindow()
    tr = Traced(w)
    gw = w.gallery_widget
    if with_gallery:
        for path, img in GALLERY:
            gw.add_image(img.copy(), path)
        gw.set_scope_all(bool(scope_all))
        switch_set_checked(gw.auto_switch_box, False)
        # ★ 把图库里那些帧的"路径标识"登记好（真实流程里由导入/点图库完成）
        for item, frame, path in gw.items():
            if path:
                w._frame_paths[id(frame)] = path
        w.current_static_image = gw.items()[0][1]     # 真实场景：当前图就是图库第 1 张
    else:
        w.current_static_image = IA.copy()

    n1 = w.add_flow_node("图片源", QPointF(40, 40))
    n1.params["source_type"] = "图片"
    n1.params["source_path"] = PA if two_sources else PC
    inv = w.add_flow_node("取反", QPointF(40, 160))
    w.add_edge(n1, inv)
    nodes = {"源(连线)": n1, "取反": inv, "孤立源": None, "孤立取反": None}
    if two_sources and isolated_source:
        n2 = w.add_flow_node("图片源", QPointF(300, 40))
        n2.params["source_type"] = "图片"
        n2.params["source_path"] = PB
        iso = w.add_flow_node("取反", QPointF(300, 160))
        nodes["孤立源"] = n2
        nodes["孤立取反"] = iso
    return w, tr, nodes


# ---------------------------------------------------------------- 1、2：运行全部必须逐张
print("--- 运行全部的范围（2 条）---")
w, tr, n = make_window(two_sources=False)
w.on_node_selected(n["取反"])
w.on_continuous_execute(); pump_batch(w)
check("① 单源 + 运行全部 + 图库 3 张 ⇒ 执行 3 次", tr.exec_calls == 3, tr.exec_calls)
w.main_window.close()

w, tr, n = make_window(two_sources=True)
w.on_node_selected(n["取反"])
w.on_continuous_execute(); pump_batch(w)
check("② ★ 多源 + 运行全部 + 图库 3 张 ⇒ 仍执行 3 次（防「多源退化」）",
      tr.exec_calls == 3, tr.exec_calls)

# ---------------------------------------------------------------- 3、4：画布显示结果
print("\n--- 批量收尾与切图的画面（2 条）---")
# 上一条窗口里：图库第 1 张 = a40(40)，流程 = 取反 ⇒ 结果应 = 215
check("③ ★ 批量跑完 ⇒ 画布 = 当前那张的【结果】(215)，不是原图(40)",
      bool(tr.disp) and tr.disp[-1] == 215.0, tr.disp[-3:])

tr.disp = []
w._show_static_image(w.gallery_widget.items()[1][1])   # 点第 2 张（210）⇒ 结果 45
pump(0.2)
check("④ ★ 点第 2 张 ⇒ 显示它的结果(45)", tr.disp and tr.disp[-1] == 45.0, tr.disp)
tr.disp = []
w._show_static_image(w.gallery_widget.items()[0][1])   # 点回第 1 张 ⇒ 仍应是 215
pump(0.2)
check("⑤ ★ 点回第 1 张 ⇒ 仍是结果(215)，不回退成原图", tr.disp and tr.disp[-1] == 215.0, tr.disp)
w.main_window.close()

# ---------------------------------------------------------------- 5：孤立源 + 运行全部
print("\n--- 孤立源 + 运行全部（1 条）---")
w, tr, n = make_window(two_sources=True, isolated_source=True)
w.on_node_selected(n["孤立源"])
w.on_continuous_execute(); pump_batch(w)
check("⑥ 选中孤立源 + 运行全部 ⇒ 逐张执行 3 次", tr.exec_calls == 3, tr.exec_calls)
ok = True
detail = []
for path, img in GALLERY:
    tr.disp = []
    w._show_static_image(img.copy())
    pump(0.15)
    got = tr.disp[-1] if tr.disp else None
    want = round(float(img.mean()), 1)
    detail.append((want, got))
    if got != want:
        ok = False
check("⑦ ★ 孤立源 + 运行全部 ⇒ 每张都变回它自己的【原图】", ok, detail)
hit_ok, hit_detail = True, []
for item, frame, path in w.gallery_widget.items():
    key = flow_engine.pipeline_input_key(w, frame)
    if w._result_cache_key(key, "continuous") not in w.result_cache:
        hit_ok = False
        hit_detail.append(path)
check("⑦b 三张图的结果都**真的进了缓存**（不是靠读不到才显示原图）", hit_ok, hit_detail)
w.main_window.close()

# ---------------------------------------------------------------- 6、7：孤立节点只执行自己
print("\n--- 孤立节点与截断（2 条）---")
w, tr, n = make_window(two_sources=True, isolated_source=True, scope_all=False)
w.on_node_selected(n["孤立取反"])
rows_before = w.execution_log.rowCount() if w.execution_log is not None else 0
tr.exec_calls = 0
w.on_continuous_execute(); pump_batch(w)
rows = w.execution_log.rowCount() if w.execution_log is not None else 0
mods8 = []
texts8 = []
if w.execution_log is not None:
    for r in range(rows_before, w.execution_log.rowCount()):
        it = w.execution_log.item(r, 2)
        col = w.execution_log.item(r, 4)      # ★ 结果数据在第 5 列（第 4 列「图像源」被隐藏）
        mods8.append(it.text() if it is not None else "")
        texts8.append(col.text() if col is not None else "")
mods8_exec = [x for x in mods8 if x and x != "提示"]
check("⑧ ★ 选中孤立处理节点 + 连续执行 ⇒ 只执行它自己（执行模块只有它 + 一行说明）",
      mods8_exec == ["取反"] and any("只执行它自己" in s for s in texts8),
      (mods8_exec, [s for s in texts8 if "只执行" in s]))
check("⑨ 同轮：右链【取反】不被执行、保持 idle",
      n["取反"].state() == "idle", n["取反"].state())
w.main_window.close()

w, tr, n = make_window(two_sources=False, scope_all=False)
w.on_node_selected(n["取反"])
w.on_continuous_execute(); pump_batch(w)
mods = []
if w.execution_log is not None:
    for r in range(w.execution_log.rowCount()):
        it = w.execution_log.item(r, 2)
        mods.append(it.text() if it is not None else "")
mods = [x for x in mods if x and x != "提示"]
check("⑩ 选中末端 + 连续执行 ⇒ 只跑该链（执行模块 = 图片源 + 取反）",
      mods == ["图片源", "取反"], mods)

# ---------------------------------------------------------------- 8、9：键口径
print("\n--- 缓存键口径（3 条）---")
w2, tr2, n2 = make_window(two_sources=False, with_gallery=False)
w2._frame_paths[id(IC)] = PC
k_write = flow_engine.pipeline_input_key(w2, IC)
k_read = w2._image_key_of(IC)
check("⑪ 单源 ⇒ 写键 == 读键", k_write == k_read, (k_write, k_read))
w2.main_window.close()

w3, tr3, n3 = make_window(two_sources=True, with_gallery=False)
w3._frame_paths[id(IA)] = PA
k_write3 = flow_engine.pipeline_input_key(w3, IA)
k_read3 = w3._image_key_of(IA)
check("⑫ ★ 多源（都跟随）⇒ 写键 == 读键", k_write3 == k_read3, (k_write3, k_read3))
# 全关跟随 ⇒ 键应含两路路径（依赖输入）
n3["源(连线)"].params["follow_gallery"] = False
n3["孤立源"].params["follow_gallery"] = False
k_nofollow = flow_engine.pipeline_input_key(w3, IA)
check("⑬ 全关跟随 ⇒ 键 = 两路路径拼接（结果依赖输入）",
      isinstance(k_nofollow, str) and "|" in k_nofollow, k_nofollow)
w3.main_window.close()

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
