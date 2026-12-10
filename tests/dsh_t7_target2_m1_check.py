# -*- coding: utf-8 -*-
"""批次7 目标2-M1 首次落地 —— 「颜色空间转换」判据（第 101 套）。

覆盖（照 VisionMaster「颜色转换」文档）：
  · RGB→灰度 9 种方式：通用加权 / 平均 / 自设比例 / 通道最小 / 通道最大 / R / G / B / 无约束加权和
  · RGB→HSV / HSI / YUV：三通道各取一条，输出统一映射到 0~255 的灰度
  · HSI 是自实现（OpenCV 没有）：用纯色块断言 H/S/I 的具体值
  · ROI：只处理框内、框外逐像素不变
  · 参数显隐 / 帮助文本 / 树位置 / 与老「灰度」节点并存（老节点不动）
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
from core.NodeRegistry import KIND_PROCESS, get_spec          # noqa: E402
from core.help_texts import HELP                              # noqa: E402
from core.node_catalog import groups                          # noqa: E402
from ops.color.ColorSpaceOps import colorspace                # noqa: E402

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


def full_roi(img):
    return (0, 0, img.shape[1], img.shape[0])


def gray_of(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def run(img, **params):
    return colorspace(img, full_roi(img), dict(params))


def spec():
    return get_spec("颜色空间转换")


def err_of(results):
    return [x for x in results if isinstance(x, dict) and x.get("__error__")]


rng = np.random.RandomState(3)
grad_gray = np.tile(np.linspace(0, 255, 60, dtype=np.uint8), (40, 1))
grad = cv2.cvtColor(grad_gray, cv2.COLOR_GRAY2BGR)
noise_gray = np.clip(128 + rng.randint(-60, 61, (30, 40)), 0, 255).astype(np.uint8)
colorful = cv2.cvtColor(noise_gray, cv2.COLOR_GRAY2BGR)
colorful[..., 0] = np.clip(noise_gray.astype(int) + 40, 0, 255)
colorful[..., 2] = np.clip(noise_gray.astype(int) - 40, 0, 255)

# ===================== 1~8：RGB→灰度 9 种方式 =====================
b = grad[..., 0].astype(np.float64)
g = grad[..., 1].astype(np.float64)
r = grad[..., 2].astype(np.float64)

out = gray_of(run(grad, cs_type="RGB→灰度", cs_gray_mode="通用加权")[0])
exp = np.rint(0.299 * r + 0.587 * g + 0.114 * b)
check("① 通用加权：与 0.299r+0.587g+0.114b 手算一致（≤1）",
      int(np.abs(out.astype(int) - exp).max()) <= 1, int(np.abs(out.astype(int) - exp).max()))

out = gray_of(run(grad, cs_type="RGB→灰度", cs_gray_mode="平均")[0])
exp = np.rint((r + g + b) / 3.0)
check("② 平均：(r+g+b)/3 一致", int(np.abs(out.astype(int) - exp).max()) <= 1,
      int(np.abs(out.astype(int) - exp).max()))

out = gray_of(run(colorful, cs_type="RGB→灰度", cs_gray_mode="通道最小值")[0])
exp = colorful.min(axis=2).astype(np.uint8)
check("③ 通道最小值：min(r,g,b) 逐像素一致", np.array_equal(out, exp))

out = gray_of(run(colorful, cs_type="RGB→灰度", cs_gray_mode="通道最大值")[0])
exp = colorful.max(axis=2).astype(np.uint8)
check("④ 通道最大值：max(r,g,b) 逐像素一致", np.array_equal(out, exp))

out = gray_of(run(grad, cs_type="RGB→灰度", cs_gray_mode="R通道")[0])
check("⑤ R 通道：等于原图 R 通道", np.array_equal(out, grad[..., 2]))
out = gray_of(run(grad, cs_type="RGB→灰度", cs_gray_mode="G通道")[0])
check("⑥ G 通道：等于原图 G 通道", np.array_equal(out, grad[..., 1]))
out = gray_of(run(grad, cs_type="RGB→灰度", cs_gray_mode="B通道")[0])
check("⑦ B 通道：等于原图 B 通道", np.array_equal(out, grad[..., 0]))

out = gray_of(run(colorful, cs_type="RGB→灰度", cs_gray_mode="自设比例",
                  cs_wr=0.1, cs_wg=0.2, cs_wb=0.7)[0])
_cb = colorful[..., 0].astype(np.float64)
_cg = colorful[..., 1].astype(np.float64)
_cr = colorful[..., 2].astype(np.float64)
exp = np.rint((0.1 * _cr + 0.2 * _cg + 0.7 * _cb) / 1.0)
check("⑧ 自设比例：权重 0.1/0.2/0.7 ⇒ 与手算一致（≤1）",
      int(np.abs(out.astype(int) - exp).max()) <= 1, int(np.abs(out.astype(int) - exp).max()))

res_bad = spec().run(None, colorful, full_roi(colorful),
                     {"cs_type": "RGB→灰度", "cs_gray_mode": "自设比例",
                      "cs_wr": 0.0, "cs_wg": 0.0, "cs_wb": 0.0})
check("⑨ 自设比例：权重和为 0 ⇒ 红 + 日志含「权重和不能为 0」",
      bool(err_of(res_bad[1])) and "权重和" in str(res_bad[1]), res_bad[1])

out = gray_of(run(colorful, cs_type="RGB→灰度", cs_gray_mode="无约束加权和",
                  cs_wr=0.5, cs_wg=0.5, cs_wb=0.5)[0])
exp = np.clip(np.rint(0.5 * (_cr + _cg + _cb)), 0, 255)
check("⑩ 无约束加权和：0.5(r+g+b) 且 clip（不除权重和）",
      int(np.abs(out.astype(int) - exp).max()) <= 1, int(np.abs(out.astype(int) - exp).max()))

# ===================== 9：HSV 三通道 =====================
hsv = cv2.cvtColor(colorful, cv2.COLOR_BGR2HSV)
out = gray_of(run(colorful, cs_type="RGB→HSV", cs_channel_hsv="H（色相）")[0])
exp = np.rint(hsv[..., 0].astype(np.float64) * 255.0 / 179.0)
check("⑪ HSV 第一通道（H）：H×255/179 一致（≤1）",
      int(np.abs(out.astype(int) - exp).max()) <= 1, int(np.abs(out.astype(int) - exp).max()))
out = gray_of(run(colorful, cs_type="RGB→HSV", cs_channel_hsv="S（饱和度）")[0])
check("⑫ HSV 第二通道（S）：与 cv2 的 S 逐像素一致", np.array_equal(out, hsv[..., 1]))
out = gray_of(run(colorful, cs_type="RGB→HSV", cs_channel_hsv="V（明度）")[0])
check("⑬ HSV 第三通道（V）：与 cv2 的 V 逐像素一致", np.array_equal(out, hsv[..., 2]))

# ===================== 10：HSI（纯色块具体值） =====================
def solid(b_, g_, r_):
    img = np.zeros((8, 8, 3), np.uint8)
    img[..., 0] = b_
    img[..., 1] = g_
    img[..., 2] = r_
    return img


red = gray_of(run(solid(0, 0, 255), cs_type="RGB→HSI", cs_channel_hsi="H（色相）")[0])
gree = gray_of(run(solid(0, 255, 0), cs_type="RGB→HSI", cs_channel_hsi="H（色相）")[0])
blue = gray_of(run(solid(255, 0, 0), cs_type="RGB→HSI", cs_channel_hsi="H（色相）")[0])
check("⑭ HSI：纯红 H=0、纯绿 H≈85、纯蓝 H≈170（H×255/360）",
      abs(int(red[0, 0]) - 0) <= 1 and abs(int(gree[0, 0]) - 85) <= 1 and abs(int(blue[0, 0]) - 170) <= 1,
      (int(red[0, 0]), int(gree[0, 0]), int(blue[0, 0])))
gray_i = gray_of(run(solid(128, 128, 128), cs_type="RGB→HSI", cs_channel_hsi="I（强度）")[0])
sat_r = gray_of(run(solid(0, 0, 255), cs_type="RGB→HSI", cs_channel_hsi="S（饱和度）")[0])
gray_s = gray_of(run(solid(128, 128, 128), cs_type="RGB→HSI", cs_channel_hsi="S（饱和度）")[0])
check("⑮ HSI：灰块 I=128、S=0；纯红 S=255",
      int(gray_i[0, 0]) == 128 and int(gray_s[0, 0]) == 0 and int(sat_r[0, 0]) == 255,
      (int(gray_i[0, 0]), int(gray_s[0, 0]), int(sat_r[0, 0])))

# ===================== 11：YUV 三通道 =====================
yuv = cv2.cvtColor(colorful, cv2.COLOR_BGR2YUV)
ok_yuv = True
for idx, ch in enumerate(("Y（亮度）", "U（色度）", "V（色度）")):
    out = gray_of(run(colorful, cs_type="RGB→YUV", cs_channel_yuv=ch)[0])
    if not np.array_equal(out, yuv[..., idx]):
        ok_yuv = False
check("⑯ YUV：三通道与 cv2.cvtColor(BGR2YUV) 逐像素一致", ok_yuv)

# ===================== 12：ROI 内外 =====================
roi = (10, 5, 20, 15)
out_roi, _ = colorspace(grad, roi, {"cs_type": "RGB→灰度", "cs_gray_mode": "通用加权"})
inside = out_roi[5:20, 10:30]
exp_in = cv2.cvtColor(grad[5:20, 10:30], cv2.COLOR_BGR2GRAY)
outside_ok = (np.array_equal(out_roi[:5], grad[:5]) and np.array_equal(out_roi[20:], grad[20:])
              and np.array_equal(out_roi[:, :10], grad[:, :10]) and np.array_equal(out_roi[:, 30:], grad[:, 30:]))
check("⑰ ROI：框内按公式变、框外逐像素等于原图",
      np.array_equal(gray_of(inside), exp_in) and outside_ok)

# ===================== 13：规格 / 参数显隐 / 帮助 / 树 =====================
sp = spec()
check("⑱ 规格：kind=process、roi=full、单输入",
      sp is not None and sp.kind == KIND_PROCESS
      and (sp.ui or {}).get("roi") == "full" and int(getattr(sp, "max_inputs", 1) or 1) == 1,
      sp and (sp.kind, sp.ui, getattr(sp, "max_inputs", None)))

vis = {}
for entry in sp.param_specs:
    key, _label, _kind, opts = entry
    vis[key] = opts.get("visible_when")
check("⑲ 参数显隐：灰度方式只属于 RGB→灰度；三个通道参数各绑一种类型；权重只属于自设/无约束",
      vis.get("cs_gray_mode") == ("cs_type", ["RGB→灰度"])
      and vis.get("cs_channel_hsv") == ("cs_type", ["RGB→HSV"])
      and vis.get("cs_channel_hsi") == ("cs_type", ["RGB→HSI"])
      and vis.get("cs_channel_yuv") == ("cs_type", ["RGB→YUV"])
      and vis.get("cs_wr") == ("cs_gray_mode", ["自设比例", "无约束加权和"])
      and vis.get("cs_wg") == ("cs_gray_mode", ["自设比例", "无约束加权和"])
      and vis.get("cs_wb") == ("cs_gray_mode", ["自设比例", "无约束加权和"]), vis)

help_txt = HELP.get("颜色空间转换", "")
check("⑳ 帮助文本：含 9 种灰度方式要点 + HSV/HSI/YUV + 与「灰度」节点区别",
      all(k in help_txt for k in ("通用加权", "自设比例", "无约束", "HSV", "HSI", "YUV", "灰度")),
      help_txt[:120])

grp = dict(groups())
names = grp.get("颜色处理", [])
check("㉑ 树位置：颜色处理组内「颜色空间转换」在「颜色提取」之前",
      "颜色空间转换" in names and "颜色提取" in names
      and names.index("颜色空间转换") < names.index("颜色提取"), names)

# ===================== 14：第 2 次修改的 4 条（ROI 继承 / 端到端 / 校验三元组 / 通道文字） =====================
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QWidget
from core.ParamRules import run_validation

_w = m.MainWindow()
_vis = {}
for _nm in ("图像增强", "图像归一化", "颜色空间转换"):
    _node = _w.add_flow_node(_nm, QPointF(100, 100))
    _dlg = m.GenericProcessDialog(_w.main_window, node=_node, main_window=_w)
    _dlg.show()
    app.processEvents()
    _rb = _dlg.findChild(QWidget, "roi_inherit")
    _vis[_nm] = bool(_rb is not None and _rb.isVisible())
    _dlg.close()
_w.main_window.close()
check("㉒ 三个节点窗口里「继承」都可见（roi=full）", all(_vis.values()), _vis)

_fixed, _corr, _errs = run_validation(spec(), {"cs_type": "RGB→灰度", "cs_gray_mode": "通用加权"})
_out_e2e, _res_e2e = spec().run(None, colorful, full_roi(colorful), _fixed)
check("㉓ 默认参数：run_validation 无异常/无错、执行不红（不再 too many values）",
      not _errs and not err_of(_res_e2e), (_errs, _res_e2e))

fixed3, c3, errs3 = run_validation(spec(), {"cs_type": "RGB→灰度", "cs_gray_mode": "自设比例",
                                            "cs_wr": 0.0, "cs_wg": 0.0, "cs_wb": 0.0})
check("㉔ 自设比例权重和 0 ⇒ errors 含「权重和不能为 0」（三元组协议）",
      any("权重和不能为 0" in e for e in errs3), errs3)

opts_map = {}
for entry in sp.param_specs:
    key, _label, _kind, o = entry
    opts_map[key] = o.get("options") or []
check("㉕ 通道下拉文字随类型：HSV=H/S/V、HSI=H/S/I、YUV=Y/U/V",
      "H（色相）" in opts_map.get("cs_channel_hsv", [])
      and "V（明度）" in opts_map.get("cs_channel_hsv", [])
      and "I（强度）" in opts_map.get("cs_channel_hsi", [])
      and "Y（亮度）" in opts_map.get("cs_channel_yuv", [])
      and "U（色度）" in opts_map.get("cs_channel_yuv", []), opts_map)

# ===================== 15：第 3 次修改（彩色输入要求：灰度输入 ⇒ 红 + 日志） =====================
_gray2d = cv2.cvtColor(colorful, cv2.COLOR_BGR2GRAY)                      # 单通道（灰度节点产物形态）
_gray3 = np.dstack([_gray2d, _gray2d, _gray2d])                          # 三通道但逐像素全灰

_out_g2, _res_g2 = spec().run(None, _gray2d, full_roi(_gray2d),
                              {"cs_type": "RGB→灰度", "cs_gray_mode": "通用加权"})
check("㉖ ★ 单通道灰度输入 ⇒ __error__ + 日志含「输入不是彩色图」+ 图像原样透传",
      bool(err_of(_res_g2))
      and any("不是彩色图" in str(x.get("__note__", "")) for x in _res_g2 if isinstance(x, dict))
      and np.array_equal(_out_g2, _gray2d), (_res_g2, _out_g2.shape))

_out_g3, _res_g3 = spec().run(None, _gray3, full_roi(_gray3),
                              {"cs_type": "RGB→HSV", "cs_channel_hsv": "H（色相）"})
check("㉗ ★ 三通道但全灰输入 ⇒ 同样 __error__ + 日志含「输入不是彩色图」",
      bool(err_of(_res_g3))
      and any("不是彩色图" in str(x.get("__note__", "")) for x in _res_g3 if isinstance(x, dict)),
      _res_g3)

_out_c, _res_c = spec().run(None, colorful, full_roi(colorful),
                            {"cs_type": "RGB→灰度", "cs_gray_mode": "通用加权"})
check("㉘ ★ 彩色输入 ⇒ 正常执行、无 __error__（零回归）",
      not err_of(_res_c) and _out_c.shape[:2] == colorful.shape[:2], _res_c)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
