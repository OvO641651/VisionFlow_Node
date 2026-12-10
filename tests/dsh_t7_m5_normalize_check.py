# -*- coding: utf-8 -*-
"""批次7 目标1-M5 首次落地 —— 「图像归一化」三档判据（第 98 套）。

测"用户能看见 / 能手算"的行为（VM 文档三档：直方图均衡化 / 直方图归一化 / 均值标准差归一化）：
  · 直方图均衡化与 cv2.equalizeHist(灰度 ROI) 逐像素一致
  · 直方图归一化：手算 LeftPos / RightPos / scale / offset 后逐像素一致
  · 均值标准差归一化：输出均值 ≈ 目标均值、标准差 ≈ 目标标准差
  · ★ 输入必须是灰度图：彩色 ⇒ 红 + 日志「请先接一个「灰度」节点」
  · ROI：统计与变换只在 ROI 内，框外逐像素等于原图
  · 各种非法参数 / 纯色图 ⇒ 红 + 日志（不崩）
★ 测试图只写内存，不落盘；不碰 image\\。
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

import main as m                                              # noqa: E402
from core.NodeRegistry import NODE_SPECS                      # noqa: E402
from core import node_catalog                                 # noqa: E402
from core.help_texts import HELP                              # noqa: E402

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


def spec():
    return NODE_SPECS.get("图像归一化")


def run(gray, roi, params):
    """gray: 2D / 3 通道同值灰度；返回 (out_bgr, results)。"""
    img = gray if gray.ndim == 3 else cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    return spec().run(None, img, roi, dict(params))


def err_text(results):
    for item in results or []:
        if isinstance(item, dict) and item.get("__error__"):
            return str(item.get("__note__") or "")
    return ""


def ch0(out):
    return out[:, :, 0]


def grad_img(h=40, w=64):
    """横向渐变 20..235（灰度），保证直方图分布可控。"""
    row = np.linspace(20, 235, w, dtype=np.float32)
    return np.tile(row, (h, 1)).astype(np.uint8)


W, H = 64, 40
FULL = (0, 0, W, H)

# ---------------- 1/2 直方图均衡化 ----------------
g = grad_img()
out, res = run(g, FULL, {"nm_type": "直方图均衡化"})
exp = cv2.equalizeHist(g)
check("① ★ 直方图均衡化 = cv2.equalizeHist(灰度) 逐像素一致",
      out is not None and np.array_equal(ch0(out), exp), None if out is None else int(np.abs(ch0(out).astype(int) - exp.astype(int)).max()))

low = np.full((H, W), 100, np.uint8)
low[:, 10:20] = 120
out_low, _ = run(low, FULL, {"nm_type": "直方图均衡化"})
check("② 低对比图 ⇒ 均衡化后方差显著变大",
      float(ch0(out_low).astype(np.float64).var()) > float(low.astype(np.float64).var()) * 4,
      (float(low.var()), float(ch0(out_low).var())))

# ---------------- 3 直方图归一化（手算） ----------------
left, right, lo, hi = 0.01, 0.01, 0, 255
hist = np.bincount(g.ravel(), minlength=256).astype(np.float64)
cdf = np.cumsum(hist) / hist.sum()
left_pos = int(np.searchsorted(cdf, left))
right_pos = int(np.searchsorted(cdf, 1.0 - right))
scale = (hi - lo) / float(right_pos - left_pos)
offset = hi - right_pos * scale
exp_norm = np.clip(g.astype(np.float64) * scale + offset, 0, 255).astype(np.uint8)
out, res = run(g, FULL, {"nm_type": "直方图归一化", "nm_left": left, "nm_right": right,
                         "nm_min": lo, "nm_max": hi})
check("③ ★ 直方图归一化：手算 LeftPos/RightPos/scale/offset ⇒ 逐像素差 ≤1",
      out is not None and int(np.abs(ch0(out).astype(int) - exp_norm.astype(int)).max()) <= 1,
      (left_pos, right_pos, round(scale, 3), round(offset, 2)) if out is None else
      int(np.abs(ch0(out).astype(int) - exp_norm.astype(int)).max()))

# ---------------- 4 彩色输入 ⇒ 红 ----------------
color = np.zeros((H, W, 3), np.uint8)
color[:, :, 2] = 200          # 纯红（通道不等）
out_c, res_c = run(color, FULL, {"nm_type": "直方图均衡化"})
check("④ ★ 彩色输入 ⇒ 红 + 日志「请先接一个「灰度」节点」，不执行",
      ("请先接一个「灰度」节点" in err_text(res_c)) or ("不是灰度" in err_text(res_c)),
      err_text(res_c))

# ---------------- 5 端到端：图片源→灰度→图像归一化 ----------------
w = m.MainWindow()
try:
    src = w.add_flow_node("图片源", __import__("PySide2.QtCore", fromlist=["QPointF"]).QPointF(60, 60))
    src.params["source_type"] = "图片"
    gray_node = w.add_flow_node("灰度", __import__("PySide2.QtCore", fromlist=["QPointF"]).QPointF(60, 160))
    norm_node = w.add_flow_node("图像归一化", __import__("PySide2.QtCore", fromlist=["QPointF"]).QPointF(60, 260))
    w.add_edge(src, gray_node)
    w.add_edge(gray_node, norm_node)
    frame = cv2.cvtColor(grad_img(32, 40), cv2.COLOR_GRAY2BGR)
    out_e2e, data_e2e, _info = w._run_flow_pipeline(frame, stop_at=norm_node)
    ok_e2e = out_e2e is not None
    for item in data_e2e or []:
        if isinstance(item, dict) and item.get("__error__"):
            ok_e2e = False
    check("⑤ ★ 端到端（图片源→灰度→图像归一化）能跑、不报错", ok_e2e, data_e2e)
finally:
    w.main_window.close()

# ---------------- 6/7/8 非法参数 ⇒ 红 ----------------
_out, res = run(g, FULL, {"nm_type": "直方图归一化", "nm_left": 0.6, "nm_right": 0.5})
check("⑥ 左端比例 + 右端比例 ≥ 1 ⇒ 红 + 日志", "必须 < 1" in err_text(res), err_text(res))

_out, res = run(g, FULL, {"nm_type": "直方图归一化", "nm_min": 200, "nm_max": 100})
check("⑦ 灰度最小值 ≥ 最大值 ⇒ 红 + 日志", "必须小于最大值" in err_text(res), err_text(res))

flat = np.full((H, W), 128, np.uint8)
_out, res = run(flat, FULL, {"nm_type": "直方图归一化"})
check("⑧ 纯色图做直方图归一化（左右端重叠）⇒ 红 + 日志", bool(err_text(res)), err_text(res))

_out, res = run(flat, FULL, {"nm_type": "均值标准差归一化", "nm_set_mean": 128, "nm_set_std": 50})
check("⑨ 纯色图做均值标准差（标准差 0）⇒ 红 + 日志「标准差为 0」",
      "标准差为 0" in err_text(res), err_text(res))

# ---------------- 10 均值标准差：均值/标准差达标 ----------------
out_m, res_m = run(g, FULL, {"nm_type": "均值标准差归一化", "nm_set_mean": 128, "nm_set_std": 50})
mm = float(ch0(out_m).mean()) if out_m is not None else -1
ss = float(ch0(out_m).std()) if out_m is not None else -1
check("⑩ ★ 均值标准差归一化：输出均值 ≈ 128、标准差 ≈ 50（容差 ≤2）",
      out_m is not None and abs(mm - 128) <= 2 and abs(ss - 50) <= 2, (round(mm, 2), round(ss, 2)))

# ---------------- 11 ROI：统计只用 ROI 内、框外不变 ----------------
roi = (8, 4, 32, 24)
out_r, _ = run(g, roi, {"nm_type": "直方图均衡化"})
same_outside = np.array_equal(out_r[:4], cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)[:4]) and \
    np.array_equal(out_r[:, :8], cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)[:, :8])
roi_exp = cv2.equalizeHist(g[4:28, 8:40])
inside_ok = np.array_equal(out_r[4:28, 8:40, 0], roi_exp)
full_out, _ = run(g, FULL, {"nm_type": "直方图均衡化"})
diff_from_full = not np.array_equal(out_r[4:28, 8:40, 0], full_out[4:28, 8:40, 0])
check("⑪ ★ ROI：统计只在 ROI 内（结果 ≠ 全图）、框外逐像素不变",
      same_outside and inside_ok and diff_from_full,
      (same_outside, inside_ok, diff_from_full))

# ---------------- 12 参数可见性 ----------------
ps = {p[0]: p[3] for p in spec().param_specs}
vis = lambda k: ps[k].get("visible_when")
check("⑫ 三档参数可见性（均衡化无参数 / 归一化 4 项 / 均值标准差 2 项）",
      vis("nm_left") == ("nm_type", ["直方图归一化"]) and
      vis("nm_min") == ("nm_type", ["直方图归一化"]) and
      vis("nm_set_mean") == ("nm_type", ["均值标准差归一化"]) and
      vis("nm_set_std") == ("nm_type", ["均值标准差归一化"]) and
      vis("nm_type") is None,
      (vis("nm_left"), vis("nm_set_mean")))

# ---------------- 13 树序 + 帮助 ----------------
order = list(dict(node_catalog.groups()).get("图像处理", ())) if hasattr(node_catalog, "groups") else []
idx = order.index("图像归一化") if "图像归一化" in order else -1
ok_order = idx > 0 and order[idx - 1] == "仿射变换" and order[idx + 1] == "灰度"
check("⑬ 树里「图像归一化」在 仿射变换 之后、灰度 之前（拼音 gui）", ok_order, (idx, order[max(0, idx - 1):idx + 2]))

helptext = HELP.get("图像归一化", "")
check("⑭ 帮助文本：写明必须灰度、参数 ①~⑦ 独占行",
      ("灰度" in helptext and "①" in helptext and "⑦" in helptext and "直方图均衡化" in helptext),
      len(helptext))

check("⑮ ui 声明：roi=full（支持 ROI 绘制/继承）", (spec().ui or {}).get("roi") == "full", spec().ui)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
