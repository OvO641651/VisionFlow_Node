# -*- coding: utf-8 -*-
"""第 88 套：批次7 目标1-M1b 第 5 次修改 —— 「仿射变换」加 `变换类型` 四档（缩放/镜像/平移/自定义）。

用户 2026.12.5：「保留现在的内容，再添加使用仿射来实现缩放、镜像、平移……自定义为现在的样子……
缩放镜像平移的算法使用仿射的函数来实现，和原本的节点在算法上区分……其他选项时不需要显示源点目标点
这些参数，只需要显示 vision master 图片中出现的参数即可。」

拍板：① 平移正 = 右/下（与「图像平移」一致，VM 相反）② 宽高比 = 输出宽/输出高（0=自动）
③ 镜像/平移不显示填充参数（固定黑）④ 默认「自定义」⑤ 不加"填充值"⑥ 名字/树位置不变、不做剪裁。

跑法： python tests\dsh_t7_m1b5_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

PASS = [0]
FAIL = [0]


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  " + name)
    else:
        FAIL[0] += 1
        print("FAIL  " + name + "   <- %r" % (detail,))


print("=" * 74)
print("第 88 套：M1b 第 5 次修改（仿射变换 = 缩放 / 镜像 / 平移 / 自定义）")
print("=" * 74)

import main as m                                          # noqa: E402
from core.NodeRegistry import get_spec                     # noqa: E402
from core import help_texts                                # noqa: E402
from ops.process import AffineOps as A                     # noqa: E402

IMG = np.full((150, 200, 3), 60, np.uint8)                 # 200×150，左上 60×60 纯红
IMG[0:60, 0:60] = (0, 0, 255)
H, W = IMG.shape[:2]
AFF = get_spec("仿射变换")


def run(params, image=None):
    src = IMG if image is None else image
    out, res = AFF.run(None, src.copy(), (0, 0, src.shape[1], src.shape[0]), dict(params))
    return out, res


def err_text(res):
    for item in res or []:
        if isinstance(item, dict) and item.get("__note__"):
            return str(item["__note__"])
    return ""


def real_params(spec):
    return [p for p in (spec.param_specs or ()) if p[2] != "label"]


# ===================== 一、参数与声明（6 项）=====================
print("\n--- 一、参数与声明（6 项）---")
keys = [p[0] for p in (AFF.param_specs or ())]
check("① ★ 第一项是「变换类型」、默认「自定义」（老项目零变化）",
      keys[0] == "aff_mode" and AFF.param_specs[0][3].get("default") == "自定义",
      (keys[:1], AFF.param_specs[0][3]))
check("② ★ 真参数 = 22 个（1 模式 + 2 缩放 + 1 镜像 + 2 平移 + 自定义那套 + 2 共用）",
      len(real_params(AFF)) == 22, len(real_params(AFF)))
pick = (getattr(AFF, "ui", None) or {}).get("pick") or {}
check("③ ui[\"pick\"] 声明了档位条件（mode_key=aff_mode / mode_value=自定义）",
      pick.get("mode_key") == "aff_mode" and pick.get("mode_value") == "自定义", pick)
check("④ 缩放档参数存在且默认 1.0 / 0.0",
      AFF.param_specs[1][0] == "aff_scale" and AFF.param_specs[2][0] == "aff_aspect"
      and AFF.param_specs[1][3].get("default") == 1.0
      and AFF.param_specs[2][3].get("default") == 0.0,
      (AFF.param_specs[1][0], AFF.param_specs[2][0]))
check("⑤ 镜像档默认「水平」、平移档默认 0 / 0",
      AFF.param_specs[3][3].get("default") == "水平"
      and AFF.param_specs[4][3].get("default") == 0
      and AFF.param_specs[5][3].get("default") == 0,
      [p[3].get("default") for p in AFF.param_specs[3:6]])
help_txt = help_texts.HELP.get("仿射变换", "")
param_lines = [ln.strip() for ln in help_txt.splitlines()]
_idx = param_lines.index("【参数】") if "【参数】" in param_lines else -1
_block = []
if _idx >= 0:
    for _ln in param_lines[_idx + 1:]:
        if _ln.startswith("【"):
            break
        if _ln:
            _block.append(_ln)
check("⑥ 帮助文本含四档 + 【参数】每行一个「：」且以 ①②③ 开头（第 85 套同口径）",
      all(t in help_txt for t in ("缩放", "镜像", "平移", "自定义"))
      and _block and all(ln[:1] in "①②③④⑤⑥⑦⑧⑨⑩⑪⑫" and ln.count("：") == 1 for ln in _block),
      _block[:3])

# ===================== 二、缩放（4 项）=====================
print("\n--- 二、缩放档（4 项）---")
out, res = run({"aff_mode": "缩放", "aff_scale": 2.0})
check("⑦ 尺度 2.0 ⇒ 输出 2W×2H = 400×300", out.shape[:2] == (300, 400) and not res,
      (out.shape, res))
out, res = run({"aff_mode": "缩放", "aff_scale": 0.5})
check("⑧ 尺度 0.5 ⇒ 输出 100×75", out.shape[:2] == (75, 100), out.shape)
out, _ = run({"aff_mode": "缩放", "aff_scale": 2.0, "aff_aspect": 1.0})
check("⑨ 宽高比 1.0 ⇒ 输出正方形 400×400", out.shape[:2] == (400, 400), out.shape)
def red_box(image):
    mask = (image[:, :, 2] > 200) & (image[:, :, 0] < 80)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1),
            int(ys.max() - ys.min() + 1))


out2, _ = run({"aff_mode": "缩放", "aff_scale": 2.0})
box2 = red_box(out2)
check("⑩ ★ 缩放 2.0 的红块从 60×60 变成 120×120（±1px；不要求与 cv2.resize 逐像素相等）",
      out2.shape[:2] == (300, 400) and box2 is not None
      and abs(box2[2] - 120) <= 1 and abs(box2[3] - 120) <= 1 and box2[0] <= 1 and box2[1] <= 1,
      (out2.shape, box2))

# ===================== 三、镜像（3 项）=====================
print("\n--- 三、镜像档（3 项）---")
for want, code, name in (("水平", 1, "水平"), ("垂直", 0, "垂直"), ("水平垂直", -1, "水平垂直")):
    out, res = run({"aff_mode": "镜像", "aff_mirror": want})
    ref = cv2.flip(IMG, code)
    diff = int(np.abs(out.astype(int) - ref.astype(int)).max())
    check("⑪ 镜像 %s ⇒ 与 cv2.flip 逐像素差 0（整数映射，零重采样）" % name,
          out.shape == IMG.shape and diff == 0 and not res, (out.shape, diff, res))

# ===================== 四、平移（3 项）=====================
print("\n--- 四、平移档（3 项）---")


def manual_shift(image, dx, dy):
    out = np.zeros_like(image)
    h, w = image.shape[:2]
    xs0, xs1 = max(0, -dx), min(w, w - dx)
    ys0, ys1 = max(0, -dy), min(h, h - dy)
    if xs0 < xs1 and ys0 < ys1:
        out[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx] = image[ys0:ys1, xs0:xs1]
    return out


for dx, dy in ((30, 20), (-30, 0), (0, -25)):
    out, res = run({"aff_mode": "平移", "aff_shift_x": dx, "aff_shift_y": dy})
    ref = manual_shift(IMG, dx, dy)
    diff = int(np.abs(out.astype(int) - ref.astype(int)).max())
    check("⑫ 平移 (%+d, %+d) ⇒ 与手工平移逐像素差 0（正 = 右 / 下）" % (dx, dy),
          out.shape == IMG.shape and diff == 0 and not res, (out.shape, diff, res))

# ===================== 五、自定义零回归（3 项）=====================
print("\n--- 五、自定义档零回归（3 项）---")
out, res = run({})
check("⑬ 自定义默认（什么都不填）⇒ 恒等 + note（原语义）",
      out.shape == IMG.shape and "对应点都是默认值" in err_text(res), res)
p = {"aff_mode": "自定义", "aff_dir": "整图映射",
     "aff_src1x": 0, "aff_src1y": 0, "aff_src2x": 60, "aff_src2y": 0,
     "aff_src3x": 0, "aff_src3y": 60,
     "aff_dst1x": 0, "aff_dst1y": 0, "aff_dst2x": 120, "aff_dst2y": 0,
     "aff_dst3x": 0, "aff_dst3y": 120, "aff_keep_size": False}
out, res = run(p)
check("⑭ 自定义 3 点映射（60×60 → 120×120，keep_size=False）⇒ 输出 120×120",
      out.shape[:2] == (120, 120), (out.shape, res))
mir = {"aff_mode": "自定义", "aff_dir": "整图映射",
       "aff_dst1x": W - 1, "aff_dst1y": 0, "aff_dst2x": 0, "aff_dst2y": 0,
       "aff_dst3x": W - 1, "aff_dst3y": H - 1}
out, res = run(mir)
check("⑮ ★ 自定义档把左右角对调 ⇒ 仍被语义校验拦（报「顺序不对」，自由度约束只在自定义）",
      "顺序不对" in err_text(res), res)

# ===================== 六、约束只在自定义（2 项）=====================
print("\n--- 六、非自定义档不经过点数校验（2 项）---")
out, res = run({"aff_mode": "镜像", "aff_mirror": "水平"})
check("⑯ 镜像档执行 **不报**「顺序不对」（本档不生成/不校验对应点）",
      not res and out.shape == IMG.shape, res)
out, res = run({"aff_mode": "平移", "aff_shift_x": 10})
check("⑰ 平移档执行不报错（点参数完全不参与）", not res, res)

# ===================== 七、参数窗口显隐（5 项）=====================
print("\n--- 七、参数窗口：四档显隐（5 项）---")
w = m.MainWindow()
w.current_static_image = IMG.copy()
ui = w.main_window
node = w.add_flow_node("仿射变换", QPointF(80, 80))
dlg = m.GenericProcessDialog(ui, node=node, main_window=w)
dlg.resize(420, 760)
dlg.show()
for _ in range(3):
    app.processEvents()
dlg.ui.tabWidget.setCurrentIndex(1)
for _ in range(3):
    app.processEvents()
ctrl = dlg.param_controls


def visible(key):
    box = ctrl.get(key)
    return None if box is None else box.isVisibleTo(dlg)


check("⑱ 默认「自定义」档：源点在、缩放/镜像/平移参数都不在",
      ctrl["aff_mode"].currentText() == "自定义" and visible("aff_src1x") is True
      and visible("aff_scale") is False and visible("aff_mirror") is False
      and visible("aff_shift_x") is False,
      (visible("aff_src1x"), visible("aff_scale"), visible("aff_mirror")))
# ★ 用 isHidden() 而不是 isVisibleTo()：当前停在「运行参数」页，基本参数页的控件 isVisibleTo 恒 False
check("⑲ 自定义档「点选对应点」行可见",
      not dlg.pick_row_widget.isHidden(), dlg.pick_row_widget.isHidden())
check("⑳ 自定义 + 摆正 ⇒ 目标点行可见但**灰掉不可编辑**（防「改了不生效」的误导）",
      visible("aff_dst1x") is True and ctrl["aff_dst1x"].isEnabled() is False,
      (visible("aff_dst1x"), ctrl["aff_dst1x"].isEnabled()))
ctrl["aff_dir"].setCurrentText("整图映射")
for _ in range(3):
    app.processEvents()
check("㉑ 切「整图映射」⇒ 目标点可编辑", ctrl["aff_dst1x"].isEnabled() is True, None)
ctrl["aff_mode"].setCurrentText("缩放")
for _ in range(3):
    app.processEvents()
check("㉒ 切「缩放」⇒ 出现尺度/宽高比/插值/填充；源点、目标点、点选行全部消失",
      visible("aff_scale") is True and visible("aff_aspect") is True
      and visible("aff_src1x") is False and visible("aff_dst1x") is False
      and visible("aff_interp") is True and visible("aff_border") is True
      and dlg.pick_row_widget.isHidden(),
      (visible("aff_scale"), visible("aff_src1x"), dlg.pick_row_widget.isHidden()))
ctrl["aff_mode"].setCurrentText("镜像")
for _ in range(3):
    app.processEvents()
check("㉓ 切「镜像」⇒ 只有镜像方向（源点/目标点/缩放参数都不可见）",
      visible("aff_mirror") is True and visible("aff_scale") is False
      and visible("aff_src1x") is False, (visible("aff_mirror"), visible("aff_scale")))
ctrl["aff_mode"].setCurrentText("平移")
for _ in range(3):
    app.processEvents()
check("㉔ 切「平移」⇒ X / Y 移动距离出现、镜像方向消失",
      visible("aff_shift_x") is True and visible("aff_shift_y") is True
      and visible("aff_mirror") is False, (visible("aff_shift_x"), visible("aff_mirror")))

# ===================== 八、边界与安全（3 项）=====================
print("\n--- 八、边界与安全（3 项）---")
fixed, notes, errors = A.validate_affine({"aff_mode": "缩放", "aff_scale": 99.0, "aff_aspect": -5.0})
check("㉕ 尺度 99 ⇒ 夹到 16；宽高比 -5 ⇒ 0（有纠正说明）",
      fixed["aff_scale"] == 16.0 and fixed["aff_aspect"] == 0.0 and len(notes) == 2,
      (fixed, notes))
fixed, notes, _e = A.validate_affine({"aff_mode": "平移", "aff_shift_x": 99999})
check("㉖ X 位移 99999 ⇒ 夹到 4096", fixed["aff_shift_x"] == 4096, fixed)
big = np.zeros((800, 1200, 3), np.uint8)
out, res = run({"aff_mode": "缩放", "aff_scale": 16.0}, image=big)
check("㉗ 缩放后超 16384 边长 ⇒ 报「太大」并跳过（不会把内存打爆）",
      "太大" in err_text(res) and out.shape == big.shape, (out.shape, res))

# ===================== 收尾 =====================
try:
    dlg.close()
    app.processEvents()
except Exception:
    pass

print()
print("=" * 74)
print("第 88 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
