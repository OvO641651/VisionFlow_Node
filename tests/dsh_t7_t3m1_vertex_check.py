# -*- coding: utf-8 -*-
"""第 108 套：批次7 目标3-M1 第 3 阶段 —— **顶点 = 两条拟合线交点** + 「显示结果」页。

为什么单独一套（记录 §8.2 / §9 #3 / §3 第 5 项）：
  · 旧算法是「相邻条带灰度差 → 取分数最高的一个边缘点」⇒ 用户实测「只有黑白像素的图片，
    找了多个位置才测出一个点，很多位置测不出点」；VM 的顶点检测是「卡尺找边缘点 →
    拟合两条边 → 交点（角点）」。本套钉住新语义：两组卡尺各拟合一条线、交点即顶点。
  · 记录 §7 表里「结果显示独立页」是 ❌：判断项（数量 / 顶点X / 顶点Y + 上下限）与
    图像显示开关现在建在 tab_3（`options["group"]="display"`），本套钉住归属、显隐与布局。

★ 判据口径（不钉可调常量）：
  · 坐标误差按**合成图的真值**（像素边界差 0.5px 属坐标系口径，容差 1px）；
  · 旋转图只断言「顶点落在四个角点之一附近」而不是钉死哪一个 —— 极性决定哪一个角，
    钉死会把判据变成"复述实现"；
  · 布局只比**相对关系**（首行贴顶 / 行距一致 / 内容不被裁），尺寸随字体派生，
    100% 与 125%（`QT_FONT_DPI=120` 子进程，JSON 文件传值）各跑一次。
"""
import json
import math
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)
os.chdir(PROJ)

import numpy as np                                       # noqa: E402
import cv2                                               # noqa: E402
from PySide2.QtCore import QPointF                       # noqa: E402
from PySide2.QtWidgets import (QApplication, QGroupBox, QLabel,  # noqa: E402
                               QScrollArea, QWidget)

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


# ----------------------------------------------------------------------
# 合成图：白方块 (60,50)-(120,110)，黑底
#   · 黑→白：A 组向上扫到 y=110（下边）、B 组向右扫到 x=60（左边） ⇒ 交点 (59.5, 109.5)
#   · 白→黑：A 组扫到 y=50、B 组扫到 x=120                  ⇒ 交点 (119.5, 49.5)
# ----------------------------------------------------------------------
SQ = np.zeros((160, 160), np.uint8)
SQ[50:110, 60:120] = 255
CORNER = cv2.cvtColor(SQ, cv2.COLOR_GRAY2BGR)
ROI = (10, 10, 140, 140)
BASE = {"vf_filter": 1, "vf_thresh": 75,
        "vf_cal_count": 10, "vf_cal_width": 120,
        "vf_cal_b_count": 10, "vf_cal_b_width": 140, "vf_reject": 10}

from ops.locate.VertexFindOps import vertex_find, _fit_line   # noqa: E402
import main as m                                              # noqa: E402
import ui.GenericProcessDialog as gpd                         # noqa: E402
from core.flow_engine import geo_of_parents                   # noqa: E402
from core.NodeRegistry import get_spec                        # noqa: E402


def run_vf(img, roi=ROI, **kw):
    p = dict(BASE)
    p.update(kw)
    return vertex_find(None, img, roi, p)


def _pages_of(name):
    host = m.MainWindow()
    node = host.add_flow_node(name, QPointF(60, 60))
    dlg = gpd.GenericProcessDialog(host.main_window, node, host)
    return [dlg.ui.tabWidget.tabText(i) for i in range(dlg.ui.tabWidget.count())]


def _measure_page():
    """量「显示结果」页的布局读数（100% 与 125% 共用）。"""
    host = m.MainWindow()
    node = host.add_flow_node("顶点查找", QPointF(90, 90))
    dlg = gpd.GenericProcessDialog(host.main_window, node, host)
    dlg.show()
    pump(8)
    dlg.ui.tabWidget.setCurrentIndex(2)
    pump(6)
    tab3 = dlg.ui.findChild(QWidget, "tab_3")
    # ★ 2026.12.13：显示页改成两个运行时分组（结果判断 / 图像显示）⇒ 量"结果判断"组
    scroll = dlg.ui.findChild(QScrollArea, "groupBox_judge_scroll")
    body = dlg.ui.findChild(QWidget, "groupBox_judge_body")
    layout = body.layout()
    fm = dlg.fontMetrics()
    ys = []
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item is None or item.layout() is None:
            continue
        label = item.layout().itemAt(0).widget()
        if isinstance(label, QLabel) and label.isVisible():
            # ★ 2026.12.12：改量"相对内容容器 body"的 y —— 之前相对 tab_3，
            #   把滚动区自身的偏移也算进"首行位置"，窗口一变矮就误判"没贴顶"。
            ys.append(label.mapTo(body, label.rect().topLeft()).y())
    widths = {}
    for i in range(dlg.ui.tabWidget.count()):
        dlg.ui.tabWidget.setCurrentIndex(i)
        pump(3)
        widths[dlg.ui.tabWidget.tabText(i)] = dlg.width()
    return {"rows": len(ys), "first": ys[0] if ys else -1,
            "last": (ys[-1] if ys else -1), "fm": fm.height(),
            "gaps": [b - a for a, b in zip(ys, ys[1:])],
            "view": scroll.viewport().height(), "widths": widths,
            # ★ 2026.12.12 用户问题①「窗口不许被内容顶长」：内容超出视口时**允许滚动**，
            #   判据从"必须全部可见"改为"要么全部可见、要么能滚动到底"。
            "scroll_max": scroll.verticalScrollBar().maximum()}


if "--json" in sys.argv:
    _path = sys.argv[sys.argv.index("--json") + 1]
    with open(_path, "w", encoding="utf-8") as fh:
        json.dump({"page": _measure_page(),
                   "tabs_取反": _pages_of("取反"),
                   "tabs_图像拼接": _pages_of("图像拼接")},
                  fh, ensure_ascii=False)
    sys.exit(0)


# ===================== 一、顶点 = 两条拟合线的交点（4 项）=====================
print("=" * 78)
print("第 108 套：批次7 目标3-M1（顶点 = 两线交点 + 结果显示页）")
print("=" * 78)

_, res_bw = run_vf(CORNER, vf_polarity="从黑到白")
i1 = res_bw[0]
check("① 黑→白：顶点 = A/B 两条拟合线的交点 (59.5, 109.5)，误差 ≤1px",
      i1.get("顶点X") is not None
      and abs(float(i1["顶点X"]) - 59.5) <= 1.0
      and abs(float(i1["顶点Y"]) - 109.5) <= 1.0, (i1.get("顶点X"), i1.get("顶点Y")))

_, res_wb = run_vf(CORNER, vf_polarity="从白到黑")
i2 = res_wb[0]
check("② 白→黑：顶点 (119.5, 49.5)，误差 ≤1px",
      i2.get("顶点X") is not None
      and abs(float(i2["顶点X"]) - 119.5) <= 1.0
      and abs(float(i2["顶点Y"]) - 49.5) <= 1.0, (i2.get("顶点X"), i2.get("顶点Y")))

fa, fb = i1.get("拟合线A"), i1.get("拟合线B")
check("③ 拟合方式 = 两线交点；两组各 ≥2 个边缘点；拟合线角度 ≈ 0° / 90°",
      i1.get("拟合方式") == "两线交点"
      and int(i1.get("边缘个数A") or 0) >= 2 and int(i1.get("边缘个数B") or 0) >= 2
      and fa is not None and fb is not None
      and abs(float(fa["角度"])) <= 1.0 and abs(abs(float(fb["角度"])) - 90.0) <= 1.0,
      (i1.get("拟合方式"), i1.get("边缘个数A"), i1.get("边缘个数B"),
       None if fa is None else fa["角度"], None if fb is None else fb["角度"]))

# 斜 20° 的方块：两组主线随边一起斜置 ⇒ 顶点仍落在角点上（任意角度，不是只支持水平/垂直）
SQR = np.zeros((240, 240), np.uint8)
SQR[50:150, 50:150] = 255
M = cv2.getRotationMatrix2D((120, 120), 20, 1.0)
ROT = cv2.cvtColor(cv2.warpAffine(SQR, M, (240, 240), flags=cv2.INTER_LINEAR,
                                  borderValue=0), cv2.COLOR_GRAY2BGR)
_th = math.radians(-20.0)
_ca, _sa = math.cos(_th), math.sin(_th)
_L = 60.0
_line_a = ((120 - _L * _ca, 120 - _L * _sa), (120 + _L * _ca, 120 + _L * _sa))
_line_b = ((120 + _L * _sa, 120 - _L * _ca), (120 - _L * _sa, 120 + _L * _ca))
_, res_rot = run_vf(ROT, roi=(0, 0, 240, 240), vf_polarity="二者均支持",
                    vf_cal_width=140, vf_cal_b_width=140, vf_reject=20,
                    vf_cal_x1=_line_a[0][0], vf_cal_y1=_line_a[0][1],
                    vf_cal_x2=_line_a[1][0], vf_cal_y2=_line_a[1][1],
                    vf_cal_b_x1=_line_b[0][0], vf_cal_b_y1=_line_b[0][1],
                    vf_cal_b_x2=_line_b[1][0], vf_cal_b_y2=_line_b[1][1])
i3 = res_rot[0]


def _tf(p):
    return (M[0, 0] * p[0] + M[0, 1] * p[1] + M[0, 2],
            M[1, 0] * p[0] + M[1, 1] * p[1] + M[1, 2])


_corners = [_tf(p) for p in ((49.5, 149.5), (149.5, 149.5), (149.5, 49.5), (49.5, 49.5))]
if i3.get("顶点X") is not None:
    _dmin = min(math.hypot(float(i3["顶点X"]) - cx, float(i3["顶点Y"]) - cy)
                for cx, cy in _corners)
else:
    _dmin = None
check("④ 斜 20°：两组主线一起斜置 ⇒ 顶点落在方块角点上（误差 ≤1px）、拟合线角度 ≈ -20° / +70°",
      _dmin is not None and _dmin <= 1.0
      and abs(float((i3.get("拟合线A") or {}).get("角度", 0)) + 20.0) <= 2.0
      and abs(float((i3.get("拟合线B") or {}).get("角度", 0)) - 70.0) <= 2.0,
      (_dmin, (i3.get("拟合线A") or {}).get("角度"), (i3.get("拟合线B") or {}).get("角度")))

# ===================== 二、异常与鲁棒（2 项）=====================
print("\n--- 二、异常与鲁棒 ---")
_, res_par = run_vf(CORNER, vf_cal_b_x1=10, vf_cal_b_y1=120,
                    vf_cal_b_x2=149, vf_cal_b_y2=120)     # B 也摆成水平 ⇒ 两线平行
note = str(res_par[0].get("__note__") or "")
check("⑤ 两条拟合线平行 ⇒ 不产生顶点：`__error__` + 文案写明「平行」（不猜、不硬给点）",
      bool(res_par[0].get("__error__")) and res_par[0].get("顶点X") is None and "平行" in note,
      res_par[0])

_pts = [{"x": 60.0, "y": float(y)} for y in range(20, 101, 10)]
_pts += [{"x": 100.0, "y": 30.0}, {"x": 100.0, "y": 80.0}]      # 2 个离群点
_f0 = _fit_line(_pts, 0)
_f2 = _fit_line(_pts, 18)
check("⑥ 剔除点数：2 个离群点 ⇒ 不剔除时残差 >5px、剔 18% 后残差 ≈0 且角度 = 90°（竖直边）",
      _f0 is not None and _f2 is not None
      and _f0["residual"] > 5.0 and _f2["residual"] <= 1.0
      and abs(abs(_f2["angle"]) - 90.0) <= 1.0,
      (_f0["residual"] if _f0 else None, _f2["residual"] if _f2 else None,
       _f2["angle"] if _f2 else None))

# ===================== 三、结果判断（edge-point 语义）=====================
print("\n--- 三、结果显示页 · 结果判断（边缘点语义）---")
_, res_ok = run_vf(CORNER, vf_polarity="从白到黑", vf_judge_ex=True,
                   vf_ex_min=0.0, vf_ex_max=200.0)
check("⑦ 边缘点X判断通过：模块状态 = OK、结果判断 = OK",
      res_ok[0].get("模块状态") == "OK" and res_ok[0].get("结果判断") == "OK",
      (res_ok[0].get("模块状态"), res_ok[0].get("结果判断")))

_, res_ng = run_vf(CORNER, vf_polarity="从白到黑", vf_judge_ex=True,
                   vf_ex_min=0.0, vf_ex_max=50.0)
check("⑧ 边缘点X判断不通过：模块状态 = NG、原因写「边缘点X #k …」、且**不**走 `__error__`（画布照刷、缓存照写）",
      res_ng[0].get("模块状态") == "NG"
      and "边缘点X" in str(res_ng[0].get("结果判断") or "")
      and not res_ng[0].get("__error__"), res_ng[0])

_text = get_spec("顶点查找").format_result(res_ng)
check("⑨ 日志文案带 NG 与原因（`format_result` 写明「边缘点X」而不是只说「顶点 (...)」）",
      "NG" in _text and "边缘点" in _text, _text)

# ★ 2026.12.12 复审修正轮新增：判断对象 = **全部边缘点**（逐点判定），不是顶点
_, res_edge_ng = run_vf(CORNER, vf_polarity="从白到黑", vf_judge_ey=True,
                        vf_ey_min=0.0, vf_ey_max=60.0)
_eye = str(res_edge_ng[0].get("结果判断") or "")
check("⑨b 边缘点Y判断逐点判定：某一边缘点 y 超出区间即 NG，文案带「边缘点Y #k」（不是只看顶点）",
      res_edge_ng[0].get("模块状态") == "NG" and "边缘点Y" in _eye
      and float(res_edge_ng[0].get("顶点Y") or 0) <= 60.0, res_edge_ng[0])

# ===================== 四、geo：点 + 两条线（2 项）=====================
print("\n--- 四、geo 数据流（点 + 线）---")
_geo = i1.get("__geo__") or {}
_lines = _geo.get("lines") or []
check("⑩ `__geo__` 同时给点（顶点）与线（两条拟合线，含 p1/p2/angle/src）",
      len(_geo.get("points") or []) == 1
      and len(_lines) == 2
      and all(set(("p1", "p2", "angle", "src")) <= set(ln) for ln in _lines)
      and all(ln.get("src") == "顶点查找" for ln in _lines), _geo)

w = m.MainWindow()
src = w.add_flow_node("图片源", QPointF(40, 40))
vf_node = w.add_flow_node("顶点查找", QPointF(220, 40))
pp_node = w.add_flow_node("点点测量", QPointF(400, 40))
w.add_edge(src, vf_node)
w.add_edge(vf_node, pp_node)
vf_node.params.update({"roi_inherit": False, "roi_x": 10, "roi_y": 10,
                       "roi_w": 140, "roi_h": 140, "vf_filter": 1, "vf_thresh": 75,
                       "vf_polarity": "从黑到白", "vf_cal_count": 10, "vf_cal_width": 120,
                       "vf_cal_b_count": 10, "vf_cal_b_width": 140})
w._execute_node(vf_node, CORNER, None, in_geo={})
_down = geo_of_parents(w, pp_node)
check("⑪ 引擎端到端：`_execute_node` 后下游 `geo_of_parents` 拿到 1 点 + 2 线",
      len(_down.get("points") or []) == 1 and len(_down.get("lines") or []) == 2, _down)

# ===================== 五、「显示结果」页（3 项）=====================
print("\n--- 五、显示结果页（归属 / 显隐 / 布局）---")
host = m.MainWindow()
node = host.add_flow_node("顶点查找", QPointF(120, 120))
dlg = gpd.GenericProcessDialog(host.main_window, node, host)
dlg.show()
pump(8)
tab3 = dlg.ui.findChild(QWidget, "tab_3")
run_tab = dlg.ui.findChild(QWidget, "tab_2")
legacy = dlg.ui.findChild(QGroupBox, "groupBox_4")


def _in_page(widget, page):
    p = widget.parentWidget()
    while p is not None:
        if p is page:
            return True
        p = p.parentWidget()
    return False


check("⑫ 判断项 / 显示开关在「显示结果」页；卡尺参数在「运行参数」页；遗留「检测结果」组隐藏",
      dlg.ui.tabWidget.count() == 3
      and _in_page(dlg.param_controls["vf_judge_ex"], tab3)
      and _in_page(dlg.param_controls["vf_show_vertex"], tab3)
      and not _in_page(dlg.param_controls["vf_rect_count"], tab3)
      and _in_page(dlg.param_controls["vf_rect_count"], run_tab)
      and legacy is not None and legacy.isHidden(),
      (dlg.ui.tabWidget.count(), legacy.isHidden() if legacy is not None else None))

_labels = [lb.text() for lb in dlg.findChildren(QLabel)]
check("⑫b 判断项命名对齐 VM / 记录 §3-5：界面行标题是「边缘点X判断 / 边缘点Y判断」（不是「顶点X判断」）",
      any("边缘点X判断" in t for t in _labels)
      and any("边缘点Y判断" in t for t in _labels)
      and not any("顶点X判断" in t for t in _labels),
      [t for t in _labels if "判断" in t][:6])

_hidden_default = dlg.param_controls["vf_ex_min"].isHidden()
dlg.param_controls["vf_judge_ex"].setChecked(True)
pump(4)
_after = dlg.param_controls["vf_ex_min"].isHidden()
check("⑬ 判断项联动：未勾选「边缘点X判断」时下限行隐藏，勾选后显示（跨页联动也生效）",
      _hidden_default is True and _after is False, (_hidden_default, _after))

_m100 = _measure_page()
check("⑭ 布局（100%）：首行贴顶（≤ 2 个字体高）、行距一致（max-min ≤2px）、内容不被裁（底 ≤ 视口）、"
      "切页不改窗口宽（≤2px）",
      _m100["rows"] >= 3 and 0 <= _m100["first"] <= 2 * _m100["fm"]
      and (not _m100["gaps"] or max(_m100["gaps"]) - min(_m100["gaps"]) <= 2)
      and (_m100["last"] + _m100["fm"] <= _m100["view"] or _m100["scroll_max"] > 0)
      and (max(_m100["widths"].values()) - min(_m100["widths"].values())) <= 2,
      _m100)

# ===================== 六、125%（子进程）与零回归（2 项）=====================
print("\n--- 六、125% 子进程 + 零回归 ---")
fd, _tmp = tempfile.mkstemp(suffix=".json", prefix="t3m1p3_")
os.close(fd)
_env = dict(os.environ)
_env["QT_FONT_DPI"] = "120"
_env["QT_QPA_PLATFORM"] = "offscreen"
_env["PYTHONIOENCODING"] = "utf-8"
_proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--json", _tmp],
                       env=_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=300)
_data = {}
try:
    with open(_tmp, "r", encoding="utf-8") as _fh:
        _data = json.load(_fh)
except Exception:
    _data = {}
finally:
    try:
        os.remove(_tmp)
    except Exception:
        pass
_page125 = _data.get("page") or {}
check("⑮ 布局（125%，`QT_FONT_DPI=120` 子进程）：行数与 100% 一致、首行贴顶、行距一致、内容不被裁",
      _proc.returncode == 0
      and _page125.get("rows") == _m100["rows"]
      and 0 <= _page125.get("first", 999) <= 2 * _page125.get("fm", 0)
      and (not _page125.get("gaps")
           or max(_page125["gaps"]) - min(_page125["gaps"]) <= 2)
      and (_page125.get("last", 999) + _page125.get("fm", 0) <= _page125.get("view", 0)
           or _page125.get("scroll_max", 0) > 0),
      (_proc.returncode, _page125, _m100["rows"]))

_reg = {"取反": ["基本参数"], "图像拼接": ["基本参数", "运行参数"]}
_bad = {}
for _name, _want in _reg.items():
    _got = _data.get("tabs_%s" % _name) or _pages_of(_name)
    if _got != _want:
        _bad[_name] = (_got, _want)
check("⑯ 零回归：没有「显示结果」参数的节点 tab_3 仍被删掉（取反 1 页 / 图像拼接 2 页）",
      not _bad, _bad)

# ===================== 七、复审修正轮追加（3 项）=====================
print("\n--- 七、复审修正轮：数量判断 / 旧键迁移 / 帮助文本 ---")
_PLAIN = np.full((160, 160, 3), 128, np.uint8)
_, res_cnt = run_vf(_PLAIN, vf_judge_count=True, vf_count_min=1, vf_count_max=5)
_cnt_text = str(res_cnt[0].get("结果判断") or "")
check("⑰ 数量判断按「边缘个数」判：纯色图无边缘点 ⇒ 0 不在 [1,5] ⇒ NG，文案写「边缘个数 0」",
      res_cnt[0].get("模块状态") == "NG" and "边缘个数 0" in _cnt_text
      and not res_cnt[0].get("__error__"), res_cnt[0])

_, res_mig = vertex_find(None, CORNER, ROI, dict(BASE, vf_polarity="从白到黑",
                                                 vf_judge_x=True, vf_x_min=0.0, vf_x_max=50.0))
check("⑱ 旧键迁移：老工程只写 `vf_judge_x/vf_x_min/vf_x_max` ⇒ 按新口径（边缘点X）生效且 NG 文案是「边缘点X」",
      res_mig[0].get("模块状态") == "NG"
      and "边缘点X" in str(res_mig[0].get("结果判断") or ""), res_mig[0])

_help = get_spec("顶点查找").help_text or ""
check("⑲ 帮助文本与新口径一致：写明「边缘点X判断 / 边缘点Y判断」和「全部边缘点」",
      "边缘点X判断" in _help and "边缘点Y判断" in _help and "全部边缘点" in _help,
      (_help.count("边缘点"), len(_help)))

print("=" * 78)
# ===================== 七、显示默认与顶点样式（2 项，2026.12.12 第 5 轮）=====================
print("\n--- 七、显示默认与顶点样式 ---")
_spec2 = get_spec("顶点查找")
_opts = dict((e[0], e[3]) for e in _spec2.param_specs if len(e) == 4)
check("⑰ 显示默认：顶点开 / 边缘点关 / 拟合线关 / 检测区域关（只留最干净的顶点）",
      _opts.get("vf_show_vertex", {}).get("default") is True
      and _opts.get("vf_show_edges", {}).get("default") is False
      and _opts.get("vf_show_fit", {}).get("default") is False
      and _opts.get("vf_show_roi", {}).get("default") is False,
      {k: _opts.get(k, {}).get("default")
       for k in ("vf_show_vertex", "vf_show_edges", "vf_show_fit", "vf_show_roi")})

import numpy as _np                                                        # noqa: E402
from ops.locate.VertexFindOps import _draw_vertex as _dv                   # noqa: E402
_base = _np.full((120, 160, 3), 30, _np.uint8)
_info = {"顶点X": 80.0, "顶点Y": 60.0, "模块状态": "OK", "形状": "矩形", "矩形": [],
         "检测区域": (20, 20, 120, 80), "边缘点": [], "拟合线A": None, "拟合线B": None}
_disp = _base.copy()
_dv(_disp, [_info], {"vf_vertex_radius": 4, "vf_ok_color": "红"})
_filled = int(_np.count_nonzero(_disp[60, 78:83, 2]))
check("⑱ 顶点半径参数生效 + 样式为实心（半径 4 ⇒ 中心 5 个像素被填充）",
      _filled >= 5, _filled)

# ===================== 六·补、矩形扫描长度与默认值（1 项，v3.2.13）=====================
from core.caliper_geometry import rect_lines as _rl                    # noqa: E402
_rect = {"cx": 60.0, "cy": 60.0, "w": 80.0, "h": 80.0, "angle": 0.0,
         "turn": "逆时针", "count": 10, "scan": 0}
_parts = _rl(_rect)
_opts3 = dict((e[0], e[3]) for e in get_spec("顶点查找").param_specs if len(e) == 4)
check("㉑ 矩形档：自动扫描长度 = 半边 + 余量（只跨目标那条边），最大结果数默认 1",
      abs(_parts["a"][2] - (40.0 + 8.0)) <= 1.0
      and abs(_parts["b"][2] - (40.0 + 8.0)) <= 1.0
      and _opts3.get("vf_max_results", {}).get("default") == 1,
      (_parts["a"][2], _parts["b"][2], _opts3.get("vf_max_results", {}).get("default")))

# ===================== 七·补、两个新开关（1 项，v3.2.12）=====================
_opts2 = dict((e[0], e[3]) for e in get_spec("顶点查找").param_specs if len(e) == 4)
check("⑳ 新开关：显示卡尺形状（运行参数页，默认开）/ 显示坐标文字（图像显示组，默认开）",
      _opts2.get("vf_show_caliper", {}).get("default") is True
      and _opts2.get("vf_show_caliper", {}).get("group") is None
      and _opts2.get("vf_show_text", {}).get("default") is True
      and _opts2.get("vf_show_text", {}).get("group") == "display",
      (_opts2.get("vf_show_caliper"), _opts2.get("vf_show_text")))

# ===================== 八、显示结果页分组（1 项，2026.12.13）=====================
print("\n--- 八、显示结果页拆成两个组（结果判断 / 图像显示）---")
_gb_judge = dlg.ui.findChild(QGroupBox, "groupBox_judge")
_gb_show = dlg.ui.findChild(QGroupBox, "groupBox_show")
_show_body = dlg.ui.findChild(QWidget, "groupBox_show_body")
_show_rows = 0
if _show_body is not None and _show_body.layout() is not None:
    for _i in range(_show_body.layout().count()):
        _it = _show_body.layout().itemAt(_i)
        if _it is not None and _it.layout() is not None:
            _show_rows += 1
check("⑲ 显示结果页拆成「结果判断」「图像显示」两个组，且各自有参数行（用户问题①）",
      _gb_judge is not None and not _gb_judge.isHidden()
      and _gb_show is not None and not _gb_show.isHidden()
      and _show_rows >= 3,
      (_gb_judge is not None, _gb_show is not None, _show_rows))

print("第 108 套结果：PASS %d · FAIL %d" % (PASS, FAIL))
if FAILED:
    print("FAILED:", FAILED)
print("=" * 78)
sys.exit(1 if FAIL else 0)
