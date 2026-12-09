# -*- coding: utf-8 -*-
"""批次7 目标1-M3 第 1 次修改 —— 「图像拼接 + 图像叠加」判据（第 96 套）。

测的都是"用户能看见/能手算"的行为：
  拼接：方向 / 数目（0=自动）/ 重叠融合四档 / 裁剪百分比 / 路数不足 / 尺寸不一致 / 交换顺序
  叠加：α 两界与中间值 / 偏移 / 尺寸不同 / 取更亮·取更暗 / 输出尺寸=底图
  通用：roi=none · 树序 · 帮助文本 · **拼接后尺寸传给下游 ROI 软范围**（用户 2026.12.9 要求）
★ 测试图只写 temp\\。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

import main as m                                              # noqa: E402
from core import flow_engine                                  # noqa: E402
from core.NodeRegistry import NODE_SPECS                      # noqa: E402
from core import node_catalog                                # noqa: E402
from core.help_texts import HELP                              # noqa: E402
from ops.process import StitchOps, BlendOps                   # noqa: E402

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


def measure_multi_input(name):
    """量「图像输入」组的几何（M3 第 3 次修改：基本参数页错位）。

    返回 dict：gaps=相邻行间隙列表 / swap_h / swap_hint / last_spacer / spacers / spacers2（幂等复测）
    """
    from PySide2.QtWidgets import QVBoxLayout as _VBox
    w0 = m.MainWindow()
    dlg = m.GenericProcessDialog(w0.main_window,
                                 node=w0.add_flow_node(name, QPointF(120, 120)),
                                 main_window=w0)
    dlg.show()
    app.processEvents()
    app.processEvents()
    lay = dlg.ui.findChild(_VBox, "verticalLayout_7")
    rows = []
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.spacerItem() is not None:
            continue
        sub = it.layout()
        if sub is None:
            continue
        wds = [sub.itemAt(j).widget() for j in range(sub.count())
               if sub.itemAt(j) is not None and sub.itemAt(j).widget() is not None]
        if wds:
            rows.append((min(x.geometry().top() for x in wds),
                         max(x.geometry().bottom() for x in wds)))
    gaps = [rows[k][0] - rows[k - 1][1] - 1 for k in range(1, len(rows))]
    swap = getattr(dlg, "multi_input_swap", None)

    def _spacers():
        return sum(1 for i in range(lay.count())
                   if lay.itemAt(i).spacerItem() is not None)

    out = {"gaps": gaps,
           "swap_h": swap.height() if swap is not None else -1,
           "swap_hint": swap.sizeHint().height() if swap is not None else -1,
           "last_spacer": lay.itemAt(lay.count() - 1).spacerItem() is not None,
           "spacers": _spacers()}
    # 幂等：再装一次（会走"第二行已存在"的分支）+ 再 show 一次，弹簧不得变成 2 根
    dlg._install_multi_input_row()
    dlg.show()
    app.processEvents()
    out["spacers2"] = _spacers()
    dlg.close()
    w0.main_window.close()
    return out


if os.environ.get("T7M3C_DPI_CHILD") == "1":   # 子进程：125% 复测（只量几何）
    _m = measure_multi_input("图像拼接")
    _ok = (bool(_m["gaps"]) and all(g <= 12 for g in _m["gaps"])
           and _m["last_spacer"] and _m["spacers"] == 1 and _m["spacers2"] == 1
           and abs(_m["swap_h"] - _m["swap_hint"]) <= 2)
    print("CHILD dpi=%s %r ok=%s" % (os.environ.get("QT_FONT_DPI"), _m, _ok))
    sys.exit(0 if _ok else 1)


TMP = os.path.join(PROJ, "temp")
os.makedirs(TMP, exist_ok=True)
W, H = 160, 120


def solid(value, w=W, h=H):
    return np.full((h, w, 3), value, np.uint8)


A, B, C = solid(40), solid(100), solid(160)


def err_note(results):
    for item in results or []:
        if isinstance(item, dict) and item.get("__error__"):
            return str(item.get("__note__") or "")
    return ""


# ---------------- 拼接 ----------------
out, res = StitchOps.image_stitch([A, B], {"st_dir": StitchOps.DIR_X})
check("① 拼接 X 方向 2 路 ⇒ 输出 2W×H", out is not None and out.shape[:2] == (H, 2 * W),
      None if out is None else out.shape)

out, res = StitchOps.image_stitch([A, B], {"st_dir": StitchOps.DIR_Y})
check("② 拼接 Y 方向 2 路 ⇒ 输出 W×2H", out is not None and out.shape[:2] == (2 * H, W),
      None if out is None else out.shape)

out, res = StitchOps.image_stitch([A, B, C], {"st_dir": StitchOps.DIR_X, "st_count": 0})
seg = (round(float(out[:, 0:W].mean()), 1), round(float(out[:, W:2 * W].mean()), 1),
       round(float(out[:, 2 * W:3 * W].mean()), 1)) if out is not None else None
check("③ 3 路（拼接数目=0 自动）⇒ 按连线顺序拼、各段均值 40/100/160",
      seg == (40.0, 100.0, 160.0), seg)

ov = 10
expect = {
    StitchOps.BLEND_MEAN: 70,
    StitchOps.BLEND_MAX: 100,
    StitchOps.BLEND_MIN: 40,
    StitchOps.BLEND_KEEP: 40,
}
got = {}
for mode in expect:
    o, _r = StitchOps.image_stitch([A, B], {"st_dir": StitchOps.DIR_X, "st_overlap": ov, "st_blend": mode})
    got[mode] = (None if o is None else (o.shape[1], int(o[0, W - ov + 2, 0])))
exp = {k: (2 * W - ov, v) for k, v in expect.items()}
check("④ 重叠 10 像素 + 融合四档 ⇒ 尺寸 2W-ov、重叠区均值/最值/接尾与手算一致", got == exp, (got, exp))

o, _r = StitchOps.image_stitch([A, B], {"st_dir": StitchOps.DIR_X, "st_crop_x": 10})
cut = int(round(W * 0.1))
check("⑤ 左右裁剪 10% ⇒ 每路先裁两边各 10% 再拼", o is not None and o.shape[:2] == (H, 2 * (W - 2 * cut)),
      None if o is None else o.shape)

o, r = StitchOps.image_stitch([A, B, C], {"st_dir": StitchOps.DIR_X, "st_count": 4})
check("⑥ 拼接数目=4 但只连 3 路 ⇒ 红 + 日志含「需要 4 路」",
      o is None and "需要 4 路" in err_note(r), (None if o is None else o.shape, err_note(r)))

o, r = StitchOps.image_stitch([A, solid(100, W + 20, H)], {"st_dir": StitchOps.DIR_X})
check("⑦ 各路尺寸不一致 ⇒ 红 + 日志含「尺寸不一致」",
      o is None and "尺寸不一致" in err_note(r), err_note(r))

o, _r = StitchOps.image_stitch([B, A], {"st_dir": StitchOps.DIR_X})
check("⑧ 交换两路顺序 ⇒ 拼接结果左右对调（首段=后接进来的那张）",
      o is not None and round(float(o[:, 0:W].mean()), 1) == 100.0 and round(float(o[:, W:].mean()), 1) == 40.0,
      None if o is None else (float(o[:, 0:W].mean()), float(o[:, W:].mean())))

# ---------------- 叠加 ----------------
out, _r = BlendOps.image_blend([A, B], {"bl_alpha": 0.0})
check("⑨ 叠加 α=0 ⇒ 输出等于底图", out is not None and float(out.mean()) == 40.0,
      None if out is None else float(out.mean()))

out, _r = BlendOps.image_blend([A, B], {"bl_alpha": 1.0})
check("⑩ 叠加 α=1 ⇒ 贴入区等于叠加图", out is not None and float(out.mean()) == 100.0,
      None if out is None else float(out.mean()))

out, _r = BlendOps.image_blend([A, B], {"bl_alpha": 0.5})
expect_half = float(cv2.addWeighted(A, 0.5, B, 0.5, 0.0).mean())
check("⑪ 叠加 α=0.5 ⇒ 与 cv2.addWeighted 手算一致（均值 70）",
      out is not None and abs(float(out.mean()) - expect_half) <= 1e-6, None if out is None else float(out.mean()))

base = solid(40, 160, 120)
over = np.zeros((60, 80, 3), np.uint8)
over[:] = (10, 20, 30)
out, _r = BlendOps.image_blend([base, over], {"bl_alpha": 1.0, "bl_dx": 30, "bl_dy": 20})
hit = out[20 + 5, 30 + 5].tolist() if out is not None else None
check("⑫ 偏移 (30,20) 生效，输出尺寸=底图（160×120）、贴入点像素=叠加图",
      out is not None and out.shape[:2] == (120, 160) and [int(v) for v in hit] == [10, 20, 30], hit)

over_big = solid(200, 300, 300)
out, _r = BlendOps.image_blend([base, over_big], {"bl_alpha": 1.0, "bl_dx": 100, "bl_dy": 80})
check("⑬ 叠加图比底图大 ⇒ 不崩、越界裁掉、输出仍=底图尺寸",
      out is not None and out.shape[:2] == (120, 160) and int(out[110, 150, 0]) == 200,
      None if out is None else (out.shape, int(out[110, 150, 0])))

out_l, _r = BlendOps.image_blend([A, B], {"bl_mode": BlendOps.MODE_LIGHT})
out_d, _r = BlendOps.image_blend([A, B], {"bl_mode": BlendOps.MODE_DARK})
check("⑭ 取更亮 / 取更暗 ⇒ 与 np.maximum / np.minimum 一致",
      float(out_l.mean()) == float(np.maximum(A, B).mean()) and float(out_d.mean()) == float(np.minimum(A, B).mean()),
      (float(out_l.mean()), float(out_d.mean())))

# ---------------- 注册 / 树序 / 帮助 ----------------
spec_st = NODE_SPECS.get("图像拼接")
spec_bl = NODE_SPECS.get("图像叠加")
check("⑮ 两节点已注册、roi=none、路数声明正确（拼接 2~8 / 叠加 2~2）",
      (spec_st is not None and spec_bl is not None
       and spec_st.ui.get("roi") == "none" and spec_bl.ui.get("roi") == "none"
       and spec_st.max_inputs == 8 and spec_st.min_inputs == 2
       and spec_bl.max_inputs == 2 and spec_bl.min_inputs == 2),
      (getattr(spec_st, "max_inputs", None), getattr(spec_bl, "max_inputs", None)))

order = [n for g, names in node_catalog.GROUPS for n in names]
check("⑯ 树序按拼音：图像裁剪 < 图像叠加 < 二值化；滤波 < 图像拼接 < 图像平移",
      order.index("图像裁剪") < order.index("图像叠加") < order.index("二值化")
      and order.index("滤波") < order.index("图像拼接") < order.index("图像平移"),
      order)

h_st, h_bl = HELP.get("图像拼接", ""), HELP.get("图像叠加", "")
check("⑰ 帮助文本两段齐备（用途/输入输出/参数/典型场景）",
      all(k in h_st for k in ("【用途】", "【输入 / 输出】", "【参数】", "【典型场景】"))
      and all(k in h_bl for k in ("【用途】", "【输入 / 输出】", "【参数】", "【典型场景】")),
      (len(h_st), len(h_bl)))

# ---------------- 拼接后尺寸 → 下游 ROI（用户 2026.12.9 要求钉住） ----------------
w = m.MainWindow()
s1 = w.add_flow_node("图片源", QPointF(40, 40))
s1.params["source_type"] = "图片"
s1.params["source_path"] = os.path.join(TMP, "_m3_a.png")
cv2.imwrite(s1.params["source_path"], A)
s2 = w.add_flow_node("图片源", QPointF(240, 40))
s2.params["source_type"] = "图片"
s2.params["source_path"] = os.path.join(TMP, "_m3_b.png")
cv2.imwrite(s2.params["source_path"], B)
st = w.add_flow_node("图像拼接", QPointF(140, 160))
inv = w.add_flow_node("取反", QPointF(140, 280))
w.add_edge(s1, st)
w.add_edge(s2, st)
w.add_edge(st, inv)

frame = flow_engine._evaluated_node_input_frame(w, inv)
check("⑱ 拼接下游节点的「输入图」= 拼接后的尺寸（2W×H）",
      frame is not None and frame.shape[:2] == (H, 2 * W),
      None if frame is None else frame.shape)

dlg = m.GenericProcessDialog(w.main_window, node=inv, main_window=w)
soft_x = dlg.spin_roi_x.property("_soft_max")
soft_w = dlg.spin_roi_w.property("_soft_max")
check("⑲ 下游 ROI 软范围按拼接后尺寸：X 上限=2W-1、W 上限=2W",
      (soft_x, soft_w) == (2 * W - 1, 2 * W), (soft_x, soft_w))
dlg.close()

roi = w._resolve_roi(inv, (H, 2 * W, 3), None)
check("⑳ 下游「继承」= 全图（区域 = 0,0,2W,H，不是原图 160×120）",
      tuple(int(v) for v in roi[:4]) == (0, 0, 2 * W, H), roi[:4])
# ---------------- M3 第 2 次修改：两节点参数下移到「运行参数」页（与 VM 对齐；图像运算仍单页） ----------------
from PySide2.QtWidgets import QWidget                        # noqa: E402

_spec_st = NODE_SPECS.get("图像拼接")
_spec_bl = NODE_SPECS.get("图像叠加")
check("㉑ ★ 拼接 / 叠加 都不再声明 params_group（参数下移到运行参数页）",
      ("params_group" not in (_spec_st.ui or {})) and ("params_group" not in (_spec_bl.ui or {})),
      ((_spec_st.ui or {}).get("params_group"), (_spec_bl.ui or {}).get("params_group")))

bl = w.add_flow_node("图像叠加", QPointF(400, 160))
w.add_edge(s1, bl)
w.add_edge(s2, bl)
dlg_st = m.GenericProcessDialog(w.main_window, node=st, main_window=w)
run_page_st = dlg_st.ui.findChild(QWidget, "tab_2")
basic_page_st = dlg_st.ui.findChild(QWidget, "tab")
_on_run = all(run_page_st is not None and run_page_st.isAncestorOf(x)
              for x in dlg_st.param_controls.values())
_off_basic = all(not basic_page_st.isAncestorOf(x)
                 for x in dlg_st.param_controls.values())
check("㉒ ★ 拼接：6 个参数行在「运行参数」页，基本参数页不再挂参数行",
      dlg_st.ui.tabWidget.count() == 2 and len(dlg_st.param_controls) == 6
      and _on_run and _off_basic,
      (dlg_st.ui.tabWidget.count(), len(dlg_st.param_controls), _on_run, _off_basic))
dlg_st.close()

dlg_bl = m.GenericProcessDialog(w.main_window, node=bl, main_window=w)
run_page_bl = dlg_bl.ui.findChild(QWidget, "tab_2")
_bl_on_run = all(run_page_bl is not None and run_page_bl.isAncestorOf(x)
                 for x in dlg_bl.param_controls.values())
check("㉒b ★ 叠加：4 个参数行同样在「运行参数」页（两页）",
      dlg_bl.ui.tabWidget.count() == 2 and len(dlg_bl.param_controls) == 4 and _bl_on_run,
      (dlg_bl.ui.tabWidget.count(), len(dlg_bl.param_controls), _bl_on_run))
dlg_bl.close()

math_node = w.add_flow_node("图像运算", QPointF(400, 300))
dlg_math = m.GenericProcessDialog(w.main_window, node=math_node, main_window=w)
check("㉓ ★ 回归：「图像运算」仍是单页（params_group=math 保留）",
      (NODE_SPECS["图像运算"].ui or {}).get("params_group") == "math"
      and dlg_math.ui.tabWidget.count() == 1,
      ((NODE_SPECS["图像运算"].ui or {}).get("params_group"), dlg_math.ui.tabWidget.count()))
dlg_math.close()

# ---------------- M3 第 3 次修改：基本参数页「图像输入」组错位（用户 2026.12.10 报） ----------------
_m_st = measure_multi_input("图像拼接")
check("㉔ ★ 拼接：「图像输入」两行贴着（行距 ≤12px；修前 46px）",
      bool(_m_st["gaps"]) and all(g <= 12 for g in _m_st["gaps"]), _m_st["gaps"])
check("㉕ ★ 拼接：组底有且只有一根弹簧（再装一次仍 1 根 = 幂等）",
      _m_st["last_spacer"] and _m_st["spacers"] == 1 and _m_st["spacers2"] == 1,
      (_m_st["last_spacer"], _m_st["spacers"], _m_st["spacers2"]))
check("㉖ ★ 拼接：「交换」按钮紧贴第二行（间隙 ≤12px；修前 46px）且高度 = sizeHint（±2）",
      len(_m_st["gaps"]) >= 2 and _m_st["gaps"][-1] <= 12
      and abs(_m_st["swap_h"] - _m_st["swap_hint"]) <= 2,
      (_m_st["gaps"], _m_st["swap_h"], _m_st["swap_hint"]))
_m_bl = measure_multi_input("图像叠加")
check("㉖b ★ 叠加同样修好（行距 ≤12 · 弹簧 1 根 · 按钮不撑大）",
      bool(_m_bl["gaps"]) and all(g <= 12 for g in _m_bl["gaps"])
      and _m_bl["spacers"] == 1 and _m_bl["spacers2"] == 1
      and abs(_m_bl["swap_h"] - _m_bl["swap_hint"]) <= 2, _m_bl)

import subprocess                                            # noqa: E402
_child_env = dict(os.environ)
_child_env["T7M3C_DPI_CHILD"] = "1"
_child_env["QT_FONT_DPI"] = "120"
_r = subprocess.run([sys.executable, os.path.abspath(__file__)],
                    capture_output=True, text=True, env=_child_env, cwd=PROJ)
check("㉗ ★ 125% DPI（QT_FONT_DPI=120）下同样贴顶、弹簧 1 根、按钮不撑大",
      _r.returncode == 0, (_r.returncode, (_r.stdout or "")[-200:], (_r.stderr or "")[-120:]))

w.main_window.close()

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
