# -*- coding: utf-8 -*-
"""批次7 目标3-M1 修复第 2 阶段：**卡尺重设计 + 主画布可编辑**（第 107 套）。

用户原话（记录 §8.3）：「VM中的卡尺是这样的吗？就一个矩形框？……**VM 卡尺最重要的可编辑功能去哪里了？**」

覆盖：
  · 卡尺几何：主线（任意角度）/ 等分条数 / 扫描长度 / 正负法向 / 退化
  · 算法（VM 7 步的可用子集）：一维投影 + 一维差分 + 峰谷极性 + 阈值 + **抛物线亚像素**
    + 边缘对配对 + 最大结果数
  · 主画布编辑：拖端点 / 拖线身 / 拖动中不写 params / 松手写一次 / 夹紧 / 下游结果随之变化
  · 非编辑模式零回归（参数窗口复用的 ImageGraphicsView 完全不受影响）
  · 参数表与 100%/125% 两档布局
★ 测试图全部内存造，不落盘、不碰 image\\。
★ 圆卡尺 / 圆弧 / 扇环**本版不支持**（随 M3 圆查找）——本套不假 pass。
"""
import json
import math
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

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


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def img_from(gray):
    return np.dstack([gray, gray, gray])


import main as m                                                     # noqa: E402
from core.caliper_geometry import (caliper_params, default_line,     # noqa: E402
                                   legacy_calipers, line_calipers)
from ops.locate.VertexFindOps import vertex_find, VERTEX_FIND_SPECS  # noqa: E402
from core.NodeRegistry import get_spec                               # noqa: E402
from core import help_texts                                          # noqa: E402

# ---- 合成图 ----
VERT = img_from(np.where(np.arange(120)[None, :] >= 50, 255, 0).astype(np.uint8).repeat(80, 0))
PAIR = img_from(np.where((np.arange(120)[None, :] >= 40) & (np.arange(120)[None, :] < 60),
                         255, 0).astype(np.uint8).repeat(80, 0))
FLAT = img_from(np.full((80, 120), 128, np.uint8))


def run_vf(img, roi=(0, 0, 120, 80), **kw):
    p = {"vf_filter": 1, "vf_thresh": 75, "vf_polarity": "从黑到白",
         "vf_cal_x1": -1, "vf_cal_y1": -1, "vf_cal_x2": -1, "vf_cal_y2": -1,
         "vf_cal_count": 10, "vf_cal_width": 30, "vf_cal_side": "正法向",
         "vf_edge_pair": False, "vf_pair_width": 0, "vf_polarity1": "二者均支持",
         "vf_max_results": 1}
    p.update(kw)
    return vertex_find(None, img, roi, p)[1][0]


print("=" * 74)
print("第 107 套：批次7 目标3-M1 卡尺重设计 + 主画布可编辑")
print("=" * 74)

# ===================== 一、卡尺几何（7 项）=====================
print("\n--- 一、卡尺几何（主线 + 等分卡尺，任意角度）---")
check("① 默认主线 = ROI 水平中线（从 ROI 左边界到右边界、y 取中线）",
      default_line((10, 20, 100, 50)) == (10, 45, 109, 45), default_line((10, 20, 100, 50)))
seg_ok = True
for ang in (0.0, 30.0, 90.0):
    rad = math.radians(ang)
    p1 = (100.0, 100.0)
    p2 = (100.0 + 60.0 * math.cos(rad), 100.0 + 60.0 * math.sin(rad))
    cals = line_calipers(p1, p2, 5, 20, "正法向")
    if len(cals) != 5:
        seg_ok = False
    for c in cals:
        seg = math.hypot(c["seg"][1][0] - c["seg"][0][0], c["seg"][1][1] - c["seg"][0][1])
        dot = c["normal"][0] * c["dir"][0] + c["normal"][1] * c["dir"][1]
        if abs(seg - 20.0) > 1e-6 or abs(dot) > 1e-6:
            seg_ok = False
check("② 0° / 30° / 90° 三种主线：都是 5 条、每条扫描长度 = 20、法向垂直主线",
      seg_ok, None)
one = line_calipers((0, 10), (40, 10), 1, 10, "正法向")
check("③ 条数 = 1 ⇒ 只有 1 条，且位于主线中点",
      len(one) == 1 and one[0]["center"] == (20.0, 10.0), one[0]["center"] if one else None)
neg = line_calipers((0, 10), (40, 10), 2, 10, "负法向")
pos = line_calipers((0, 10), (40, 10), 2, 10, "正法向")
check("④ 正 / 负法向 ⇒ 法向互为相反数",
      abs(neg[0]["normal"][0] + pos[0]["normal"][0]) < 1e-9
      and abs(neg[0]["normal"][1] + pos[0]["normal"][1]) < 1e-9,
      (pos[0]["normal"], neg[0]["normal"]))
check("⑤ 主线退化（两端点重合）⇒ 几何为空（不抛异常）",
      line_calipers((10, 10), (10, 10), 3, 10) == [], None)
check("⑥ 新键优先：同时给旧 vf_scan 与新主线 ⇒ 用新主线（不迁移）",
      caliper_params({"vf_scan": 5, "vf_dir": "从上到下",
                      "vf_cal_x1": 1, "vf_cal_y1": 2, "vf_cal_x2": 3, "vf_cal_y2": 4,
                      "vf_cal_count": 7, "vf_cal_width": 9}, (0, 0, 50, 50))
      == ((1, 2), (3, 4), 7, 9, "正法向", False),
      caliper_params({"vf_scan": 5, "vf_dir": "从上到下",
                      "vf_cal_x1": 1, "vf_cal_y1": 2, "vf_cal_x2": 3, "vf_cal_y2": 4,
                      "vf_cal_count": 7, "vf_cal_width": 9}, (0, 0, 50, 50)))
check("⑦ 旧参数迁移：vf_scan / vf_dir 仍能换算成主线 + 数量 + 扫描长度（老工程不报错）",
      legacy_calipers({"vf_scan": 5, "vf_dir": "从左到右"}, (10, 20, 100, 50))
      == ((60, 20, 60, 69), 10, 100, "正法向"),
      legacy_calipers({"vf_scan": 5, "vf_dir": "从左到右"}, (10, 20, 100, 50)))

# ===================== 二、算法（10 项）=====================
print("\n--- 二、算法（投影 + 一维差分 + 极性 + 阈值 + 亚像素 + 边缘对）---")
r1 = run_vf(VERT, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
            vf_cal_count=5, vf_cal_width=100)
check("⑧ 竖边（黑→白）：顶点 x ≈ 49.5（边界位置，误差 ≤0.6）",
      r1["顶点X"] is not None and abs(float(r1["顶点X"]) - 49.5) <= 0.6, r1["顶点X"])
check("⑨ 竖边 + 「从白到黑」⇒ 0 个边缘；「二者均支持」⇒ 每条卡尺 1 个",
      run_vf(VERT, vf_polarity="从白到黑", vf_cal_x1=60, vf_cal_y1=20,
             vf_cal_x2=60, vf_cal_y2=69, vf_cal_count=5, vf_cal_width=100)["边缘个数"] == 0
      and run_vf(VERT, vf_polarity="二者均支持", vf_cal_x1=60, vf_cal_y1=20,
                 vf_cal_x2=60, vf_cal_y2=69, vf_cal_count=5, vf_cal_width=100)["边缘个数"] == 5,
      None)
# 斜边：把竖边图按 30° 旋转不了（会引入插值），直接用「主线斜 30°、扫描法向」测同一条竖边：
# 竖边是竖直的 ⇒ 主线沿竖直方向时法向水平 ⇒ 能扫到；主线斜 30° 时也能扫到（任意角度投影）
r_diag = run_vf(VERT, vf_cal_x1=40, vf_cal_y1=10, vf_cal_x2=80, vf_cal_y2=70,
                vf_cal_count=3, vf_cal_width=120)
check("⑩ 任意角度：主线斜置（30°）仍能扫到竖直边，且每条卡尺都有边缘",
      r_diag["边缘个数"] == 3 and abs(float(r_diag["顶点X"]) - 49.5) <= 1.0,
      (r_diag["边缘个数"], r_diag["顶点X"]))
low = img_from(np.where(np.arange(120)[None, :] >= 50, 130, 100).astype(np.uint8).repeat(80, 0))
check("⑪ 阈值：低对比边（差 30）在阈值 75 下不报、阈值 20 下报",
      run_vf(low, vf_thresh=75, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
             vf_cal_count=3, vf_cal_width=100)["边缘个数"] == 0
      and run_vf(low, vf_thresh=20, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
                 vf_cal_count=3, vf_cal_width=100)["边缘个数"] == 3,
      None)
xs = np.arange(120, dtype=np.float32)
sig = (255.0 / (1.0 + np.exp(-(xs - 60.3) / 2.5))).astype(np.uint8)
LOGI = img_from(np.tile(sig, (80, 1)))
r_sub = run_vf(LOGI, vf_thresh=15, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
               vf_cal_count=3, vf_cal_width=120)
check("⑫ 亚像素：斜坡边真值 60.3 ⇒ 顶点 x 误差 ≤0.6（抛物线插值）",
      r_sub["顶点X"] is not None and abs(float(r_sub["顶点X"]) - 60.3) <= 0.6, r_sub["顶点X"])
r_pair = run_vf(PAIR, vf_edge_pair=True, vf_pair_width=20, vf_polarity="从黑到白",
                vf_polarity1="从白到黑", vf_cal_x1=60, vf_cal_y1=20,
                vf_cal_x2=60, vf_cal_y2=69, vf_cal_count=5, vf_cal_width=120)
check("⑬ 边缘对：宽 20 的两条边 ⇒ 命中、配对中点 ≈ 49.5、间距字段 ≈ 20",
      r_pair["边缘个数"] == 5 and r_pair["边缘明细"]
      and abs(float(r_pair["边缘明细"][0]["边缘对"][2]) - 20.0) <= 0.6
      and abs(float(r_pair["边缘明细"][0]["x"]) - 49.0) <= 1.0,
      r_pair["边缘明细"][:1])
r_no1 = run_vf(PAIR, vf_edge_pair=True, vf_pair_width=20, vf_polarity="从黑到白",
               vf_polarity1="从黑到白", vf_cal_x1=60, vf_cal_y1=20,
               vf_cal_x2=60, vf_cal_y2=69, vf_cal_count=5, vf_cal_width=120)
check("⑭ 边缘1极性生效：把边缘1极性设成「从黑到白」⇒ 配不出边缘对（0）",
      r_no1["边缘个数"] == 0, r_no1["边缘个数"])
three = img_from(np.where(((np.arange(120)[None, :] >= 30) & (np.arange(120)[None, :] < 40))
                          | ((np.arange(120)[None, :] >= 70) & (np.arange(120)[None, :] < 80)),
                          200, 0).astype(np.uint8).repeat(80, 0))
r_n1 = run_vf(three, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
              vf_cal_count=5, vf_cal_width=120, vf_max_results=1)
r_n3 = run_vf(three, vf_cal_x1=60, vf_cal_y1=20, vf_cal_x2=60, vf_cal_y2=69,
              vf_cal_count=5, vf_cal_width=120, vf_max_results=3)
check("⑮ 最大结果数：同一条卡尺上有 2 条黑→白边 ⇒ 1 只报 1 个（5 条卡尺共 5）、3 报 2 个（共 10）",
      r_n1["边缘个数"] == 5 and r_n3["边缘个数"] == 10,
      (r_n1["边缘个数"], r_n3["边缘个数"]))
check("⑯ 图像原样透传 + `__geo__` + 边缘明细带卡尺序号",
      vertex_find(None, VERT, (0, 0, 120, 80),
                  {"vf_cal_x1": 60, "vf_cal_y1": 20, "vf_cal_x2": 60, "vf_cal_y2": 69,
                   "vf_cal_count": 2, "vf_cal_width": 100})[0] is VERT
      and isinstance(r1.get("__geo__"), dict)
      and r1["边缘明细"][0]["卡尺序号"] == 0, r1.get("__geo__"))
from ops.locate.VertexFindOps import validate_vertex                     # noqa: E402
_fixed, _notes, _errors = validate_vertex({"vf_cal_x1": 50, "vf_cal_y1": 50,
                                           "vf_cal_x2": 50, "vf_cal_y2": 50})
check("⑰ 主线两端点重合 ⇒ 校验给出提示；运行时退回「自动主线」不报错、不崩",
      any("重合" in n for n in _notes) and _errors == []
      and int(vertex_find(None, VERT, (0, 0, 120, 80), _fixed)[1][0].get("边缘个数", -1)) >= 0,
      (_notes, None))

# ===================== 三、主画布编辑（8 项）=====================
print("\n--- 三、主画布可编辑（拖端点 / 拖线身 / 松手才写）---")
host = m.MainWindow()
host.main_window.resize(1200, 800)
host.main_window.show()
pump()
view = host.image_view
view.resize(700, 500)
node = host.add_flow_node("顶点查找", QPointF(200, 100))
node.params.update({"roi_inherit": False, "roi_x": 0, "roi_y": 0, "roi_w": 120, "roi_h": 80,
                    "vf_cal_count": 6, "vf_cal_width": 60,
                    "vf_cal_x1": -1, "vf_cal_y1": -1, "vf_cal_x2": -1, "vf_cal_y2": -1})
view.set_image(VERT, image_key=1)
host.on_node_selected(node)
pump()
ed = getattr(view, "caliper_editor", None)
check("⑱ 选中「顶点查找」⇒ 主画布编辑层装上并画出主线/卡尺/手柄（≥ 条数+3 个图元）",
      ed is not None and len(ed._items) >= 6 + 3, None if ed is None else len(ed._items))

from widgets.ImageGraphicsView import ImageGraphicsView                     # noqa: E402
plain = ImageGraphicsView()
check("⑲ 非主画布实例（参数窗口框选复用）默认**没有**编辑层、拖拽模式仍是 ScrollHandDrag",
      getattr(plain, "caliper_editor", None) is None
      and plain.dragMode() == ImageGraphicsView.ScrollHandDrag, plain.dragMode())

# 拖端点：自动主线 = ROI 水平中线 (0,40)-(119,40)
before = dict(node.params)
view_pos = view.mapFromScene(QPointF(0, 40))
began = ed.begin(view_pos)
check("⑳ 左键命中主线端点 ⇒ 开始拖动；拖动中 params 一个键都没写",
      began and ed.dragging() and dict(node.params) == before, (began, node.params == before))
ed.move_to(view.mapFromScene(QPointF(0, 10)))
during = dict(node.params)
ed.end()
check("㉑ 拖动过程中 params 不变；松手后 X1/Y1 写进 params（x1=0, y1=10）",
      during == before and node.params.get("vf_cal_x1") == 0
      and node.params.get("vf_cal_y1") == 10, (during == before, node.params.get("vf_cal_y1")))

# 拖线身：整体平移
host.on_node_selected(node)
ed = view.caliper_editor
node.params.update({"vf_cal_x1": 20, "vf_cal_y1": 20, "vf_cal_x2": 80, "vf_cal_y2": 20})
host.on_node_selected(node)
ed = view.caliper_editor
p1_before = (node.params.get("vf_cal_x1"), node.params.get("vf_cal_y1"),
             node.params.get("vf_cal_x2"), node.params.get("vf_cal_y2"))
mid = view.mapFromScene(QPointF((p1_before[0] + p1_before[2]) / 2.0,
                                (p1_before[1] + p1_before[3]) / 2.0))
ed.begin(mid)
ed.move_to(view.mapFromScene(QPointF((p1_before[0] + p1_before[2]) / 2.0 + 20,
                                    (p1_before[1] + p1_before[3]) / 2.0 + 5)))
ed.end()
p1_after = (node.params.get("vf_cal_x1"), node.params.get("vf_cal_y1"),
            node.params.get("vf_cal_x2"), node.params.get("vf_cal_y2"))
check("㉒ 拖线身 ⇒ 整体平移（dx=20, dy=5，相对位移一致、主线长度不变）",
      (p1_after[0] - p1_before[0], p1_after[1] - p1_before[1]) == (20, 5)
      and (p1_after[2] - p1_before[2], p1_after[3] - p1_before[3]) == (20, 5)
      and abs(math.hypot(p1_after[2] - p1_after[0], p1_after[3] - p1_after[1])
              - math.hypot(p1_before[2] - p1_before[0], p1_before[3] - p1_before[1])) < 1e-6,
      (p1_before, p1_after))

# 端点夹紧：拖到图外
ed.begin(view.mapFromScene(QPointF(float(p1_after[0]), float(p1_after[1]))))
ed.move_to(view.mapFromScene(QPointF(-500, -500)))
ed.end()
check("㉓ 拖到图外 ⇒ 端点被夹进图像内 [0, W-1] / [0, H-1]",
      0 <= node.params.get("vf_cal_x1", -1) <= 119
      and 0 <= node.params.get("vf_cal_y1", -1) <= 79,
      (node.params.get("vf_cal_x1"), node.params.get("vf_cal_y1")))

# 下游结果随卡尺变化：主线上移到 y=40 时扫不到边（扫描长度 60 覆盖 y 10..70 仍能扫到）
node.params.update({"vf_cal_x1": 70, "vf_cal_y1": 10, "vf_cal_x2": 70, "vf_cal_y2": 70,
                    "vf_cal_width": 60})
_out, res_moved, _roi, _spec = host._execute_node(node, VERT, None)
check("㉔ 编辑后的卡尺真正参与算法（主线移到 x=70、扫描 60 ⇒ 覆盖边缘 x≈49.5）",
      res_moved[0]["边缘个数"] >= 1 and abs(float(res_moved[0]["顶点X"]) - 49.5) <= 1.0,
      res_moved[0]["顶点X"])
node.params.update({"vf_cal_x1": 115, "vf_cal_y1": 10, "vf_cal_x2": 115, "vf_cal_y2": 70})
node.params["vf_cal_width"] = 10
_out2, res_none, _roi2, _spec2 = host._execute_node(node, VERT, None)
check("㉕ 卡尺移到边缘之外（x=115、扫描 10px）⇒ 边缘 0 个（编辑真的改变检测结果）",
      int(res_none[0]["边缘个数"]) == 0, res_none[0]["边缘个数"])
check("㉖ 拖动已记入撤销栈 / 页面标脏（不是绕开撤销直接改 params）",
      bool(getattr(host, "_undo_stack", None) is not None
           and host._undo_stack.depth >= 1)
      and bool(host.flow_page_mgr.current_page.get("dirty")),
      (None if getattr(host, "_undo_stack", None) is None else host._undo_stack.depth,))

# 选中别的节点 ⇒ 退出编辑模式
other = host.add_flow_node("灰度", QPointF(500, 300))
host.on_node_selected(other)
pump()
check("㉗ 选中别的节点 ⇒ 编辑层清空（图元 0 个、node 为 None）",
      view.caliper_editor is not None and len(view.caliper_editor._items) == 0
      and view.caliper_editor.node is None, None)
host.on_node_selected(None)
pump()
check("㉘ 取消选中 ⇒ 仍然清空（不残留手柄，不抛异常）",
      view.caliper_editor is not None and len(view.caliper_editor._items) == 0, None)

# ★ 2026.12.12 复审修正轮：切页 / 删节点 / 切图三条路径都必须清掉旧手柄
from widgets.caliper_edit import clear_caliper_editor, sync_caliper_editor  # noqa: E402
host.on_node_selected(node)
pump()
_n_before = len(view.caliper_editor._items)
clear_caliper_editor(host)
pump()
_n_cleared = len(view.caliper_editor._items)
sync_caliper_editor(host)
pump()
_n_again = len(view.caliper_editor._items)
check("㉘b 强制清除后能重建：clear ⇒ 图元 0；再 sync（仍选中该节点）⇒ 手柄重新出现（不是一次性失效）",
      _n_before > 0 and _n_cleared == 0 and _n_again == _n_before,
      (_n_before, _n_cleared, _n_again))

host.on_node_selected(node)
pump()
_deleted_ok = True
try:
    host.delete_flow_node(node)
except Exception as _exc:                                           # noqa: BLE001
    _deleted_ok = False
    _err = _exc
pump()
check("㉘c 删掉「顶点查找」节点 ⇒ 不崩、选中被清、画布上手柄 0 个（不留旧手柄）",
      _deleted_ok and host.selected_node is None
      and len(view.caliper_editor._items) == 0, None if _deleted_ok else None)

_src_fe = open(os.path.join(PROJ, "core", "flow_engine.py"), encoding="utf-8").read()
_src_main = open(os.path.join(PROJ, "main.py"), encoding="utf-8").read()
check("㉘d 接线（源码级）：切图 `_show_static_image` 调 `_sync_caliper_overlay`；切页与删节点调 "
      "`clear_caliper_editor`（复审 P2 的三条残留路径都有出口）",
      "_sync_caliper_overlay(self)" in _src_fe
      and _src_fe.count("def _sync_caliper_overlay") == 1
      and _src_main.count("clear_caliper_editor(self)") >= 2,
      (_src_fe.count("_sync_caliper_overlay(self)"), _src_main.count("clear_caliper_editor(self)")))

# ===================== 四、参数表 / 帮助 / 布局（4 项）=====================
print("\n--- 四、参数表 / 帮助 / 100%+125% 布局 ---")
spec = get_spec("顶点查找")
keys = [entry[0] for entry in spec.param_specs]
check("㉙ 参数表：形状/矩形/直线/公共键齐备，旧 vf_scan / vf_dir / vf_cal_* 已不在表里（v3.2.9 事实型更新）",
      all(k in keys for k in ("vf_shape", "vf_rect_cx", "vf_rect_cy", "vf_rect_w",
                              "vf_rect_h", "vf_rect_angle", "vf_rect_turn",
                              "vf_rect_count", "vf_rect_scan",
                              "vf_line_x1", "vf_line_y1", "vf_line_x2", "vf_line_y2",
                              "vf_filter", "vf_thresh", "vf_polarity", "vf_max_results",
                              "vf_reject"))
      and "vf_scan" not in keys and "vf_dir" not in keys
      and "vf_cal_count" not in keys, keys)
rect_specs = [e for e in spec.param_specs
              if e[0] in ("vf_rect_cx", "vf_rect_count", "vf_reject")]
line_specs = [e for e in spec.param_specs if e[0] in ("vf_line_x1", "vf_line_y2")]
check("㉚ 显隐：矩形档参数只在「矩形」显示、直线档参数只在「直线」显示（v3.2.9 事实型更新）",
      len(rect_specs) == 3 and len(line_specs) == 2
      and all(e[3].get("visible_when") == ("vf_shape", ["矩形"]) for e in rect_specs)
      and all(e[3].get("visible_when") == ("vf_shape", ["直线"]) for e in line_specs),
      ([e[0] for e in rect_specs], [e[0] for e in line_specs]))
help_txt = help_texts.HELP.get("顶点查找", "")
param_lines = [ln for ln in help_txt.splitlines() if ln.strip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪"]
check("㉛ 帮助文本：≤11 个参数行、每行一个「：」、写明主线可拖 + 圆卡尺本版不支持",
      len(param_lines) <= 11 and all(ln.count("：") == 1 for ln in param_lines)
      and "拖" in help_txt and "圆卡尺" in help_txt, (len(param_lines),))

from ui.GenericProcessDialog import GenericProcessDialog              # noqa: E402

dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
dlg.show()
pump()
rows100 = len(dlg.param_controls)
width100 = dlg.width()
dlg.close()

temp_dir = os.path.join(PROJ, "temp")
if not os.path.isdir(temp_dir):
    os.makedirs(temp_dir)
json_path = os.path.join(temp_dir, "_t3m1_p2_125.json")
if os.path.exists(json_path):
    os.remove(json_path)
py_path = os.path.join(temp_dir, "_t3m1_p2_125.py")
with open(py_path, "w", encoding="utf-8") as fh:
    fh.write(
        "# -*- coding: utf-8 -*-\n"
        "import json, os, sys\n"
        "os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')\n"
        "PROJ = %r\n"
        "sys.path.insert(0, PROJ)\n"
        "os.chdir(PROJ)\n"
        "from PySide2.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "import main as m\n"
        "from PySide2.QtCore import QPointF\n"
        "host = m.MainWindow()\n"
        "node = host.add_flow_node('顶点查找', QPointF(200, 100))\n"
        "from ui.GenericProcessDialog import GenericProcessDialog\n"
        "d = GenericProcessDialog(parent=None, node=node, main_window=host)\n"
        "d.show()\n"
        "app.processEvents()\n"
        "out = {'rows': len(d.param_controls), 'width': d.width(),\n"
        "       'dpi': d.logicalDpiX()}\n"
        "d.close()\n"
        "json.dump(out, open(%r, 'w'))\n" % (PROJ, json_path))
env = dict(os.environ)
env["QT_FONT_DPI"] = "120"
subprocess.run([sys.executable, py_path], env=env, timeout=180)
got = {}
if os.path.exists(json_path):
    try:
        got = json.load(open(json_path, encoding="utf-8"))
    except Exception:
        got = {}
check("㉜ 125%（QT_FONT_DPI=120）：参数行数与 100% 一致、窗口宽不超 400（布局没被顶爆）",
      got.get("rows") == rows100 and 0 < got.get("width", 0) <= 400,
      (rows100, width100, got))

print("\n--- 十二、极性箭头 + 拖动跟手（2 项，2026.12.12 第 5 轮）---")
from PySide2.QtWidgets import QGraphicsPolygonItem                         # noqa: E402
import widgets.caliper_edit as _ce                                          # noqa: E402

_rnode = host.add_flow_node("顶点查找", QPointF(300, 120))
_rnode.params.update({"vf_shape": "矩形", "vf_rect_cx": 60, "vf_rect_cy": 40,
                      "vf_rect_w": 60, "vf_rect_h": 40, "vf_rect_angle": 0})
host.selected_node = _rnode
_red = _ce.sync_caliper_editor(host)
_polys = [it for it in _red._items if isinstance(it, QGraphicsPolygonItem)]
check("㉝ 矩形档：编辑层**只画 4 条边的极性箭头**（v3.2.13 事实型更新）",
      len(_polys) == 4, len(_polys))
_rnode.params.update({"vf_shape": "直线", "vf_line_x1": 10, "vf_line_y1": 40,
                      "vf_line_x2": 110, "vf_line_y2": 40})
host.selected_node = _rnode
_red = _ce.sync_caliper_editor(host)
_polys2 = [it for it in _red._items if isinstance(it, QGraphicsPolygonItem)]
check("㉝b 直线档：编辑层画 **1 个**极性箭头（起点→终点）", len(_polys2) == 1, len(_polys2))

_rnode.params.update({"vf_shape": "矩形", "vf_rect_cx": 60, "vf_rect_cy": 40,
                      "vf_rect_w": 60, "vf_rect_h": 40})
host.selected_node = _rnode
_red = _ce.sync_caliper_editor(host)
_p0 = _red._scene_pos(_red.view.mapFromScene(QPointF(60, 40)))
_began = _red.begin(_red.view.mapFromScene(QPointF(60, 40)))
_red.move_to(_red.view.mapFromScene(QPointF(61, 40)))     # 拖 1 个场景像素
_off = None
if _red._drag is not None:
    _off = abs(float(_red._drag["data"]["cx"]) - float(_red._drag["origin"]["cx"]))
_red.end()
check("㉞ 拖线身 1px ⇒ 几何位移 ≤1.5px（修「动一点跳一大段」的累积位移 bug）",
      _began and _off is not None and _off <= 1.5, (_began, _off))

_rnode.params["vf_show_caliper"] = False
_red_hidden = _ce.sync_caliper_editor(host)
check("㉟ 关掉「显示卡尺形状」⇒ 编辑层不画任何图元（v3.2.12 新增开关）",
      _red_hidden is not None and len(_red_hidden._items) == 0,
      None if _red_hidden is None else len(_red_hidden._items))
_rnode.params["vf_show_caliper"] = True
_ce.sync_caliper_editor(host)

print("=" * 74)
print("第 107 套结果：PASS %d · FAIL %d" % (PASS, FAIL))
if FAILED:
    print("FAILED:", FAILED)
print("=" * 74)

try:
    from PySide2.QtGui import QIcon
    QIcon.clearTheme() if hasattr(QIcon, "clearTheme") else None
except Exception:
    pass
sys.exit(1 if FAIL else 0)
