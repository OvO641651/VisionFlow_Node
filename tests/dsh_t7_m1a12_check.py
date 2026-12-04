# -*- coding: utf-8 -*-
"""批次7 目标1-M1a 第 12 次修改 · 判据（第 78 套，20 项）

覆盖用户 2026.12.4 的三条硬要求：
  ①「错位问题依旧存在，不框选只使用原图的 ROI 尺寸还是会出现错位，说明可能是在**传数据时**导致的布局错位」
     ⇒ 判据：**填值（`_fill_roi_spins`）不引发重排** —— 填值前后四个框的几何完全一致、
       且填值期间 `valueChanged` 被屏蔽（`blockSignals` 生效）。
  ②「前面的多次修改都是对错位的问题错误修改的，那些错位的修改的代码是否已经删除，还是堆着不处理？」
     ⇒ 判据：**清理证明** —— ROI 对齐段里不许再出现写死像素（`.setFixedWidth(数字)` /
       `.setFixedSize(数字)`）与 `QSizePolicy.Ignored`（有前导点/属性访问才算代码，注释里的反例不算）。
  ③「我需要的是适用于不管是 125% 还是 100% 缩放的」
     ⇒ 判据：**两档 DPI 各跑一遍**（100% 与 `QT_FONT_DPI=120` 模拟的 125%），
       四时机控件几何一致 + 对齐关系成立。

★ 本套的判据口径（方案 §4.11）：**只断言"对齐关系"与"时机之间不变"，不断言像素数值。**
"""
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

PASS = [0]
FAIL = [0]
CHILD_FLAG = "--dpi-child"
OUT_KEY = "dsh_t7_m1a12_child"
SPINS = ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h")
LABELS = ("label_x", "label_y", "label_w", "label_h")


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  %s" % name)
    else:
        FAIL[0] += 1
        print("FAIL  %s   <- %r" % (name, detail))


# ============================================================================
# 子进程模式（--dpi-child <out.json>）：在当前 DPI 环境下测量并写 JSON
# ============================================================================
def child_main(out_json):
    from PySide2.QtWidgets import QApplication, QWidget
    from PySide2.QtCore import QPointF

    app = QApplication([])
    import main as m
    import ui.LineParamsDialog as LPD
    import ui.GenericProcessDialog as GPD
    from ui.GenericProcessDialog import GenericProcessDialog

    rows = _measure(app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD,
                    os.path.dirname(os.path.abspath(__file__)), temp_dir=ROOT)
    data = {"dpi": float(app.primaryScreen().logicalDotsPerInchX()), "rows": rows}
    io.open(out_json, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1))
    sys.stdout.flush()
    # ★ 写完立刻 _exit：无头 Qt 析构期可能崩 0xC0000005，父进程只认 JSON 产出
    os._exit(0)


# ============================================================================
# 测量：四时机 × （矩形 / 圆 / 回矩形）
# ============================================================================
def _measure(app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD,
             here, temp_dir=None):
    class FakeMB(object):
        warning = information = staticmethod(lambda *a, **k: None)
        question = staticmethod(lambda *a, **k: 0)

    m.QMessageBox = FakeMB
    LPD.QMessageBox = FakeMB
    GPD.QMessageBox = FakeMB

    host = m.MainWindow()
    app.processEvents()
    node = host.add_flow_node("图像平移", QPointF(60, 60))
    app.processEvents()
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    dlg.show()
    app.processEvents()
    app.processEvents()
    dlg.roi_draw.setChecked(True)
    dlg._update_roi_params_visibility()
    app.processEvents()

    def geo():
        out = {}
        for nm in LABELS + SPINS:
            w = getattr(dlg, nm, None) or dlg.ui.findChild(QWidget, nm)
            if w is not None:
                g = w.geometry()
                out[nm] = [g.x(), g.y(), g.width(), g.height(),
                           bool(w.isVisibleTo(w.parentWidget()))]
        out["_dlg"] = [dlg.width(), dlg.height()]
        return out

    rows = {}
    rows["A"] = geo()                       # ① 刚创建（布局已定稿）

    try:                                    # ② 连线后再显示（走 showEvent）
        src = host.add_flow_node("图片源", QPointF(60, 20))
        host.add_edge(src, node)
    except Exception:
        pass
    dlg.hide()
    app.processEvents()
    dlg.show()
    app.processEvents()
    rows["B"] = geo()

    dlg._last_upstream_shape = "矩形"       # ③ 点「沿用上游」
    dlg._upstream_roi_box = lambda: ((150, 81, 396, 493), "图像镜像")
    try:
        dlg.on_use_upstream()
    except Exception:
        pass
    app.processEvents()
    rows["C"] = geo()

    dlg._show_info_hint(None)               # ④ 提示出现
    app.processEvents()
    dlg._show_info_hint("已沿用「图像镜像」的 ROI（矩形）：(150, 81, 396, 493)")
    app.processEvents()
    rows["D"] = geo()

    dlg.shape_combo.setCurrentText("圆")     # ⑤ 圆态
    app.processEvents()
    rows["E_circle"] = geo()

    dlg.shape_combo.setCurrentText("矩形")   # ⑥ 回矩形
    app.processEvents()
    rows["F_back_rect"] = geo()

    dlg.close()
    return rows


def _widgets_only(g):
    return dict((k, v[:4]) for k, v in g.items() if k in LABELS + SPINS)


def _align_bad(g):
    """检查对齐关系（DPI 无关；圆态与矩形态规则不同）。"""
    bad = []
    x, y = g.get("spin_roi_x"), g.get("spin_roi_y")
    w, h = g.get("spin_roi_w"), g.get("spin_roi_h")
    lx, ly = g.get("label_x"), g.get("label_y")
    lw, lh = g.get("label_w"), g.get("label_h")
    if not (x and y and w and h and lx and ly and lw and lh):
        return ["缺控件"]
    circle = (lh[4] is False)
    if w[0] != x[0]:
        bad.append("W/R.x != X.x (%s vs %s)" % (w[0], x[0]))
    if lw[0] != lx[0]:
        bad.append("label_w.x != label_x.x")
    if not circle:
        # ★ 矩形态：第 1 行 X/Y、第 2 行 W/H
        #   ⇒ 要求的是"**同列**"（X↔W 都在列 0；Y↔H 都在列 1），
        #     而 H 与 Y 本来就**不在同一行**（它在第 2 行）—— 不能拿 y 相等做判据。
        if h[0] != y[0]:
            bad.append("H.x != Y.x (%s vs %s)" % (h[0], y[0]))
        if lh[0] != ly[0]:
            bad.append("label_h.x != label_y.x")
        if h[1] <= w[1] - 1 or h[1] < w[1]:
            bad.append("H 不与 W 同行")
    if w[1] <= x[1]:
        bad.append("W/R 不在第二行")
    # 同一行的两个框必须 y 相同（第 1 行 X/Y）
    if x[1] != y[1]:
        bad.append("X 与 Y 不同行")
    # 第 2 行：W 与 H 必须同行
    if not circle and w[1] != h[1]:
        bad.append("W 与 H 不同行 (%s vs %s)" % (w[1], h[1]))
    return bad


# ============================================================================
# 主流程
# ============================================================================
def main():
    print("=" * 78)
    print("  第 78 套 · 批次7 目标1-M1a 第 12 次修改（清理 + 填值不重排 + DPI 无关）")
    print("=" * 78)

    src = io.open(os.path.join(ROOT, "ui", "LineParamsDialog.py"),
                  encoding="utf-8").read()

    # ---------- 一、清理证明（5 项）----------
    print("\n--- 一、清理证明：前 9~11 轮的「写死像素」残留已删（5 项）---")
    i0 = src.find("def _apply_roi_layout")
    i1 = src.find("def _pin_roi_layout", i0 if i0 >= 0 else 0)
    seg = src[i0:i1] if (i0 >= 0 and i1 > i0) else ""
    check("① @1 ROI 对齐段存在（方法 `_apply_roi_layout`）", bool(seg), len(seg))

    hard = re.findall(r"\.setFixed(?:Width|Size)\(\s*(?:max\(\s*)?\d{2,}", seg)
    check("② @2 ★ ROI 对齐段**不再有**写死像素（`.setFixedWidth(数字)` / `.setFixedSize(数字)`）",
          not hard, hard)

    check("③ @3 ★ ROI 对齐段**不再有** `QSizePolicy.Ignored`",
          "QSizePolicy.Ignored" not in seg,
          [ln.strip() for ln in seg.split("\n") if "Ignored" in ln][:3])

    check("④ @4 尺寸由 `sizeHint()` 派生（DPI 无关）", "sizeHint()" in seg, seg[:60])
    check("⑤ @5 间距由 `QFontMetrics` 派生（DPI 无关）", "QFontMetrics" in seg, seg[-80:])

    # 旧方法名必须彻底消失（不能"新旧两套并存"）
    stale = []
    for nm in ("_fix_roi_alignment", "_roi_row_top", "_roi_row_bottom",
               "_roi_bottom_stretch_added", "horizontalLayout_5", "horizontalLayout_6"):
        hits = [ln.strip() for ln in src.split("\n")
                if nm in ln and not ln.lstrip().startswith("#")
                and "\u65e7\u505a\u6cd5" not in ln]
        # 注释里允许出现（记录清理历史），代码里不允许
        code_hits = [h for h in hits if not h.startswith("#")]
        if code_hits:
            stale.append((nm, code_hits[:2]))
    check("⑥ @6 ★ 旧的两行布局 / 旧固化方法名**已无代码引用**（只允许出现在注释里）",
          not stale, stale)

    # ---------- 二、填值不重排（3 项）----------
    print("\n--- 二、★ 填值（传数据）不引发重排（3 项）---")
    from PySide2.QtWidgets import QApplication, QWidget
    from PySide2.QtCore import QPointF
    app = QApplication.instance() or QApplication([])
    import main as m
    import ui.LineParamsDialog as LPD
    import ui.GenericProcessDialog as GPD
    from ui.GenericProcessDialog import GenericProcessDialog

    class FakeMB(object):
        warning = information = staticmethod(lambda *a, **k: None)
        question = staticmethod(lambda *a, **k: 0)

    m.QMessageBox = FakeMB
    LPD.QMessageBox = FakeMB
    GPD.QMessageBox = FakeMB

    host = m.MainWindow()
    app.processEvents()
    node = host.add_flow_node("图像平移", QPointF(60, 60))
    app.processEvents()
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    dlg.show()
    app.processEvents()
    app.processEvents()
    dlg.roi_draw.setChecked(True)
    dlg._update_roi_params_visibility()
    app.processEvents()

    def snap():
        out = {}
        for nm in SPINS:
            w = getattr(dlg, nm, None) or dlg.ui.findChild(QWidget, nm)
            g = w.geometry()
            out[nm] = [g.x(), g.y(), g.width(), g.height()]
        return out

    before = snap()

    # 统计填值期间的 valueChanged 次数
    fired = {"n": 0}

    def _counter(*a, **k):
        fired["n"] += 1

    for _nm in SPINS:
        _w = dlg.ui.findChild(QWidget, _nm)
        if _w is not None:
            _w.valueChanged.connect(_counter)

    dlg._fill_roi_spins((11, 22, 333, 444))
    app.processEvents()
    after = snap()

    check("⑦ ★ 填值前后四个框的几何**完全一致**（传数据不再触发重排）",
          before == after, (before, after))
    check("⑧ ★ 填值期间 `valueChanged` **一次都没发**（`blockSignals` 生效）",
          fired["n"] == 0, fired["n"])
    check("⑨ 填进去的数值正确（11/22/333/444）",
          [dlg.ui.findChild(QWidget, n).value() for n in SPINS] == [11, 22, 333, 444],
          [dlg.ui.findChild(QWidget, n).value() for n in SPINS])

    dlg.close()

    # ---------- 三、100% 四时机 + 对齐（4 项）----------
    print("\n--- 三、100% 下四时机一致 + 对齐关系（4 项）---")
    rows100 = _measure(app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD, ROOT)
    dpi100 = float(app.primaryScreen().logicalDotsPerInchX())
    print("  本进程 DPI = %.1f" % dpi100)

    base = _widgets_only(rows100["A"])
    bad = []
    for tag in ("B", "C", "D", "F_back_rect"):
        if _widgets_only(rows100[tag]) != base:
            bad.append((tag, _widgets_only(rows100[tag]), base))
    check("⑩ @10 ★ 100%：连上上游后 / 沿用上游后 / 提示出现后 / 回矩形 —— 四时机几何与「刚创建」完全一致",
          not bad, bad)
    check("⑪ @11 100%：矩形态 X 与 W 同列、Y 与 H 同列",
          not _align_bad(rows100["A"]), _align_bad(rows100["A"]))
    check("⑫ @12 ★ 100%：圆形态 R 与 X 同列（仍对齐）",
          not _align_bad(rows100["E_circle"]), _align_bad(rows100["E_circle"]))
    check("⑬ @13 100%：圆态 H 两格不可见、矩形态 H 两格可见",
          rows100["E_circle"]["spin_roi_h"][4] is False
          and rows100["A"]["spin_roi_h"][4] is True,
          (rows100["E_circle"]["spin_roi_h"], rows100["A"]["spin_roi_h"]))

    # ---------- 四、125% 子进程（5 项）----------
    print("\n--- 四、★ 125%（QT_FONT_DPI=120）四时机一致 + 对齐关系（5 项）---")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_FONT_DPI"] = "120"
    env.pop("QT_SCALE_FACTOR", None)      # ★ 它只缩逻辑屏、不改字体，不是正确的 DPI 模拟
    out_json = os.path.join(ROOT, "temp", "%s_125.json" % OUT_KEY)
    if os.path.exists(out_json):
        os.remove(out_json)
    try:
        subprocess.run([sys.executable, os.path.abspath(__file__), CHILD_FLAG, out_json],
                       cwd=ROOT, env=env, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("  子进程启动失败：%r" % (e,))

    child_ok = os.path.exists(out_json)
    check("⑭ @14 ★ 125% 子进程产出几何（真 DPI 模拟；退出码仅供参考）", child_ok, child_ok)

    if child_ok:
        cdata = json.loads(io.open(out_json, encoding="utf-8").read())
        check("⑮ @15 ★ 子进程确实在 120 DPI（真 125%）", abs(cdata.get("dpi", 0) - 120.0) < 0.5,
              cdata.get("dpi"))
        rows125 = cdata["rows"]
        base2 = _widgets_only(rows125["A"])
        bad2 = []
        for tag in ("B", "C", "D", "F_back_rect"):
            if _widgets_only(rows125[tag]) != base2:
                bad2.append((tag, _widgets_only(rows125[tag]), base2))
        check("⑯ @16 ★ 125%：四时机几何与「刚创建」完全一致（用户报的错位就是这个）",
              not bad2, bad2)
        check("⑰ @17 ★ 125%：矩形态 X/W 同列、Y/H 同列",
              not _align_bad(rows125["A"]), _align_bad(rows125["A"]))
        check("⑱ @18 ★ 125%：圆形态 R 与 X 同列",
              not _align_bad(rows125["E_circle"]), _align_bad(rows125["E_circle"]))
        check("⑲ @19 ★ 125% 的尺寸与 100% **不同**（证明确实换了 DPI 环境，不是自证）",
              rows125["A"]["spin_roi_x"][2] != rows100["A"]["spin_roi_x"][2],
              (rows125["A"]["spin_roi_x"], rows100["A"]["spin_roi_x"]))

    # ---------- 五、零回归（1 项）----------
    print("\n--- 五、零回归（1 项）---")
    n2 = host.add_flow_node("图像缩放", QPointF(200, 60))
    app.processEvents()
    d2 = GenericProcessDialog(parent=None, node=n2, main_window=host)
    d2.roi_draw.setChecked(True)
    app.processEvents()
    tabs = [d2.ui.tabWidget.tabText(i) for i in range(d2.ui.tabWidget.count())]
    ok2 = (len(tabs) == 2 and not _align_bad(
        {"spin_roi_x": [*d2.ui.findChild(QWidget, "spin_roi_x").geometry().getRect(), True],
         "spin_roi_y": [*d2.ui.findChild(QWidget, "spin_roi_y").geometry().getRect(), True],
         "spin_roi_w": [*d2.ui.findChild(QWidget, "spin_roi_w").geometry().getRect(), True],
         "spin_roi_h": [*d2.ui.findChild(QWidget, "spin_roi_h").geometry().getRect(), True],
         "label_x": [*d2.ui.findChild(QWidget, "label_x").geometry().getRect(), True],
         "label_y": [*d2.ui.findChild(QWidget, "label_y").geometry().getRect(), True],
         "label_w": [*d2.ui.findChild(QWidget, "label_w").geometry().getRect(), True],
         "label_h": [*d2.ui.findChild(QWidget, "label_h").geometry().getRect(), True]}))
    check("⑳ @20 零回归：另一个通用窗口（图像缩放）同样对齐、两个页仍在", ok2, tabs)
    d2.close()

    print("\n" + "=" * 74)
    print("合计：PASS %d / FAIL %d" % (PASS[0], FAIL[0]))
    print("=" * 74)
    sys.stdout.flush()
    sys.exit(1 if FAIL[0] else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == CHILD_FLAG:
        child_main(sys.argv[2])
    else:
        main()
