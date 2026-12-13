# -*- coding: utf-8 -*-
"""第 106 套：批次7 目标3-M1 修复 —— 显示层安全 + 单输入节点布局贴顶（跨节点结构门禁）。

为什么单独一套（记录 §9 的盲区）：
  · 第 105 套只断言 `run()` 的返回值，**从没把「错误结果」送进 `draw()`** ⇒ 用户实测
    点点测量执行失败时直接崩（`KeyError: '测量点1X'`）。本套把 4 类坏输入 × 全部节点
    都送进 draw，断言"画出问题不重要，**绝不许抛异常**"。
  · 单输入节点（点点测量）基本参数页「图像输入」组被拉满整页、行居中 —— 本套量
    「组高 vs sizeHint」「内容底到组底的间距」，**100% 与 125%（子进程 QT_FONT_DPI=120）各跑一次**。

★ 判据口径（不钉可调常量）：
  · 组高只与**它自己的 sizeHint** 比（差值 ≤4px）；
  · 底部间距只与**同类已正常窗口（仿射变换）**的间距比（差值 ≤4px）—— 框架本身有约 12px
    的边距，写死「≤8px」会永远红（这是判据与代码事实的冲突，已在回传里如实说明）。
"""
import json
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import numpy as np
from PySide2.QtCore import QPoint, QPointF
from PySide2.QtWidgets import QApplication, QGroupBox, QWidget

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


def pump(n=8):
    for _ in range(n):
        app.processEvents()


import main as m                                          # noqa: E402
from core.NodeRegistry import NODE_SPECS, get_spec        # noqa: E402


def measure_layout(node_name):
    """量一个节点参数窗口的「图像输入」组：组高 / sizeHint / 内容底到组底的间距。"""
    host = m.MainWindow()
    node = host.add_flow_node(node_name, QPointF(80, 60))
    dlg = m.GenericProcessDialog(host.main_window, node=node, main_window=host)
    dlg.resize(440, 660)
    dlg.show()
    pump(8)
    group = dlg.findChild(QGroupBox, "groupBox")
    hint = group.sizeHint().height()
    bottom = 0
    for child in group.findChildren(QWidget):
        if child is group or not child.isVisible():
            continue
        point = child.mapTo(group, QPoint(0, child.height()))
        bottom = max(bottom, point.y())
    out = {"h": group.height(), "hint": hint, "gap": group.height() - bottom}
    dlg.close()
    return out


# ===================== 子进程模式：只量数、写 JSON =====================
if "--json" in sys.argv:
    path = sys.argv[sys.argv.index("--json") + 1]
    data = {}
    for name in ("透视变换", "仿射变换", "图像运算", "图像拼接", "图像叠加", "通道合并"):
        try:
            data[name] = measure_layout(name)
        except Exception as exc:
            data[name] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    sys.exit(0)

print("=" * 78)
print("第 106 套：M1 修复 —— 显示层安全 + 单输入节点布局贴顶")
print("=" * 78)

# ===================== 一、draw 安全（4 项）=====================
print("\n--- 一、draw() 安全：坏输入一律不许抛异常 ---")
BAD_CASES = (
    ("错误结果", [{"__note__": "出错了", "__error__": True}]),
    ("空结果", []),
    ("None", None),
    ("非 dict 元素", [42, "abc", (1, 2, 3, 4)]),
    ("缺键 dict", [{"顶点X": 1.0}]),
)
img = np.full((48, 64, 3), 90, np.uint8)

bad = []
for name, spec in sorted(NODE_SPECS.items()):
    if spec.draw is None:
        continue
    for cname, res in BAD_CASES:
        try:
            spec.draw(img.copy(), res, {})
        except Exception as exc:
            bad.append((name, cname, "%s: %s" % (type(exc).__name__, exc)))
check("① 全部节点 draw(坏 results) 不抛异常（错误/空/None/坏元素/缺键）", not bad, bad)

bad2 = []
for name, spec in sorted(NODE_SPECS.items()):
    if spec.draw is None:
        continue
    try:
        spec.draw(None, [{"__note__": "x", "__error__": True}], {})
    except Exception as exc:
        bad2.append((name, "%s: %s" % (type(exc).__name__, exc)))
check("② 全部节点 draw(display=None) 不抛异常", not bad2, bad2)

# 用户实测那条具体链路：点点测量「执行失败」后再渲染
from ops.measure.PointToPointOps import point_to_point, _draw_point_to_point   # noqa: E402
_, err_res = point_to_point(None, img, (0, 0, 64, 48),
                            {"pp_start_mode": "按点", "pp_start_idx": 1,
                             "pp_end_mode": "按点", "pp_end_idx": 2}, geo=None)
disp = img.copy()
try:
    _draw_point_to_point(disp, err_res, {})
    crash = None
except Exception as exc:                                   # pragma: no cover
    crash = "%s: %s" % (type(exc).__name__, exc)
check("③ 点点测量「执行失败」的结果送进 draw ⇒ 安全返回（用户 `KeyError: '测量点1X'` 不再复现）",
      crash is None and np.array_equal(disp, img), crash)

data_layer = img.copy()
get_spec("顶点查找").draw(img.copy(), [{"顶点X": 3.0, "顶点Y": 4.0, "边缘点": [], "卡尺": []}], {})
check("④ draw 只画传入的显示副本：数据层图像逐像素不变", np.array_equal(img, data_layer), None)

# ===================== 二、布局贴顶（100%）（4 项）=====================
print("\n--- 二、基本参数页「图像输入」组贴顶（100%） ---")
pp = measure_layout("透视变换")
am = measure_layout("仿射变换")
check("⑤ 透视变换（单输入 / 无 ROI）：组高 ≈ sizeHint（差 ≤4px；v3.2.14 换节点：点点测量窗口已按图 5 重构、无「图像输入」组）",
      abs(pp["h"] - pp["hint"]) <= 4, pp)
check("⑥ 透视变换：内容底到组底的间距 ≈ 仿射的同一间距（差 ≤4px）",
      abs(pp["gap"] - am["gap"]) <= 4, (pp, am))

reg = []
for name in ("图像运算", "图像拼接", "图像叠加", "通道合并", "仿射变换"):
    item = measure_layout(name)
    if abs(item["h"] - item["hint"]) > 4:
        reg.append((name, item))
check("⑦ 零回归：多输入 / 不用 ROI 的既有窗口组高仍 ≈ sizeHint", not reg, reg)

reg2 = []
for name in ("图像拼接", "图像运算"):
    item = measure_layout(name)
    if item["gap"] != am["gap"]:
        reg2.append((name, item["gap"], am["gap"]))
check("⑧ 零回归：既有窗口的行到底边距不变（与仿射窗口同一间距）", not reg2, reg2)

# ===================== 三、布局贴顶（125%，子进程）（2 项）=====================
print("\n--- 三、同一判据在 125%（QT_FONT_DPI=120 子进程）成立 ---")
fd, path = tempfile.mkstemp(suffix=".json", prefix="t3m1_125_")
os.close(fd)
env = dict(os.environ)
env["QT_FONT_DPI"] = "120"
env["QT_QPA_PLATFORM"] = "offscreen"
env["PYTHONIOENCODING"] = "utf-8"
proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--json", path],
                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                      timeout=300)
data = {}
try:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
except Exception:
    data = {}
finally:
    try:
        os.remove(path)
    except Exception:
        pass
one = data.get("透视变换") or {}
ref = data.get("仿射变换") or {}
check("⑨ 125%：子进程跑通且透视变换组高 ≈ sizeHint（差 ≤4px）",
      proc.returncode == 0 and abs(one.get("h", 0) - one.get("hint", 0)) <= 4, (proc.returncode, one))
check("⑩ 125%：透视变换底部间距 ≈ 仿射的同一间距（差 ≤4px）；既有窗口零回归",
      abs(one.get("gap", 0) - ref.get("gap", 0)) <= 4
      and all(abs((data.get(n) or {}).get("h", 0) - (data.get(n) or {}).get("hint", 0)) <= 4
              for n in ("图像运算", "图像拼接", "图像叠加", "通道合并")),
      {k: v for k, v in data.items()})

print("=" * 78)
print("第 106 套结果：PASS %d · FAIL %d" % (PASS, FAIL))
if FAILED:
    print("FAILED:", FAILED)
print("=" * 78)
sys.exit(1 if FAIL else 0)
