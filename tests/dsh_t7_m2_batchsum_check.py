# -*- coding: utf-8 -*-
"""第 93 套：运行全部的「结果汇总」保护判据（批次7 目标1-M2 第 5 轮修复）。

修前预期：②③④ 红（没有汇总、没有失败原因）；①⑤⑥ 绿（回归保护）。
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
import main as m                                         # noqa: E402
from widgets.gallery_icons import switch_set_checked      # noqa: E402

PASS, FAIL = [0], [0]
COL_RESULT = 4          # 结果数据列（第 3 列「图像源」被 setColumnHidden 隐藏）
TMP = os.path.join(PROJ, "temp", "_batchsum")


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  " + name)
    else:
        FAIL[0] += 1
        print("FAIL  " + name + "   <- %r" % (detail,))


def make_img(name, size, val):
    os.makedirs(TMP, exist_ok=True)
    p = os.path.join(TMP, name)
    cv2.imwrite(p, np.full((size, size, 3), val, np.uint8))
    return p


def pump(w, seconds=8.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.004)
        if w._batch_state is None:
            break
    app.processEvents()


def log_rows(w):
    tbl = w.execution_log
    rows = []
    for r in range(tbl.rowCount()):
        cells = []
        for c in range(tbl.columnCount()):
            it = tbl.item(r, c)
            cells.append(it.text() if it is not None else "")
        rows.append(cells)
    return rows


def run_batch(gallery_sizes, fixed_size=256, follow_second=True):
    """建 2 源 + 图像运算，跑「运行全部」，返回 (日志行, 结尾提示列表)。"""
    w = m.MainWindow()
    a = make_img("fix_a_%d.png" % fixed_size, fixed_size, 40)
    b = make_img("fix_b_%d.png" % fixed_size, fixed_size, 60)
    gw = w.gallery_widget
    for i, (sz, val) in enumerate(gallery_sizes):
        p = make_img("gal_%d_%d.png" % (i, sz), sz, 30 + i * 10)
        gw.add_image(cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR), p)
    gw.set_scope_all(True)
    switch_set_checked(gw.auto_switch_box, False)

    n1 = w.add_flow_node("图片源", QPointF(40, 40))
    n1.params["source_type"] = "图片"
    n1.params["source_path"] = a
    n1.params["follow_gallery"] = False          # 固定尺寸，不跟随
    n2 = w.add_flow_node("图片源", QPointF(300, 40))
    n2.params["source_type"] = "图片"
    n2.params["source_path"] = b
    n2.params["follow_gallery"] = follow_second
    math_node = w.add_flow_node("图像运算", QPointF(160, 180))
    w.add_edge(n1, math_node)
    w.add_edge(n2, math_node)

    w.current_static_image = cv2.imdecode(np.fromfile(a, np.uint8), cv2.IMREAD_COLOR)
    w.on_node_selected(math_node)
    # ★ M2 第 6 轮（2026.12.6）：按钮对「多输入链」已不批量（见第 94 套 ⑥）
    #   ⇒ 本套直接调批量入口，验的仍是"批量汇总机制"本身（单输入链走按钮时用的就是它）。
    w.run_all_images("continuous")
    pump(w)
    rows = log_rows(w)
    hints = [r for r in rows if r[2] == "提示"]
    return rows, hints


# ===================== ① 失败 2 张 ⇒ 结尾要报成功/失败数字 =====================
rows, hints = run_batch([(256, 111), (128, 112), (256, 113), (128, 114)])
end = [h[COL_RESULT] for h in hints if "运行全部结束" in h[COL_RESULT]]
check("① 4 张（2 成功 2 失败）⇒ 结尾提示含「成功 2」和「失败 2」",
      bool(end) and "成功 2" in end[-1] and "失败 2" in end[-1], end)

# ===================== ② 失败主要原因：只汇总一次 =====================
reason = [h[COL_RESULT] for h in hints if "失败主要原因" in h[COL_RESULT]]
check("② 有且只有 1 行「失败主要原因：…两路输入尺寸不一致…」",
      len(reason) == 1 and "两路输入尺寸不一致" in reason[0], reason)

# ===================== ③ 逐张错误行不重复膨胀 =====================
err_rows = [r for r in rows if "两路输入尺寸不一致" in r[COL_RESULT]]
check("③ 逐张错误行 = 失败张数（2 行），汇总行只 1 行 ⇒ 短语共 3 处（不再逐张各来一行汇总）",
      len(err_rows) == 3, [r[COL_RESULT][:24] for r in err_rows])

# ===================== ④ 全部成功 ⇒ 原文案不变 =====================
rows2, hints2 = run_batch([(256, 21), (256, 22), (256, 23), (256, 24)])
end2 = [h[COL_RESULT] for h in hints2 if "运行全部结束" in h[COL_RESULT]]
check("④ 全部成功 ⇒ 结尾仍是「运行全部结束：共执行 4/4 张」（原文案，回归）",
      end2 == ["运行全部结束：共执行 4/4 张"], end2)
check("④b 全部成功 ⇒ 没有「失败主要原因」行",
      not any("失败主要原因" in h[COL_RESULT] for h in hints2),
      [h[COL_RESULT] for h in hints2])

# ===================== ⑤ 单张失败不中断：4 张都跑了 =====================
ran = [r for r in rows if r[2] in ("图片源", "图像运算")]
check("⑤ 有失败也继续跑：4 张都执行了（执行类日志行 ≥ 4）", len(ran) >= 4, len(ran))

# ===================== ⑥ 用户停止 ⇒ 原文案不变 =====================
w = m.MainWindow()
rows3, hints3 = None, None
try:
    gw = w.gallery_widget
    p = make_img("stop_one.png", 256, 50)
    gw.add_image(cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR), p)
    gw.set_scope_all(True)
    switch_set_checked(gw.auto_switch_box, False)
    n1 = w.add_flow_node("图片源", QPointF(40, 40))
    n1.params["source_type"] = "图片"
    n1.params["source_path"] = p
    rev = w.add_flow_node("取反", QPointF(40, 160))
    w.add_edge(n1, rev)
    w.current_static_image = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
    w.on_node_selected(rev)
    w.on_continuous_execute()
    w.stop_batch()                     # 立刻按"停止"
    pump(w)
    rows3 = log_rows(w)
    hints3 = [r[COL_RESULT] for r in rows3 if r[2] == "提示"]
except Exception as exc:
    hints3 = ["EXC:%r" % (exc,)]
check("⑥ 用户停止 ⇒ 提示仍是「用户停止，批量执行中断」（原文案）",
      any("用户停止，批量执行中断" in h for h in (hints3 or [])), hints3)

print("\n总计：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
sys.exit(0 if FAIL[0] == 0 else 1)
