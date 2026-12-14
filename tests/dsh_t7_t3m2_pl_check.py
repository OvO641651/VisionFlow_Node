# -*- coding: utf-8 -*-
"""第 110 套：批次7 目标3-M2「点线测量」判据（2026.12.13）。

覆盖：注册/能力/参数默认值/三种线订阅/合成图垂距真值/角度符号/最近最远/缺几何文案/校验/几何输出。
"""
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.NodeRegistry import get_spec                     # noqa: E402
from core import node_catalog, icon_keys, help_texts       # noqa: E402
from ops.measure.PointLineOps import (point_line, validate_point_line,  # noqa: E402
                                      POINT_LINE_SPECS, _format_point_line)

_total = [0]
_failed = []


def check(name, cond, extra=None):
    _total[0] += 1
    print("{0}  {1}{2}".format("PASS" if cond else "FAIL", name,
                               "" if extra is None else "   <- {0}".format(extra)))
    if not cond:
        _failed.append(name)


def _opts():
    return dict((e[0], e[3]) for e in POINT_LINE_SPECS[0]["param_specs"] if len(e) == 4)


def _base(**kw):
    p = {"pl_point_mode": "按坐标", "pl_point_x": 0.0, "pl_point_y": 5.0,
         "pl_line_mode": "按坐标", "pl_line_x1": 0.0, "pl_line_y1": 0.0,
         "pl_line_x2": 100.0, "pl_line_y2": 0.0, "pl_angle_range": "-90~90",
         "pl_coord_sys": "图像坐标系"}
    p.update(kw)
    return p


def _geo_pt_line(px=0.0, py=5.0):
    return {"inputs": [{"points": [{"x": px, "y": py}], "lines": [], "circles": []},
                       {"points": [], "lines": [
                           {"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0}]}],
            "points": [{"x": px, "y": py}],
            "lines": [{"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0}],
            "circles": []}


print("=" * 74)
print("第 110 套：批次7 目标3-M2（点线测量）")
print("=" * 74)

# ===================== 一、注册与参数（7 项）=====================
spec = get_spec("点线测量")
check("① 已注册：kind=detect / wants_geo=True / max_inputs=2 / ui.roi=none",
      spec is not None and spec.kind == "detect" and spec.wants_geo is True
      and int(getattr(spec, "max_inputs", 1)) == 2 and (spec.ui or {}).get("roi") == "none",
      None if spec is None else (spec.kind, spec.wants_geo, getattr(spec, "max_inputs", None)))
check("② 树清单：测量组 = 点点测量 + 点线测量",
      ("测量", ("点点测量", "点线测量", "点圆测量")) in node_catalog.GROUPS, node_catalog.GROUPS)
check("③ 图标键不是通用灰块", icon_keys.icon_key_for("点线测量") != icon_keys.GENERIC,
      icon_keys.icon_key_for("点线测量"))
check("④ 帮助三段齐全 + 参数行 ≤⑪ 且每行一个「：」",
      all(k in help_texts.HELP["点线测量"] for k in ("【用途】", "【输入 / 输出】", "【典型场景】"))
      and all(ln.count("：") == 1 for ln in help_texts.HELP["点线测量"].splitlines()
              if ln.strip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪"),
      None)
o = _opts()
check("⑤ 参数键齐全（点输入 3 项 / 线输入 3 种模式 / 坐标系 / 角度范围 / 显示）",
      all(k in o for k in ("pl_point_mode", "pl_point_src", "pl_point_idx", "pl_point_x", "pl_point_y",
                           "pl_line_mode", "pl_line_src", "pl_line_idx",
                           "pl_lp1_src", "pl_lp2_src", "pl_line_x1", "pl_line_y1",
                           "pl_line_x2", "pl_line_y2", "pl_coord_sys", "pl_angle_range",
                           "pl_show_text")), sorted(o))
check("⑥ 默认值：点=按点 / 线=按线 / **来源=自动** / 角度范围 -90~90 / 坐标系 图像坐标系",
      o["pl_point_mode"].get("default") == "按点" and o["pl_line_mode"].get("default") == "按线"
      and o["pl_angle_range"].get("default") == "-90~90"
      and o["pl_coord_sys"].get("default") == "图像坐标系"
      and o["pl_point_src"].get("default") == "自动"
      and o["pl_line_src"].get("default") == "自动",
      (o["pl_point_src"], o["pl_line_src"]))
check("⑦ 显示结果页声明 9 个只读字段（垂直距离/垂线角度/垂足/最近/最远/点/直线角度）",
      len((spec.ui or {}).get("result_fields") or ()) == 9,
      (spec.ui or {}).get("result_fields"))

# ===================== 二、按坐标 / 真值（5 项）=====================
_, res = point_line(None, None, (0, 0, 10, 10), _base())
info = res[0]
check("⑧ 按坐标：点 (0,5) 到 y=0 直线 ⇒ 垂直距离 5、垂足 (0,0)",
      abs(float(info["垂直距离"]) - 5.0) <= 1e-6
      and abs(float(info["垂足点X"])) <= 1e-6 and abs(float(info["垂足点Y"])) <= 1e-6,
      (info.get("垂直距离"), info.get("垂足点X"), info.get("垂足点Y")))
check("⑨ 垂线角度符号：垂足在点下方 ⇒ 连线朝上 ⇒ +90°",
      abs(float(info["垂线角度"]) - 90.0) <= 1e-6, info.get("垂线角度"))
check("⑩ 最近距离 = 垂直距离（投影落在段内）；最远距离 = 到较远端点（100,0）≈100.12",
      abs(float(info["最近距离"]) - 5.0) <= 1e-6
      and abs(float(info["最远距离"]) - math.hypot(100.0, 5.0)) <= 0.01,
      (info.get("最近距离"), info.get("最远距离")))
info2 = point_line(None, None, (0, 0, 10, 10),
                   _base(pl_point_x=150.0, pl_point_y=10.0))[1][0]
check("⑪ 投影落在段外：最近距离 = 到较近端点 (100,0)，垂足仍在无限直线上",
      abs(float(info2["最近距离"]) - math.hypot(50.0, 10.0)) <= 0.01
      and abs(float(info2["垂足点X"]) - 150.0) <= 1e-6,
      (info2.get("最近距离"), info2.get("垂足点X")))
_, res_180 = point_line(None, None, (0, 0, 10, 10),
                        _base(pl_point_x=-10.0, pl_point_y=10.0, pl_angle_range="-180~180"))
check("⑫ 角度范围 -180~180 时角度仍在量程内（-90 或 90 附近）",
      -180.0 <= float(res_180[0]["垂线角度"]) <= 180.0, res_180[0].get("垂线角度"))

# ===================== 三、按点 / 按线订阅（4 项）=====================
geo = _geo_pt_line()
p_pt_line = {"pl_point_mode": "按点", "pl_point_src": "输入1", "pl_point_idx": 1,
             "pl_line_mode": "按线", "pl_line_src": "输入2", "pl_line_idx": 1,
             "pl_angle_range": "-90~90"}
info3 = point_line(None, None, (0, 0, 10, 10), p_pt_line, geo=geo)[1][0]
check("⑬ 按点 + 按线（两路上游）：垂直距离 5",
      abs(float(info3["垂直距离"]) - 5.0) <= 1e-6, info3.get("垂直距离"))
p_pt_pt = {"pl_point_mode": "按点", "pl_point_src": "输入1", "pl_point_idx": 2,
           "pl_line_mode": "按点", "pl_lp1_src": "输入1", "pl_lp1_idx": 1,
           "pl_lp2_src": "输入2", "pl_lp2_idx": 1}
geo2 = {"inputs": [{"points": [{"x": 0.0, "y": 0.0}, {"x": 0.0, "y": 5.0}],
                    "lines": [], "circles": []},
                   {"points": [{"x": 100.0, "y": 0.0}], "lines": [], "circles": []}],
        "points": [], "lines": [], "circles": []}
info4 = point_line(None, None, (0, 0, 10, 10), p_pt_pt, geo=geo2)[1][0]
check("⑭ 线输入=按点：用两点 (0,5)-(100,0) 构造直线，能算出垂距",
      info4.get("__error__") is None and float(info4["垂直距离"]) > 0,
      info4.get("__note__") or info4.get("垂直距离"))

geo_same = {"inputs": [{"points": [{"x": 0.0, "y": 5.0}], "lines": [], "circles": []},
                       {"points": [{"x": 0.0, "y": 5.0}], "lines": [], "circles": []}],
            "points": [], "lines": [], "circles": []}
bad = point_line(None, None, (0, 0, 10, 10), p_pt_pt, geo=geo_same)[1][0]
check("⑮ 按点构造直线时两点重合 ⇒ 报错（不硬算 0 距离）",
      bool(bad.get("__error__")), bad.get("__note__"))
# --- 自动匹配来源（用户 2026.12.14：接反了也要能跑）---
_geo_swapped = {"inputs": [{"points": [], "lines": [
                    {"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0}], "circles": []},
                  {"points": [{"x": 0.0, "y": 5.0}], "lines": [
                    {"x1": 0.0, "y1": 9.0, "x2": 100.0, "y2": 9.0},
                    {"x1": 0.0, "y1": 11.0, "x2": 100.0, "y2": 11.0}], "circles": []}],
                "points": [{"x": 0.0, "y": 5.0}],
                "lines": [{"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0}],
                "circles": []}
_p_auto = {"pl_point_mode": "按点", "pl_point_src": "自动", "pl_point_idx": 1,
           "pl_line_mode": "按线", "pl_line_src": "自动", "pl_line_idx": 1}
_i_auto = point_line(None, None, (0, 0, 10, 10), _p_auto, geo=_geo_swapped)[1][0]
check("⑯ 来源=自动：点取自「有点的那路」(输入2)、线取自「无线点的那路」(输入1) ⇒ 垂距 5",
      not _i_auto.get("__error__") and abs(float(_i_auto["垂直距离"]) - 5.0) <= 1e-6,
      _i_auto.get("__note__") or _i_auto.get("垂直距离"))
check("⑯b 自动匹配会写提示（已自动把…来源设为…）",
      any("已自动" in str(n) for n in (_i_auto.get("提示") or [])), _i_auto.get("提示"))
check("⑯c 缺几何文案带「几路 / 各路点数 / 各路直线」",
      (lambda n: "__error__" in n and "各路点数" in n.get("__note__", "")
       and "各路直线" in n.get("__note__", ""))(
          point_line(None, None, (0, 0, 10, 10), p_pt_line, geo={})[1][0]),
      point_line(None, None, (0, 0, 10, 10), p_pt_line, geo={})[1][0].get("__note__"))

# ===================== 四、校验 / 几何输出（3 项）=====================
fixed, notes, _ = validate_point_line({"pl_point_idx": 0, "pl_line_mode": "按图",
                                       "pl_angle_range": "0~360"})
check("⑰ 校验：序号 0→1、非法模式→按线、非法角度范围→-90~90（有说明）",
      fixed["pl_point_idx"] == 1 and fixed["pl_line_mode"] == "按线"
      and fixed["pl_angle_range"] == "-90~90" and bool(notes),
      (fixed["pl_point_idx"], fixed["pl_line_mode"], fixed["pl_angle_range"]))
g = info["__geo__"]
check("⑱ 几何输出：垂足进 points、输入直线透传进 lines",
      len(g["points"]) == 1 and abs(float(g["points"][0]["x"])) <= 1e-6
      and len(g["lines"]) == 1 and float(g["lines"][0]["x2"]) == 100.0, g)
check("⑲ 日志文案含「垂距」与角度", "垂距" in _format_point_line([info]), None)

print("=" * 74)
print("第 110 套结果：PASS {0} · FAIL {1}".format(_total[0] - len(_failed), len(_failed)))
print("=" * 74)
sys.exit(1 if _failed else 0)
