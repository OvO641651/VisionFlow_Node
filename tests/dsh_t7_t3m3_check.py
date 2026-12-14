# -*- coding: utf-8 -*-
"""第 111 套：批次7 目标3-M3「圆查找」判据（2026.12.14）。

覆盖：注册/目录/图标/帮助/参数键与默认值/合成圆真值/边缘类型/极性/阈值/滤波/剔除/
      初定位/拟合三法/半径合格/无圆报错/几何输出/校验/日志。
"""
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from core.NodeRegistry import get_spec  # noqa: E402
from core import node_catalog, icon_keys, help_texts  # noqa: E402
from ops.locate.CircleFindOps import (CIRCLE_FIND_SPECS, circle_find,  # noqa: E402
                                      validate_circle_find, _format_circle_find,
                                      _draw_circle_find)

_total = [0]
_failed = []


def check(name, cond, extra=None):
    _total[0] += 1
    print("{0}  {1}{2}".format("PASS" if cond else "FAIL", name,
                               "" if extra is None else "   <- {0}".format(extra)))
    if not cond:
        _failed.append(name)


def _opts():
    return dict((e[0], e[3]) for e in CIRCLE_FIND_SPECS[0]["param_specs"] if len(e) == 4)


def _base(**kw):
    p = {"cf_cx": 128, "cf_cy": 128, "cf_radius": 60, "cf_height": 20,
         "cf_count": 36, "cf_width": 3, "cf_polarity": "任意",
         "cf_edge_type": "最强", "cf_edge_th": 20, "cf_filter": 1,
         "cf_reject_pts": 3, "cf_reject_dist": 3.0,
         "cf_coarse": False, "cf_fit_init": "局部", "cf_fit_mode": "最小二乘"}
    p.update(kw)
    return p


def _disk(radius=60, center=(128, 128), size=(256, 256)):
    img = np.zeros((size[1], size[0], 3), np.uint8)
    cv2.circle(img, center, radius, (255, 255, 255), -1)
    return img


print("=" * 74)
print("第 111 套：批次7 目标3-M3（圆查找）")
print("=" * 74)

# ===================== 一、注册与参数（8 项）=====================
spec = get_spec("圆查找")
check("① 已注册：kind=detect / wants_geo / ui.roi=none / caliper_edit=circle_find",
      spec is not None and spec.kind == "detect" and spec.wants_geo is True
      and (spec.ui or {}).get("roi") == "none"
      and (spec.ui or {}).get("caliper_edit") == "circle_find",
      None if spec is None else (spec.kind, spec.wants_geo, (spec.ui or {}).get("roi")))
check("② 树清单：定位组含 圆查找", ("定位", ("顶点查找", "直线查找", "圆查找", "卡尺工具")) in node_catalog.GROUPS,
      node_catalog.GROUPS)
check("③ 图标键不是通用灰块", icon_keys.icon_key_for("圆查找") != icon_keys.GENERIC,
      icon_keys.icon_key_for("圆查找"))
check("④ 帮助三段齐全 + ①~⑪ 每行一个「：」",
      all(k in help_texts.HELP["圆查找"] for k in ("【用途】", "【输入 / 输出】", "【典型场景】"))
      and all(ln.count("：") == 1 for ln in help_texts.HELP["圆查找"].splitlines()
              if ln.strip()[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪"), None)
o = _opts()
check("⑤ 参数键齐全（圆心/内外径/角度/数量/宽度/边缘/剔除/初定位/拟合/判断/显示）",
      all(k in o for k in ("cf_cx", "cf_cy", "cf_radius", "cf_height", "cf_angle_start",
                           "cf_angle_sweep", "cf_count", "cf_width", "cf_edge_type",
                           "cf_polarity", "cf_edge_th", "cf_filter", "cf_reject_pts",
                           "cf_reject_dist", "cf_coarse", "cf_downsample",
                           "cf_fit_init", "cf_fit_mode", "cf_judge_r", "cf_r_min",
                           "cf_r_max", "cf_show_caliper", "cf_show_points",
                           "cf_show_text", "cf_show_roi")), sorted(o))
check("⑥ 默认值：圆心=-1(自动) · 半径40 · 高20 · 数量10 · 宽10 · 极性任意 · 阈值20 · 滤波1 · 拟合最小二乘/局部 · 初定位关",
      o["cf_cx"].get("default") == -1 and o["cf_cy"].get("default") == -1
      and o["cf_radius"].get("default") == 40 and o["cf_height"].get("default") == 20
      and o["cf_count"].get("default") == 10 and o["cf_width"].get("default") == 10
      and o["cf_polarity"].get("default") == "任意" and o["cf_edge_th"].get("default") == 20
      and o["cf_filter"].get("default") == 1
      and o["cf_fit_mode"].get("default") == "最小二乘"
      and o["cf_fit_init"].get("default") == "局部"
      and o["cf_coarse"].get("default") is False,
      (o["cf_count"], o["cf_width"], o["cf_radius"], o["cf_polarity"]))
check("⑦ 显示结果页声明 9 个只读字段", len((spec.ui or {}).get("result_fields") or ()) == 9,
      (spec.ui or {}).get("result_fields"))
_r8 = circle_find(None, _disk(28, (64, 48), (128, 96)), (0, 0, 128, 96),
                   {"cf_radius": -1, "cf_height": -1})[1][0]
check("⑧ 显式 -1（自动）在 128×96 图上自动解析为居中/自动半径",
      not _r8.get("__error__") and abs(_r8.get("圆心X", 0) - 63.5) <= 1.5
      and abs(_r8.get("圆心Y", 0) - 47.5) <= 1.5 and abs(_r8.get("圆半径", 0) - 28) <= 2,
      _r8.get("__note__") or (_r8.get("圆心X"), _r8.get("圆半径")))

# ===================== 二、合成圆与算法（7 项）=====================
img = _disk(60)
_, res = circle_find(None, img, (0, 0, 256, 256), _base())
r = res[0] if res else {}
check("⑨ 合成圆 r=60：圆心 (128,128) 误差 ≤1px、半径误差 ≤1px",
      not r.get("__error__") and abs(r.get("圆心X", 0) - 128) <= 1
      and abs(r.get("圆心Y", 0) - 128) <= 1 and abs(r.get("圆半径", 0) - 60) <= 1,
      r.get("__note__") or (r.get("圆心X"), r.get("圆心Y"), r.get("圆半径")))
check("⑩ 亚像素：半径误差 ≤0.5px、拟合误差小、边缘点 36",
      abs(r.get("圆半径", 0) - 60) <= 0.5 and r.get("拟合误差", 9) <= 0.5
      and r.get("边缘点个数") == 36,
      (r.get("拟合误差"), r.get("边缘点个数")))

# 双边缘图：黑→白在 r=40，白→黑在 r=60
ring = np.zeros((256, 256, 3), np.uint8)
cv2.circle(ring, (128, 128), 60, (255, 255, 255), -1)
cv2.circle(ring, (128, 128), 40, (0, 0, 0), -1)
_, rf = circle_find(None, ring, (0, 0, 256, 256),
                    _base(cf_radius=55, cf_height=50, cf_edge_type="第一条", cf_polarity="任意"))
_, rl = circle_find(None, ring, (0, 0, 256, 256),
                    _base(cf_radius=55, cf_height=50, cf_edge_type="最后一条", cf_polarity="任意"))
check("⑪ 边缘类型：第一条 ≈ r=40、最后一条 ≈ r=60（双边缘图）",
      not rf[0].get("__error__") and not rl[0].get("__error__")
      and abs(rf[0].get("圆半径", 0) - 40) <= 1.5 and abs(rl[0].get("圆半径", 0) - 60) <= 1.5,
      (rf[0].get("圆半径"), rl[0].get("圆半径")))
_, rpol = circle_find(None, img, (0, 0, 256, 256), _base(cf_polarity="白到黑"))
check("⑫ 极性：白盘黑底 ⇒ 「白到黑」能检出", not rpol[0].get("__error__"),
      rpol[0].get("__note__"))
_, rbad = circle_find(None, img, (0, 0, 256, 256), _base(cf_polarity="黑到白"))
check("⑬ 极性选反（黑到白）⇒ 报错 + 可定位文案（含极性与有效点数）",
      bool(rbad[0].get("__error__")) and "黑到白" in str(rbad[0].get("__note__"))
      and "有效点" in str(rbad[0].get("__note__")), rbad[0].get("__note__"))
_, rth = circle_find(None, img, (0, 0, 256, 256), _base(cf_edge_th=255))
check("⑭ 阈值 255 ⇒ 无边缘点 ⇒ 报错", bool(rth[0].get("__error__")), rth[0].get("__note__"))
_, rflt = circle_find(None, img, (0, 0, 256, 256), _base(cf_filter=5))
check("⑮ 滤波尺寸 5 仍能检出、误差可控",
      not rflt[0].get("__error__") and abs(rflt[0].get("圆半径", 0) - 60) <= 1.5,
      rflt[0].get("__note__") or rflt[0].get("圆半径"))

# ===================== 三、初定位 / 拟合 / 判断（5 项）=====================
_, rco = circle_find(None, img, (0, 0, 256, 256), _base(cf_coarse=True, cf_downsample=2))
check("⑯ 初定位开 + 下采样 2：仍检出、半径误差 ≤1.5",
      not rco[0].get("__error__") and abs(rco[0].get("圆半径", 0) - 60) <= 1.5,
      rco[0].get("__note__") or rco[0].get("圆半径"))
_, rglob = circle_find(None, img, (0, 0, 256, 256), _base(cf_fit_init="全局"))
check("⑰ 全局初始拟合可检出", not rglob[0].get("__error__") and abs(rglob[0].get("圆半径", 0) - 60) <= 1,
      rglob[0].get("__note__"))
check("⑱ 拟合方式 huber / tukey 均可跑（不报错）",
      all(not circle_find(None, img, (0, 0, 256, 256), _base(cf_fit_mode=m))[1][0].get("__error__")
          for m in ("huber", "tukey")), None)
_, rng = circle_find(None, img, (0, 0, 256, 256), _base(cf_judge_r=True, cf_r_min=100.0, cf_r_max=200.0))
check("⑲ 半径合格：r=60 < 最小 100 ⇒ 半径合格=False，但**不抛 __error__**（NG 不走错误）",
      not rng[0].get("__error__") and rng[0].get("半径合格") is False,
      (rng[0].get("半径合格"), rng[0].get("__note__")))
_, rempty = circle_find(None, np.zeros((256, 256, 3), np.uint8), (0, 0, 256, 256), _base())
check("⑳ 全黑图 ⇒ 报「有效边缘点不足 3 个」", bool(rempty[0].get("__error__"))
      and "有效边缘点不足 3" in str(rempty[0].get("__note__")), rempty[0].get("__note__"))

# ===================== 四、扇环 / 几何 / 校验（4 项）=====================
_, rsector = circle_find(None, img, (0, 0, 256, 256), _base(cf_angle_sweep=180.0))
check("㉑ 角度范围 180°（扇环）仍可拟合圆（圆心/半径误差 ≤2px）",
      not rsector[0].get("__error__") and abs(rsector[0].get("圆心X", 0) - 128) <= 2
      and abs(rsector[0].get("圆半径", 0) - 60) <= 2,
      rsector[0].get("__note__") or rsector[0].get("圆心X"))
g = r.get("__geo__") or {}
check("㉒ 几何输出：circles 1 个（带 r_in=50/start/sweep）+ 圆心进 points（kind=circle_center）",
      len(g.get("circles") or []) == 1 and abs(float(g["circles"][0]["r"]) - 60) <= 1
      and abs(float(g["circles"][0].get("r_in", -1)) - 50) <= 1e-6
      and "start" in g["circles"][0] and "sweep" in g["circles"][0]
      and any(p.get("kind") == "circle_center" for p in (g.get("points") or [])), g)
check("㉓ 日志文案含「圆心」与「半径」", "圆心" in _format_circle_find([r]) and "半径" in _format_circle_find([r]), None)
fixed, notes, _ = validate_circle_find({"cf_count": 1, "cf_edge_type": "x", "cf_polarity": "x",
                                        "cf_fit_mode": "x", "cf_fit_init": "x",
                                        "cf_angle_sweep": 0, "cf_edge_th": 999})
check("㉔ 校验：数量 1→3 · 非法枚举→默认 · 角度 0→1 · 阈值 999→255（有说明）",
      fixed["cf_count"] == 3 and fixed["cf_edge_type"] == "最强"
      and fixed["cf_polarity"] == "任意" and fixed["cf_fit_mode"] == "最小二乘"
      and fixed["cf_angle_sweep"] == 1.0 and fixed["cf_edge_th"] == 255 and bool(notes),
      (fixed["cf_count"], fixed["cf_angle_sweep"], fixed["cf_edge_th"]))

check("㉕ 运行参数有「ROI 形状」且唯一选项 = 圆+基准圆（对齐直线查找）",
      o.get("cf_shape", {}).get("options") == ["圆+基准圆"]
      and o.get("cf_shape", {}).get("default") == "圆+基准圆", o.get("cf_shape"))

# —— 顶点箭头机制（不钉具体比例值，只保证"随缩放"这个机制）——
from PySide2.QtWidgets import QApplication, QGraphicsScene  # noqa: E402
from PySide2.QtGui import QColor  # noqa: E402
from widgets.caliper_edit import CaliperEditor  # noqa: E402
_app = QApplication.instance() or QApplication([])
_scene = QGraphicsScene()
_ed = CaliperEditor.__new__(CaliperEditor)
_ed._items = []
_ed._add_arrow(_scene, (10, 10), (1, 0), QColor(0, 0, 0), scale_with_zoom=True, size_scene=7.0)
_a_scaled = _ed._items[-1]
_ed._add_arrow(_scene, (10, 10), (1, 0), QColor(0, 0, 0), scale_with_zoom=False)
_a_fixed = _ed._items[-1]
check("㉖ 顶点箭头机制：随缩放=True 时无 IgnoresTransformations（不钉比例数值，只锁机制）",
      not bool(_a_scaled.flags() & _a_scaled.ItemIgnoresTransformations)
      and bool(_a_fixed.flags() & _a_fixed.ItemIgnoresTransformations), None)

check("㉗ 参数表不含已删的 cf_coarse_sens（圆定位敏感度——本项目算法未使用）",
      "cf_coarse_sens" not in o, sorted(o))

# —— 结果层（图像层）绘制：结果圆/圆心常显；检测区域/轮廓点/文字按开关 ——
import numpy as _np  # noqa: E402
_d1 = _np.zeros((256, 256, 3), _np.uint8)
_draw_circle_find(_d1, [r], dict(_base(), cf_show_roi=False, cf_show_points=False,
                                  cf_show_text=False))
_green1 = int(_np.sum((_d1[:, :, 1] > 100) & (_d1[:, :, 0] < 80) & (_d1[:, :, 2] < 80)))
_red1 = int(_np.sum((_d1[:, :, 2] > 150) & (_d1[:, :, 1] < 80)))
_d2 = _np.zeros((256, 256, 3), _np.uint8)
_draw_circle_find(_d2, [r], dict(_base(), cf_show_roi=True, cf_show_points=True,
                                  cf_show_text=True))
_orange = int(_np.sum((_d2[:, :, 0] < 80) & (_d2[:, :, 1] > 100) & (_d2[:, :, 2] > 150)))
check("㉘ 结果层：常显绿色结果圆 + 红色圆心；开「检测区域」后出现橙黄外接圆",
      _green1 > 0 and _red1 > 0 and _orange > 0, (_green1, _red1, _orange))

print("=" * 74)
print("第 111 套结果：PASS {0} · FAIL {1}".format(_total[0] - len(_failed), len(_failed)))
print("=" * 74)
sys.exit(1 if _failed else 0)
