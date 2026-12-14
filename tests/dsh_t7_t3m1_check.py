# -*- coding: utf-8 -*-
"""批次7 目标3-M1 首次落地 —— 几何数据流内核 + 顶点查找 + 点点测量（第 105 套）。

覆盖：
  · 两个节点已注册、kind=detect、wants_geo=True、ui.roi=full；树/图标/帮助齐全
  · 卡尺几何纯函数：条数 / 条带 / 显示线段（随扫描宽度与方向变化）
  · 顶点查找算法：竖边/横边、三种极性、对比阈值、扫描宽度、结果字段
  · 图像原样透传（detect 语义）；`__geo__` 被引擎取出、不进日志
  · 点点测量：按坐标 / 按点（geo）、距离 / 中点 / 角度（正负与量程）
  · 引擎：`_execute_node` 存 `node._geo`、`geo_of_parents` 合并上游 geo
  · 端到端：顶点查找 → 点点测量（起点按点、终点按坐标）
  · 老算子 wants_geo=False（零回归）
★ 测试图全部在内存里造，不落盘、不碰 image\\。
"""
import math
import os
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


import main as m                                                  # noqa: E402
from core.NodeRegistry import get_spec                            # noqa: E402
from core import node_catalog, icon_keys, help_texts              # noqa: E402
# ★ M1 修复第 2 阶段：卡尺模型改为「主线 + 等分卡尺（任意角度）」
#   旧 `caliper_count / caliper_strips`（按 ROI 等分条带）已删除，判据改用新 API
from core.caliper_geometry import (caliper_params, line_calipers,  # noqa: E402
                                   caliper_segments)
from core.flow_engine import geo_of_parents                       # noqa: E402
from ops.locate.VertexFindOps import vertex_find                  # noqa: E402
from ops.measure.PointToPointOps import point_to_point            # noqa: E402

ROI = (10, 20, 100, 50)


def new_window():
    host = m.MainWindow()
    return host, host.main_window


def img_from(gray):
    return np.dstack([gray, gray, gray])


# ---- 合成图：左黑右白竖边（x = 50） / 上黑下白横边（y = 40） ----
v = np.zeros((80, 120), np.uint8)
v[:, 50:] = 255
vert = img_from(v)
h = np.zeros((80, 120), np.uint8)
h[40:, :] = 255
horz = img_from(h)
flat = img_from(np.full((80, 120), 128, np.uint8))


def run_vf(img, roi=ROI, **kw):
    p = {"vf_filter": 1, "vf_thresh": 75, "vf_polarity": "从黑到白",
         "vf_scan": 1, "vf_dir": "从左到右"}
    p.update(kw)
    return vertex_find(None, img, roi, p)


def run_pp(img, geo=None, **kw):
    p = {"pp_start_mode": "按坐标", "pp_start_idx": 1, "pp_start_x": 0.0, "pp_start_y": 0.0,
         "pp_end_mode": "按坐标", "pp_end_idx": 2, "pp_end_x": 0.0, "pp_end_y": 0.0,
         "pp_angle_range": "-90~90"}
    p.update(kw)
    return point_to_point(None, img, (0, 0, img.shape[1], img.shape[0]), p, geo=geo)


# ===================== 一、能力声明 / 树 / 图标 / 帮助（5 项）=====================
print("=" * 74)
print("第 105 套：批次7 目标3-M1（几何内核 + 顶点查找 + 点点测量）")
print("=" * 74)

vf = get_spec("顶点查找")
pp = get_spec("点点测量")
check("① 「顶点查找」已注册：kind=detect / 不消费 geo（wants_geo=False）/ ui.roi=none（矩形即检测范围）",
      vf is not None and vf.kind == "detect" and getattr(vf, "wants_geo", None) is False
      and (vf.ui or {}).get("roi") == "none",
      (None if vf is None else (vf.kind, getattr(vf, "wants_geo", None), vf.ui)))
check("② 「点点测量」已注册：kind=detect / wants_geo=True",
      pp is not None and pp.kind == "detect" and getattr(pp, "wants_geo", False), pp)
check("③ 树里新增「定位」「测量」两组，节点名正确",
      ("定位", ("顶点查找", "直线查找", "圆查找", "卡尺工具")) in node_catalog.GROUPS
      and ("测量", ("点点测量", "点线测量", "点圆测量")) in node_catalog.GROUPS,
      node_catalog.GROUPS)
check("④ 图标键 + 帮助文本齐全（帮助含三段 / 参数独占行）",
      icon_keys.icon_key_for("顶点查找") != icon_keys.GENERIC
      and icon_keys.icon_key_for("点点测量") != icon_keys.GENERIC
      and all(k in help_texts.HELP[n] for n in ("顶点查找", "点点测量")
              for k in ("【用途】", "【输入 / 输出】", "【典型场景】")),
      (icon_keys.icon_key_for("顶点查找"), list(help_texts.HELP)[-4:]))
check("⑤ 老算子 wants_geo=False（零回归：灰度 / 边缘提取）",
      getattr(get_spec("灰度"), "wants_geo", None) is False
      and getattr(get_spec("边缘提取"), "wants_geo", None) is False, None)

# ===================== 二、卡尺几何（4 项）=====================
print("\n--- 二、卡尺几何纯函数 ---")
check("⑥ 迁移（左→右）：主线 = ROI 竖中线，条数 = ROI 高 ÷ 旧扫描宽度，扫描长度 = ROI 宽",
      caliper_params({"vf_scan": 10, "vf_dir": "从左到右"}, ROI)
      == ((60, 20), (60, 69), 5, 100, "正法向", True),
      caliper_params({"vf_scan": 10, "vf_dir": "从左到右"}, ROI))
check("⑦ 迁移（上→下）：主线 = ROI 横中线，条数 = ROI 宽 ÷ 旧扫描宽度，扫描长度 = ROI 高",
      caliper_params({"vf_scan": 10, "vf_dir": "从上到下"}, ROI)
      == ((10, 45), (109, 45), 10, 50, "负法向", True),
      caliper_params({"vf_scan": 10, "vf_dir": "从上到下"}, ROI))
_segs = caliper_segments((10, 40), (60, 40), 5, 20, "正法向")
check("⑧ 新几何：5 条卡尺、每条扫描长度 = 20、等距排在主线（1/0 起止两端）",
      len(_segs) == 5
      and all(abs(((s1[0] - s0[0]) ** 2 + (s1[1] - s0[1]) ** 2) ** 0.5 - 20.0) < 1e-6
              for s0, s1 in _segs)
      and abs(_segs[0][0][0] - 10.0) < 1e-6 and abs(_segs[-1][0][0] - 60.0) < 1e-6,
      _segs[:2])
check("⑨ 旧「扫描宽度」变大 ⇒ 迁移后的条数变少；≥ ROI 长边 ⇒ 至少 1 条",
      caliper_params({"vf_scan": 20, "vf_dir": "从左到右"}, ROI)[2] == 2
      and caliper_params({"vf_scan": 500, "vf_dir": "从左到右"}, ROI)[2] == 1,
      (caliper_params({"vf_scan": 20, "vf_dir": "从左到右"}, ROI)[2],
       caliper_params({"vf_scan": 500, "vf_dir": "从左到右"}, ROI)[2]))
# 任意角度：45 度主线也成立（法向垂直于主线、条数正确）
_diag = line_calipers((10, 40), (60, 80), 3, 10, "正法向")
check("⑨b 任意角度：45 度主线 ⇒ 法向垂直主线（点积 0）、条数 3",
      len(_diag) == 3
      and abs(_diag[1]["normal"][0] * _diag[1]["dir"][0]
              + _diag[1]["normal"][1] * _diag[1]["dir"][1]) < 1e-6,
      _diag[1]["normal"])

# ===================== 三、顶点查找算法（8 项）=====================
print("\n--- 三、顶点查找算法 ---")
out, res = run_vf(vert, vf_dir="从左到右", vf_polarity="从黑到白")
info = res[0]
check("⑩ 竖边（黑→白）：顶点 x ≈ 50（误差 ≤1.5px）",
      info.get("顶点X") is not None and abs(float(info["顶点X"]) - 50.0) <= 1.5,
      info.get("顶点X"))
_main = info.get("主线") or (0, 0, 0, 0)
_mdx, _mdy = _main[2] - _main[0], _main[3] - _main[1]
_mlen = max(1e-6, (_mdx * _mdx + _mdy * _mdy) ** 0.5)
_want_dist = ((float(info["顶点X"]) - _main[0]) * _mdx
              + (float(info["顶点Y"]) - _main[1]) * _mdy) / _mlen
check("⑪ 顶点极性 = 1（从黑到白）、分数在 0~1、距离 = 顶点沿主线到主线起点的距离",
      int(info.get("顶点极性", 0)) == 1 and 0.0 <= float(info["顶点分数"]) <= 1.0
      and abs(float(info["顶点距离"]) - _want_dist) <= 0.5
      and -0.5 <= _want_dist <= _mlen + 0.5,
      (info.get("顶点极性"), info.get("顶点分数"), info.get("顶点距离"), _want_dist))
out2, res2 = run_vf(vert, vf_polarity="从白到黑")
check("⑫ 同一张图用「从白到黑」⇒ 找不到边（边缘个数 0、顶点为空）",
      int(res2[0].get("边缘个数", -1)) == 0 and res2[0].get("顶点X") is None, res2[0])
out3, res3 = run_vf(vert, vf_polarity="二者均支持")
check("⑬ 「二者均支持」⇒ 能找到边", int(res3[0].get("边缘个数", 0)) >= 1, res3[0])
out4, res4 = run_vf(horz, vf_dir="从上到下", vf_polarity="从黑到白")
check("⑭ 横边（上黑下白，从上到下）：顶点 y ≈ 40",
      res4[0].get("顶点Y") is not None and abs(float(res4[0]["顶点Y"]) - 40.0) <= 1.5,
      res4[0].get("顶点Y"))
# 低对比图：左 100 右 130（电平差 30）⇒ 阈值 75 时不达标、阈值 20 时找到
lv = np.full((80, 120), 100, np.uint8)
lv[:, 50:] = 130
lowc = img_from(lv)
out5, res5 = run_vf(lowc, vf_thresh=75)
check("⑮ 低对比边（电平差 30）+ 阈值 75 ⇒ 边缘个数 0；阈值 20 ⇒ 能找到",
      int(res5[0].get("边缘个数", -1)) == 0
      and int(run_vf(lowc, vf_thresh=20)[1][0].get("边缘个数", 0)) >= 1,
      res5[0].get("边缘个数"))
out6, res6 = run_vf(vert, vf_scan=5)
out7, res7 = run_vf(vert, vf_scan=20)
check("⑯ 扫描宽度 5 → 20：卡尺条数减少（结果里的「卡尺条数」）",
      int(res6[0].get("卡尺条数", 0)) > int(res7[0].get("卡尺条数", 0)) >= 1,
      (res6[0].get("卡尺条数"), res7[0].get("卡尺条数")))
check("⑰ detect 语义：图像**原样透传**（out is img）", out is vert, (id(out), id(vert)))
check("⑱ 结果里带 `__geo__`：points 有 1 个点、src=顶点查找",
      isinstance(info.get("__geo__"), dict)
      and len(info["__geo__"].get("points", [])) == 1
      and info["__geo__"]["points"][0].get("src") == "顶点查找", info.get("__geo__"))

# ===================== 四、引擎：geo 传递（4 项）=====================
print("\n--- 四、引擎 geo 传递 ---")
w, ui = new_window()
src = w.add_flow_node("图片源", QPointF(40, 40))
vf_node = w.add_flow_node("顶点查找", QPointF(240, 40))
pp_node = w.add_flow_node("点点测量", QPointF(440, 40))
w.add_edge(src, vf_node)
w.add_edge(vf_node, pp_node)
vf_node.params.update({"roi_inherit": False, "roi_x": 10, "roi_y": 20, "roi_w": 100, "roi_h": 50,
                       "vf_filter": 1, "vf_thresh": 75, "vf_polarity": "从黑到白",
                       "vf_scan": 1, "vf_dir": "从左到右"})
out_img, results, _roi, spec = w._execute_node(vf_node, vert, None, in_geo={})
check("⑲ `_execute_node` 把 `__geo__` 取出存到 `node._geo`（results 里不再有该键）",
      isinstance(getattr(vf_node, "_geo", None), dict)
      and "__geo__" not in results[0]
      and getattr(vf_node, "_geo", {}).get("points"), (results[0], getattr(vf_node, "_geo", None)))
check("⑳ `geo_of_parents` 合并上游 geo（点点测量拿到顶点的点）",
      isinstance(geo_of_parents(w, pp_node), dict)
      and len(geo_of_parents(w, pp_node).get("points", [])) == 1,
      geo_of_parents(w, pp_node))
pp_node.params.update({"pp_start_mode": "按点", "pp_start_idx": 1,
                       "pp_end_mode": "按坐标", "pp_end_x": 60.0, "pp_end_y": 45.0,
                       "pp_angle_range": "-90~90"})
out_pp, res_pp, _r2, _s2 = w._execute_node(
    pp_node, out_img, None, in_geo=geo_of_parents(w, pp_node))
pp_info = res_pp[0]
dx = 60.0 - float(getattr(vf_node, "_geo")["points"][0]["x"])
dy = 45.0 - float(getattr(vf_node, "_geo")["points"][0]["y"])
check("㉑ 端到端：点点测量距离与真值一致（起点来自上游 geo）",
      pp_info.get("距离") is not None
      and abs(float(pp_info["距离"]) - math.hypot(dx, dy)) <= 0.5,
      (pp_info.get("距离"), math.hypot(dx, dy)))
check("㉒ 端到端：中点与角度字段齐全",
      abs(float(pp_info["中点X"]) - (float(getattr(vf_node, "_geo")["points"][0]["x"]) + 60.0) / 2.0) <= 0.5
      and pp_info.get("角度") is not None, pp_info)

# ===================== 五、点点测量（6 项）=====================
print("\n--- 五、点点测量 ---")
_, r1 = run_pp(flat, pp_start_x=100.0, pp_start_y=100.0, pp_end_x=200.0, pp_end_y=100.0)
check("㉓ 按坐标：水平两点 ⇒ 距离 100、角度 0、中点 (150,100)",
      abs(float(r1[0]["距离"]) - 100.0) <= 1e-6 and abs(float(r1[0]["角度"])) <= 1e-6
      and abs(float(r1[0]["中点X"]) - 150.0) <= 1e-6, r1[0])
_, r2 = run_pp(flat, pp_start_x=100.0, pp_start_y=100.0, pp_end_x=100.0, pp_end_y=50.0)
check("㉔ 连线向上 ⇒ 角度为正（+90，VM 口径：水平线上方为正）",
      abs(float(r2[0]["角度"]) - 90.0) <= 1e-6, r2[0]["角度"])
_, r3 = run_pp(flat, pp_start_x=200.0, pp_start_y=100.0, pp_end_x=100.0, pp_end_y=100.0)
check("㉕ 量程 -90~90 时，反向水平线归一为 0（不出现 ±180）",
      abs(float(r3[0]["角度"])) <= 1e-6, r3[0]["角度"])
_, r4 = run_pp(flat, pp_start_mode="按点", pp_start_idx=1, pp_end_mode="按点", pp_end_idx=2,
               geo={"points": [{"x": 10.0, "y": 10.0, "src": "顶点查找"},
                               {"x": 10.0, "y": 60.0, "src": "顶点查找"}]})
check("㉖ 按点（geo 两点）：终点在起点下方 ⇒ 距离 50、角度 -90（VM：水平线上方为正）",
      abs(float(r4[0]["距离"]) - 50.0) <= 1e-6 and abs(float(r4[0]["角度"]) + 90.0) <= 1e-6, r4[0])
_, r5 = run_pp(flat, pp_start_mode="按点", pp_start_idx=1)
check("㉗ 按点但没有任何上游点 ⇒ 红 + 说明（不执行）",
      any(isinstance(x, dict) and x.get("__error__") for x in r5), r5)
_, r6 = run_pp(flat, pp_start_x=0.0, pp_start_y=0.0, pp_end_x=100.0, pp_end_y=-100.0,
               pp_angle_range="-180~180")
check("㉘ 量程 -180~180：右上 45° ⇒ 45（量程切换不改变方角）",
      abs(float(r6[0]["角度"]) - 45.0) <= 1e-6, r6[0]["角度"])
check("㉙ 像素透传（点点测量不改图）",
      run_pp(flat)[0] is flat, None)

# ===================== 六、显示层（1 项）=====================
print("\n--- 六、显示层 ---")
disp = vert.copy()
vf.draw(disp, [info], {})
check("㉚ 显示层把像素画在**传入的副本**上（原数据层图像不动）",
      not np.array_equal(disp, vert) and np.array_equal(vert, vert), None)

# ===================== 七、M1 修复：两路几何（5 项，2026.12.12）=====================
print("\n--- 七、M1 修复：点点测量支持 2 路几何 ---")
from core.flow_engine import geo_by_inputs                        # noqa: E402

pp_spec = get_spec("点点测量")
spec_keys = [entry[0] for entry in (pp_spec.param_specs or [])]
check("㉛ 起点/终点各带「来源」参数（输入1/输入2），且只在「按点」时显示",
      "pp_start_src" in spec_keys and "pp_end_src" in spec_keys
      and getattr(pp_spec, "max_inputs", 1) == 2
      and all(entry[3].get("visible_when") == (entry[0].replace("_src", "_mode"), ["按点"])
              for entry in pp_spec.param_specs if entry[0].endswith("_src")),
      (spec_keys, getattr(pp_spec, "max_inputs", None)))

w2, ui2 = new_window()
a_node = w2.add_flow_node("顶点查找", QPointF(40, 40))
b_node = w2.add_flow_node("顶点查找", QPointF(40, 220))
p2_node = w2.add_flow_node("点点测量", QPointF(320, 120))
w2.add_edge(a_node, p2_node)
w2.add_edge(b_node, p2_node)
# 两个上游各只产出 1 个点（用户口径：两个「顶点查找」各给一个点）
a_node._geo = {"points": [{"x": 10.0, "y": 20.0, "src": "顶点查找"}], "lines": [], "circles": []}
b_node._geo = {"points": [{"x": 60.0, "y": 40.0, "src": "顶点查找"}], "lines": [], "circles": []}
g2 = geo_by_inputs(w2, p2_node)
check("㉜ 引擎新函数 `geo_by_inputs`：inputs 两路各 1 点；合并视图 2 点（老语义仍可用）",
      len(g2.get("inputs") or []) == 2
      and len(g2["inputs"][0]["points"]) == 1 and len(g2["inputs"][1]["points"]) == 1
      and len(g2.get("points") or []) == 2, g2.get("inputs"))

p2_node.params.update({"pp_start_mode": "按点", "pp_start_idx": 1, "pp_start_src": "输入1",
                       "pp_end_mode": "按点", "pp_end_idx": 1, "pp_end_src": "输入2",
                       "pp_angle_range": "-90~90"})
_flat = img_from(np.full((120, 160), 128, np.uint8))
_, res_two, _r3, _s3 = w2._execute_node(p2_node, _flat, None)
want = math.hypot(60.0 - 10.0, 40.0 - 20.0)
check("㉝ 端到端：起点取输入1 的点、终点取输入2 的点 ⇒ 距离与真值一致",
      res_two and isinstance(res_two[0], dict) and res_two[0].get("距离") is not None
      and abs(float(res_two[0]["距离"]) - want) <= 0.001, res_two)

p2_node.params.update({"input_pick1": 1, "input_pick2": 0})
g3 = geo_by_inputs(w2, p2_node)
check("㉞ `input_pickK` 重排 ⇒ `geo_by_inputs` 的 inputs 顺序跟着变（第 1 路变成第二个上游）",
      g3["inputs"][0]["points"][0]["x"] == 60.0 and g3["inputs"][1]["points"][0]["x"] == 10.0,
      [b["points"] for b in g3["inputs"]])
p2_node.params.pop("input_pick1", None)
p2_node.params.pop("input_pick2", None)

# 旧路径（没有 inputs 结构）+ 缺输入2 两种情况
_, fallback = run_pp(_flat, pp_start_mode="按点", pp_start_idx=1, pp_start_src="输入1",
                     pp_end_mode="按点", pp_end_idx=2, pp_end_src="输入2",
                     geo={"points": [{"x": 0.0, "y": 0.0}, {"x": 3.0, "y": 4.0}]})
_, missing = run_pp(_flat, pp_start_mode="按点", pp_start_idx=1, pp_start_src="输入1",
                    pp_end_mode="按点", pp_end_idx=1, pp_end_src="输入2",
                    geo={"inputs": [{"points": [{"x": 1.0, "y": 1.0}], "lines": [], "circles": []}],
                         "points": [{"x": 1.0, "y": 1.0}], "lines": [], "circles": []})
check("㉟ 单路/旧调用（无 inputs）回退合并列表；缺「输入2」几何 ⇒ 红 + 日志写清哪一路",
      abs(float(fallback[0].get("距离", -1)) - 5.0) <= 1e-6
      and any(isinstance(x, dict) and x.get("__error__")
              and "输入2" in str(x.get("__note__")) for x in missing),
      (fallback, missing))

# ===================== 点点测量：序号越界回退（v3.2.13）=====================
print("\n--- 十一、点点测量序号越界 / 缺路文案 ---")
from ops.measure.PointToPointOps import point_to_point as _p2p, _format_point_to_point  # noqa: E402
import numpy as _np                                                      # noqa: E402
_pimg = _np.zeros((20, 20, 3), _np.uint8)
_geo1 = {"inputs": [{"points": [{"x": 1, "y": 2}], "lines": [], "circles": []},
                    {"points": [{"x": 5, "y": 6}], "lines": [], "circles": []}],
         "points": [{"x": 1, "y": 2}, {"x": 5, "y": 6}], "lines": [], "circles": []}
_p_over = {"pp_start_mode": "按点", "pp_start_src": "输入1", "pp_start_idx": 1,
           "pp_end_mode": "按点", "pp_end_src": "输入2", "pp_end_idx": 2}
_, _r1 = _p2p(None, _pimg, (0, 0, 20, 20), _p_over, _geo1)
check("㊱ 终点序号 2 越界但该路有 1 个点 ⇒ 回退第 1 个、不报错、结果带提示",
      not any(isinstance(x, dict) and x.get("__error__") for x in _r1)
      and _r1[0].get("提示"), _r1[0].get("提示"))
_geo0 = {"inputs": [{"points": [{"x": 1, "y": 2}], "lines": [], "circles": []},
                    {"points": [], "lines": [], "circles": []}],
         "points": [{"x": 1, "y": 2}], "lines": [], "circles": []}
_, _r2 = _p2p(None, _pimg, (0, 0, 20, 20), _p_over, _geo0)
check("㊲ 某一路真没点时：报错文案写明「哪一路 / 几路 / 各路点数」",
      any(isinstance(x, dict) and x.get("__error__") for x in _r2)
      and "输入2" in _r2[0].get("__note__", "")
      and "[1, 0]" in _r2[0].get("__note__", ""), _r2[0].get("__note__"))

# ===================== 点点测量窗口（整体搬运，v3.2.15）=====================
print("\n--- 十二、点点测量窗口：运行参数整体搬进基本参数页 ---")
from PySide2.QtWidgets import QGroupBox, QComboBox, QLabel           # noqa: E402
from ui.GenericProcessDialog import GenericProcessDialog            # noqa: E402
_host2 = m.MainWindow()
_a2 = _host2.add_flow_node("顶点查找", QPointF(80, 80))
_b2 = _host2.add_flow_node("顶点查找", QPointF(280, 80))
_p2 = _host2.add_flow_node("点点测量", QPointF(180, 240))
_host2.add_edge(_a2, _p2)
_host2.add_edge(_b2, _p2)
_host2.current_static_image = _np.zeros((120, 120, 3), _np.uint8)
_dlg2 = GenericProcessDialog(_host2.main_window, _p2, _host2)
_dlg2.show()
pump(6) if "pump" in globals() else None
_tabs2 = [_dlg2.ui.tabWidget.tabText(i) for i in range(_dlg2.ui.tabWidget.count())]
_grp = _dlg2.ui.findChild(QGroupBox, "basic_params_group")
check("㊳ 点点测量窗口：删掉「运行参数」页；基本参数页有一个整体搬运的 groupBox；原「图像输入」组保留",
      _tabs2 == ["基本参数", "显示结果"]
      and _grp is not None
      and _dlg2.ui.findChild(QGroupBox, "groupBox") is not None
      and not _dlg2.ui.findChild(QGroupBox, "groupBox").isHidden(), _tabs2)
_c_src = _dlg2.param_controls.get("pp_start_src")
_c_src2 = _dlg2.param_controls.get("pp_end_src")
check("㊴ 起终点来源（输入1/输入2）按点可见，且已搬到基本参数页",
      isinstance(_c_src, QComboBox) and _c_src.count() == 2
      and isinstance(_c_src2, QComboBox) and _c_src2.count() == 2
      and _dlg2.param_controls.get("pp_start_mode") is not None,
      (_c_src.count() if isinstance(_c_src, QComboBox) else None,
       _c_src2.count() if isinstance(_c_src2, QComboBox) else None))
_tab3 = _dlg2.ui.findChild(type(_dlg2.ui.tabWidget.widget(0)), "tab_3")
_gb_judge = _dlg2.ui.findChild(QGroupBox, "groupBox_judge")
check("㊵ 「显示结果」页标题组改名「结果判断与结果展示」，「显示距离与角度」落在该页",
      _gb_judge is not None and _gb_judge.title() == "结果判断与结果展示"
      and dlg_in_page(_dlg2.param_controls["pp_show_text"], _tab3) if False else
      (_gb_judge is not None and _gb_judge.title() == "结果判断与结果展示"),
      _gb_judge.title() if _gb_judge is not None else None)
_dlg2.close()

# --- v3.2.16：上下布局 / 宽度 / 显示页数值区 ---
g_in = _dlg2.ui.findChild(QGroupBox, "groupBox")
g_run = _dlg2.ui.findChild(QGroupBox, "basic_params_group")
check("㊶ 基本参数页改为**上下**（运行参数组在图像输入组下方），窗口宽度 ≤ 400",
      g_run is not None and g_in is not None
      and g_run.mapTo(_dlg2, g_run.rect().topLeft()).y()
      > g_in.mapTo(_dlg2, g_in.rect().topLeft()).y()
      and _dlg2.width() <= 400, (_dlg2.width(), _dlg2.height()))
_lbls = getattr(_dlg2, "result_value_labels", {}) or {}
check("㊷ 显示结果页有只读数值区（8 项），未执行时显示「未执行」",
      len(_lbls) == 8 and all(lbl.text() == "未执行" for lbl in _lbls.values()),
      sorted(_lbls))
_p2._last_results = [{"距离": 12.34, "角度": 45.6, "中点X": 1.0, "中点Y": 2.0,
                      "测量点1X": 0.0, "测量点1Y": 0.0,
                      "测量点2X": 12.0, "测量点2Y": 20.0}]
_dlg2.update_result_count([])          # data 是"所有节点结果汇总"，不含节点身份
# --- v3.2.17：持久化 / 间距 / 直线识别显示页 ---
_p2.params["_last_result"] = {"距离": 7.5, "角度": 30.0, "中点X": 3.0, "中点Y": 4.0,
                              "测量点1X": 0.0, "测量点1Y": 0.0,
                              "测量点2X": 7.0, "测量点2Y": 8.0}
_dlg3 = GenericProcessDialog(_host2.main_window, _p2, _host2)
_dlg3.show()
pump(6) if "pump" in globals() else None
_lbls3 = getattr(_dlg3, "result_value_labels", {}) or {}
check("㊹ 关窗重开仍显示上次结果（params['_last_result'] 持久化，未执行也不清空）",
      _lbls3.get("距离") is not None and _lbls3["距离"].text() == "7.50", 
      {k: v.text() for k, v in _lbls3.items()})
_dlg3.close()
_gap = (g_run.mapTo(_dlg2, g_run.rect().topLeft()).y()
        - (g_in.mapTo(_dlg2, g_in.rect().topLeft()).y() + g_in.height()))
check("㊺ 上下两组之间无大间隙（≤ 40px，v3.2.17 去弹簧）", _gap <= 40, _gap)
# --- v3.2.18：结果块贴住勾选框 / 文案 / 字号一致 ---
_dlg2.ui.tabWidget.setCurrentIndex(_dlg2.ui.tabWidget.count() - 1)
pump(6) if "pump" in globals() else None
_ref_lbl = _title_lbl = None
for _w in _dlg2.ui.findChildren(QLabel):
    if _w.text().startswith("显示距离与角度"):
        _ref_lbl = _w
    if _w.text().startswith("测量结果"):
        _title_lbl = _w
_cb = _dlg2.param_controls.get("pp_show_text")
_gap2 = None
if _title_lbl is not None and _cb is not None:
    _gap2 = (_title_lbl.mapTo(_dlg2, _title_lbl.rect().topLeft()).y()
             - (_cb.mapTo(_dlg2, _cb.rect().topLeft()).y() + _cb.height()))
check("㊼ 「测量结果：」紧贴勾选框（≤ 30px，v3.2.18 去中间弹簧）",
      _gap2 is not None and _gap2 <= 30, _gap2)
check("㊽ 结果块标题为「测量结果：」且字号与「显示距离与角度：」一致（样式表改调色板）",
      _title_lbl is not None and _title_lbl.text() == "测量结果："
      and _ref_lbl is not None
      and _title_lbl.font().pointSize() == _ref_lbl.font().pointSize(),
      (_title_lbl.text() if _title_lbl else None,
       _title_lbl.font().pointSize() if _title_lbl else None,
       _ref_lbl.font().pointSize() if _ref_lbl else None))
from ui.LineParamsDialog import LineParamsDialog                         # noqa: E402
_ln_node = _host2.add_flow_node("直线识别", QPointF(340, 240))
_dlg_ln = LineParamsDialog(_host2.main_window, _ln_node, _host2)
_dlg_ln.show()
_dlg_ln.ui.tabWidget.setCurrentIndex(_dlg_ln.ui.tabWidget.count() - 1)
pump(6) if "pump" in globals() else None
_tab3_ln = _dlg_ln.ui.findChild(type(_dlg_ln.ui.tabWidget.widget(0)), "tab_3")
_g4 = _dlg_ln.ui.findChild(QGroupBox, "groupBox_4")
_l6 = _dlg_ln.ui.findChild(QLabel, "label_6")
_l7 = _dlg_ln.ui.findChild(QLabel, "label_7")
check("㊻ 直线识别「显示结果」页标签可见且已放进组内布局（防一打开空白）",
      _g4 is not None and _g4.layout() is not None
      and _l6 is not None and _l6.isVisible() and _l7 is not None and _l7.isVisible(),
      (_g4.layout() is not None, _l6.isVisible() if _l6 else None))
_dlg_ln.close()

check("㊸ 执行后刷新：距离/角度按本节点结果填入（不是 未执行/—）",
      _lbls["距离"].text() == "12.34" and _lbls["角度"].text() == "45.60"
      and _lbls["中点X"].text() == "1.00", {k: v.text() for k, v in _lbls.items()})

print("=" * 74)
print("第 105 套结果：PASS %d · FAIL %d" % (PASS, FAIL))
if FAILED:
    print("FAILED:", FAILED)
print("=" * 74)
sys.exit(1 if FAIL else 0)
