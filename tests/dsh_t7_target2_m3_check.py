# -*- coding: utf-8 -*-
"""批次7 目标2-M3 首次落地 —— 「通道运算」判据（第 103 套）。

覆盖：
  · 同图通道间五种运算（相加 / 相减 / 绝对差 / 比值 / 归一化差）与 numpy 手算一致
  · 饱和 / 负数截 0 / 除零保护（纯黑）口径
  · A = B 的恒等情形
  · ROI 内变、ROI 外不变；输出 3 通道同值、尺寸不变
  · 参数显隐（比值系数 / 归一化 ε）、帮助文本、树位置
  · 灰度输入 ⇒ 红 + 日志（本节点要求彩色输入）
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
from ops.color.ChannelMathOps import channel_math             # noqa: E402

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


def err_of(results):
    return [x for x in results if isinstance(x, dict) and x.get("__error__")]


def calc(img, op, a="R", b="G", k=1.0, eps=1.0):
    return channel_math(img, None, {"cmx_op": op, "cmx_a": a, "cmx_b": b,
                                    "cmx_k": k, "cmx_eps": eps})


IDX = {"B": 0, "G": 1, "R": 2}


def expect(img, op, a="R", b="G", k=1.0, eps=1.0):
    x = img[..., IDX[a]].astype(np.float32)
    y = img[..., IDX[b]].astype(np.float32)
    if op == "通道相加":
        v = x + y
    elif op == "通道相减":
        v = x - y
    elif op == "绝对差":
        v = np.abs(x - y)
    elif op == "通道比值":
        v = (x + 1.0) / (y + 1.0) * k
    else:                                   # 归一化差
        v = ((x - y) / (x + y + eps) + 1.0) * 127.5
    v = np.clip(np.rint(v), 0, 255).astype(np.uint8)
    return np.dstack([v, v, v])


# 已知彩色图（BGR 顺序：B=30, G=120, R=210）
pure = np.zeros((24, 32, 3), np.uint8)
pure[:] = (30, 120, 210)
rng = np.random.RandomState(7)
color = np.dstack([rng.randint(0, 256, (30, 40)).astype(np.uint8) for _ in range(3)])

sp = get_spec("通道运算")
check("① 节点「通道运算」已注册（kind=process）",
      sp is not None and sp.kind == KIND_PROCESS, sp)
check("② 单输入、ui.roi = full",
      int(getattr(sp, "max_inputs", 0) or 0) == 1 and (sp.ui or {}).get("roi") == "full",
      (getattr(sp, "max_inputs", None), sp.ui))

# ---- 五种运算 ----
out, _ = calc(color, "通道相加")
check("③ 通道相加 = R + G（含饱和）", out is not None and np.array_equal(out, expect(color, "通道相加")),
      None if out is None else int(np.abs(out.astype(int) - expect(color, "通道相加").astype(int)).max()))

sat = np.zeros((8, 8, 3), np.uint8)
sat[:] = (0, 200, 200)                      # G=200, R=200
o2, _ = calc(sat, "通道相加")
check("④ 相加饱和：200 + 200 ⇒ 255", o2 is not None and int(o2[0, 0, 0]) == 255,
      None if o2 is None else int(o2[0, 0, 0]))

out, _ = calc(color, "通道相减")
check("⑤ 通道相减 = R − G（负数截 0）", out is not None and np.array_equal(out, expect(color, "通道相减")),
      None if out is None else int(np.abs(out.astype(int) - expect(color, "通道相减").astype(int)).max()))
o3, _ = calc(color, "通道相减", a="G", b="R")
diff_swap = np.array_equal(o3, expect(color, "通道相减", a="G", b="R"))
check("⑥ 相减 A/B 交换 ⇒ 方向相反（不是同一张图）",
      o3 is not None and diff_swap and not np.array_equal(o3, out), None)

out, _ = calc(color, "绝对差")
check("⑦ 绝对差 = |R − G|", out is not None and np.array_equal(out, expect(color, "绝对差")),
      None if out is None else int(np.abs(out.astype(int) - expect(color, "绝对差").astype(int)).max()))

out, _ = calc(color, "通道比值", k=2.0)
check("⑧ 通道比值 = (R+1)/(G+1) × 2", out is not None and np.array_equal(out, expect(color, "通道比值", k=2.0)),
      None if out is None else int(np.abs(out.astype(int) - expect(color, "通道比值", k=2.0).astype(int)).max()))
black = np.zeros((6, 6, 3), np.uint8)
ob, _ = calc(black, "通道比值", k=3.0)
check("⑨ 纯黑除零保护：比值 (0+1)/(0+1) × 3 ⇒ 3", ob is not None and int(ob[0, 0, 0]) == 3,
      None if ob is None else int(ob[0, 0, 0]))

out, _ = calc(color, "归一化差")
check("⑩ 归一化差 = ((R−G)/(R+G+1)+1)×127.5", out is not None and np.array_equal(out, expect(color, "归一化差")),
      None if out is None else int(np.abs(out.astype(int) - expect(color, "归一化差").astype(int)).max()))
on, _ = calc(black, "归一化差")
check("⑪ 纯黑归一化差 ⇒ 128（0 映射到中灰）", on is not None and int(on[0, 0, 0]) == 128,
      None if on is None else int(on[0, 0, 0]))

# ---- A = B 恒等情形 ----
oa, _ = calc(pure, "通道相加", a="G", b="G")
os_, _ = calc(pure, "通道相减", a="G", b="G")
od, _ = calc(pure, "绝对差", a="G", b="G")
orr, _ = calc(pure, "通道比值", a="G", b="G", k=1.5)
onm, _ = calc(pure, "归一化差", a="G", b="G")
check("⑫ A = B：相加 = 2A（120×2=240）、相减/绝对差 = 0、比值 = 1.5→2、归一化差 = 128",
      oa is not None and int(oa[0, 0, 0]) == 240 and int(os_[0, 0, 0]) == 0
      and int(od[0, 0, 0]) == 0 and int(orr[0, 0, 0]) == 2 and int(onm[0, 0, 0]) == 128,
      (None if oa is None else int(oa[0, 0, 0]), None if os_ is None else int(os_[0, 0, 0]),
       None if od is None else int(od[0, 0, 0]), None if orr is None else int(orr[0, 0, 0]),
       None if onm is None else int(onm[0, 0, 0])))

# ---- ROI ----
full, _ = calc(color, "绝对差")
roi_out, _ = channel_math(color, (4, 6, 10, 8), {"cmx_op": "通道相减", "cmx_a": "R",
                                                 "cmx_b": "G", "cmx_k": 1.0, "cmx_eps": 1.0})
x, y, w, h = 4, 6, 10, 8
outer = np.ones(color.shape[:2], bool)
outer[y:y + h, x:x + w] = False
check("⑬ ROI 内按公式变、ROI 外逐像素等于原图",
      roi_out is not None and np.array_equal(roi_out[outer], color[outer])
      and not np.array_equal(roi_out[y:y + h, x:x + w], color[y:y + h, x:x + w]), None)

# ---- 输出形态 ----
check("⑭ 输出 3 通道同值、尺寸不变",
      out is not None and out.shape == color.shape and out.shape[2] == 3
      and np.array_equal(out[..., 0], out[..., 2]), None)

# ---- 参数显隐 ----
specs = {e[0]: (e[3] or {}) for e in sp.param_specs}
vis_k = specs.get("cmx_k", {}).get("visible_when")
vis_eps = specs.get("cmx_eps", {}).get("visible_when")
check("⑮ 比值系数仅在「通道比值」显示、ε 仅在「归一化差」显示",
      vis_k == ("cmx_op", ["通道比值"]) and vis_eps == ("cmx_op", ["归一化差"]),
      (vis_k, vis_eps))

# ---- 帮助 / 树 / 灰度输入 ----
check("⑯ 帮助文本存在且含「图像运算」区别说明",
      bool(HELP.get("通道运算")) and "图像运算" in HELP.get("通道运算", ""), None)
names = []
for _g, items in groups():
    names.extend(items)
check("⑰ 树里在「颜色处理」组下", "通道运算" in names, names[-6:])

gray = np.full((10, 10), 90, np.uint8)
gr, gres = sp.run(None, gray, None, {})
check("⑱ 灰度输入 ⇒ 不执行 + __error__（要求彩色）",
      err_of(gres) and np.array_equal(gr, gray), gres)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for _n in FAILED:
        print("  - " + _n)
sys.exit(0 if FAIL == 0 else 1)
