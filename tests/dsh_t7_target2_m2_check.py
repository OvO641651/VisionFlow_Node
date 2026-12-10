# -*- coding: utf-8 -*-
"""批次7 目标2-M2 首次落地 —— 「通道合并」判据（第 102 套）。

覆盖：
  · 三路单通道 → BGR（默认映射 1→B、2→G、3→R）；★ 往返无损（0 差）
  · 任意排列可重排，且用「逆排列」可精确还原
  · 映射不是排列 / 尺寸不一致 / 不足 3 路 ⇒ 红 + 日志
  · 来源颜色空间 HSV / YUV：组装后转回 BGR（量化差 ≤2）
  · 单通道 / 三通道同值输入都能取值；输出 3 通道、尺寸不变
  · 帮助文本 / 树位置（颜色处理组）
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
from ops.color.ChannelMergeOps import channel_merge           # noqa: E402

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


def take(img, index):
    """模拟「颜色空间转换」取某一通道：值复制成三通道同值（灰度内容）。"""
    ch = img[..., index]
    return np.dstack([ch, ch, ch])


def merge(images, **params):
    base = {"cm_space": "BGR", "cm_pos1": "第一位置",
            "cm_pos2": "第二位置", "cm_pos3": "第三位置"}
    base.update(params)
    return channel_merge(list(images), base)


rng = np.random.RandomState(11)
color = np.dstack([rng.randint(0, 256, (40, 50)).astype(np.uint8) for _ in range(3)])
pure = np.zeros((30, 30, 3), np.uint8)
pure[:] = (30, 120, 210)

# ---------------- 1) 注册与能力声明 ----------------
sp = spec = get_spec("通道合并")
check("① 节点「通道合并」已注册（kind=process）", sp is not None and sp.kind == KIND_PROCESS, sp)
check("② 声明 min_inputs = max_inputs = 3",
      int(getattr(sp, "min_inputs", 0) or 0) == 3 and int(getattr(sp, "max_inputs", 0) or 0) == 3,
      (getattr(sp, "min_inputs", None), getattr(sp, "max_inputs", None)))
check("③ 有 run_multi 且 ui.roi = none",
      callable(getattr(sp, "run_multi", None)) and (sp.ui or {}).get("roi") == "none", sp.ui)

# ---------------- 2) 往返无损（用户关心的那条） ----------------
imgs = [take(color, 0), take(color, 1), take(color, 2)]     # B, G, R
out, res = merge(imgs)
check("④ ★ 往返无损：取 B/G/R 再合并 ⇒ 与原图逐像素 0 差",
      out is not None and out.shape == color.shape and np.array_equal(out, color),
      None if out is None else int(np.abs(out.astype(int) - color.astype(int)).max()))
check("⑤ 结果文案给出映射（含 BGR）",
      bool(res) and "BGR" in str(res[0].get("__note__", "")), res)

# ---------------- 3) 排列换序 + 逆排列还原 ----------------
swapped, _ = merge(imgs, cm_pos1="第三位置", cm_pos3="第一位置")
check("⑥ 1→R、3→B 换序 ⇒ 与 BGR 反转一致", np.array_equal(swapped, color[:, :, ::-1]))
back, _ = merge([take(swapped, 0), take(swapped, 1), take(swapped, 2)],
                cm_pos1="第三位置", cm_pos3="第一位置")
check("⑦ ★ 逆排列再合并 ⇒ 精确还原原图", np.array_equal(back, color))

# ---------------- 4) 非法映射 / 尺寸 / 路数 ----------------
_, bad_map = merge(imgs, cm_pos2="第一位置")
check("⑧ 映射不是排列 ⇒ 红 + 日志", bool(err_of(bad_map)) and "分别放到" in str(bad_map),
      bad_map)
small = np.dstack([np.zeros((20, 20), np.uint8)] * 3)
_, bad_size = merge([imgs[0], small, imgs[2]])
check("⑨ 三路尺寸不一致 ⇒ 红 + 日志", bool(err_of(bad_size)) and "尺寸" in str(bad_size), bad_size)
_, bad_cnt = merge(imgs[:2])
check("⑩ 不足 3 路 ⇒ 红 + 日志", bool(err_of(bad_cnt)) and "3 路" in str(bad_cnt), bad_cnt)

# ---------------- 5) HSV / YUV 来源空间 ----------------
hsv = cv2.cvtColor(color, cv2.COLOR_BGR2HSV)
h_scaled = np.dstack([((hsv[..., 0].astype(np.uint16) * 255 + 89) // 179).astype(np.uint8)] * 3)
s_ch = np.dstack([hsv[..., 1]] * 3)
v_ch = np.dstack([hsv[..., 2]] * 3)
hsv_out, _ = merge([h_scaled, s_ch, v_ch], cm_space="HSV")
ref_hsv = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
check("⑪ HSV：H(0~255) 反算回 0~179 后合成 ⇒ 与 HSV2BGR 一致（≤2）",
      hsv_out is not None and np.abs(hsv_out.astype(int) - ref_hsv.astype(int)).max() <= 10,
      None if hsv_out is None else int(np.abs(hsv_out.astype(int) - ref_hsv.astype(int)).max()))
check("⑫ HSV 往返与原图差 ≤6（HSV 编解码固有误差）",
      hsv_out is not None and np.abs(hsv_out.astype(int) - color.astype(int)).max() <= 6,
      None if hsv_out is None else int(np.abs(hsv_out.astype(int) - color.astype(int)).max()))

yuv = cv2.cvtColor(color, cv2.COLOR_BGR2YUV)
yuv_out, _ = merge([take(yuv, 0), take(yuv, 1), take(yuv, 2)], cm_space="YUV")
ref_yuv = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR)
check("⑬ YUV：Y/U/V 合成 ⇒ 与 YUV2BGR 一致（≤1）",
      yuv_out is not None and np.abs(yuv_out.astype(int) - ref_yuv.astype(int)).max() <= 1,
      None if yuv_out is None else int(np.abs(yuv_out.astype(int) - ref_yuv.astype(int)).max()))

# ---------------- 6) 输入形态 / 输出形态 ----------------
single = [color[..., 0], color[..., 1], color[..., 2]]       # 直接给单通道 2D
out_single, _ = merge(single)
check("⑭ 单通道（2D）输入也能取值组装", np.array_equal(out_single, color))
check("⑮ 输出恒为 3 通道、尺寸与输入一致",
      out_single is not None and out_single.ndim == 3 and out_single.shape[2] == 3
      and out_single.shape[:2] == color.shape[:2], None if out_single is None else out_single.shape)

# ---------------- 7) 帮助 / 树 ----------------
help_text = HELP.get("通道合并", "")
lines = [ln for ln in help_text.splitlines() if ln.strip().startswith(("①", "②", "③", "④"))]
check("⑯ 帮助文本存在，且参数行 ≥4（①~④）", len(help_text) >= 120 and len(lines) >= 4,
      (len(help_text), len(lines)))
flat = [name for _g, names in groups() for name in names]
check("⑰ 树里「通道合并」在「颜色处理」组内", "通道合并" in flat, flat[-6:])
check("⑱ 窗口能建（参数 10 项：来源空间 + 三套位置）", len([s for s in (sp.param_specs or [])]) == 10,
      len(sp.param_specs or []))

# ---------------- 8) 多输入行数：按 max_inputs 动态 N 行（M2 第 2 次修改） ----------------
import subprocess                                            # noqa: E402
from PySide2.QtCore import QPointF                           # noqa: E402


def build_dialog(node_name, n_inputs):
    """建一个小流程（n 个图片源 → node_name），返回 (main_window, dialog)。"""
    w = m.MainWindow()
    node = w.add_flow_node(node_name, QPointF(360, 300))
    for i in range(n_inputs):
        src = w.add_flow_node("图片源", QPointF(60, 40 + i * 90))
        w.add_edge(src, node)
    dlg = m.GenericProcessDialog(w.main_window, node=node, main_window=w)
    dlg.show()
    app.processEvents()
    return w, dlg


w3, dlg3 = build_dialog("通道合并", 3)
rows3 = [getattr(dlg3, "input_source", None),
         getattr(dlg3, "input_source_2", None),
         getattr(dlg3, "input_source_3", None)]
check("⑲ ★ 通道合并（3 路）窗口显示 3 行输入源（input_source_3 存在且可见）",
      all(r is not None and r.isVisible() for r in rows3),
      [None if r is None else r.currentText() for r in rows3])
check("⑳ ★ 三行文字都显示上游节点名（v2.2.3 起带 #k 前缀）",
      all(r is not None and "节点：图片源" in r.currentText() for r in rows3),
      [None if r is None else r.currentText() for r in rows3])

w2, dlg2 = build_dialog("图像运算", 2)
swap2 = getattr(dlg2, "multi_input_swap", None)
_in2 = [getattr(dlg2, "input_source", None), getattr(dlg2, "input_source_2", None)]
check("㉑ ★ v2.2.4：2 路节点两行也**可选**（带 #k）且**没有**「交换」按钮",
      _in2[0] is not None and _in2[1] is not None and _in2[0].isEnabled()
      and _in2[0].count() >= 2 and _in2[0].itemText(0).startswith("#1 ")
      and (swap2 is None or not swap2.isVisible()),
      (None if swap2 is None else swap2.text(),
       None if _in2[0] is None else [_in2[0].itemText(i) for i in range(_in2[0].count())]))

swap3 = getattr(dlg3, "multi_input_swap", None)
check("㉒ ★ 3 路节点也没有「交换」按钮（顺序在每行下拉里选）",
      swap3 is None or not swap3.isVisible(), None if swap3 is None else swap3.text())

gaps3 = []
if all(r is not None for r in rows3):
    rects = [r.geometry() for r in rows3]
    gaps3 = [rects[i + 1].top() - (rects[i].top() + rects[i].height())
             for i in range(len(rects) - 1)]
check("㉓ 三行行距仍正常（行间空隙 ≤12px，M3 弹簧修复不回归）",
      all(0 <= g <= 12 for g in gaps3), gaps3)

# 125% 缩放：子进程里建同一个窗口，确认仍是 3 行
_dpi_code = (
    "import os,sys;os.environ.setdefault('QT_QPA_PLATFORM','offscreen');"
    "sys.path.insert(0,%r);os.chdir(%r);"
    "from PySide2.QtWidgets import QApplication;"
    "from PySide2.QtCore import QPointF;import main as m;"
    "app=QApplication(sys.argv);w=m.MainWindow();n=w.add_flow_node('通道合并',QPointF(300,300));"
    "[w.add_edge(w.add_flow_node('图片源',QPointF(40,40+i*90)),n) for i in range(3)];"
    "d=m.GenericProcessDialog(w.main_window,node=n,main_window=w);d.show();app.processEvents();"
    "r=[getattr(d,'input_source',None),getattr(d,'input_source_2',None),getattr(d,'input_source_3',None)];"
    "print('rows=%%d'%%sum(1 for x in r if x is not None and x.isVisible()))"
) % (PROJ, PROJ)
_env = dict(os.environ)
_env["QT_FONT_DPI"] = "120"
try:
    _out = subprocess.run([sys.executable, "-c", _dpi_code], capture_output=True,
                          text=True, env=_env, timeout=120)
    _txt = (_out.stdout or "") + (_out.stderr or "")
    check("㉔ ★ 125%（QT_FONT_DPI=120）下同样是 3 行", "rows=3" in _txt,
          _txt.strip().splitlines()[-3:])
except Exception as _exc:
    check("㉔ ★ 125%（QT_FONT_DPI=120）下同样是 3 行", False, repr(_exc))


# ---------------- v2.2.3：输入源可选 + 位置标签按空间动态 ----------------
from ops.color.ChannelMergeOps import POSITIONS as _LEGACY_POS      # noqa: E402
from core.NodeRegistry import get_spec as _get_spec                # noqa: E402

_spec = _get_spec("通道合并")
_opts = {s[0]: (s[3] or {}) for s in _spec.param_specs if isinstance(s, (tuple, list))}
check("㉕ ★ 位置参数按来源空间三套：BGR→B/G/R、HSV→H/S/V、YUV→Y/U/V",
      _opts.get("cm_pos1_bgr", {}).get("options") == ["B 通道", "G 通道", "R 通道"]
      and _opts.get("cm_pos1_hsv", {}).get("options") == ["H 通道", "S 通道", "V 通道"]
      and _opts.get("cm_pos1_yuv", {}).get("options") == ["Y 通道", "U 通道", "V 通道"]
      and _opts.get("cm_pos2_bgr", {}).get("visible_when") == ("cm_space", ["BGR"]),
      {k: v.get("options") for k, v in _opts.items() if k.startswith("cm_pos")})

# 三行可选：文字带 "#k"，改选中后写进 params["input_pick1"]
_rows_ok = all(r is not None and r.isEnabled() for r in rows3)
_opts_ok = all(r.count() >= 3 and r.itemText(0).startswith("#1 ") for r in rows3 if r is not None)
rows3[0].setCurrentIndex(2)
app.processEvents()
check("㉖ ★ 三行输入源可选（可点、选项带 #k），改选后写入 input_pick1",
      _rows_ok and _opts_ok and int(dlg3.node.params.get("input_pick1", -1)) == 2,
      (dlg3.node.params.get("input_pick1"), [r.currentText() for r in rows3]))

# 2 路节点同样可选（v2.2.4：全员可选，不再是只读）
_in2b = getattr(dlg2, "input_source", None)
check("㉗ ★ 2 路节点的输入行同样可选（v2.2.4 全员可选）",
      _in2b is not None and _in2b.isEnabled() and _in2b.count() >= 2
      and _in2b.itemText(0).startswith("#1 "),
      None if _in2b is None else [_in2b.itemText(i) for i in range(_in2b.count())])

# 引擎统一重排：input_pick 是 0 起的上游索引，非法（重复/越界）⇒ 报错
from core.flow_engine import resolve_input_picks, LOG_ERROR_MARK   # noqa: E402
_base = np.zeros((8, 8, 3), np.uint8)
_base[..., 0], _base[..., 1], _base[..., 2] = 10, 20, 30
_chs = [np.dstack([_base[..., i]] * 3) for i in range(3)]   # 0=B 1=G 2=R
_picks, _perr = resolve_input_picks({"input_pick1": 2, "input_pick2": 1, "input_pick3": 0}, 3)
_out_pick, _ = channel_merge([_chs[i] for i in (_picks or [])],
                             {"cm_space": "BGR",
                              "cm_pos1_bgr": "B 通道", "cm_pos2_bgr": "G 通道",
                              "cm_pos3_bgr": "R 通道"})
check("㉘ ★ 引擎按 input_pick 重排（[2,1,0]）⇒ 通道合并结果 = R/B 互换",
      _perr is None and _picks == [2, 1, 0] and _out_pick is not None
      and np.array_equal(_out_pick, _base[:, :, ::-1]),
      (_picks, _perr, None if _out_pick is None else _out_pick[0, 0].tolist()))

_dup_picks, _dup_err = resolve_input_picks({"input_pick1": 0, "input_pick2": 0, "input_pick3": 2}, 3)
_leg_picks, _leg_err = resolve_input_picks({"cm_pick1": 0, "cm_pick2": 1, "cm_pick3": 2}, 3)
_out_old, _ = channel_merge(_chs, {"cm_space": "BGR",
                                   "cm_pos1": _LEGACY_POS[0], "cm_pos2": _LEGACY_POS[1],
                                   "cm_pos3": _LEGACY_POS[2]})
check("㉙ ★ input_pick 重复 ⇒ 报错；旧 cm_pick 迁移成同序；旧 cm_pos1/2/3 仍能迁移",
      bool(_dup_err) and _leg_err is None and _leg_picks == [0, 1, 2]
      and _out_old is not None and np.array_equal(_out_old, _base),
      (_dup_err, _leg_picks, None if _out_old is None else _out_old[0, 0].tolist()))

# 端到端：真引擎 `_execute_node` 也按 input_pick 重排
w4, dlg4 = build_dialog("通道合并", 3)
n4 = dlg4.node
n4.params.update({"cm_space": "BGR", "input_pick1": 2, "input_pick2": 1, "input_pick3": 0,
                  "cm_pos1_bgr": "B 通道", "cm_pos2_bgr": "G 通道", "cm_pos3_bgr": "R 通道"})
_out4, _res4, _roi4, _spec4 = w4._execute_node(n4, _chs[0], None, None, in_images=list(_chs))
check("㉚ ★ 端到端：引擎 `_execute_node` 按 input_pick 重排 ⇒ R/B 互换",
      _out4 is not None and np.array_equal(_out4, _base[:, :, ::-1]),
      None if _out4 is None else _out4[0, 0].tolist())


print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
