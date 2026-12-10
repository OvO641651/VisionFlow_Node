# -*- coding: utf-8 -*-
"""批次7 目标1-M4 第 1 次落地 —— 「图像增强」四档判据（第 97 套）。

测"用户能看见 / 能手算"的行为（VM 文档四档：锐化 / 对比度 / Gamma / 亮度校正）：
  · 每档的"不操作"取值必须**逐像素等于原图**（锐化 0 / 对比度 100 / Gamma 1 / 增益 100+补偿 0）
  · 其余取值与 numpy 手算一致；锐化核偶数要按奇数生效
  · ROI：框内按公式变、框外逐像素等于原图
  · 通用：ui["roi"]="full"（支持绘制 + 继承） · 树序（二值化 < 图像增强 < 仿射变换）· 帮助文本 · 档位参数可见性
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
    return NODE_SPECS.get("图像增强")


def run(img, roi, params):
    return spec().run(None, img, roi, dict(params))


def base_img(h=40, w=48):
    """横向渐变（0..255），保证锐化 / 对比度都有差异；BGR 三通道同值。"""
    row = np.linspace(20, 235, w, dtype=np.float32)
    gray = np.tile(row, (h, 1))
    return cv2.cvtColor(gray.astype(np.uint8), cv2.COLOR_GRAY2BGR)


FULL = (0, 0, 48, 40)


def near(a, b, tol=1):
    return a.shape == b.shape and int(np.abs(a.astype(np.int16) - b.astype(np.int16)).max()) <= tol


IMG = base_img()


# ---------------- ① 锐化 ----------------
def hand_sharpen(img, k, s):
    f = img.astype(np.float32)
    blur = cv2.blur(f, (k, k))
    return np.clip(f + (f - blur) * (s / 100.0), 0, 255).astype(np.uint8)


out_sh, _ = run(IMG, FULL, {"en_type": "锐化", "en_strength": 100, "en_kernel": 3})
check("① 锐化 核3/强度100 ⇒ 与手算一致（差 ≤1）",
      near(out_sh, hand_sharpen(IMG, 3, 100)), out_sh[20, 24].tolist())

out_zero, _ = run(IMG, FULL, {"en_type": "锐化", "en_strength": 0, "en_kernel": 3})
check("② 锐化 强度=0 ⇒ 逐像素等于原图", near(out_zero, IMG, 0), out_zero[20, 24].tolist())

out_k4, _ = run(IMG, FULL, {"en_type": "锐化", "en_strength": 100, "en_kernel": 4})
out_k5, _ = run(IMG, FULL, {"en_type": "锐化", "en_strength": 100, "en_kernel": 5})
check("③ 锐化 核填 4 ⇒ 按 5 生效（奇数化）", near(out_k4, out_k5, 0), (out_k4[10, 10].tolist(), out_k5[10, 10].tolist()))

# ---------------- ② 对比度 ----------------
def hand_contrast(img, c):
    f = img.astype(np.float32)
    mm = float(f.mean())
    return np.clip((f - mm) * (c / 100.0) + mm, 0, 255).astype(np.uint8)


out_c100, _ = run(IMG, FULL, {"en_type": "对比度", "en_contrast": 100})
check("④ 对比度 系数=100 ⇒ 逐像素等于原图", near(out_c100, IMG, 0), out_c100[20, 24].tolist())

out_c0, _ = run(IMG, FULL, {"en_type": "对比度", "en_contrast": 0})
mean_v = float(IMG.astype(np.float32).mean())
check("⑤ 对比度 系数=0 ⇒ 全图等于均值",
      int(np.abs(out_c0.astype(np.float32) - mean_v).max()) <= 1, (int(out_c0.mean()), round(mean_v, 1)))

out_c200, _ = run(IMG, FULL, {"en_type": "对比度", "en_contrast": 200})
check("⑥ 对比度 系数=200 ⇒ 与手算一致", near(out_c200, hand_contrast(IMG, 200)), out_c200[20, 24].tolist())

# ---------------- ③ Gamma ----------------
def gamma_lut(g):
    x = np.arange(256, dtype=np.float64) / 255.0
    return np.clip((x ** max(float(g), 0.01)) * 255.0, 0, 255).astype(np.uint8)


out_g1, _ = run(IMG, FULL, {"en_type": "Gamma", "en_gamma": 1.0})
check("⑦ Gamma=1.0 ⇒ 逐像素等于原图", near(out_g1, IMG, 0), out_g1[20, 24].tolist())

out_g05, _ = run(IMG, FULL, {"en_type": "Gamma", "en_gamma": 0.5})
hand_g05 = cv2.LUT(IMG, gamma_lut(0.5))
check("⑧ Gamma=0.5 ⇒ 暗部提亮（均值上升）且与 LUT 一致",
      float(out_g05.mean()) > float(IMG.mean()) and near(out_g05, hand_g05),
      (round(float(IMG.mean()), 1), round(float(out_g05.mean()), 1)))

out_g2, _ = run(IMG, FULL, {"en_type": "Gamma", "en_gamma": 2.0})
check("⑨ Gamma=2.0 ⇒ 暗部压暗（均值下降）且与 LUT 一致",
      float(out_g2.mean()) < float(IMG.mean()) and near(out_g2, cv2.LUT(IMG, gamma_lut(2.0))),
      (round(float(IMG.mean()), 1), round(float(out_g2.mean()), 1)))

# ---------------- ④ 亮度校正 ----------------
out_b0, _ = run(IMG, FULL, {"en_type": "亮度校正", "en_gain": 100, "en_offset": 0})
check("⑩ 亮度校正 增益100/补偿0 ⇒ 逐像素等于原图（不是全黑）", near(out_b0, IMG, 0), out_b0[20, 24].tolist())

out_off, _ = run(IMG, FULL, {"en_type": "亮度校正", "en_gain": 100, "en_offset": 50})
hand_off = np.clip(IMG.astype(np.float32) + 50, 0, 255).astype(np.uint8)
check("⑪ 亮度校正 补偿=+50 ⇒ 每像素 +50（饱和）", near(out_off, hand_off, 0), out_off[20, 24].tolist())

out_half, _ = run(IMG, FULL, {"en_type": "亮度校正", "en_gain": 50, "en_offset": 0})
hand_half = np.clip(IMG.astype(np.float32) * 0.5, 0, 255).astype(np.uint8)
check("⑫ 亮度校正 增益=50 ⇒ 每像素 ×0.5（差 ≤1）", near(out_half, hand_half, 1), out_half[20, 24].tolist())

# ---------------- ROI ----------------
roi = (10, 8, 20, 16)
out_roi, _ = run(IMG, roi, {"en_type": "亮度校正", "en_gain": 100, "en_offset": 30})
x, y, w, h = roi
outside_same = near(out_roi[:y], IMG[:y], 0) and near(out_roi[y + h:], IMG[y + h:], 0) \
    and near(out_roi[:, :x], IMG[:, :x], 0) and near(out_roi[:, x + w:], IMG[:, x + w:], 0)
inside_ok = near(out_roi[y:y + h, x:x + w],
                 np.clip(IMG[y:y + h, x:x + w].astype(np.float32) + 30, 0, 255).astype(np.uint8), 0)
check("⑬ ROI：框内按公式变、框外逐像素等于原图", outside_same and inside_ok, (outside_same, inside_ok))

# ---------------- 通用 ----------------
sp = spec()
check("⑭ 已注册 + ui['roi']='full'（支持 ROI 绘制/继承）",
      sp is not None and sp.ui.get("roi") == "full", None if sp is None else sp.ui)

ui_text = open(os.path.join(PROJ, "main.ui"), encoding="utf-8").read()
try:
    order_ok = ui_text.index("图像运算") < ui_text.index("图像增强")
except ValueError:
    order_ok = False
check("⑮ 树里位置：拼音序 ⇒ 图像运算 < 图像增强（组内最后一个）", order_ok, None)

check("⑯ 在 node_catalog 的「图像处理」组里",
      "图像增强" in dict(node_catalog.GROUPS)["图像处理"], None)

help_txt = HELP.get("图像增强", "")
check("⑰ 帮助文本：四档 + 增益 100 = 原样 均写明",
      all(k in help_txt for k in ("锐化", "对比度", "Gamma", "亮度校正", "100")), help_txt[:60])

# 参数可见性：每档参数只在自己那一档显示
opts = {k: (v if len(v) < 4 else v[3]) for k, v in
        ((p[0], p) for p in (sp.param_specs or []))}
vis = {k: (opts[k].get("visible_when") if isinstance(opts[k], dict) else None) for k in opts}
expect_vis = {
    "en_strength": ("en_type", ["锐化"]),
    "en_kernel": ("en_type", ["锐化"]),
    "en_contrast": ("en_type", ["对比度"]),
    "en_gamma": ("en_type", ["Gamma"]),
    "en_gain": ("en_type", ["亮度校正"]),
    "en_offset": ("en_type", ["亮度校正"]),
}
vis_ok = all(vis.get(k) == v for k, v in expect_vis.items())
check("⑱ 档位参数可见性：六项 visible_when 各自绑对档位", vis_ok, vis)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
