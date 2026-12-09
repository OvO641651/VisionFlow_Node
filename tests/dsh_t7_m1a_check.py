# -*- coding: utf-8 -*-
"""批次7 目标1-M1a「几何变换 5 个算子 + 树干改名 + 树按拼音重排」判据（第 67 套）。

批次7 方案 §4.4 定稿的 5 个节点（纯参数、零 UI 改动，走 GenericProcessDialog 照表生成）：
  图像缩放 · 图像旋转 · 图像平移 · 图像镜像 · 图像裁剪

用户 2026.12.3 拍板：
  ① M1 拆 M1a（本套）/ M1b（仿射、透视，需点选交互，未做）
  ② 裁剪越界 = **自动收紧到图内 + 日志一行**；完全在图外 ⇒ **跳过 + 报错**
  ③ 树里 **按首字拼音 a→z 排序**（新增项与已有节点一起重排）
  ④ 边界填充默认 **黑**
  ⑤ 树干 **「处理」→「图像处理」**
  ⑥ 裁剪 W/H 填 0 = 到边缘（w=0 ⇒ 原宽-x）

★ 探针先说清两件事（2026.12.3 实测）：
  · 旋转**正角度 = 逆时针**（红块从左上转到左下）；
  · **尺寸会变的算子（缩放 / 旋转 / 裁剪）作用于整图** —— `apply_to_roi` 要求输出尺寸 == ROI 尺寸，
    尺寸一变就没法回填，所以这三个不走 ROI；平移 / 镜像尺寸不变，仍支持 ROI。

判据（24 项）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                      # noqa: E402
import cv2                                              # noqa: E402

from core import node_catalog                           # noqa: E402
from core.NodeRegistry import KIND_PROCESS, NODE_SPECS  # noqa: E402
from core.icon_keys import icon_key_for                 # noqa: E402
from ops.process.CropOps import CROP_SPECS              # noqa: E402
from ops.process.FlipOps import FLIP_SPECS              # noqa: E402
from ops.process.RotateOps import ROTATE_SPECS          # noqa: E402
from ops.process.TranslateOps import TRANSLATE_SPECS    # noqa: E402
from ops.process.ZoomOps import ZOOM_SPECS              # noqa: E402

PASS = 0
FAIL = 0
FAILS = []

NEW_NODES = ("图像缩放", "图像旋转", "图像平移", "图像镜像", "图像裁剪")
FULL = (0, 0, 100, 80)


def check(name, cond, detail=None):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + name)
    else:
        FAIL += 1
        FAILS.append(name)
        print("FAIL  " + name + ("" if detail is None else ("   <- %r" % (detail,))))


def spec_of(name):
    return NODE_SPECS.get(name)


def make_img():
    """100×80 三通道：左上 10×10 纯红块，其余全黑（便于判断"转到哪去了"）。"""
    img = np.zeros((80, 100, 3), dtype=np.uint8)
    img[0:10, 0:10] = (0, 0, 255)
    return img


def red_center(img):
    """红块中心坐标（找不到返回 None）。"""
    hit = np.argwhere((img[:, :, 2] > 200) & (img[:, :, 0] < 60))
    if not len(hit):
        return None
    return float(hit[:, 1].mean()), float(hit[:, 0].mean())


print("=" * 74)
print("批次7 目标1-M1a 判据（第 67 套）：5 个几何变换 + 树干改名 + 拼音重排")
print("=" * 74)

# ---------------------------------------------------------------- 一、注册与外观
print("\n--- 一、注册与外观（5 项）---")
check("① 5 个新算子都在 NODE_SPECS 里",
      all(n in NODE_SPECS for n in NEW_NODES),
      [n for n in NEW_NODES if n not in NODE_SPECS])
check("② 5 个都是处理类（会改图 ⇒ KIND_PROCESS）",
      all(spec_of(n).kind == KIND_PROCESS for n in NEW_NODES),
      [spec_of(n).kind for n in NEW_NODES])
# ★ 2026.12.4（M1a 第 2 次修改）：图像裁剪的 param_specs 故意为空（裁剪框改由「绘制/框选」
#   决定，声明 ui.roi = draw_sync）⇒ 这里拆成两条断言：4 个有参数表 + 裁剪是 draw_sync 且无参数。
check("③ 另外 4 个都有参数表（走通用窗口照表生成）",
      all(spec_of(n).param_specs for n in NEW_NODES if n != "图像裁剪"),
      [len(spec_of(n).param_specs or ()) for n in NEW_NODES if n != "图像裁剪"])
check("③b ★ 图像裁剪无手填参数、且声明 draw_sync（裁剪框用框选）",
      not (spec_of("图像裁剪").param_specs or ()) and spec_of("图像裁剪").ui.get("roi") == "draw_sync",
      (spec_of("图像裁剪").param_specs, getattr(spec_of("图像裁剪"), "ui", None)))
check("④ 5 个都有 help_text 且含【用途】",
      all("【用途】" in (spec_of(n).help_text or "") for n in NEW_NODES),
      [n for n in NEW_NODES if "【用途】" not in (spec_of(n).help_text or "")])
check("⑤ 5 个都有图标键（svg 缺文件时灰方块兜底，但键本身要登记）",
      all(icon_key_for(n) != "generic" for n in NEW_NODES),
      [(n, icon_key_for(n)) for n in NEW_NODES])

# ---------------------------------------------------------------- 二、图像缩放
print("\n--- 二、图像缩放（3 项）---")
img = make_img()
out2 = ZOOM_SPECS[0]["run"](None, img, FULL, {"zoom_scale": 2.0})[0]
check("⑥ 缩放系数 2.0 ⇒ 尺寸翻倍（160h × 200w）", out2.shape == (160, 200, 3), out2.shape)
out05 = ZOOM_SPECS[0]["run"](None, img, FULL, {"zoom_scale": 0.5})[0]
check("⑦ 缩放系数 0.5 ⇒ 尺寸减半（40h × 50w）", out05.shape == (40, 50, 3), out05.shape)
outwh = ZOOM_SPECS[0]["run"](None, img, FULL,
                             {"zoom_scale": 2.0, "zoom_w": 50, "zoom_h": 40})[0]
check("⑧ 目标宽高优先于系数（50×40，忽略 2.0）", outwh.shape == (40, 50, 3), outwh.shape)

# ---------------------------------------------------------------- 三、图像旋转
print("\n--- 三、图像旋转（4 项）---")
rot0 = ROTATE_SPECS[0]["run"](None, img, FULL, {"rot_angle": 0})[0]
check("⑨ 旋转 0° ⇒ 与原图逐像素相等", np.array_equal(rot0, img), None)
keep90 = ROTATE_SPECS[0]["run"](None, img, FULL,
                                {"rot_angle": 90, "rot_keep_size": True})[0]
check("⑩ 90° 且保持原尺寸 ⇒ 尺寸不变（80h × 100w）", keep90.shape == (80, 100, 3), keep90.shape)
free90 = ROTATE_SPECS[0]["run"](None, img, FULL,
                                {"rot_angle": 90, "rot_keep_size": False})[0]
check("⑪ 90° 且不保持原尺寸 ⇒ 尺寸互换（100h × 80w）", free90.shape == (100, 80, 3), free90.shape)
center = red_center(free90)
check("⑫ ★ 旋转正角度 = 逆时针（不保持尺寸时红块从左上来到了左下）",
      center is not None and center[0] < free90.shape[1] / 2.0 and center[1] > free90.shape[0] / 2.0,
      center)

# ---------------------------------------------------------------- 四、图像平移
print("\n--- 四、图像平移（3 项）---")
t0 = TRANSLATE_SPECS[0]["run"](None, img, FULL, {"shift_dx": 0, "shift_dy": 0})[0]
check("⑬ 平移 (0,0) ⇒ 与原图逐像素相等", np.array_equal(t0, img), None)
t10 = TRANSLATE_SPECS[0]["run"](None, img, FULL, {"shift_dx": 10, "shift_dy": 5})[0]
check("⑭ 平移 (10,5) ⇒ 左上角变成填充色（默认黑 0,0,0）",
      tuple(int(v) for v in t10[0, 0]) == (0, 0, 0), tuple(int(v) for v in t10[0, 0]))
# ★ 红块在左上角，负位移太大就整块移出画面 ⇒ 用小位移 (-3,-2) 才测得到"往左上挪"
tneg = TRANSLATE_SPECS[0]["run"](None, img, FULL, {"shift_dx": -3, "shift_dy": -2})[0]
_nc = red_center(tneg)
check("⑮ 负位移（-3,-2）⇒ 红块中心相对原中心往左上方挪（相对口径，不钉像素）",
      _nc is not None and _nc[0] < 4.5 and _nc[1] < 4.5, _nc)
white = TRANSLATE_SPECS[0]["run"](None, img, FULL,
                                  {"shift_dx": 10, "shift_dy": 0, "shift_border": "白"})[0]
check("⑯ 白填充 ⇒ 纯白三通道 (255,255,255)（不是单值 255 = 纯蓝）",
      tuple(int(v) for v in white[0, 0]) == (255, 255, 255), tuple(int(v) for v in white[0, 0]))

# ---------------------------------------------------------------- 五、图像镜像
print("\n--- 五、图像镜像（3 项）---")
fh = FLIP_SPECS[0]["run"](None, img, FULL, {"flip_dir": "水平"})[0]
check("⑰ 水平镜像 ⇒ 第 0 列 == 原最后一列", np.array_equal(fh[:, 0], img[:, -1]), None)
fv = FLIP_SPECS[0]["run"](None, img, FULL, {"flip_dir": "垂直"})[0]
check("⑱ 垂直镜像 ⇒ 第 0 行 == 原最后一行", np.array_equal(fv[0, :], img[-1, :]), None)
fb = FLIP_SPECS[0]["run"](None, img, FULL, {"flip_dir": "双向"})[0]
check("⑲ 双向 == 水平后再垂直", np.array_equal(fb, FLIP_SPECS[0]["run"](None, fh, FULL, {"flip_dir": "垂直"})[0]), None)

# ---------------------------------------------------------------- 六、图像裁剪
print("\n--- 六、图像裁剪（4 项）---")
# ★ 批次7 目标1-M1a 第 2 次修改：裁剪框改由「绘制 / 框选」出来的 ROI 决定
#   （参数里的 crop_x/y/w/h 已删除）⇒ 这里改成把 ROI 当裁剪框传进去验证，断言强度不降。
c1, r1 = CROP_SPECS[0]["run"](None, img, (10, 5, 40, 30), {})
check("⑳ 框选 (10,5,40,30) ⇒ 输出 30h × 40w", c1.shape == (30, 40, 3), c1.shape)
span, r2 = CROP_SPECS[0]["run"](None, img, (0, 0, 500, 500), {})
notes = [str(it.get("__note__", "")) for it in r2 if isinstance(it, dict)]
check("㉑ ★ 框选超出图像 ⇒ 自动收紧到整图（80h × 100w）且结果里写明「已收紧」",
  span.shape == (80, 100, 3) and any("已收紧" in n for n in notes), (span.shape, notes))
zero, r3 = CROP_SPECS[0]["run"](None, img, (0, 0, 0, 0), {})
check("㉒ ★ 没框选（ROI 尺寸 0）⇒ 输出整图 80h × 100w，且结果里说明「未框选」",
  zero.shape == (80, 100, 3) and any("未框选" in str(it) for it in r3), (zero.shape, r3))
outside, r4 = CROP_SPECS[0]["run"](None, img, (200, 200, 0, 0), {})
errors = [it for it in r4 if isinstance(it, dict) and it.get("__error__")]
check("㉓ ★ 框选完全在图外 ⇒ 结果带 __error__（引擎据此把节点标红 + 写原因）",
  bool(errors) and "完全在图外" in str(errors[0].get("text", "")),
  (outside.shape, r4))

# ---------------------------------------------------------------- 七、树干与树项
print("\n--- 七、树干改名与拼音重排（3 项）---")
groups = dict(node_catalog.groups())
check("㉔ 树干叫「图像处理」（不再是「处理」）",
      "图像处理" in groups and "处理" not in groups, sorted(groups))
check("㉕ 树干下老 6 + M1a 的 5 个节点都在（M1b 又加了 2 个，见第 84 套）",
      set(NEW_NODES) <= set(groups.get("图像处理", ()))
      and set(("灰度", "取反", "滤波", "二值化", "形态学", "边缘提取")) <= set(groups.get("图像处理", ())),
      groups.get("图像处理"))
# ★ 批次7 目标1-M1b：加了「仿射变换」(fang) 与「透视变换」(tou)
EXPECT_ORDER = ["边缘提取", "图像裁剪", "图像叠加", "二值化", "仿射变换", "图像归一化", "灰度", "图像镜像", "滤波",
                "图像拼接", "图像平移", "取反", "图像缩放", "透视变换", "形态学", "图像旋转",
                "图像运算", "图像增强"]
check("㉖ ★ 子树项严格按首字拼音 a→z（bian < cai < er < fang < gui < hui < jing < lv < pin < ping < qu < suo < tou < xing < xuan < yun < zeng）",
      list(groups.get("图像处理", ())) == EXPECT_ORDER, groups.get("图像处理"))

# ---------------------------------------------------------------- 八、零回归
print("\n--- 八、零回归（2 项）---")
gray_out = NODE_SPECS["灰度"].run(None, img, FULL, {})[0]
check("㉗ 老算子「灰度」行为不变（3 通道输出、尺寸不变）",
      gray_out.shape == img.shape and gray_out.ndim == 3, gray_out.shape)
inv_out = NODE_SPECS["取反"].run(None, img, FULL, {})[0]
check("㉘ 老算子「取反」行为不变（红块变成青色 = 255,255,0 的 BGR）",
      tuple(int(v) for v in inv_out[0, 0]) == (255, 255, 0), tuple(int(v) for v in inv_out[0, 0]))

# ---------------------------------------------------------------- 九、抗调参
# ---------------------------------------------------------------- 九、抗调参
print("\n--- 九、抗调参（1 项）---")


def _default_of(spec, key):
    for k, _label, _kind, opts in spec.param_specs or []:
        if k == key:
            return (opts or {}).get("default")
    return None


saved = []
for node_name, key, alt in (("图像缩放", "zoom_interp", "最近邻"),
                            ("图像镜像", "flip_dir", "垂直"),
                            ("图像旋转", "rot_border", "白")):
    spec = NODE_SPECS[node_name]
    saved.append((spec, key, _default_of(spec, key)))
    for entry in spec.param_specs:
        if entry[0] == key:
            entry[3]["default"] = alt
try:
    again = NODE_SPECS["图像缩放"].run(None, make_img(), FULL, {"zoom_scale": 2.0})[0]
    check("㉙ ★ 抗调参：把默认值改成别的值后，显式传参的用例仍绿（引用常量、不钉默认值）",
          again.shape == (160, 200, 3), again.shape)
finally:
    for spec, key, value in saved:
        for entry in spec.param_specs:
            if entry[0] == key:
                entry[3]["default"] = value

print("")
print("=" * 74)
print("合计：PASS %d · FAIL %d" % (PASS, FAIL))
if FAILS:
    print("失败项：")
    for name in FAILS:
        print("  - " + name)
print("=" * 74)

# ★ 退出前放掉可能的 Qt 资源引用（本套不建 Qt 控件，保险起见仍清一次）
try:
    from PySide2.QtWidgets import QApplication
    from PySide2.QtGui import QIcon
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
except Exception:
    pass

sys.exit(1 if FAIL else 0)
