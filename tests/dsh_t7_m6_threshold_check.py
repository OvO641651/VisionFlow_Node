# -*- coding: utf-8 -*-
"""批次7 目标1-M6 第 1 次落地 —— 「二值化」扩 4 档判据（第 99 套）。

原有 3 档（固定阈值 / Otsu / 自适应）**零回归**；新增 4 档照 VisionMaster 文档：
  · 硬阈值（区间）：low<=gray<=high ⇒ 前景；**low > high ⇒ 区间外为前景**（VM 的反转语义）
  · 均值二值化：diff = gray − boxFilter；按「比较类型 + 阈值偏移量」判定前景
  · 高斯二值化：diff = gray − GaussianBlur；同上
  · Sauvola：th = m·(1 + k·(std/r − 1))；亮背景 gray>th、暗背景 gray<th ⇒ 前景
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

import main as m                                              # noqa: E402
from core.NodeRegistry import get_spec                        # noqa: E402
from core.help_texts import HELP                              # noqa: E402
from ops.process.ThresholdOps import threshold, _run_threshold  # noqa: E402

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


def make_gradient(h=40, w=60):
    """0~255 横向渐变的三通道图（灰度值随 x 变化，便于手算）。"""
    g = np.tile(np.linspace(0, 255, w, dtype=np.uint8), (h, 1))
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def make_gray_only(h=40, w=60):
    return np.tile(np.linspace(0, 255, w, dtype=np.uint8), (h, 1))


def make_blobs(h=60, w=80):
    """一半暗、一半亮，带噪声（Sauvola / 均值用）。"""
    rng = np.random.RandomState(7)
    g = np.zeros((h, w), np.uint8)
    g[:, : w // 2] = 30
    g[:, w // 2:] = 200
    g = np.clip(g.astype(np.int32) + rng.randint(-8, 9, (h, w)), 0, 255).astype(np.uint8)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def gray_of(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def full_roi(img):
    """整图 ROI（★ 注意 w/h=0 会被 apply_to_roi 当成"越界不处理"，必须给真实尺寸）。"""
    return (0, 0, img.shape[1], img.shape[0])


def run_mode(img, **params):
    p = dict(params)
    return threshold(img, full_roi(img), p)


def err_of(results):
    return [x for x in results if isinstance(x, dict) and x.get("__error__")]


grad = make_gradient()
blobs = make_blobs()

# ===================== 1、原有 3 档零回归 =====================
g = gray_of(grad)
out_fixed = run_mode(grad, thresh_mode="固定阈值", thresh_value=127, thresh_maxval=255, thresh_type="二值")
_exp_fixed = np.where(g > 127, 255, 0).astype(np.uint8)
check("① 零回归：固定阈值（gray>th ⇒ 255）逐像素一致",
      np.array_equal(gray_of(out_fixed), _exp_fixed),
      int(np.abs(gray_of(out_fixed).astype(int) - _exp_fixed).max()))

out_otsu = run_mode(grad, thresh_mode="Otsu", thresh_maxval=255, thresh_type="二值")
_used, _exp_otsu = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
check("② 零回归：Otsu 与 cv2.threshold(THRESH_OTSU) 逐像素一致",
      np.array_equal(gray_of(out_otsu), _exp_otsu))

out_adp = run_mode(grad, thresh_mode="自适应", thresh_maxval=255, thresh_type="二值")
_exp_adp = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 11, 2)
check("③ 零回归：自适应（MEAN_C, block=11, C=2）逐像素一致",
      np.array_equal(gray_of(out_adp), _exp_adp))

# ===================== 2、硬阈值（区间） =====================
edge_gray = np.array([[79, 80, 180, 181]] * 4, dtype=np.uint8)
edge = cv2.cvtColor(edge_gray, cv2.COLOR_GRAY2BGR)
out_rng = run_mode(edge, thresh_mode="硬阈值（区间）", thresh_low=80, thresh_high=180,
                   thresh_maxval=255, thresh_type="二值")
rr = gray_of(out_rng)
check("④ 区间：80 与 180 都在前景（闭区间）", int(rr[0, 1]) == 255 and int(rr[0, 2]) == 255,
      (int(rr[0, 1]), int(rr[0, 2])))
check("⑤ 区间：79 / 181 是背景（边界外）", int(rr[0, 0]) == 0 and int(rr[0, 3]) == 0,
      (int(rr[0, 0]), int(rr[0, 3])))
_exp_rng = np.where((edge_gray >= 80) & (edge_gray <= 180), 255, 0).astype(np.uint8)
check("⑥ 区间：与 numpy 手算逐像素一致", np.array_equal(rr, _exp_rng))

out_rev = run_mode(grad, thresh_mode="硬阈值（区间）", thresh_low=180, thresh_high=80,
                   thresh_maxval=255, thresh_type="二值")
_exp_rev = np.where((g < 180) & (g > 80), 255, 0).astype(np.uint8)
check("⑦ 区间：low > high ⇒ 区间外为前景（VM 反转语义）",
      np.array_equal(gray_of(out_rev), _exp_rev),
      int(np.abs(gray_of(out_rev).astype(int) - _exp_rev).max()))

res_bad_rng = _run_threshold(None, grad, full_roi(grad), {"thresh_mode": "硬阈值（区间）",
                                                "thresh_low": 100, "thresh_high": 100})
check("⑧ 区间：low == high ⇒ 红 + 日志（__error__ + 文案）",
      bool(err_of(res_bad_rng[1])) and "低阈值" in str(res_bad_rng[1]), res_bad_rng[1])

# ===================== 3、均值二值化 =====================
def expect_diff(img3, bg_func, cmp_name, offset, maxval=255):
    gg = gray_of(img3).astype(np.int32)
    bg = bg_func(gg.astype(np.uint8)).astype(np.int32)
    diff = gg - bg
    if cmp_name == "大于等于":
        mask = diff >= offset
    elif cmp_name == "小于等于":
        mask = diff <= offset
    elif cmp_name == "等于":
        mask = diff == offset
    else:
        mask = diff != offset
    return np.where(mask, maxval, 0).astype(np.uint8)


box_bg = lambda im: cv2.boxFilter(im, -1, (15, 15))
for cmp_name in ("大于等于", "小于等于", "等于", "不等于"):
    out_m = run_mode(blobs, thresh_mode="均值", thresh_box_w=15, thresh_box_h=15,
                     thresh_cmp=cmp_name, thresh_offset=0, thresh_maxval=255, thresh_type="二值")
    exp_m = expect_diff(blobs, box_bg, cmp_name, 0)
    check("⑨ 均值：比较类型「%s」逐像素一致" % cmp_name,
          np.array_equal(gray_of(out_m), exp_m),
          int(np.abs(gray_of(out_m).astype(int) - exp_m).max()))

out_m0 = run_mode(blobs, thresh_mode="均值", thresh_box_w=15, thresh_box_h=15,
                  thresh_cmp="大于等于", thresh_offset=0, thresh_maxval=255, thresh_type="二值")
out_m10 = run_mode(blobs, thresh_mode="均值", thresh_box_w=15, thresh_box_h=15,
                   thresh_cmp="大于等于", thresh_offset=10, thresh_maxval=255, thresh_type="二值")
check("⑩ 均值：偏移量 +10 ⇒ 前景像素数变少",
      int((gray_of(out_m10) > 0).sum()) < int((gray_of(out_m0) > 0).sum()),
      (int((gray_of(out_m0) > 0).sum()), int((gray_of(out_m10) > 0).sum())))

# ===================== 4、高斯二值化 =====================
gauss_bg = lambda im: cv2.GaussianBlur(im, (5, 5), 0)
out_g = run_mode(blobs, thresh_mode="高斯", thresh_gauss_k=5, thresh_gauss_sigma=0,
                 thresh_cmp="大于等于", thresh_offset=0, thresh_maxval=255, thresh_type="二值")
exp_g = expect_diff(blobs, gauss_bg, "大于等于", 0)
check("⑪ 高斯：与 GaussianBlur(5,5,0) 的 diff 判据逐像素一致",
      np.array_equal(gray_of(out_g), exp_g),
      int(np.abs(gray_of(out_g).astype(int) - exp_g).max()))

# ===================== 5、Sauvola =====================
def expect_sauvola(img3, k, r, split, w=15, h=15, maxval=255):
    gg = gray_of(img3).astype(np.float32)
    m_ = cv2.boxFilter(gg, -1, (w, h))
    m2 = cv2.boxFilter(gg * gg, -1, (w, h))
    std = np.sqrt(np.maximum(m2 - m_ * m_, 0))
    th = m_ * (1.0 + k * (std / float(r) - 1.0))
    mask = (gg > th) if split == "亮背景" else (gg < th)
    return np.where(mask, maxval, 0).astype(np.uint8)


for split in ("亮背景", "暗背景"):
    out_s = run_mode(blobs, thresh_mode="Sauvola", thresh_k=0.5, thresh_r=128,
                     thresh_split=split, thresh_box_w=15, thresh_box_h=15,
                     thresh_maxval=255, thresh_type="二值")
    exp_s = expect_sauvola(blobs, 0.5, 128, split)
    check("⑫ Sauvola：%s 与手算 m(1+k(std/r−1)) 逐像素一致" % split,
          np.array_equal(gray_of(out_s), exp_s),
          int(np.abs(gray_of(out_s).astype(int) - exp_s).max()))

res_bad_r = _run_threshold(None, blobs, full_roi(blobs), {"thresh_mode": "Sauvola", "thresh_r": 0})
check("⑬ Sauvola：动态范围 r=0 ⇒ 红 + 日志（__error__ + 文案）",
      bool(err_of(res_bad_r[1])) and "动态范围" in str(res_bad_r[1]), res_bad_r[1])

# ===================== 6、参数表 / 可见性 / 帮助 =====================
spec = get_spec("二值化")
modes = None
for item in spec.param_specs:
    if item[0] == "thresh_mode":
        modes = item[3].get("options")
check("⑭ 阈值方式下拉 = 7 档且顺序正确",
      modes == ["固定阈值", "Otsu", "自适应", "硬阈值（区间）", "均值", "高斯", "Sauvola"], modes)

vis = {item[0]: item[3].get("visible_when") for item in spec.param_specs}
check("⑮ 参数可见性：low/high 只在区间档、box 在均值/Sauvola、gauss 只在高斯、k/r/split 只在 Sauvola",
      vis.get("thresh_low") == ("thresh_mode", ["硬阈值（区间）"])
      and vis.get("thresh_box_w") == ("thresh_mode", ["均值", "Sauvola"])
      and vis.get("thresh_gauss_k") == ("thresh_mode", ["高斯"])
      and vis.get("thresh_k") == ("thresh_mode", ["Sauvola"]), vis)

help_txt = HELP.get("二值化", "")
check("⑯ 帮助文本写明 low>high 反转语义与 Sauvola 公式",
      "低阈值" in help_txt and "高阈值" in help_txt and ("区间外" in help_txt or "取反" in help_txt)
      and "Sauvola" in help_txt, help_txt[:120])

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
