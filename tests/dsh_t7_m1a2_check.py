# -*- coding: utf-8 -*-
"""批次7 目标1-M1a 第 2 次修改的判据（第 68 套）。

覆盖（用户 2026.12.4 拍板的四条语义）：
  A  ROI = 「取哪块作为本节点的输入」
  B  尺寸会变的算子（缩放 / 旋转）也保留 ROI：输出 = 那块的结果
  C  ROI 必须沿数据流传递
  D  ROI 坐标相对「本节点的输入图」
以及两个 UI 改造：
  E  参数窗口用 ui["roi"] 能力声明（数据驱动，不在 dialog 里为某个节点写 if）
  F  图像裁剪 = draw_sync（只留「绘制 / 框选」，框完就是裁剪区）

跑法： python tests\dsh_t7_m1a2_check.py
"""
import sys

sys.path.insert(0, ".")

import numpy as np

TOTAL = [0]
FAILED = [0]


def check(title, ok, detail=None):
    TOTAL[0] += 1
    if not ok:
        FAILED[0] += 1
    print("%s  %s%s" % ("PASS" if ok else "FAIL", title,
                        "" if ok else "   <- %r" % (detail,)))


# ---------------------------------------------------------------- 造图
# 200x150：左上 60x60 纯红，其余深灰 —— 裁/缩/旋都能看出颜色差异
IMG = np.full((150, 200, 3), 60, np.uint8)
IMG[0:60, 0:60] = (0, 0, 255)

from core.NodeRegistry import get_spec
from ops.process.CropOps import CROP_SPECS

print("\n--- 一、能力声明 ui[\"roi\"]（5 项）---")
check("① 图像缩放 ui.roi == full（保留 ROI）", get_spec("图像缩放").ui.get("roi") == "full",
      getattr(get_spec("图像缩放"), "ui", None))
check("② 图像旋转 ui.roi == full（保留 ROI）", get_spec("图像旋转").ui.get("roi") == "full",
      getattr(get_spec("图像旋转"), "ui", None))
check("③ 图像平移 ui.roi == full", get_spec("图像平移").ui.get("roi") == "full",
      getattr(get_spec("图像平移"), "ui", None))
check("④ 图像镜像 ui.roi == full", get_spec("图像镜像").ui.get("roi") == "full",
      getattr(get_spec("图像镜像"), "ui", None))
check("⑤ 图像裁剪 ui.roi == draw_sync（只留绘制 / 框选）",
      get_spec("图像裁剪").ui.get("roi") == "draw_sync",
      getattr(get_spec("图像裁剪"), "ui", None))
check("⑥ 老算子没写声明 ⇒ ui 为空 dict（等价 full，零回归）",
      (getattr(get_spec("灰度"), "ui", None) or {}) == {},
      getattr(get_spec("灰度"), "ui", None))

print("\n--- 二、ROI = 取哪块做输入（缩放 / 旋转）（7 项）---")
zs = get_spec("图像缩放")
# ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：ROI 默认「就地」（ROI 内缩放 + 中心锚点贴回，
#   输出尺寸不变）；「裁出」才是「输出 = 那块 × 系数」。下面按模式分别断言。
ZP = {"zoom_scale": 2.0, "zoom_w": 0, "zoom_h": 0, "zoom_interp": "线性"}
out_roi, _ = zs.run(None, IMG, (0, 0, 100, 100), dict(ZP, zoom_roi_mode="裁出"))
check("⑦ ★ 缩放 ROI + 「裁出」⇒ 输出 200×200（不是整图 2×）",
      out_roi.shape[:2] == (200, 200), out_roi.shape)
out_roi_local, _ = zs.run(None, IMG, (0, 0, 100, 100), dict(ZP))
check("⑦b ★ 缩放 ROI + 「就地」（默认）⇒ 输出仍 = 原图尺寸（框外不动）",
      out_roi_local.shape[:2] == IMG.shape[:2], out_roi_local.shape)
out_full, _ = zs.run(None, IMG, (0, 0, 200, 150), dict(ZP))
check("⑧ 缩放 ROI 覆盖整图 ⇒ 输出 400×300（与「作用于整图」等价，零回归）",
      out_full.shape[:2] == (300, 400), out_full.shape)
# 输出内容：ROI 那块是纯红（左上 60x60 在 100x100 内）⇒ 裁出后整块都应是红
patch_center = out_roi[100, 100]
check("⑨ ★ 缩放 ROI「裁出」的输出内容来自那块（纯红区域放大后中心仍是红）",
      int(patch_center[2]) > 200 and int(patch_center[0]) < 60, patch_center.tolist())

rs = get_spec("图像旋转")
# ★ 批次7 目标1-M1a 第 3 次修改：ROI 默认「就地」⇒ ROI 内旋转 + 中心锚点贴回，输出尺寸不变
RP = {"rot_angle": 90.0, "rot_keep_size": True, "rot_cx": -1, "rot_cy": -1,
      "rot_border": "黑", "rot_roi_mode": "就地"}
out_rot_roi, _ = rs.run(None, IMG, (0, 0, 100, 100), dict(RP))
check("⑩ ★ 旋转 ROI 就地（默认）⇒ 输出仍是原图尺寸（200×150），框外一个像素不动",
      out_rot_roi.shape[:2] == IMG.shape[:2], out_rot_roi.shape)
out_rot_cut, _ = rs.run(None, IMG, (0, 0, 100, 100), dict(RP, rot_roi_mode="裁出"))
check("⑩b 旋转 ROI 选「裁出」⇒ 输出 = 那块旋转后的结果（100×100）",
      out_rot_cut.shape[:2] == (100, 100), out_rot_cut.shape)
out_rot_full, _ = rs.run(None, IMG, (0, 0, 200, 150), dict(RP))
check("⑪ 旋转 ROI 覆盖整图 ⇒ 输出 200×150（零回归）", out_rot_full.shape[:2] == (150, 200),
      out_rot_full.shape)

print("\n--- 三、裁剪 = draw_sync（4 项）---")
c_ok, r_ok = CROP_SPECS[0]["run"](None, IMG, (10, 5, 40, 30), {})
check("⑫ 框选 (10,5,40,30) ⇒ 输出 30h × 40w", c_ok.shape == (30, 40, 3), c_ok.shape)
c_none, r_none = CROP_SPECS[0]["run"](None, IMG, (0, 0, 0, 0), {})
check("⑬ ★ 没框选（ROI 0 尺寸）⇒ 整图输出（框了才裁）", c_none.shape == (150, 200, 3),
      c_none.shape)
notes = [str(it.get("__note__", "")) for it in r_none if isinstance(it, dict)]
check("⑭ 没框选时结果里说明「未框选」（不静默）", any("未框选" in n for n in notes), notes)
check("⑮ ★ 裁剪节点不再有 crop_x/y/w/h 参数（手填框已删）",
      not any(str(k).startswith("crop_") and k not in ("crop_hint",)
              for k, _l, _k, _o in (get_spec("图像裁剪").param_specs or [])),
      get_spec("图像裁剪").param_specs)
print("\n--- 四、ROI 沿数据流传递（直接串 _execute_node，测的是同一段引擎逻辑）（5 项）---")
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide2.QtWidgets import QApplication, QMainWindow

_app = QApplication.instance() or QApplication(sys.argv)
import main as m

host = m.MainWindow()
host.main_window = QMainWindow()
host.main_window.resize(1000, 700)
host.current_static_image = IMG.copy()
host.current_static_path = "probe.png"


def mk(name, params=None, pos=(80, 40)):
    from PySide2.QtCore import QPointF
    node = host.add_flow_node(name, QPointF(pos[0], pos[1]))
    if params:
        node.params.update(params)
    return node


from core.flow_engine import FlowEngineMixin

# A 流程：镜像(自己画框 10,10,100,80) → 平移(继承) → 缩放(继承)
mir = mk("图像镜像", {"roi_x": 10, "roi_y": 10, "roi_w": 100, "roi_h": 80,
                     "roi_inherit": False, "roi_shape": "矩形", "flip_dir": "水平"}, (80, 40))
shf = mk("图像平移", {"roi_inherit": True, "roi_source": "roi", "roi_margin": 0,
                     "shift_dx": 0, "shift_dy": 0, "shift_border": "黑"}, (80, 160))
zom = mk("图像缩放", {"roi_inherit": True, "roi_source": "roi", "roi_margin": 0,
                     "zoom_scale": 1.0, "zoom_w": 0, "zoom_h": 0, "zoom_interp": "线性"}, (80, 280))

out_m, _r, roi_m, _s = host._execute_node(mir, IMG, None, None)
out_s, _r2, roi_s, _s2 = host._execute_node(shf, out_m, None, roi_m)
out_z, _r3, roi_z, _s3 = host._execute_node(zom, out_s, None, roi_s)
print("    实测 roi_info：镜像=%s 平移=%s 缩放=%s" % (roi_m[:4], roi_s[:4], roi_z[:4]))
# ★ 批次7 目标1-M1a 第 3 次修改（用户 2026.12.4）：ROI 语义重构后——
#   「绘制」= 自己用这块；「继承」= 全图（**不再**沿数据流继承上游的框）。
#   ⇒ 旧断言"三者 ROI 逐级一致"已被推翻；这里断言新语义，并补一条"绘制 + 就地"的正例。
IMG_H, IMG_W = IMG.shape[:2]
check("⑯ ★★ A 流程：镜像「绘制」ROI(10,10,100,80) ⇒ 它自己就用这块",
      roi_m[:4] == (10, 10, 100, 80), roi_m[:4])
check("⑰ ★★ A 流程：平移「继承」⇒ 全图（不再被上游那个框带跑）",
      roi_s[:4] == (0, 0, IMG_W, IMG_H), roi_s[:4])
check("⑱ ★★ A 流程：缩放「继承」⇒ 全图（同上）",
      roi_z[:4] == (0, 0, IMG_W, IMG_H), roi_z[:4])
zom.params.update({"roi_inherit": False, "roi_x": 10, "roi_y": 10, "roi_w": 100, "roi_h": 80})
_out_z2, _r4, roi_z2, _s4 = host._execute_node(zom, out_s, None, None)
check("⑱b ★ 缩放改成「绘制」框 (10,10,100,80) ⇒ 就用这块（就地：输出尺寸仍=原图）",
      roi_z2[:4] == (10, 10, 100, 80) and _out_z2.shape[:2] == (IMG_H, IMG_W),
      (roi_z2[:4], _out_z2.shape))

# B 流程：上游不设 ROI ⇒ 全链全图
mir2 = mk("图像镜像", {"roi_inherit": True, "roi_source": "roi", "roi_margin": 0,
                      "flip_dir": "水平"}, (300, 40))
shf2 = mk("图像平移", {"roi_inherit": True, "roi_source": "roi", "roi_margin": 0,
                      "shift_dx": 0, "shift_dy": 0, "shift_border": "黑"}, (300, 160))
zom2 = mk("图像缩放", {"roi_inherit": True, "roi_source": "roi", "roi_margin": 0,
                      "zoom_scale": 1.0, "zoom_w": 0, "zoom_h": 0, "zoom_interp": "线性"}, (300, 280))
o1, _q, r1, _t = host._execute_node(mir2, IMG, None, None)
o2, _q2, r2, _t2 = host._execute_node(shf2, o1, None, r1)
o3, _q3, r3, _t3 = host._execute_node(zom2, o2, None, r2)
full = (0, 0, 200, 150)
print("    实测 roi_info（B）：镜像=%s 平移=%s 缩放=%s" % (r1[:4], r2[:4], r3[:4]))
check("⑲ ★ B 流程：上游不设 ROI ⇒ 平移 / 缩放都拿到全图",
      r2[:4] == full and r3[:4] == full, (r2[:4], r3[:4]))



print("\n--- 五、防腐化：dialog 里不许为某个节点写 if（2 项）---")
import io as _io

dialog_src = _io.open("ui/LineParamsDialog.py", encoding="utf-8", newline="").read()
gen_src = _io.open("ui/GenericProcessDialog.py", encoding="utf-8", newline="").read()
# ★ 只钉「有没有针对节点名写分支」这件事（注释 / docstring 里出现算子名不算问题）
node_names = ("图像裁剪", "图像缩放", "图像旋转", "图像平移", "图像镜像")
hit = []
for _src in (dialog_src, gen_src):
    for _line in _src.split("\n"):
        _code = _line.split("#")[0]          # 去掉行尾注释再看
        if "name ==" not in _code:
            continue
        for _n in node_names:
            if ('"' + _n + '"') in _code or ("'" + _n + "'") in _code:
                hit.append(_line.strip())
check("⑳ ★ 参数窗口里**没有**针对新算子名写 if 分支（能力全靠声明，不是堆 if）",
      hit == [], hit)
check("㉑ ★ 参数窗口按 ui 能力分派（_roi_cap / _apply_roi_caps 存在）",
      "_apply_roi_caps" in dialog_src and "_roi_cap" in dialog_src, None)

print("\n--- 六、零回归（3 项）---")
sh = get_spec("图像平移")
o_sh, _ = sh.run(None, IMG, (0, 0, 200, 150), {"shift_dx": 0, "shift_dy": 0, "shift_border": "黑"})
check("㉒ 平移 dx=dy=0 ⇒ 与原图逐像素相等", np.array_equal(o_sh, IMG), None)
roi_sh, _ = sh.run(None, IMG, (100, 60, 100, 90), {"shift_dx": 5, "shift_dy": 5, "shift_border": "黑"})
check("㉓ ★ 平移仍支持 ROI（ROI 外区域保持原样：左上角还是那个红块）",
      np.array_equal(roi_sh[0:10, 0:10], IMG[0:10, 0:10]), roi_sh[0, 0].tolist())
fl = get_spec("图像镜像")
o_fl, _ = fl.run(None, IMG, (0, 0, 200, 150), {"flip_dir": "水平"})
check("㉔ 镜像 水平 ⇒ 第 0 列 == 原最后一列",
      np.array_equal(o_fl[:, 0], IMG[:, -1]), None)

print("\n合计：PASS %d · FAIL %d" % (TOTAL[0] - FAILED[0], FAILED[0]))
sys.exit(0 if FAILED[0] == 0 else 1)

