# -*- coding: utf-8 -*-
"""批次7 目标1-M2 第 6 轮 —— 执行语义通用化判据（第 94 套）。

测的都是"用户看得见的行为"：
  场景3 一条链 + 孤立节点：运行全部 ⇒ 图库每张都跑该链
  场景4 多输入链：① 出错不刷画布/不覆盖缓存　② 结果只归属"输入的那几张图"（不吞图）
  场景5 多输入链无视运行模式（只跑 1 次）；普通链遵守
  场景1/2 回归：单源批量的"点别图看到该图结果"、两条链各自的批量
  通用：按 max_inputs 判（3 输入也认）
★ 测试图只写 temp\\。
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

import main as m                                          # noqa: E402
from widgets.gallery_icons import switch_set_checked       # noqa: E402
from core import flow_engine                               # noqa: E402
from core.NodeRegistry import NODE_SPECS                   # noqa: E402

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


def solid(name, value, w=160, h=120):
    path = os.path.join(TMP, "_sem6_" + name + ".png")
    img = np.full((h, w, 3), value, np.uint8)
    cv2.imwrite(path, img)
    return path, img


PA, IA = solid("a40", 40)
PB, IB = solid("b100", 100)
PC, IC = solid("c160", 160)
PD, ID = solid("d60", 60, 200, 140)      # 与 A 尺寸不同（给"出错"用）
ADD_AB = 140                              # 图像加：40 + 100（饱和）

GALLERY = [(PA, IA), (PB, IB), (PC, IC)]


def pump(seconds=0.4):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.003)


def pump_batch(w, seconds=10.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.003)
        if w._batch_state is None and time.time() - t0 > 0.2:
            break
    pump(0.3)


class Traced(object):
    def __init__(self, w):
        self.disp = []
        orig = w._display_image

        def traced(img, image_key=None):
            self.disp.append(round(float(np.mean(img)), 1))
            return orig(img, image_key)

        w._display_image = traced
        self.exec_calls = 0
        ex = w._execute_static

        def traced_exec(frame, mode, node=None, **kw):
            self.exec_calls += 1
            return ex(frame, mode, node, **kw)

        w._execute_static = traced_exec


def new_window(gallery=GALLERY, show_gallery=True):
    w = m.MainWindow()
    tr = Traced(w)
    gw = w.gallery_widget
    if show_gallery:
        for path, img in gallery:
            gw.add_image(img.copy(), path)
        gw.set_scope_all(True)
        switch_set_checked(gw.auto_switch_box, False)
        for item, frame, path in gw.items():
            if path:
                w._frame_paths[id(frame)] = path
        w.current_static_image = gw.items()[0][1]
    return w, tr, gw


def click(w, tr, index):
    """按真实图库点击的顺序：先同步图片源路径，再换画布。"""
    items = w.gallery_widget.items()
    _item, frame, path = items[index]
    if path:
        w._sync_source_nodes_to_path(path)
    tr.disp = []
    w._show_static_image(frame)
    pump(0.15)
    return tr.disp[-1] if tr.disp else None


def src(w, path, xy):
    n = w.add_flow_node("图片源", QPointF(*xy))
    n.params["source_type"] = "图片"
    n.params["source_path"] = path
    return n


# ================================================================ 场景3
print("\n--- 场景3：一条链 + 孤立节点（运行全部应逐张跑该链）---")
w, tr, gw = new_window()
s1 = src(w, PA, (40, 40))
inv = w.add_flow_node("取反", QPointF(40, 160))
w.add_edge(s1, inv)
src(w, PB, (360, 40))                       # 孤立源：不连线
w.on_node_selected(inv)
tr.exec_calls = 0
w.on_continuous_execute()
pump_batch(w)
check("① 选中链内节点 + 运行全部 ⇒ 执行 3 次（不是 1 次）", tr.exec_calls == 3, tr.exec_calls)
got = []
ok = True
for i in range(3):
    g = click(w, tr, i)
    want = round(255.0 - float(GALLERY[i][1].mean()), 1)
    got.append((want, g))
    if g != want:
        ok = False
check("② 逐张点回 ⇒ 每张显示的都是「它自己的取反结果」（不是原图）", ok, got)
w.main_window.close()

# ================================================================ 场景4-(2) 不吞图
print("\n--- 场景4-(2)：多输入链的结果只归属「输入的那几张图」 ---")
w, tr, gw = new_window()
s1 = src(w, PA, (40, 40)); s1.params["follow_gallery"] = False
s2 = src(w, PB, (360, 40)); s2.params["follow_gallery"] = False
mn = w.add_flow_node("图像运算", QPointF(200, 220))
mn.params["math_op"] = "图像加"
w.add_edge(s1, mn); w.add_edge(s2, mn)
w.on_node_selected(mn)
click(w, tr, 2)                              # 画布 = 图3（160）
tr.disp = []
tr.exec_calls = 0
w.on_continuous_execute()
pump(0.4)
check("③ 点图3 再连续执行 ⇒ 画布 = 两路输入的和(140)", tr.disp and tr.disp[-1] == ADD_AB, tr.disp[-3:])
check("④ ★ 再点图3 ⇒ 显示图3 自己(160)，不被结果吞掉", click(w, tr, 2) == 160.0, click(w, tr, 2))
# ★ M2 第 7 轮（2026.12.7 用户实测）：多输入链的结果**不归属图库任何一张图** ⇒
#   点图1（即便它是输入之一）也显示它自己的原图，不再读运行结果。
check("⑤ 点图1（是输入之一）⇒ 显示图1 原图(40)（多输入链结果不归属图库图）",
      click(w, tr, 0) == 40.0, click(w, tr, 0))
check("⑥ 运行全部不应把这条多输入链展开成 3 次（多输入链只跑 1 次）",
      tr.exec_calls == 1, tr.exec_calls)
w.main_window.close()

# ================================================================ 场景4-(1) 出错不刷画布
print("\n--- 场景4-(1)：出错不刷画布、不覆盖旧缓存 ---")
w, tr, gw = new_window(gallery=[(PA, IA), (PD, ID), (PC, IC)])
w.gallery_widget.set_scope_all(False)        # ★ 用「运行选中」制造"单次执行 + 出错"场景
s1 = src(w, PA, (40, 40)); s1.params["follow_gallery"] = False
s2 = src(w, PD, (360, 40)); s2.params["follow_gallery"] = False
mn = w.add_flow_node("图像运算", QPointF(200, 220))
mn.params["math_op"] = "图像加"
w.add_edge(s1, mn); w.add_edge(s2, mn)
w.on_node_selected(mn)
before = click(w, tr, 2)                      # 画布 = 图3（160）
tr.disp = []
w.on_continuous_execute()
pump(0.4)
check("⑦ ★ 执行出错 ⇒ 画布【完全不被刷新】（显示调用 0 次；以前会被刷成源1的 40）",
      before == 160.0 and tr.disp == [], (before, tr.disp))
check("⑧ 出错后节点标红", mn.state() == "error", mn.state())
rows = w.execution_log.rowCount() if w.execution_log is not None else 0
texts = []
for r in range(rows):
    it = w.execution_log.item(r, 4)
    if it is not None:
        texts.append(it.text())
check("⑨ 日志写明原因（含「尺寸不一致」）", any("尺寸不一致" in t for t in texts), texts[-2:])
check("⑩ 点回图3 ⇒ 仍是 160（出错没有覆盖它的结果）", click(w, tr, 2) == 160.0, click(w, tr, 2))
w.main_window.close()

# ================================================================ 场景5 与 回归
print("\n--- 场景5 / 场景1 / 场景2 回归 ---")
w, tr, gw = new_window()
s1 = src(w, PA, (40, 40))
inv = w.add_flow_node("取反", QPointF(40, 160)); w.add_edge(s1, inv)
w.on_node_selected(inv)
tr.exec_calls = 0
w.on_continuous_execute(); pump_batch(w)
check("⑪ 单源链 + 运行全部 ⇒ 3 次（零回归）", tr.exec_calls == 3, tr.exec_calls)
check("⑫ ★ 单源链 + 运行全部 ⇒ 点第 2 张显示它的结果(45)",
      click(w, tr, 1) == round(255.0 - float(GALLERY[1][1].mean()), 1), click(w, tr, 1))
check("⑬ 点回第 1 张 ⇒ 仍是结果(215)", click(w, tr, 0) == 215.0, click(w, tr, 0))
w.main_window.close()

w, tr, gw = new_window()
s1 = src(w, PA, (40, 40))
i1 = w.add_flow_node("取反", QPointF(40, 160)); w.add_edge(s1, i1)
s2 = src(w, PB, (360, 40))
b1 = w.add_flow_node("二值化", QPointF(360, 160)); w.add_edge(s2, b1)
w.on_node_selected(b1)
tr.exec_calls = 0
w.on_continuous_execute(); pump_batch(w)
check("⑭ 两条链 + 运行全部 + 选链2处理节点 ⇒ 3 次（零回归）", tr.exec_calls == 3, tr.exec_calls)
w.main_window.close()

# ================================================================ 通用：3 输入
print("\n--- 通用：按 max_inputs 判（不认节点名）---")
has_fn = hasattr(flow_engine, "chain_has_multi_input")
check("⑮ 存在通用判定函数 chain_has_multi_input", has_fn, has_fn)
ok3 = False
if has_fn:
    w, tr, gw = new_window(show_gallery=False)
    s1 = src(w, PA, (40, 40))
    inv = w.add_flow_node("取反", QPointF(40, 160)); w.add_edge(s1, inv)
    real = flow_engine.get_spec
    try:
        def fake(name):
            sp = real(name)
            if name == "取反" and sp is not None:
                class _S(object):
                    max_inputs = 3
                return _S()
            return sp
        flow_engine.get_spec = fake
        ok3 = bool(flow_engine.chain_has_multi_input(w, inv))
    finally:
        flow_engine.get_spec = real
    w.main_window.close()
check("⑯ ★ 3 输入（max_inputs=3）也判成「多输入链」（不写死 2）", ok3, ok3)

# ---------------- 帮助文本：三个按钮 / 两路跟随 的语义必须写清（M2 第 8 轮补） ----------------
from core.help_texts import HELP as _HELP
_src_help = _HELP.get("图片源", "")
check("⑰ ★ 图片源帮助写明「跟随不决定跑几张」+ 运行选中/运行全部的区别",
      ("不决定跑几张" in _src_help and "运行选中" in _src_help
       and "运行全部" in _src_help and "跑 N 遍" in _src_help), _src_help[:80])
_math_help = _HELP.get("图像运算", "")
check("⑱ ★ 图像运算帮助写明「两源都跟随 ⇒ 两路同步成同一张」",
      ("同步成同一张" in _math_help and "都取消" in _math_help), _math_help[:80])

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
