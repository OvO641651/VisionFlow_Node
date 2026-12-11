# -*- coding: utf-8 -*-
"""批次7 目标2-M4 落地 —— 「颜色提取」扩档判据（第 104 套）。

覆盖：
  · 单区间默认档与扩档前逐像素一致（老工程零回归）
  · 多区间并集 / 每区间独立模型（HSV / RGB / HSI / YUV 混用）
  · 反选、最小/最大面积过滤（8 连通连通域）
  · 输出掩码（255 / 0）与"保留原色"命中像素数一致
  · 区间2 的"低 > 高自动互换"、面积 min/max 互换
  · 参数显隐（区间数 / 每区间模型）、帮助文本、树位置
★ 测试图全部在内存里造，不落盘、不碰 image\\。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import cv2
import numpy as np
from PySide2.QtWidgets import QApplication

from core.NodeRegistry import KIND_PROCESS, get_spec          # noqa: E402
from core.help_texts import HELP                              # noqa: E402
from core.node_catalog import groups                          # noqa: E402
from ops.color.ColorExtractOps import run_color_extract, validate_color_extract  # noqa: E402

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


def run(img, params, roi=None):
    if roi is None:
        roi = (0, 0, img.shape[1], img.shape[0])
    out, res = run_color_extract(None, img, roi, params)
    return out, res


def pixels(plane):
    return int(cv2.countNonZero(cv2.cvtColor(plane, cv2.COLOR_BGR2GRAY) if plane.ndim == 3 else plane))


# ---- 测试图：左半红、右半蓝（BGR）----
img = np.zeros((40, 40, 3), np.uint8)
img[:, :20] = (0, 0, 255)          # 红
img[:, 20:] = (255, 0, 0)          # 蓝
red_zone = np.zeros((40, 40), bool)
red_zone[:, :20] = True
blue_zone = ~red_zone

sp = get_spec("颜色提取")
check("① 节点「颜色提取」已注册（kind=process、roi=full）",
      sp is not None and sp.kind == KIND_PROCESS and (sp.ui or {}).get("roi", "full") == "full", sp)

# ---- ② 单区间默认档 = 扩档前行为（HSV 默认红色）----
out, res = run(img, {"color_model": "HSV"})
expect = np.zeros_like(img)
expect[red_zone] = img[red_zone]
check("② 单区间默认档：红色保留、蓝色变黑（与扩档前一致）",
      np.array_equal(out, expect), None if out is None else int(np.abs(out.astype(int) - expect.astype(int)).max()))
check("② 结果 dict 带像素计数 800/1600、区间数 1",
      res and res[0].get("提取像素") == 800 and res[0].get("总像素") == 1600
      and res[0].get("区间数") == 1, res)

# ---- ③ 两区间并集（红 + 蓝，同一模型 HSV）----
two = {"range_count": "2", "color_model": "HSV",
       "color_model_2": "HSV",
       "rng2_c1_low": 100, "rng2_c1_high": 140, "rng2_c2_low": 70, "rng2_c2_high": 255,
       "rng2_c3_low": 50, "rng2_c3_high": 255}
out2, res2 = run(img, two)
check("③ 两区间并集：红 + 蓝都保留、其余（黑底）没有",
      np.array_equal(out2, img) and res2[0].get("提取像素") == 1600
      and res2[0].get("区间数") == 2, res2)
check("③ 两区间只开 1 个（range_count=1）⇒ 蓝色又被剔除",
      run(img, dict(two, range_count="1"))[1][0].get("提取像素") == 800, None)

# ---- ④ 混模型：区间1 HSV 抓红、区间2 RGB 抓蓝 ----
mixed = {"range_count": "2", "color_model": "HSV", "color_model_2": "RGB",
         "rng2_c1_low": 0, "rng2_c1_high": 100,
         "rng2_c2_low": 0, "rng2_c2_high": 100,
         "rng2_c3_low": 150, "rng2_c3_high": 255}
outm, resm = run(img, mixed)
check("④ 混模型（HSV 红 + RGB 蓝）⇒ 两块都保留", np.array_equal(outm, img) and resm[0].get("提取像素") == 1600, resm)

# ---- ⑤ HSI（H 0~255）：纯红 ⇒ H≈0 ----
hsi = {"color_model": "HSI", "hsi_h_low": 0, "hsi_h_high": 8,
       "hsi_s_low": 70, "hsi_s_high": 255, "hsi_i_low": 50, "hsi_i_high": 255}
outh, resh = run(img, hsi)
check("⑤ HSI 模型：纯红命中（H 0~8）、蓝不命中", resh[0].get("提取像素") == 800
      and np.array_equal(outh, expect), resh)

# ---- ⑥ YUV：蓝色块命中 ----
yuv = {"color_model": "YUV", "yuv_y_low": 0, "yuv_y_high": 60,
       "yuv_u_low": 200, "yuv_u_high": 255, "yuv_v_low": 80, "yuv_v_high": 140}
outy, resy = run(img, yuv)
check("⑥ YUV 模型：蓝块命中（Y/U/V 三个分量同时落在区间内）", resy[0].get("提取像素") == 800, resy)

# ---- ⑦ 反选 ----
outi, resi = run(img, {"color_model": "HSV", "invert": True})
check("⑦ 反选：命中区变黑、区间外保留原色（像素和 = 全图）",
      np.array_equal(outi, np.where(red_zone[..., None], 0, img).astype(np.uint8))
      and resi[0].get("提取像素") == 800, resi)

# ---- ⑧ / ⑨ 面积过滤 ----
blobs = np.zeros((60, 60, 3), np.uint8)
blobs[2:5, 2:5] = (0, 0, 255)        # 3×3 = 9 像素
blobs[20:50, 20:50] = (0, 0, 255)    # 30×30 = 900 像素
out_min, res_min = run(blobs, {"color_model": "HSV", "min_area": 50})
check("⑧ min_area=50：3×3 小点被去掉、30×30 大块保留",
      res_min[0].get("提取像素") == 900, res_min)
out_max, res_max = run(blobs, {"color_model": "HSV", "max_area": 50})
check("⑨ max_area=50：大块被去掉、小点保留",
      res_max[0].get("提取像素") == 9, res_max)

# ---- ⑩ 输出掩码 ----
out_mask, res_mask = run(img, {"color_model": "HSV", "output_mode": "输出掩码"})
ok_mask = (int(out_mask[0, 0, 0]) == 255 and int(out_mask[0, 39, 0]) == 0
           and np.array_equal(out_mask[..., 0], out_mask[..., 2]))
check("⑩ 输出掩码：命中=255、未命中=0、三通道同值，且命中数与保留原色版一致",
      ok_mask and res_mask[0].get("提取像素") == 800, res_mask)

# ---- ⑪ 区间2 低 > 高互换 + 面积 min/max 互换 ----
fixed, notes, errors = validate_color_extract({"range_count": "2", "color_model_2": "HSV",
                                              "rng2_c1_low": 150, "rng2_c1_high": 10,
                                              "min_area": 500, "max_area": 50})
check("⑪ 区间2 低>高自动互换 + 面积 min/max 互换 + 零错误",
      fixed.get("rng2_c1_low") == 10 and fixed.get("rng2_c1_high") == 150
      and fixed.get("min_area") == 50 and fixed.get("max_area") == 500
      and not errors and len(notes) >= 2, (fixed.get("rng2_c1_low"), fixed.get("min_area"), notes))

# ---- ⑫ 参数显隐 ----
specs = {e[0]: (e[3] or {}) for e in sp.param_specs}
vis2 = specs.get("rng2_c1_low", {}).get("visible_when")
vis3 = specs.get("rng3_c1_low", {}).get("visible_when")
vis1 = specs.get("hsv_h_low", {}).get("visible_when")
check("⑫ 参数显隐：区间2 行仅在 2/3、区间3 行仅在 3、区间1 的 HSV 行仅 HSV 模型",
      vis2 == ("range_count", ["2", "3"]) and vis3 == ("range_count", ["3"])
      and vis1 == ("color_model", ["HSV"]), (vis2, vis3, vis1))
check("⑫ 全局 5 个参数齐备（区间数 / 输出 / 反选 / 最小面积 / 最大面积）",
      all(k in specs for k in ("range_count", "output_mode", "invert", "min_area", "max_area")),
      sorted(specs)[:8])

# ---- ⑬ 帮助 / 树 / 文案 ----
help_txt = HELP.get("颜色提取", "")
check("⑬ 帮助文本写明多区间 / 反选 / 面积过滤 / 掩码",
      all(w in help_txt for w in ("区间", "反选", "面积", "掩码")), help_txt[:80])
names = []
for _g, items in groups():
    names.extend(items)
check("⑭ 树里在「颜色处理」组下", "颜色提取" in names, names[-6:])
check("⑮ 执行日志文案 = 提取到 800 个像素（50.0%）",
      sp.format_result(res) == "提取到 800 个像素（50.0%）", sp.format_result(res))

# ---- ⑯ ROI 内外 ----
roi_fixed, _ = run(img, {"color_model": "HSV"}, roi=(25, 5, 10, 10))
x, y, w, h = 25, 5, 10, 10
outer = np.ones(img.shape[:2], bool)
outer[y:y + h, x:x + w] = False
check("⑯ ROI 内按阈值、ROI 外逐像素原样",
      np.array_equal(roi_fixed[outer], img[outer])
      and int(roi_fixed[y:y + h, x:x + w].sum()) == 0, None)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for _n in FAILED:
        print("  - " + _n)
sys.exit(0 if FAIL == 0 else 1)
