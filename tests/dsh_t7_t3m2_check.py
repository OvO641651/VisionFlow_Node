# -*- coding: utf-8 -*-
"""第 109 套：批次7 目标3-M2「直线查找」判据（2026.12.13）。

覆盖：注册/能力声明/参数默认值/合成图真值/极性/角度归一化与使能/反向/几何输出/安全边界。
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.NodeRegistry import get_spec                     # noqa: E402
from core import node_catalog, icon_keys, help_texts       # noqa: E402
from ops.locate.LineFindOps import (line_find, validate_line_find,  # noqa: E402
                                    LINE_FIND_SPECS, _format_line_find)

_failed = []
_total = [0]


def check(name, cond, extra=None):
    _total[0] += 1
    tag = "PASS" if cond else "FAIL"
    print("{0}  {1}{2}".format(tag, name, "" if extra is None else "   <- {0}".format(extra)))
    if not cond:
        _failed.append(name)
    return bool(cond)


def _spec_index(key):
    for entry in LINE_FIND_SPECS[0]["param_specs"]:
        if entry[0] == key:
            return entry
    return None


def _base(**kw):
    p = {"lf_line_x1": 60, "lf_line_y1": 150, "lf_line_x2": 340, "lf_line_y2": 150,
         "lf_count": 12, "lf_height": 40, "lf_width": 3, "lf_polarity": "从白到黑",
         "lf_edge_th": 20, "lf_filter": 1, "lf_reject_pts": 3, "lf_reject_dist": 3.0,
         "lf_fit_scope": "局部", "lf_fit_mode": "最小二乘", "lf_angle_norm": True}
    p.update(kw)
    return p


def _img_edge():
    img = np.full((300, 400, 3), 255, np.uint8)
    img[150:260, 60:340] = 0
    return img


def _img_diag():
    import cv2
    img = np.full((400, 400, 3), 255, np.uint8)
    cv2.fillPoly(img, [np.array([[80, 320], [320, 80], [400, 160], [160, 400]], np.int32)], (0, 0, 0))
    return img


print("=" * 74)
print("第 109 套：批次7 目标3-M2（直线查找）")
print("=" * 74)

# ===================== 一、注册与能力（6 项）=====================
spec = get_spec("直线查找")
check("① 已注册：kind=detect / wants_geo=True / max_inputs=1 / ui.roi=none",
      spec is not None and spec.kind == "detect" and spec.wants_geo is True
      and int(getattr(spec, "max_inputs", 1)) == 1 and (spec.ui or {}).get("roi") == "none",
      None if spec is None else (spec.kind, spec.wants_geo, spec.ui))
check("② 树清单：定位组 = 顶点查找 + 直线查找",
      ("定位", ("顶点查找", "直线查找", "圆查找", "卡尺工具")) in node_catalog.GROUPS, node_catalog.GROUPS)
check("③ 图标键不是通用灰块", icon_keys.icon_key_for("直线查找") != icon_keys.GENERIC,
      icon_keys.icon_key_for("直线查找"))
check("④ 帮助文本三段齐全 + 参数段 ≥8 行",
      all(k in help_texts.HELP["直线查找"] for k in ("【用途】", "【输入 / 输出】", "【参数】"))
      and sum(1 for ln in help_texts.HELP["直线查找"].splitlines()
              if ln.strip().startswith(("①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧"))) >= 8,
      None)
check("⑤ 参数键齐全（形状/矩形/基准线/卡尺/边缘/角度/剔除/拟合/显示）",
      all(_spec_index(k) is not None for k in (
          "lf_shape", "lf_line_x1", "lf_count", "lf_height", "lf_width",
          "lf_edge_type", "lf_dir", "lf_polarity", "lf_edge_th", "lf_filter",
          "lf_reverse", "lf_angle_norm", "lf_angle_enable", "lf_reject_pts",
          "lf_reject_dist", "lf_fit_scope", "lf_fit_mode")), None)
_opts = dict((e[0], e[3]) for e in LINE_FIND_SPECS[0]["param_specs"] if len(e) == 4)
check("⑥ 关键默认值：数量 6 / 高 30 / 投影宽 5 / 阈值 20 / 滤波 1 / **极性任意** / 拟合最小二乘",
      _opts["lf_count"].get("default") == 6 and _opts["lf_height"].get("default") == 30
      and _opts["lf_width"].get("default") == 5
      and _opts["lf_edge_th"].get("default") == 20
      and _opts["lf_filter"].get("default") == 1
      and _opts["lf_polarity"].get("default") == "任意"
      and _opts["lf_fit_mode"].get("default") == "最小二乘",
      (_opts["lf_count"], _opts["lf_height"], _opts["lf_width"]))

# ===================== 二、合成图真值（6 项）=====================
img = _img_edge()
_, res = line_find(None, img, (0, 0, 400, 300), _base())
info = res[0]
check("⑦ 水平边：起点/终点 Y ≈ 150（真值 150，容差 1.5）",
      abs(float(info["直线起点Y"]) - 150.0) <= 1.5 and abs(float(info["直线终点Y"]) - 150.0) <= 1.5,
      (info.get("直线起点Y"), info.get("直线终点Y")))
check("⑧ 水平边：角度 ≈ 0°、拟合误差小、点数 = 卡尺数",
      abs(float(info["直线角度"])) <= 1.0 and float(info["拟合误差"]) <= 0.5
      and int(info["边缘点个数"]) == 12,
      (info["直线角度"], info["拟合误差"], info["边缘点个数"]))
check("⑨ 端点被裁剪在矩形 ROI 内（x ∈ [20,380]）",
      20.0 <= float(info["直线起点X"]) <= 380.0 and 20.0 <= float(info["直线终点X"]) <= 380.0,
      (info["直线起点X"], info["直线终点X"]))
check("⑩ 几何输出：geo.lines 一条、字段齐全、points 为轮廓点",
      len(info["__geo__"]["lines"]) == 1
      and all(k in info["__geo__"]["lines"][0] for k in ("x1", "y1", "x2", "y2", "angle", "error", "points")),
      info["__geo__"]["lines"][0].get("angle"))
_i_pol = line_find(None, img, (0, 0, 400, 300), _base(lf_polarity="从黑到白"))[1][0]
check("⑪ 极性选反（黑到白）⇒ **必须报错**（已删自动反向，用户 2026.12.14 拍板）",
      bool(_i_pol.get("__error__")) and "当前极性「从黑到白」" in str(_i_pol.get("__note__")),
      _i_pol.get("__note__"))
check("⑫ 任意极性：能检出该边",
      not line_find(None, img, (0, 0, 400, 300), _base(lf_polarity="任意"))[1][0].get("__error__"), None)
_i_any = line_find(None, img, (0, 0, 400, 300), _base(lf_polarity="任意"))[1][0]
check("⑫b 默认「任意」：两个方向都能检出（不依赖自动反向）",
      not _i_any.get("__error__") and not (_i_any.get("提示") or []),
      _i_any.get("__note__"))

# ===================== 三、角度 / 反向 / 使能（5 项）=====================
img2 = _img_diag()
p_diag = {"lf_rect_cx": 200, "lf_rect_cy": 200, "lf_rect_w": 360, "lf_rect_h": 360,
          "lf_line_x1": 80, "lf_line_y1": 300, "lf_line_x2": 320, "lf_line_y2": 80,
          "lf_count": 16, "lf_height": 40, "lf_width": 3, "lf_polarity": "从白到黑",
          "lf_edge_th": 20, "lf_filter": 1, "lf_angle_norm": True}
_, res_d = line_find(None, img2, (0, 0, 400, 400), p_diag)
di = res_d[0]
check("⑬ 斜边 45°：角度 ≈ 45°（容差 1°）", abs(float(di["直线角度"]) - 45.0) <= 1.0, di["直线角度"])
check("⑭ 角度归一化：输出落在 (-90, 90]",
      -90.0 < float(di["直线角度"]) <= 90.0, di["直线角度"])
_, res_rev = line_find(None, img, (0, 0, 400, 300), _base(lf_reverse=True))
ri = res_rev[0]
check("⑮ 反向：起点与终点互换（X 大小关系翻转）",
      (float(info["直线起点X"]) - float(info["直线终点X"]))
      * (float(ri["直线起点X"]) - float(ri["直线终点X"])) < 0,
      (info["直线起点X"], ri["直线起点X"]))
_, res_ng = line_find(None, img2, (0, 0, 400, 400),
                      dict(p_diag, lf_angle_enable=True, lf_angle_expect=0.0, lf_angle_tol=5.0))
check("⑯ 角度使能超差 ⇒ 角度合格=False，但**不**抛 __error__（NG 走状态）",
      res_ng[0].get("角度合格") is False and not res_ng[0].get("__error__"),
      res_ng[0].get("角度合格"))
_, res_ok = line_find(None, img, (0, 0, 400, 300),
                      _base(lf_angle_enable=True, lf_angle_expect=0.0, lf_angle_tol=5.0))
check("⑰ 角度使能合格 ⇒ 角度合格=True", res_ok[0].get("角度合格") is True, res_ok[0].get("角度合格"))

# ===================== 四、边缘类型 / 拟合 / 校验（5 项）=====================
for et in ("最强", "第一条", "最后一条", "接近中线"):
    _, r = line_find(None, img, (0, 0, 400, 300), _base(lf_edge_type=et))
    check("⑱ 边缘类型「{0}」都能出线".format(et),
          not r[0].get("__error__") and abs(float(r[0]["直线起点Y"]) - 150.0) <= 1.5,
          r[0].get("__note__") or r[0]["直线起点Y"])
for mode in ("最小二乘", "huber", "tukey"):
    _, r = line_find(None, img, (0, 0, 400, 300), _base(lf_fit_mode=mode))
    check("⑲ 拟合方式「{0}」结果一致（角度≈0、误差≤0.5）".format(mode),
          abs(float(r[0]["直线角度"])) <= 1.0 and float(r[0]["拟合误差"]) <= 0.5,
          (r[0]["直线角度"], r[0]["拟合误差"]))
fixed, notes, errors = validate_line_find(dict(_base(lf_count=9999, lf_edge_th=-5)))
check("⑳ 校验：卡尺数量 9999 → 200、阈值负数 → 0（有纠正说明）",
      fixed["lf_count"] == 200 and fixed["lf_edge_th"] == 0.0 and bool(notes), (fixed["lf_count"], fixed["lf_edge_th"]))
check("㉑ 安全：无输入 / 纯色图 ⇒ 不崩，返回 __note__",
      line_find(None, None, (0, 0, 10, 10), {})[1][0].get("__note__") is not None
      and line_find(None, np.full((50, 50, 3), 255, np.uint8), (0, 0, 50, 50), _base())[1][0].get("__note__") is not None,
      None)
check("㉒ 日志文案含「直线」与角度", "直线" in _format_line_find([info]), None)

# ===================== 五、画布编辑层（v3.2.26 遗留①）=====================
from widgets.caliper_edit import _shape_of, _lf_line_of, _lf_calipers, node_supports_caliper_edit  # noqa: E402
check("㉓ 直线查找已声明卡尺可编辑，且声明为 line_find 形态（不再靠 params 猜）",
      (LINE_FIND_SPECS[0].get("ui") or {}).get("caliper_edit") == "line_find"
      and (LINE_FIND_SPECS[0].get("ui") or {}).get("new_defaults") == "line_find", None)
check("㉔ 编辑层形状识别：lf_* 参数 ⇒ 走「直线查找」分支",
      _shape_of({"lf_rect_cx": 100, "lf_count": 6}) == "直线查找", None)
_p1, _p2 = _lf_line_of({}, (400, 300))
check("㉕ 基准线缺省 = 图像水平中间、最左到中间（x 0→200、y=150）",
      abs(_p1[1] - 150.0) <= 1 and abs(_p2[1] - 150.0) <= 1
      and abs(_p1[0] - 0.0) <= 1 and abs(_p2[0] - 200.0) <= 1, (_p1, _p2))
check("㉖ 基准线给了 4 个数 ⇒ 直接用；卡尺框按数量均布、尺寸取参数",
      _lf_line_of({"lf_line_x1": 10, "lf_line_y1": 20, "lf_line_x2": 30, "lf_line_y2": 40}, (400, 300))
      == ((10.0, 20.0), (30.0, 40.0))
      and len(_lf_calipers({"lf_count": 4, "lf_height": 30, "lf_width": 5}, (10.0, 20.0), (30.0, 40.0))) == 4, None)

from widgets.measure_overlay import LF_LINE_COLOR, LF_LINE_PX  # noqa: E402
from ops.locate.LineFindOps import _COLOR_LINE  # noqa: E402
check("㉗ 结果线：绿色（覆盖层）+ 2px；图像层兜底色同为绿（用户 2026.12.14）",
      LF_LINE_COLOR.green() >= 180 and LF_LINE_COLOR.red() < 60 and LF_LINE_COLOR.blue() < 60
      and abs(LF_LINE_PX - 2.0) < 1e-6 and _COLOR_LINE == (0, 255, 0),
      (LF_LINE_COLOR.getRgb(), LF_LINE_PX, _COLOR_LINE))
from widgets.measure_overlay import PIXEL_OFFSET  # noqa: E402
check("㉘ 覆盖层坐标口径 +0.5（数据=像素中心，绘制=画布左上角口径）",
      abs(float(PIXEL_OFFSET) - 0.5) < 1e-9, PIXEL_OFFSET)

print("=" * 74)
print("第 109 套结果：PASS {0} · FAIL {1}".format(
    _total[0] - len(_failed), len(_failed)))
print("=" * 74)
sys.exit(1 if _failed else 0)
