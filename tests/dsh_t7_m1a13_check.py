# -*- coding: utf-8 -*-
"""第 79 套：批次7 目标1-M1a 第 13 次修改（独立复审 P1/P2/P3）的判据。

P1：ROI 参数区**两列间距**过挤（原 4px）⇒ 改为 `setHorizontalSpacing(max(10, 字体高//3))`
P2：死代码 `_layout_roi_blocks()`（空实现 + 3 处调用）⇒ 全部删除
P3：门禁文案写死「批次6 技术方案」⇒ 改成按实际读到的方案名动态拼

★ 判据口径：只断言**关系**（gap 下限 / 同列 / 等宽 / 残留数），不写死像素。
★ 两档都跑：100%（默认）与 125%（QT_FONT_DPI=120 子进程，与第 78 套同法）。
"""
import io
import json
import os
import re
import subprocess
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, PROJ)

from PySide2.QtWidgets import QApplication, QLabel, QSpinBox  # noqa: E402
from PySide2.QtGui import QFontMetrics  # noqa: E402

CHECK_TOTAL = 0
FAILED = 0


def check(name, cond, detail=None):
    global CHECK_TOTAL, FAILED
    CHECK_TOTAL += 1
    if cond:
        print("PASS %s" % name)
    else:
        FAILED += 1
        print("FAIL %s  ->  %r" % (name, detail))


class FakeNode(object):
    def __init__(self, name="图像平移"):
        self.name = name
        self.params = {}
        self.input_source = None
        self._undo_uid = 1


def _make_dialog(app):
    from ui.LineParamsDialog import LineParamsDialog
    dlg = LineParamsDialog(None, FakeNode())
    dlg.roi_draw.setChecked(True)
    dlg._apply_roi_layout()
    return dlg


def _widgets(dlg):
    d = {}
    for nm in ("label_x", "label_y", "label_w", "label_h"):
        d[nm] = dlg.ui.findChild(QLabel, nm)
    for nm in ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h"):
        d[nm] = dlg.ui.findChild(QSpinBox, nm)
    return d


def _measure(app, widths=(315, 340, 390)):
    """返回 {宽: 指标 dict}；同时返回字体高度。"""
    dlg = _make_dialog(app)
    w = _widgets(dlg)
    fm = QFontMetrics(dlg.font())
    out = {}
    for wd in widths:
        dlg.resize(wd, 500)
        app.processEvents()
        sx, sy = w["spin_roi_x"], w["spin_roi_y"]
        ly = w["label_y"]
        sw = w["spin_roi_w"]
        out[wd] = {
            "gap_col": ly.x() - (sx.x() + sx.width()),
            "gap_label": sx.x() - (w["label_x"].x() + w["label_x"].width()),
            "same_col_wx": sw.x() == sx.x(),
            "same_row_xy": sx.y() == sy.y(),
            "same_width_wn": sx.width() == sw.width(),
            "spin_w": sx.width(),
        }
    # 圆态：R（=原 W）必须与 X 同列
    dlg.shape_combo.setCurrentText("圆")
    app.processEvents()
    dlg._apply_roi_layout()
    app.processEvents()
    out["circle_R_same_col"] = (w["spin_roi_w"].x() == w["spin_roi_x"].x())
    out["circle_R_below"] = (w["spin_roi_w"].y() > w["spin_roi_x"].y())
    dlg.shape_combo.setCurrentText("矩形")
    app.processEvents()
    dlg.deleteLater()
    app.processEvents()
    return out, fm.height()


def _child_measure():
    """★ 125% 档：子进程里测，写 JSON 到 temp（不走管道，避开沙箱 EPERM）。"""
    out_path = os.path.join(PROJ, "temp", "dsh_t7_m1a13_child.json")
    code = (
        "import io,json,os,sys\n"
        "sys.path.insert(0, %r)\n" % PROJ +
        "os.environ['QT_QPA_PLATFORM']='offscreen'\n"
        "from PySide2.QtWidgets import QApplication,QLabel,QSpinBox\n"
        "app=QApplication([])\n"
        "from ui.LineParamsDialog import LineParamsDialog\n"
        "from PySide2.QtGui import QFontMetrics\n"
        "class N(object):\n"
        "    def __init__(self):\n"
        "        self.name='图像平移';self.params={};self.input_source=None;self._undo_uid=1\n"
        "dlg=LineParamsDialog(None,N())\n"
        "dlg.roi_draw.setChecked(True)\n"
        "dlg._apply_roi_layout()\n"
        "lx=dlg.ui.findChild(QLabel,'label_x');sx=dlg.ui.findChild(QSpinBox,'spin_roi_x')\n"
        "ly=dlg.ui.findChild(QLabel,'label_y');sy=dlg.ui.findChild(QSpinBox,'spin_roi_y')\n"
        "sw=dlg.ui.findChild(QSpinBox,'spin_roi_w')\n"
        "fm=QFontMetrics(dlg.font())\n"
        "res={'dpi':app.primaryScreen().logicalDotsPerInch(),'fh':fm.height(),'byw':{}}\n"
        "for wd in (315,340,390):\n"
        "    dlg.resize(wd,500);app.processEvents()\n"
        "    res['byw'][str(wd)]={'gap_col':ly.x()-(sx.x()+sx.width()),"
        "'same_col_wx':sw.x()==sx.x(),'same_width':sx.width()==sw.width(),'spin_w':sx.width()}\n"
        "io.open(%r,'w',encoding='utf-8').write(json.dumps(res))\n" % out_path
    )
    env = dict(os.environ)
    env["QT_FONT_DPI"] = "120"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        if os.path.exists(out_path):
            os.remove(out_path)
        subprocess.run([sys.executable, "-c", code], env=env, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(out_path):
            return None
        return json.loads(io.open(out_path, encoding="utf-8").read())
    except Exception:
        return None


def main():
    app = QApplication.instance() or QApplication([])
    print("=" * 70)
    print("第 79 套：M1a 第 13 次修改（复审 P1/P2/P3）")
    print("=" * 70)

    # ---------- 一、源码残留（P2 / P1 的实现方式）----------
    src = io.open(os.path.join(PROJ, "ui", "LineParamsDialog.py"),
                  encoding="utf-8", newline="").read()
    code_lines = [ln for ln in src.split("\n") if not ln.strip().startswith("#")]
    code_only = "\n".join(code_lines)
    check("① 死代码 _layout_roi_blocks 已彻底删除（0 处）",
          src.count("_layout_roi_blocks") == 0, src.count("_layout_roi_blocks"))
    check("② 旧 grid.setSpacing( 已不再使用（0 处）",
          code_only.count("grid.setSpacing(") == 0, code_only.count("grid.setSpacing("))
    check("③ 已改用 setHorizontalSpacing（≥1 处）",
          code_only.count("setHorizontalSpacing(") >= 1, code_only.count("setHorizontalSpacing("))
    check("④ 行间距独立设置 setVerticalSpacing（≥1 处）",
          code_only.count("setVerticalSpacing(") >= 1, code_only.count("setVerticalSpacing("))

    # ---------- 二、P3：门禁文案不再写死「批次6」----------
    runner = io.open(os.path.join(PROJ, "tests", "dsh_run_all_checks.py"),
                     encoding="utf-8", newline="").read()
    print_lines = [ln for ln in runner.split("\n")
                   if "print(" in ln and "批次6 技术方案" in ln]
    check("⑤ 门禁 print 文案里不再写死「批次6 技术方案」（0 处）",
          len(print_lines) == 0, print_lines[:2])
    check("⑥ 门禁文案改为动态 _plan_label", "_plan_label" in runner, None)

    # ---------- 三、P1：间距与对齐（100%）----------
    m, fh = _measure(app)
    check("⑦ 100%% 字体高 > 0（度量可用，%d）" % fh, fh > 0, fh)
    for wd in (315, 340, 390):
        d = m[wd]
        check("⑧ 100%% 宽%d：两列间距 ≥ 8（实测 %d）" % (wd, d["gap_col"]),
              d["gap_col"] >= 8, d)
        check("⑨ 100%% 宽%d：W 与 X 同列" % wd, d["same_col_wx"], d)
        check("⑩ 100%% 宽%d：X 与 Y 同行" % wd, d["same_row_xy"], d)
        check("⑪ 100%% 宽%d：X 与 W 等宽（列宽不被内容撑开）" % wd,
              d["same_width_wn"], d)
    check("⑫ 100%% 圆态：R 与 X 同列", m["circle_R_same_col"], None)
    check("⑬ 100%% 圆态：R 在 X 下方（第二行）", m["circle_R_below"], None)

    # ---------- 四、P1：间距与对齐（125%，子进程）----------
    ch = _child_measure()
    check("⑭ 125%% 子进程产出了测量数据", ch is not None, ch)
    if ch:
        check("⑮ 125%% 逻辑 DPI 真的变成 120（实测 %s）" % ch.get("dpi"),
              abs(float(ch.get("dpi", 0)) - 120.0) < 1.0, ch.get("dpi"))
        check("⑯ 125%% 字体比 100%% 大（%s > %d）" % (ch.get("fh"), fh),
              int(ch.get("fh", 0)) > fh, (ch.get("fh"), fh))
        for wd in ("315", "340", "390"):
            d = (ch.get("byw") or {}).get(wd)
            check("⑰ 125%% 宽%s：两列间距 ≥ 8（实测 %s）" % (wd, d and d.get("gap_col")),
                  bool(d) and d["gap_col"] >= 8, d)
            check("⑱ 125%% 宽%s：W 与 X 同列" % wd, bool(d) and d["same_col_wx"], d)
            check("⑲ 125%% 宽%s：X 与 W 等宽" % wd, bool(d) and d["same_width"], d)

    # ---------- 五、零回归：其它节点窗口能正常打开 ----------
    try:
        for nm in ("取反", "滤波", "图像缩放"):
            from ui.GenericProcessDialog import GenericProcessDialog
            d2 = GenericProcessDialog(None, FakeNode(nm))
            d2.deleteLater()
        ok2 = True
    except Exception as e:  # noqa: BLE001
        ok2 = False
        print("  通用窗口异常：%r" % (e,))
    check("⑳ 零回归：通用窗口（取反/滤波/图像缩放）都能构造", ok2, None)

    print("-" * 70)
    print("合计：%d 项，PASS %d，FAIL %d" % (CHECK_TOTAL, CHECK_TOTAL - FAILED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    rc = main()
    try:
        sys.stdout.flush()
    except Exception:
        pass
    os._exit(rc)
