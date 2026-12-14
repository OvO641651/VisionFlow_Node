# -*- coding: utf-8 -*-
"""第 112 套：批次7 目标3-M3「点圆测量」判据（2026.12.14）。

覆盖：注册/目录/图标/帮助/参数默认/按坐标真值（中心/最近/最远/角度）/点在圆内·圆上·圆心/
      按圆·按参数/来源自动匹配/角度范围/缺几何文案/几何输出/日志/校验。
"""
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.NodeRegistry import get_spec  # noqa: E402
from core import node_catalog, icon_keys, help_texts  # noqa: E402
from ops.measure.PointCircleOps import (POINT_CIRCLE_SPECS, point_circle,  # noqa: E402
                                        validate_point_circle, _format_point_circle)

_total = [0]
_failed = []


def check(name, cond, extra=None):
    _total[0] += 1
    print("{0}  {1}{2}".format("PASS" if cond else "FAIL", name,
                               "" if extra is None else "   <- {0}".format(extra)))
    if not cond:
        _failed.append(name)


def _opts():
    return dict((e[0], e[3]) for e in POINT_CIRCLE_SPECS[0]["param_specs"] if len(e) == 4)


def _base(**kw):
    p = {"pc_point_mode": "按坐标", "pc_point_x": 0.0, "pc_point_y": 0.0,
         "pc_circle_mode": "按参数", "pc_cx": 10.0, "pc_cy": 0.0, "pc_radius": 3.0,
         "pc_angle_range": "-180~180"}
    p.update(kw)
    return p


print("=" * 74)
print("第 112 套：批次7 目标3-M3（点圆测量）")
print("=" * 74)

# ===================== 一、注册与参数（7 项）=====================
spec = get_spec("点圆测量")
check("① 已注册：kind=detect / wants_geo / max_inputs=2 / ui.roi=none",
      spec is not None and spec.kind == "detect" and spec.wants_geo is True
      and int(getattr(spec, "max_inputs", 1)) == 2 and (spec.ui or {}).get("roi") == "none",
      None if spec is None else (spec.kind, spec.wants_geo, getattr(spec, "max_inputs", None)))
check("② 树清单：测量组含 点圆测量",
      ("测量", ("点点测量", "点线测量", "点圆测量")) in node_catalog.GROUPS, node_catalog.GROUPS)
check("③ 图标键不是通用灰块", icon_keys.icon_key_for("点圆测量") != icon_keys.GENERIC,
      icon_keys.icon_key_for("点圆测量"))
check("④ 帮助三段齐全 + ①~⑪ 每行一个「：」",
      all(k in help_texts.HELP["点圆测量"] for k in ("【用途】", "【输入 / 输出】", "【典型场景】"))
      and all(ln.count("：") == 1 for ln in help_texts.HELP["点圆测量"].splitlines()
              if ln.strip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪"), None)
o = _opts()
check("⑤ 参数键齐全（点模式/来源/坐标/圆模式/来源/圆心半径/内径角/坐标系/角度范围/显示）",
      all(k in o for k in ("pc_point_mode", "pc_point_src", "pc_point_idx", "pc_point_x",
                           "pc_point_y", "pc_circle_mode", "pc_circle_src", "pc_circle_idx",
                           "pc_cx", "pc_cy", "pc_radius", "pc_r_in", "pc_angle_start",
                           "pc_angle_sweep", "pc_angle_range", "pc_show_text")),
      sorted(o))
check("⑥ 默认值：点=按点 / 圆=按圆 / 来源=自动 / 角度范围 -180~180",
      o["pc_point_mode"].get("default") == "按点"
      and o["pc_circle_mode"].get("default") == "按圆"
      and o["pc_point_src"].get("default") == "自动"
      and o["pc_circle_src"].get("default") == "自动"
      and o["pc_angle_range"].get("default") == "-180~180",
      (o["pc_point_mode"], o["pc_circle_mode"], o["pc_angle_range"]))
check("⑦ 显示结果页声明 10 个只读字段",
      len((spec.ui or {}).get("result_fields") or ()) == 10,
      (spec.ui or {}).get("result_fields"))

# ===================== 二、按参数真值（6 项）=====================
info = point_circle(None, None, (0, 0, 10, 10), _base())[1][0]
check("⑧ 按参数：点 (0,0)、圆 (10,0,r=3) ⇒ 中心 10 / 最近 7 / 最远 13 / 角度 180°",
      not info.get("__error__") and abs(info["中心距离"] - 10.0) <= 1e-6
      and abs(info["最近距离"] - 7.0) <= 1e-6 and abs(info["最远距离"] - 13.0) <= 1e-6
      and abs(abs(info["角度"]) - 180.0) <= 1e-6,
      (info.get("中心距离"), info.get("最近距离"), info.get("最远距离"), info.get("角度")))
g = info.get("__geo__") or {}
near = [p for p in (g.get("points") or []) if p.get("kind") == "circle_nearest"]
far = [p for p in (g.get("points") or []) if p.get("kind") == "circle_farthest"]
check("⑨ 最近点 (7,0)、最远点 (13,0)",
      near and far and abs(near[0]["x"] - 7.0) <= 1e-6 and abs(near[0]["y"]) <= 1e-6
      and abs(far[0]["x"] - 13.0) <= 1e-6,
      (near, far))
inner = point_circle(None, None, (0, 0, 10, 10), _base(pc_point_x=11.0))[1][0]
check("⑩ 点在圆内（点 (11,0)）：中心 1 / 最近 2 / 最远 4",
      abs(inner["中心距离"] - 1.0) <= 1e-6 and abs(inner["最近距离"] - 2.0) <= 1e-6
      and abs(inner["最远距离"] - 4.0) <= 1e-6,
      (inner.get("中心距离"), inner.get("最近距离"), inner.get("最远距离")))
onedge = point_circle(None, None, (0, 0, 10, 10), _base(pc_point_x=13.0))[1][0]
check("⑪ 点在圆上（点 (13,0)）：最近 0 / 最远 6",
      abs(onedge["最近距离"]) <= 1e-6 and abs(onedge["最远距离"] - 6.0) <= 1e-6,
      (onedge.get("最近距离"), onedge.get("最远距离")))
center = point_circle(None, None, (0, 0, 10, 10), _base(pc_point_x=10.0))[1][0]
check("⑫ 点在圆心（d=0）：最近=最远=半径 3 / 角度 0（不崩、不除零）",
      abs(center["中心距离"]) <= 1e-9 and abs(center["最近距离"] - 3.0) <= 1e-6
      and abs(center["最远距离"] - 3.0) <= 1e-6 and abs(center["角度"]) <= 1e-9,
      (center.get("中心距离"), center.get("最近距离"), center.get("最远距离"), center.get("角度")))
_a45 = point_circle(None, None, (0, 0, 10, 10), _base(pc_point_x=13.0, pc_point_y=-3.0))[1][0]
check("⑬ 角度定义：点相对圆心，水平向右 0°、上方为正（点 (13,-3) 在上方 ⇒ +45°）",
      abs(_a45["角度"] - 45.0) <= 1.5, _a45.get("角度"))

# ===================== 三、按圆 / 按点 / 自动来源（4 项）=====================
geo2 = {"inputs": [{"points": [], "circles": [{"cx": 10.0, "cy": 0.0, "r": 3.0}], "lines": []},
                   {"points": [{"x": 0.0, "y": 0.0}], "circles": [], "lines": []}],
        "points": [], "circles": [], "lines": []}
auto = point_circle(None, None, (0, 0, 10, 10),
                    {"pc_point_mode": "按点", "pc_point_src": "自动",
                     "pc_circle_mode": "按圆", "pc_circle_src": "自动",
                     "pc_angle_range": "-180~180"}, geo=geo2)[1][0]
check("⑭ 来源自动：点取自输入2、圆取自输入1（接反也能测）⇒ 中心 10、最近 7",
      not auto.get("__error__") and abs(auto["中心距离"] - 10.0) <= 1e-6
      and abs(auto["最近距离"] - 7.0) <= 1e-6,
      auto.get("__note__") or auto.get("中心距离"))
check("⑮ 自动匹配写提示（已自动把点/圆来源设为…）",
      any("已自动" in str(n) for n in (auto.get("提示") or [])), auto.get("提示"))
check("⑯ 按圆 + 按点（显式来源） ⇒ 中心 10",
      abs(point_circle(None, None, (0, 0, 10, 10),
                       {"pc_point_mode": "按点", "pc_point_src": "输入2", "pc_point_idx": 1,
                        "pc_circle_mode": "按圆", "pc_circle_src": "输入1", "pc_circle_idx": 1,
                        "pc_angle_range": "-180~180"}, geo=geo2)[1][0]["中心距离"] - 10.0) <= 1e-6,
      None)
geo_nocircle = {"inputs": [{"points": [], "circles": [], "lines": []},
                            {"points": [{"x": 0.0, "y": 0.0}], "circles": [], "lines": []}],
                 "points": [], "circles": [], "lines": []}
badcircle = point_circle(None, None, (0, 0, 10, 10),
                          _base(pc_circle_mode="按圆", pc_circle_src="输入1",
                                pc_point_mode="按坐标"), geo=geo_nocircle)[1][0]
check("⑰ 按圆但该路没有圆 ⇒ 报错文案带「几何 / 点数 / 圆数」",
      bool(badcircle.get("__error__")) and "圆数" in str(badcircle.get("__note__"))
      and "点数" in str(badcircle.get("__note__")),
      badcircle.get("__note__"))

# ===================== 四、角度范围 / 校验 / 日志（4 项）=====================
angbad = point_circle(None, None, (0, 0, 10, 10), _base(pc_angle_range="-90~90"))[1][0]
check("⑱ 角度范围 -90~90：点 (0,0) 角度 180° 越界 ⇒ 报错并说明",
      bool(angbad.get("__error__")) and "角度" in str(angbad.get("__note__")), angbad.get("__note__"))
fixed, notes, _ = validate_point_circle({"pc_point_mode": "x", "pc_circle_mode": "x",
                                         "pc_point_src": "x", "pc_circle_src": "x",
                                         "pc_angle_range": "x"})
check("⑲ 校验：非法枚举都回默认（有说明）",
      fixed["pc_point_mode"] == "按点" and fixed["pc_circle_mode"] == "按圆"
      and fixed["pc_point_src"] == "自动" and fixed["pc_circle_src"] == "自动"
      and fixed["pc_angle_range"] == "-180~180" and bool(notes),
      (fixed["pc_point_mode"], fixed["pc_angle_range"]))
check("⑳ 日志文案精简：含「中心」「最近」「最远」「角」且不为长串",
      all(k in _format_point_circle([info]) for k in ("中心", "最近", "最远", "角"))
      and len(_format_point_circle([info])) <= 48,
      _format_point_circle([info]))
check("㉑ 几何输出：最近/最远点进 points、圆透传进 circles",
      len(g.get("circles") or []) == 1 and abs(float(g["circles"][0]["r"]) - 3.0) <= 1e-6
      and len(g.get("points") or []) == 2,
      g)

check("㉒ pc_show_text 声明 group=display ⇒ 保留「显示结果」页（与点线/点点一致）",
      (o.get("pc_show_text") or {}).get("group") == "display", o.get("pc_show_text"))

# ★ 2026.12.14：两路都是圆查找（都同时有点+圆）⇒ 点避开圆来源，取另一路
_two_cf = {"inputs": [
    {"points": [{"x": 128.0, "y": 128.0}], "circles": [{"cx": 128.0, "cy": 128.0, "r": 60.0, "r_in": 50.0}], "lines": []},
    {"points": [{"x": 158.0, "y": 128.0}], "circles": [{"cx": 158.0, "cy": 128.0, "r": 40.0, "r_in": 30.0}], "lines": []}],
    "points": [], "circles": [], "lines": []}
_two = point_circle(None, None, (0, 0, 10, 10),
                    {"pc_point_mode": "按点", "pc_point_src": "自动",
                     "pc_circle_mode": "按圆", "pc_circle_src": "自动",
                     "pc_angle_range": "-180~180"}, geo=_two_cf)[1][0]
check("㉓ 两路都是圆查找：圆=输入1、点=输入2（中心距 30，不再同源得 0）",
      not _two.get("__error__") and abs(_two["中心距离"] - 30.0) <= 1e-6
      and abs(_two["圆半径"] - 60.0) <= 1e-6, _two.get("__note__") or _two.get("中心距离"))
check("㉔ 自动避让提示写清「避开圆来源」",
      any("避开" in str(n) for n in (_two.get("提示") or [])), _two.get("提示"))
check("㉕ 圆内径随几何 r_in：按圆 ⇒ 50（不再恒 0）",
      abs(_two["圆内径"] - 50.0) <= 1e-6, _two.get("圆内径"))
_pure = {"inputs": [
    {"points": [{"x": 128.0, "y": 128.0}], "circles": [{"cx": 128.0, "cy": 128.0, "r": 60.0, "r_in": 50.0}], "lines": []},
    {"points": [{"x": 0.0, "y": 0.0}], "circles": [], "lines": []}],
    "points": [], "circles": [], "lines": []}
_pu = point_circle(None, None, (0, 0, 10, 10),
                   {"pc_point_mode": "按点", "pc_point_src": "自动",
                    "pc_circle_mode": "按圆", "pc_circle_src": "自动",
                    "pc_angle_range": "-180~180"}, geo=_pure)[1][0]
check("㉖ 有点+没圆的那一路优先当点来源（点 (0,0)，圆 (128,128) r=60 ⇒ 中心 √(128²+128²)）",
      not _pu.get("__error__")
      and abs(_pu["中心距离"] - (128.0 ** 2 + 128.0 ** 2) ** 0.5) <= 1e-2,
      _pu.get("__note__") or _pu.get("中心距离"))

check("㉗ 参数表不含已删的 pc_coord_sys（与点点/点线测量一致，无坐标系选择）",
      "pc_coord_sys" not in o, sorted(o))

print("=" * 74)
print("第 112 套结果：PASS {0} · FAIL {1}".format(_total[0] - len(_failed), len(_failed)))
print("=" * 74)
sys.exit(1 if _failed else 0)
