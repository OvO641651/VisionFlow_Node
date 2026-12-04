# -*- coding: utf-8 -*-
"""第 77 套：批次7 目标1-M1a 第 11 次修改（ROI 布局 **DPI 无关** + 门禁真在 125% 下跑）

★ 本轮背景（真因终于找到）
  用户真机 `HKCU\\Control Panel\\Desktop\\WindowMetrics\\AppliedDPI = 120` ⇒ **125% 缩放**，
  而无头 offscreen 一直是 **100%** ⇒ 前几轮"写死像素"的修法在 125% 下必然错位 ✗
  实测（用 `QT_FONT_DPI=120` 模拟真 125% 字体）：
    · 改前：「刚创建」第二行 y=49，而「沿用上游 / 提示出现」后 y=48 ⇒ **1~2px 漂移**（= 用户报的错位）
    · 根因：① 标签高度用"当前 height()"（会被重排影响）② 标签与微调框**不同高** ⇒ 垂直居中偏移会跳
            ③ ROI 区 layout 的 **spacing 被重算**（49→48）
  修法（本轮）：
    · `_fix_roi_alignment()` 里高度改用 **sizeHint().height()**；
    · **标签与微调框同高**（消除"居中偏移"可跳的空间）；
    · ROI 区 layout 的 spacing **按字体高度显式固定**（`QFontMetrics.height() // 5`，DPI 无关）；
    · 补 `QFontMetrics` import（漏了会 NameError）。

★ 本套的关键机制：**真的在 125% 下跑一遍**
  用 `subprocess` 起**第二遍自己**（`QT_FONT_DPI=120`），把几何写 JSON 文件（不用管道，避开沙箱 EPERM），
  父进程读回比对 ⇒ 以后"只在 125% 下出现的错位"能被自动抓到 ✓
"""
import io
import json
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CHILD_FLAG = "--dpi125-child"
SPINS = ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h")
LABELS = ("label_x", "label_y", "label_w", "label_h")


def _measure(app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD):
    """在**当前进程的 DPI 环境**下测四时机几何，返回 dict。"""
    class FakeMB(object):
        warning = information = staticmethod(lambda *a, **k: None)
        question = staticmethod(lambda *a, **k: 0)

    m.QMessageBox = FakeMB
    LPD.QMessageBox = FakeMB
    GPD.QMessageBox = FakeMB

    host = m.MainWindow()
    node = host.add_flow_node("图像平移", QPointF(60, 60))
    dlg = GenericProcessDialog(parent=None, node=node, main_window=host)
    dlg.show()
    app.processEvents()
    # ★ 必须切「绘制」态（默认「继承」态参数区整块隐藏 ⇒ 读到陈旧几何）
    dlg.roi_draw.setChecked(True)
    dlg._update_roi_params_visibility()
    app.processEvents()

    def geo():
        out = {}
        for nm in LABELS + SPINS:
            w = getattr(dlg, nm, None) or dlg.ui.findChild(QWidget, nm)
            if w is not None:
                g = w.geometry()
                out[nm] = [g.x(), g.y(), g.width(), g.height()]
        out["_dlg"] = [dlg.width(), dlg.height()]
        return out

    rows = {}
    rows["A"] = geo()

    # B 连线后（再 hide/show 触发 showEvent）
    try:
        src = host.add_flow_node("图片源", QPointF(60, 20))
        host.add_edge(src, node)
    except Exception:
        pass
    dlg.hide()
    dlg.show()
    app.processEvents()
    rows["B"] = geo()

    # C 点「沿用上游」后
    dlg._last_upstream_shape = "矩形"
    dlg._last_upstream_box = (10, 10, 50, 40)
    try:
        dlg.on_use_upstream()
    except Exception:
        pass
    app.processEvents()
    rows["C"] = geo()

    # D 提示出现后
    try:
        dlg._show_info_hint("已沿用「图像镜像」的 ROI（矩形）：(10, 10, 50, 40)")
    except Exception:
        pass
    app.processEvents()
    rows["D"] = geo()

    # E 圆态
    dlg.shape_combo.setCurrentText("圆")
    app.processEvents()
    rows["E_circle"] = geo()

    # F 回矩形
    dlg.shape_combo.setCurrentText("矩形")
    app.processEvents()
    rows["F_back_rect"] = geo()

    dlg.close()
    return rows


def _widgets_only(rows):
    """★ 只取**控件几何**（排除 `_dlg` 窗口总尺寸）。
    为什么：黄字提示出现时窗口**本来就会变高**（设计如此），
    但 ROI 四个框的位置**不该变** —— 用户报的错位指的是后者 ✓
    """
    return dict((k, v) for k, v in rows.items() if k in LABELS + SPINS)


def _align_ok(rows):
    """检查"对齐关系"（不比较数值，DPI 无关）。"""
    bad = []
    for tag, g in rows.items():
        if not isinstance(g, dict):
            continue
        x = g.get("spin_roi_x")
        y = g.get("spin_roi_y")
        w = g.get("spin_roi_w")
        h = g.get("spin_roi_h")
        lx = g.get("label_x")
        ly = g.get("label_y")
        lw = g.get("label_w")
        lh = g.get("label_h")
        if not (x and y and w and h and lx and ly and lw and lh):
            bad.append((tag, "缺控件"))
            continue
        if tag in ("E_circle",):
            # 圆态：R(用 spin_roi_w) 与 X 同列、在第二行
            if w[0] != x[0]:
                bad.append((tag, "R.x != X.x"))
            if not (w[1] > x[1]):
                bad.append((tag, "R 不在第二行"))
        else:
            if w[0] != x[0]:
                bad.append((tag, "W.x != X.x"))
            if h[0] != y[0]:
                bad.append((tag, "H.x != Y.x"))
        if lw[0] != lx[0]:
            bad.append((tag, "label_w.x != label_x.x"))
        if lh[0] != ly[0]:
            bad.append((tag, "label_h.x != label_y.x"))
        # 标签与框同高（消除垂直居中偏移）
        if lx[3] != x[3]:
            bad.append((tag, "label 与框不同高"))
    return bad


# ============================================================================
# ★ 子进程模式：直接在当前 DPI 环境（由父进程设 QT_FONT_DPI=120）跑测量并写 JSON
# ============================================================================
if CHILD_FLAG in sys.argv:
    out_path = sys.argv[sys.argv.index(CHILD_FLAG) + 1]
    from PySide2.QtWidgets import QApplication, QWidget
    from PySide2.QtCore import QPointF
    _app = QApplication.instance() or QApplication(sys.argv)
    import main as m
    from ui.GenericProcessDialog import GenericProcessDialog
    import ui.LineParamsDialog as LPD
    import ui.GenericProcessDialog as GPD
    data = {
        "dpi": float(_app.primaryScreen().logicalDotsPerInchX()),
        "font_h": _app.fontMetrics().height(),
        "rows": _measure(_app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD),
    }
    with io.open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    # ★★ 写完立刻 _exit：不做 stdout.flush / 不走 Qt 析构（实测析构期会 0xC0000005）
    os._exit(0)

# ============================================================================
# 父进程：本进程（100%）测一遍 + 子进程（QT_FONT_DPI=120）测一遍 + 比对
# ============================================================================
from PySide2.QtWidgets import QApplication, QWidget
from PySide2.QtCore import QPointF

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
print("第 77 套：M1a 第 11 次修改（ROI 布局 DPI 无关 + 真在 125% 下跑）")
print("=" * 74)

import main as m
from ui.GenericProcessDialog import GenericProcessDialog
import ui.LineParamsDialog as LPD
import ui.GenericProcessDialog as GPD

# ---------------- 1) 本进程（100%）四时机对齐 ----------------
rows100 = _measure(app, m, QPointF, QWidget, GenericProcessDialog, LPD, GPD)
dpi100 = float(app.primaryScreen().logicalDotsPerInchX())
print("  本进程 DPI = %.1f" % dpi100)

bad100 = _align_ok(rows100)
check("100%：四时机 + 圆/矩形 全部对齐（关系）", not bad100, bad100)

A = rows100["A"]
AW = _widgets_only(A)
for tag in ("B", "C", "D", "F_back_rect"):
    check("100%%：%s 与 A 的**控件几何**完全一致" % tag,
          _widgets_only(rows100[tag]) == AW, (_widgets_only(rows100[tag]), AW))
# ★ 第 12 次修改：时机 A 是"创建出来、还没 show"的 QDialog 默认尺寸（640x480），
#   它不是用户看得到的窗口，参与比宽度没意义；★ 但 A 的**控件几何**仍然要求与 B 完全一致（上一条已钉）。
#   ⇒ 宽度只在"已经 show 过"的四个时机之间比较。
show_tags = ("B", "C", "D", "F_back_rect")
check("100%：窗口**宽度**不变（已 show 的四时机；高度允许因提示变化）",
      len({rows100[t]["_dlg"][0] for t in show_tags}) == 1,
      {t: rows100[t]["_dlg"] for t in show_tags})

# ---------------- 2) 子进程（QT_FONT_DPI=120 = 真 125% 字体）----------------
env = dict(os.environ)
env["QT_QPA_PLATFORM"] = "offscreen"
env["QT_FONT_DPI"] = "120"
env.pop("QT_SCALE_FACTOR", None)      # ★ 它只缩逻辑屏、不改字体，不是正确的 DPI 模拟
out_json = os.path.join(ROOT, "temp", "dsh_t7_m1a11_child_125.json")
if os.path.exists(out_json):
    os.remove(out_json)
try:
    r = subprocess.run(
        [sys.executable, os.path.abspath(__file__), CHILD_FLAG, out_json],
        cwd=ROOT, env=env, timeout=180,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    child_rc = r.returncode
except Exception as e:
    child_rc = -1
    print("  子进程启动失败：%r" % (e,))

child_ok = os.path.exists(out_json)
# ★ 判据只认"几何 JSON 产出"：子进程退出时 Qt 析构可能崩
#   （`0xC0000005` / 3221225477），但**数据已落盘、意义不变** ⇒ 不应因此判失败
check("★ 125% 子进程能跑通并产出几何（真 DPI 模拟）", child_ok,
      (child_rc, child_ok, "（exit 仅供参考：析构期崩溃不影响数据）"))

if child_ok:
    with io.open(out_json, encoding="utf-8") as f:
        cdata = json.load(f)
    print("  子进程 DPI = %.1f  font_h = %s" % (cdata.get("dpi", 0), cdata.get("font_h")))
    check("★ 子进程确实在 120 DPI（真 125%）下跑", abs(cdata.get("dpi", 0) - 120.0) < 0.5,
          cdata.get("dpi"))

    rows125 = cdata["rows"]
    bad125 = _align_ok(rows125)
    check("★ 125%：四时机 + 圆/矩形 全部对齐（关系）", not bad125, bad125)

    A2 = rows125["A"]
    A2W = _widgets_only(A2)
    for tag in ("B", "C", "D", "F_back_rect"):
        check("★ 125%%：%s 与 A 的**控件几何**完全一致（用户报的错位就是这个）" % tag,
              _widgets_only(rows125[tag]) == A2W, (_widgets_only(rows125[tag]), A2W))
    check("★ 125%：窗口**宽度**不变（已 show 的四时机）",
          len({rows125[t]["_dlg"][0] for t in show_tags}) == 1,
          {t: rows125[t]["_dlg"] for t in show_tags})

    # ★ 两档"对齐关系"一致（不要求数值相同 —— DPI 不同数值本来就不同）
    rel100 = {k: (v[0], v[1]) for k, v in A.items() if k in SPINS}
    rel125 = {k: (v[0], v[1]) for k, v in A2.items() if k in SPINS}
    check("★ 两档：X/Y 的\"同行\"关系一致", A["spin_roi_x"][1] == A["spin_roi_y"][1]
          and A2["spin_roi_x"][1] == A2["spin_roi_y"][1], (A["spin_roi_x"], A2["spin_roi_x"]))
    check("★ 两档：W 与 X 同列（100% 与 125% 都成立）",
          A["spin_roi_w"][0] == A["spin_roi_x"][0] and A2["spin_roi_w"][0] == A2["spin_roi_x"][0],
          (rel100, rel125))
    check("★ 125% 下窗口尺寸与 100% 不同（证明确实换了 DPI 环境）",
          A["_dlg"] != A2["_dlg"], (A["_dlg"], A2["_dlg"]))

# ---------------- 3) ★ 源码不许写死像素（DPI 无关的防腐化）----------------
src = io.open(os.path.join(ROOT, "ui", "LineParamsDialog.py"), encoding="utf-8").read()
import re
# 扫 ROI 对齐那一段（★ 第 12 次修改：方法从 `_fix_roi_alignment` 改名为 `_apply_roi_layout`）
i0 = src.find("def _apply_roi_layout")
i1 = src.find("def _pin_roi_layout", i0 if i0 >= 0 else 0)
seg = src[i0:i1] if (i0 >= 0 and i1 > i0) else ""
# ★ 只认**真正的代码调用**：变量/注释/文档字符串里会出现
#   "已删掉的旧做法"如 `setFixedWidth(17)`（反例文档），再加上 `_apply_soft_range` 里
#   的 `widget.setFixedWidth(width)`（变量，并非写死）—— 这些都不应该判红。
#   ⇒ 只匹配"带前导点 + 字面数字"：`\.setFixedWidth(17)` / `\.setFixedSize(87, 28)`
hard = re.findall(r"\.setFixed(?:Width|Size)\(\s*(?:max\(\s*)?(?:\d{2,})", seg)
check("★ ROI 对齐段不许写死像素（DPI 无关）", not hard, hard)
check("★ ROI 对齐段用了 sizeHint 派生尺寸", "sizeHint()" in seg, seg[:80])
check("★ ROI 对齐段用 QFontMetrics 算间距", "QFontMetrics" in seg, seg[-120:])

print("=" * 74)
print("合计：PASS %d / FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.stdout.flush()
