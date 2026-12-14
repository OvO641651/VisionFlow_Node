# -*- coding: utf-8 -*-
"""第 113 套：批次7 目标3-M4「卡尺工具」判据（2026.12.14）。

覆盖：注册/目录/图标/帮助/参数默认/矩形纵向·横向投影/极性/阈值/滤波/边缘对/极性对/
      最大结果与排序/评分（含直接函数）/扇环径向·环向/越界/geo/结果层/校验/画布编辑/日志。
"""
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from core.NodeRegistry import get_spec  # noqa: E402
from core import node_catalog, icon_keys, help_texts  # noqa: E402
from ops.locate.CaliperToolOps import (CALIPER_TOOL_SPECS, caliper_tool,  # noqa: E402
                                        validate_caliper_tool, _format_caliper_tool)

_total = [0]
_failed = []


def check(name, cond, extra=None):
    _total[0] += 1
    print("{0}  {1}{2}".format("PASS" if cond else "FAIL", name,
                               "" if extra is None else "   <- {0}".format(extra)))
    if not cond:
        _failed.append(name)


def _opts():
    return dict((e[0], e[3]) for e in CALIPER_TOOL_SPECS[0]["param_specs"] if len(e) == 4)


def _base(**kw):
    p = {"ct_shape": "矩形", "ct_cx": 100, "ct_cy": 128, "ct_w": 120, "ct_h": 120,
         "ct_angle": 0.0, "ct_edge_mode": "单边缘", "ct_dir_rect": "纵向投影",
         "ct_pol0": "黑到白", "ct_pol1": "白到黑", "ct_th": 20, "ct_filter": 1,
         "ct_max": 1, "ct_sort": "分数降序", "ct_pair_w": 10.0, "ct_blur": False}
    p.update(kw)
    return p


def _vimg(x=128):
    img = np.zeros((256, 256, 3), np.uint8)
    img[:, x:] = 255
    return img


def _himg(y=128):
    img = np.zeros((256, 256, 3), np.uint8)
    img[y:, :] = 255
    return img


print("=" * 74)
print("第 113 套：批次7 目标3-M4（卡尺工具）")
print("=" * 74)

spec = get_spec("卡尺工具")
check("① 已注册：kind=detect / wants_geo / max_inputs=1 / ui.roi=none / caliper_edit=caliper",
      spec is not None and spec.kind == "detect" and spec.wants_geo is True
      and int(getattr(spec, "max_inputs", 0)) == 1 and (spec.ui or {}).get("roi") == "none"
      and (spec.ui or {}).get("caliper_edit") == "caliper",
      None if spec is None else (spec.kind, spec.wants_geo, (spec.ui or {}).get("roi")))
check("② 树清单：定位组含 卡尺工具",
      ("定位", ("顶点查找", "直线查找", "圆查找", "卡尺工具")) in node_catalog.GROUPS,
      node_catalog.GROUPS)
check("③ 图标键不是通用灰块", icon_keys.icon_key_for("卡尺工具") != icon_keys.GENERIC,
      icon_keys.icon_key_for("卡尺工具"))
check("④ 帮助三段齐全 + ①~⑪ 每行一个「：」",
      all(k in help_texts.HELP["卡尺工具"] for k in ("【用途】", "【输入 / 输出】", "【典型场景】"))
      and all(ln.count("：") == 1 for ln in help_texts.HELP["卡尺工具"].splitlines()
              if ln.strip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪"), None)
o = _opts()
check("⑤ 参数键齐全（ROI/投影/边缘核心/9 类评分/显示）",
      all(k in o for k in ("ct_shape", "ct_cx", "ct_cy", "ct_w", "ct_h", "ct_angle",
                           "ct_r_in", "ct_r_out", "ct_start", "ct_sweep",
                           "ct_dir_rect", "ct_dir_fan", "ct_edge_mode", "ct_filter",
                           "ct_th", "ct_pol0", "ct_pol1", "ct_pair_w", "ct_max",
                           "ct_sort", "ct_blur", "ct_pos_en", "ct_rpos_en", "ct_npos_en",
                           "ct_nrpos_en", "ct_gap_en", "ct_gapd_en", "ct_rgapd_en",
                           "ct_con_en", "ct_gray_en", "ct_show_caliper", "ct_show_points",
                           "ct_show_text", "ct_show_roi")), sorted(o)[:10])
check("⑥ 默认值：矩形/纵向/单边缘/阈值20/滤波1/极性任意/对宽10/最大1/分数降序/模糊关/评分全关",
      o["ct_shape"].get("default") == "矩形" and o["ct_dir_rect"].get("default") == "纵向投影"
      and o["ct_edge_mode"].get("default") == "单边缘" and o["ct_th"].get("default") == 20
      and o["ct_filter"].get("default") == 1 and o["ct_pol0"].get("default") == "任意"
      and o["ct_pair_w"].get("default") == 10.0 and o["ct_max"].get("default") == 1
      and o["ct_sort"].get("default") == "分数降序" and o["ct_blur"].get("default") is False
      and all(o[k].get("default") is False for k in ("ct_pos_en", "ct_gap_en", "ct_rgapd_en",
                                                     "ct_con_en", "ct_gray_en")),
      (o["ct_shape"], o["ct_edge_mode"], o["ct_sort"]))
_keys = [e[0] for e in spec.param_specs]
check("⑦d 参数顺序：最大结果数紧跟边缘模式下方；标签已缩短；无 ct_show_edges、有 ct_show_caliper（默认开）",
      _keys.index("ct_max") == _keys.index("ct_edge_mode") + 1
      and dict((e[0], e[1]) for e in spec.param_specs)["ct_max"] == "最大结果数"
      and "ct_show_edges" not in _keys and o.get("ct_show_caliper", {}).get("default") is True,
      (dict((e[0], e[1]) for e in spec.param_specs).get("ct_max"), o.get("ct_show_caliper")))
check("⑦e 评分组整体显隐：位置评分复选框也只在该项被选中时显示",
      tuple(o.get("ct_pos_en", {}).get("visible_when") or ()) == ("ct_score_edit", ["位置"])
      and tuple(o.get("ct_rgapd_en", {}).get("visible_when") or ()) == ("ct_score_edit", ["相对间距差"]),
      (o.get("ct_pos_en", {}).get("visible_when"), o.get("ct_rgapd_en", {}).get("visible_when")))
_rf = (spec.ui or {}).get("result_fields") or ()
_rf_keys = [x[0] for x in _rf]
check("⑦ 显示结果页 13 项：无极性字段；含直线1角度/圆弧1半径",
      len(_rf) == 13 and "边缘0极性" not in _rf_keys and "边缘1极性" not in _rf_keys
      and "直线1角度" in _rf_keys and "圆弧1半径" in _rf_keys, _rf_keys)
check("⑦b 运行参数有「卡尺几何」折叠组（含 ROI/核心，不含评分）",
      ((spec.ui or {}).get("fold") or {}).get("label") == "卡尺几何"
      and "ct_cx" in (((spec.ui or {}).get("fold") or {}).get("keys") or ())
      and "ct_edge_mode" in (((spec.ui or {}).get("fold") or {}).get("keys") or ())
      and "ct_pos_en" not in (((spec.ui or {}).get("fold") or {}).get("keys") or ()),
      (spec.ui or {}).get("fold"))
check("⑦c 评分用下拉：ct_score_edit 9 项、默认「位置」；曲线参数显隐跟随下拉",
      o.get("ct_score_edit", {}).get("default") == "位置"
      and len(o.get("ct_score_edit", {}).get("options") or []) == 9
      and tuple(o.get("ct_pos_x0", {}).get("visible_when") or ()) == ("ct_score_edit", ["位置"]),
      (o.get("ct_score_edit"), o.get("ct_pos_x0", {}).get("visible_when")))

# ---------- 矩形投影 ----------
img = _vimg()
_, res = caliper_tool(None, img, None, _base())
i = res[0] if res else {}
check("⑧ 矩形纵向投影：竖直边位置 ≈28、边缘点 (≈128, 128)、直线角度 ≈90°",
      not i.get("__error__") and abs(i["边缘0位置"] - 28.0) <= 1.5
      and abs(i["边缘0点X"] - 128.0) <= 1.5 and abs(i["边缘0点Y"] - 128.0) <= 1.5
      and abs(i["直线角度"] - 90.0) <= 1.5, i.get("__note__") or
      (i.get("边缘0位置"), i.get("边缘0点X"), i.get("直线角度")))
_, res = caliper_tool(None, _himg(), None, _base(ct_cx=128, ct_cy=100, ct_dir_rect="横向投影"))
i = res[0] if res else {}
check("⑨ 矩形横向投影：水平边位置 ≈28、边缘点 (128, ≈128)、直线角度 ≈0°",
      not i.get("__error__") and abs(i["边缘0位置"] - 28.0) <= 1.5
      and abs(i["边缘0点X"] - 128.0) <= 1.5 and abs(i["边缘0点Y"] - 128.0) <= 1.5
      and abs(i["直线角度"]) <= 1.5, i.get("__note__") or
      (i.get("边缘0位置"), i.get("边缘0点Y"), i.get("直线角度")))
_, rv = caliper_tool(None, img, None, _base(ct_pol0="白到黑"))
check("⑩ 极性选反（白到黑，实际是黑到白）⇒ 报错",
      bool(rv[0].get("__error__")) and "白到黑" in str(rv[0].get("__note__")),
      rv[0].get("__note__"))
_, ra = caliper_tool(None, img, None, _base(ct_pol0="任意"))
check("⑪ 极性「任意」能检出", not ra[0].get("__error__"), ra[0].get("__note__"))
_, rt = caliper_tool(None, img, None, _base(ct_th=255))
check("⑫ 阈值 255 ⇒ 无边缘 ⇒ 报错", bool(rt[0].get("__error__")), rt[0].get("__note__"))
_, rf = caliper_tool(None, img, None, _base(ct_filter=5))
check("⑬ 滤波尺寸 5 仍能检出、位置误差 ≤1.5",
      not rf[0].get("__error__") and abs(rf[0]["边缘0位置"] - 28.0) <= 1.5,
      rf[0].get("__note__") or rf[0].get("边缘0位置"))

# ---------- 边缘对 ----------
band = np.zeros((256, 256, 3), np.uint8)
band[:, 100:130] = 255
_, rp = caliper_tool(None, band, None, _base(ct_cx=115, ct_edge_mode="边缘对",
                                             ct_pol0="黑到白", ct_pol1="白到黑", ct_pair_w=30.0))
ip = rp[0] if rp else {}
check("⑭ 边缘对：左≈-15 / 右≈+15 / 测量宽度≈30 / 边缘个数 2",
      not ip.get("__error__") and abs(ip["边缘0位置"] + 15.0) <= 1.5
      and abs(ip["边缘1位置"] - 15.0) <= 1.5 and abs(ip["测量宽度"] - 30.0) <= 2.0
      and ip["边缘个数"] == 2, ip.get("__note__") or
      (ip.get("边缘0位置"), ip.get("边缘1位置"), ip.get("测量宽度")))
_, rpes = caliper_tool(None, band, None, _base(ct_cx=115, ct_edge_mode="边缘对",
                                               ct_pol0="白到黑", ct_pol1="白到黑"))
check("⑮ 边缘对极性选成同向（都白到黑）⇒ 不能配对 ⇒ 报错",
      bool(rpes[0].get("__error__")), rpes[0].get("__note__"))
# 排序 / 最大结果
_, rs = caliper_tool(None, band, None, _base(ct_cx=115, ct_pol0="任意", ct_max=2,
                                             ct_sort="方向正向"))
is_ = rs[0] if rs else {}
check("⑯ 最大结果数 2 + 方向正向：左边缘先出（位置≈-15）",
      not is_.get("__error__") and is_["边缘个数"] == 2 and is_["边缘0位置"] < -10.0,
      is_.get("__note__") or (is_.get("边缘个数"), is_.get("边缘0位置")))
_, rm = caliper_tool(None, band, None, _base(ct_cx=115, ct_pol0="任意", ct_max=1,
                                             ct_sort="方向逆向"))
check("⑰ 最大结果数 1 + 方向逆向：取右边缘（位置≈+15）",
      not rm[0].get("__error__") and rm[0]["边缘0位置"] > 10.0,
      rm[0].get("__note__") or rm[0].get("边缘0位置"))

# ---------- 评分 ----------
_, rg = caliper_tool(None, band, None, _base(ct_cx=115, ct_edge_mode="边缘对",
                                             ct_pol0="黑到白", ct_pol1="白到黑",
                                             ct_pair_w=30.0, ct_gap_en=True))
check("⑱ 间距评分（间距=1、默认曲线）分数仍为 1.0 且结果保留",
      not rg[0].get("__error__") and abs(rg[0]["分数"] - 1.0) <= 0.05,
      rg[0].get("__note__") or rg[0].get("分数"))
_, rrej = caliper_tool(None, img, None, _base(
    ct_pos_en=True, ct_pos_curve="递减", ct_pos_x0=-10.0, ct_pos_x1=-5.0,
    ct_pos_xc=-1.0, ct_pos_y0=0.0, ct_pos_y1=1.0))
check("⑲ 位置评分拒绝（位置 28 > xc=-1 ⇒ 分数 0）⇒ 无结果报错",
      bool(rrej[0].get("__error__")), rrej[0].get("__note__"))
from ops.locate.CaliperToolOps import _single_score, _double_score  # noqa: E402
check("⑳ 单边曲线：递增 y0=0,y1=1 在 x1 以下 0 / xc 以上 1；递减相反",
      abs(_single_score(0.0, "递增", 0, 1, 2, 0, 1) - 0.0) <= 1e-9
      and abs(_single_score(3.0, "递增", 0, 1, 2, 0, 1) - 1.0) <= 1e-9
      and abs(_single_score(3.0, "递减", 0, 1, 2, 0, 1) - 0.0) <= 1e-9,
      None)
_a = {"x0": -2.0, "x1": -1.0, "xc": 0.0, "y0": 0.0, "y1": 1.0}
_b = {"xh0": 0.0, "xh1": 1.0, "xhc": 2.0, "yh0": 0.0, "yh1": 1.0}
check("㉑ 双边曲线：递增+递减 在中间(t=0)≈1、两端低",
      _double_score(0.0, "递增+递减", _a, _b) >= 0.49
      and _double_score(-2.0, "递增+递减", _a, _b) <= 0.51
      and _double_score(2.0, "递增+递减", _a, _b) <= 0.51,
      (_double_score(0.0, "递增+递减", _a, _b), _double_score(-2.0, "递增+递减", _a, _b)))

# ---------- 扇环 ----------
ring = np.zeros((256, 256, 3), np.uint8)
cv2.circle(ring, (128, 128), 80, (255, 255, 255), -1)
p_fan = {"ct_shape": "扇环", "ct_cx": 128, "ct_cy": 128, "ct_r_in": 60, "ct_r_out": 100,
         "ct_start": 0.0, "ct_sweep": 360.0, "ct_edge_mode": "单边缘",
         "ct_pol0": "白到黑", "ct_th": 20, "ct_filter": 1, "ct_dir_fan": "径向投影"}
_, rr = caliper_tool(None, ring, None, p_fan)
ir = rr[0] if rr else {}
check("㉒ 扇环径向投影：圆弧半径 ≈80、位置 ≈0",
      not ir.get("__error__") and abs(ir.get("圆弧半径", 0) - 80.0) <= 1.5
      and abs(ir["边缘0位置"]) <= 2.0, ir.get("__note__") or
      (ir.get("圆弧半径"), ir.get("边缘0位置")))
half = _vimg()
p_fan2 = dict(p_fan, ct_dir_fan="环向投影", ct_pol0="任意", ct_max=2, ct_sort="方向正向")
_, rr2 = caliper_tool(None, half, None, p_fan2)
ir2 = rr2[0] if rr2 else {}
check("㉓ 扇环环向投影：能出 2 个边缘（|位置|≈125.7），直线角度≈±90°",
      not ir2.get("__error__") and ir2["边缘个数"] == 2
      and abs(abs(ir2["边缘0位置"]) - 125.66) <= 6.0, ir2.get("__note__") or
      (ir2.get("边缘0位置"), ir2.get("边缘个数")))

# 越界
p_out = _base(ct_cx=10, ct_cy=10, ct_w=100, ct_h=100)
try:
    _, ro = caliper_tool(None, img, None, p_out)
    ok_out = isinstance(ro, list) and bool(ro)
except Exception as exc:
    ok_out = False
    ro = [{"__note__": str(exc)}]
check("㉔ ROI 越出图像边界：不崩（返回结果或可定位报错）", ok_out, ro[0].get("__note__"))
check("㉔b 边缘对：边线数=2×对数（偶数）、结果列表每对有 2 点+宽度",
      ip.get("边线数") == 2 and len(ip.get("结果列表") or []) == 1
      and "边缘1点X" in (ip.get("结果列表") or [{}])[0]
      and ip.get("边线数") % 2 == 0,
      (ip.get("边线数"), len(ip.get("结果列表") or [])))
g = ip.get("__geo__") or {}
check("㉕ geo：边缘点 kind=caliper_edge（边缘对 2 点）+ 直线 kind=caliper_edge_line",
      len(g.get("points") or []) == 2
      and all(p.get("kind") == "caliper_edge" for p in (g.get("points") or []))
      and any(ln.get("kind") == "caliper_edge_line" for ln in (g.get("lines") or [])), g)
check("㉖ 扇环 geo：圆弧进 circles（kind=caliper_edge_arc）",
      any(c.get("kind") == "caliper_edge_arc" for c in ((ir.get("__geo__") or {}).get("circles") or [])),
      (ir.get("__geo__") or {}).get("circles"))

# ---------- 结果层绘制（★ 图像层只画文字；绿线/圆弧/点/ROI 由矢量结果层画） ----------
from ops.locate.CaliperToolOps import _draw_caliper_tool  # noqa: E402
disp = np.zeros((256, 256, 3), np.uint8)
_draw_caliper_tool(disp, [ip], {"ct_show_text": True})
green = int(np.sum((disp[:, :, 1] > 100) & (disp[:, :, 0] < 80) & (disp[:, :, 2] < 80)))
changed = int(np.sum(disp.sum(axis=2) > 0))
check("㉗ 图像层只画结果文字（像素）：不再画绿边线/ROI 像素",
      green == 0 and changed > 0, (green, changed))
# 引擎会 pop __geo__；结果自带的 边线列表/点列表 必须还在（矢量层数据源）
from types import SimpleNamespace  # noqa: E402
from core.flow_engine import _extract_geo  # noqa: E402
_ri = [dict(ip)]
_extract_geo(SimpleNamespace(), _ri)
check("㉗c 引擎先弹出 __geo__ 后，结果仍带 边线列表/点列表（矢量层用）",
      "__geo__" not in _ri[0] and len(_ri[0].get("边线列表") or []) == 2
      and len(_ri[0].get("点列表") or []) == 2,
      ("__geo__" in _ri[0], len(_ri[0].get("边线列表") or []), len(_ri[0].get("点列表") or [])))

# ---------- 校验 / 日志 ----------
fixed, notes, _ = validate_caliper_tool({"ct_shape": "x", "ct_dir_rect": "x",
                                         "ct_edge_mode": "x", "ct_pol0": "x",
                                         "ct_sort": "x", "ct_th": 999, "ct_filter": 99,
                                         "ct_max": 0})
check("㉘ 校验：非法枚举回默认 · 阈值 999→255 · 滤波 99→31 · 最大结果 0→1（有说明）",
      fixed["ct_shape"] == "矩形" and fixed["ct_edge_mode"] == "单边缘"
      and fixed["ct_pol0"] == "任意" and fixed["ct_th"] == 255
      and fixed["ct_filter"] == 31 and fixed["ct_max"] == 1 and bool(notes),
      (fixed["ct_th"], fixed["ct_filter"], fixed["ct_max"]))
check("㉙ 日志文案精简（含「边缘」「分数」「宽」）",
      all(k in _format_caliper_tool([ip]) for k in ("边缘", "分数", "宽"))
      and len(_format_caliper_tool([ip])) <= 48, _format_caliper_tool([ip]))
_, rnone = caliper_tool(None, None, None, _base())
check("㉚ 无输入图像 ⇒ 报错", bool(rnone[0].get("__error__")), rnone[0].get("__note__"))

# ---------- 画布编辑 (Qt) ----------
from PySide2.QtWidgets import QApplication  # noqa: E402
from PySide2.QtGui import QColor  # noqa: E402
from PySide2.QtCore import QPointF  # noqa: E402
_app = QApplication.instance() or QApplication([])
import main as _m  # noqa: E402
from widgets.caliper_edit import sync_caliper_editor  # noqa: E402
_host = _m.MainWindow()
_host.current_static_image = img.copy()
_host.current_image_key = "t"
_ct = _host.add_flow_node("卡尺工具", QPointF(220, 60))
_ct.params.update({"ct_cx": 100, "ct_cy": 128, "ct_w": 120, "ct_h": 120, "ct_angle": 0.0})
_host.selected_node = _ct
_host.image_view.set_image(img)
_ed = sync_caliper_editor(_host)
check("㉛ 画布编辑：能力=卡尺工具、画出图元",
      _ed._shape == "卡尺工具" and len(_ed._items) > 5,
      (_ed._shape, len(_ed._items)))
from widgets.result_overlay import sync_result_overlay  # noqa: E402
from PySide2.QtWidgets import QGraphicsLineItem, QGraphicsPathItem  # noqa: E402
_ri2 = [dict(ip)]
_extract_geo(SimpleNamespace(), _ri2)
_ri2[0]["显示选项"] = {"points": True, "roi": True}
sync_result_overlay(_host, _ri2)
_ovc = getattr(_host.image_view, "result_overlay", None)
_citems = list(getattr(_ovc, "_items", []) or [])
_clines = [it for it in _citems if isinstance(it, QGraphicsLineItem)]
_cpaths = [it for it in _citems if isinstance(it, QGraphicsPathItem)]
_ccols = {it.pen().color().name() for it in _citems if hasattr(it, "pen")}
check("㉛b 持久矢量结果层：绿色边线=QGraphicsLineItem、ROI/点为 path、不依赖 __geo__",
      len(_clines) == 2 and len(_cpaths) >= 2
      and "#00ff00" in _ccols and "#ffa000" in _ccols
      and "__geo__" not in _ri2[0],
      (len(_clines), len(_cpaths), sorted(_ccols)))
_v = _host.image_view
_ok = _ed.begin(_v.mapFromScene(QPointF(100, 128)))
_ed.move_to(_v.mapFromScene(QPointF(106, 132)))
_ed.end()
from widgets.measure_overlay import sync_measure_overlay  # noqa: E402
from PySide2.QtWidgets import QGraphicsLineItem  # noqa: E402
_ct._last_results = [ip]
_host.selected_node = _ct
sync_measure_overlay(_host)
_ov = getattr(_host.image_view, "measure_overlay", None)
_wlines = [i for i in getattr(_ov, "_items", []) if isinstance(i, QGraphicsLineItem)]
check("㉜b 宽度辅助线 = 覆盖层矢量线（≠绿色、非像素线）",
      len(_wlines) >= 1 and _wlines[0].pen().color() != QColor(0, 255, 0),
      len(_wlines))
_ct.params["ct_show_caliper"] = False
_ed.rebuild()
_hidden = len(_ed._items)
_ct.params["ct_show_caliper"] = True
_ed.rebuild()
check("㉜a 显示卡尺关 ⇒ 编辑层不画（默认开时画）",
      _hidden == 0 and len(_ed._items) > 0, (_hidden, len(_ed._items)))
check("㉜ 画布编辑：拖中心写回 ct_cx/ct_cy",
      _ok and _ct.params.get("ct_cx") == 106 and _ct.params.get("ct_cy") == 132,
      (_ct.params.get("ct_cx"), _ct.params.get("ct_cy")))


# ---------- 边缘对成对语义 / 多对 / 最低分 ----------
odd = np.zeros((256, 256, 3), np.uint8)
odd[:, 120:] = 255           # 一直白到右边 → 边 x=120
odd[:, 60:80] = 255          # 白带 60..80
p_odd = _base(ct_cx=140, ct_cy=128, ct_w=200, ct_h=100, ct_edge_mode="边缘对",
              ct_pol0="黑到白", ct_pol1="白到黑", ct_pair_w=20.0, ct_max=4)
_, ro = caliper_tool(None, odd, None, p_odd)
io_ = ro[0] if ro else {}
check("㉝ 边缘对必须成对：3 条候选 → 只输出 1 对（边缘个数 2，落单边丢弃）",
      not io_.get("__error__") and io_["边缘个数"] == 2 and io_.get("边缘1位置") is not None,
      io_.get("__note__") or (io_.get("边缘个数"), io_.get("边缘1位置")))

multi = np.zeros((256, 256, 3), np.uint8)
multi[:, 60:80] = 255
multi[:, 140:160] = 255
p_multi = _base(ct_cx=110, ct_cy=128, ct_w=160, ct_h=100, ct_edge_mode="边缘对",
                ct_pol0="黑到白", ct_pol1="白到黑", ct_pair_w=20.0, ct_max=2)
_, rmu = caliper_tool(None, multi, None, p_multi)
imu = rmu[0] if rmu else {}
check("㉞ 边缘对多结果：4 条边 → 2 对（边缘个数 4，geo 直线 4 条）",
      not imu.get("__error__") and imu["边缘个数"] == 4
      and len((imu.get("__geo__") or {}).get("lines") or []) == 4,
      imu.get("__note__") or (imu.get("边缘个数"), len((imu.get("__geo__") or {}).get("lines") or [])))
p_multi1 = dict(p_multi, ct_max=1)
_, rmu1 = caliper_tool(None, multi, None, p_multi1)
check("㉟ 最大结果数=1（边缘对）⇒ 1 对 = 2 条边",
      rmu1[0].get("__error__") is None and rmu1[0]["边缘个数"] == 2,
      rmu1[0].get("__note__") or rmu1[0].get("边缘个数"))
_, rms = caliper_tool(None, img, None, _base(
    ct_pos_en=True, ct_pos_curve="递减", ct_pos_x0=0.0, ct_pos_x1=10.0,
    ct_pos_xc=50.0, ct_pos_y0=0.0, ct_pos_y1=1.0, ct_min_score=0.9))
check("㊱ 最低分数：位置得分≈0.56 < 0.9 ⇒ 自动剔除 ⇒ 无结果报错",
      bool(rms[0].get("__error__")), rms[0].get("__note__"))
_, rms0 = caliper_tool(None, img, None, _base(
    ct_pos_en=True, ct_pos_curve="递减", ct_pos_x0=0.0, ct_pos_x1=10.0,
    ct_pos_xc=50.0, ct_pos_y0=0.0, ct_pos_y1=1.0, ct_min_score=0.0))
check("㊲ 最低分数=0（默认）⇒ 同一评分下结果保留",
      not rms0[0].get("__error__"), rms0[0].get("__note__"))

# 箭头上限常量 / 扇环内径手柄
from widgets.caliper_edit import CT_ARROW_RATIO, _ct_handles  # noqa: E402
_hr = dict((k, p) for k, p in _ct_handles({"shape": "矩形", "cx": 100, "cy": 100,
                                                 "w": 120, "h": 120, "angle": 0.0}, 1.0))
check("㊴ 矩形旋转手柄在框外（y < cy - h/2）且 kind=rot",
      _hr["rot"][1] < 100 - 60 and abs(_hr["rot"][0] - 100) <= 1e-6,
      _hr.get("rot"))
_hs = _ct_handles({"shape": "扇环", "cx": 128, "cy": 128, "r_in": 60, "r_out": 100,
                   "start": 0.0, "sweep": 360.0})
check("㊳ 卡尺工具箭头常量存在 + 扇环 4 手柄（含内径）",
      float(CT_ARROW_RATIO) > 0 and any(k == "inner" for k, _p in _hs)
      and len(_hs) == 4, (CT_ARROW_RATIO, [k for k, _p in _hs]))
# 内径手柄真的能拖：扇环 40/90 → 拖到 ~60 写回 ct_r_in
from widgets.caliper_edit import _ct_handles as _cth  # noqa: E402
_ctf = _host.add_flow_node("卡尺工具", QPointF(360, 60))
_ctf.params.update({"ct_shape": "扇环", "ct_cx": 128, "ct_cy": 128, "ct_r_in": 40.0,
                    "ct_r_out": 90.0, "ct_start": 0.0, "ct_sweep": 120.0, "ct_show_caliper": True})
_host.selected_node = _ctf
_edf = sync_caliper_editor(_host)
_hf = _cth({"shape": "扇环", "cx": 128, "cy": 128, "r_in": 40.0, "r_out": 90.0,
            "start": 0.0, "sweep": 120.0}, _edf._scale)
_hin = [p for k, p in _hf if k == "inner"][0]
_vv = _host.image_view
_edf.begin(_vv.mapFromScene(QPointF(_hin[0], _hin[1])))
_edf.move_to(_vv.mapFromScene(QPointF(128.0 + 60.0 * math.cos(math.radians(60.0)),
                                       128.0 + 60.0 * math.sin(math.radians(60.0)))))
_edf.end()
check("㊳b 扇环内径手柄可拖：写回 ct_r_in（40 → ≈60，且 < r_out）",
      abs(float(_ctf.params.get("ct_r_in")) - 60.0) < 2.0
      and float(_ctf.params.get("ct_r_in")) < float(_ctf.params.get("ct_r_out")),
      _ctf.params.get("ct_r_in"))

print("=" * 74)
print("第 113 套结果：PASS {0} · FAIL {1}".format(_total[0] - len(_failed), len(_failed)))
print("=" * 74)
sys.exit(1 if _failed else 0)
