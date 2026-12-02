# -*- coding: utf-8 -*-
"""批次6 目标7-M2「折叠 + 双击复位状态同步」判据（第 65 套）。

用户报的现象（2026.12.1 原话）：
  「如果**点击了树控件把手把树控件隐藏了，再双击布局恢复布局，会导致树控件没有显示，
    但是却占了布局**的问题。」

根因（探针实测）：
  折叠走三件事 —— `panel.setVisible(False)` · `_closed = True` · `sizes=[把手宽, …]`；
  而双击分界线只调 `reset_splitters()` ⇒ **只 setSizes**，面板仍隐藏、`_closed` 仍 True
  ⇒ 宽度只回来一部分（被隐藏面板的 sizeHint 拖成 ~147，而不是基线）且**树看不见**
  ⇒ 用户看到"占了布局却看不到树" ✗

修法（`7.2.1`）：
  · `_ToolboxCollapseHost.reset_to_expanded()`：可见性 + `_closed` + 箭头 + 折叠前快照 一次复位
  · `reset_splitters()` **开头**先复位折叠态，**再**按常量 setSizes（顺序反了会被隐藏面板吃掉宽度）
  · 顺带把折叠把手宽从硬编码 14 改成引用 `COLLAPSE_HANDLE_W`

判据（7 项）：
  ① 折叠后双击复位 ⇒ sizes **等于**未折叠时复位的基线（★ 同一次运行内两两比较，不写死 174）
  ② 树可见：`panel.isVisible()` 且 `panel.width() > COLLAPSE_HANDLE_W`
  ③ `_closed == False` 且按钮文本 == `COLLAPSE_ARROW_OPEN`
  ④ 复位后把手仍可用（双向）：折叠 ⇒ 左宽 ≈ `COLLAPSE_HANDLE_W`；再展开 ⇒ 左宽 > 把手
  ⑤ 复位幂等：连点两次 handle，sizes 一致
  ⑥ 未折叠时复位**无副作用**（sizes 不变、面板仍可见、`_closed` False）
  ⑦ 双击真实事件路径（`_SplitterResetHost.eventFilter` 收到 MouseButtonDblClick）能触发复位
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2 import QtWidgets                            # noqa: E402
from PySide2.QtGui import QMouseEvent                     # noqa: E402
from PySide2.QtCore import QEvent, QTimer, Qt             # noqa: E402

import main as m                                          # noqa: E402
from widgets import FlowPages as FP                       # noqa: E402

PASS = 0
FAIL = 0
FAILS = []


def check(name, cond, detail=None):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + name)
    else:
        FAIL += 1
        FAILS.append(name)
        print("FAIL  " + name + ("" if detail is None else ("   <- %r" % (detail,))))


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = m.MainWindow()
    win.main_window.resize(1280, 800)
    win.main_window.show()
    app.processEvents()

    # 产品入口：main.py 里传的是 self.main_window（QMainWindow）
    mw = win.main_window
    host = FP.install_toolbox_collapse(mw)
    FP.install_main_splitter(mw)
    splitter = FP._find_splitter(mw, FP.MAIN_SPLITTER_NAME)
    panel = mw.findChild(QtWidgets.QTabWidget, "tool_tab_widget")

    # 让布局稳定（与产品一致：singleShot(0) 之后才量）
    QTimer.singleShot(0, app.quit)
    app.exec_()
    app.processEvents()

    check("①前置：窗口 / 分割器 / 面板 / 折叠宿主都在",
          host is not None and splitter is not None and panel is not None,
          (host, splitter, panel))
    if host is None or splitter is None or panel is None:
        return 1

    # ---- 基线：**未折叠**状态下双击复位得到的 sizes（同一次运行内比较，不写死常量数值）----
    FP.reset_splitters(mw)
    app.processEvents()
    baseline = list(splitter.sizes())
    base_visible = panel.isVisible()

    # ---- 折叠 ----
    host.toggle()
    app.processEvents()
    collapsed_left = list(splitter.sizes())[0]
    check("①前置：折叠后左宽 ≈ 折叠把手宽 COLLAPSE_HANDLE_W",
          abs(collapsed_left - FP.COLLAPSE_HANDLE_W) <= 2,
          (collapsed_left, FP.COLLAPSE_HANDLE_W))

    # ---- 折叠后双击复位 ----
    FP.reset_splitters(mw)
    app.processEvents()
    after = list(splitter.sizes())

    check("①折叠后双击复位 ⇒ sizes 等于未折叠时的基线（同一次运行内两两比较）",
          after == baseline, (after, baseline))
    check("②复位后树可见且宽度 > 把手宽（不再「占着布局看不见」）",
          panel.isVisible() and panel.width() > FP.COLLAPSE_HANDLE_W,
          (panel.isVisible(), panel.width(), FP.COLLAPSE_HANDLE_W))
    check("③复位后 _closed=False 且箭头 == COLLAPSE_ARROW_OPEN",
          getattr(host, "_closed", None) is False
          and host._button.text() == FP.COLLAPSE_ARROW_OPEN,
          (getattr(host, "_closed", None), host._button.text()))

    # ---- ④ 复位后把手仍可用（双向）----
    host.toggle()
    app.processEvents()
    left_after_collapse = list(splitter.sizes())[0]
    host.toggle()
    app.processEvents()
    left_after_expand = list(splitter.sizes())[0]
    check("④复位后把手仍可用（折叠 ⇒ ≈把手宽；再展开 ⇒ > 把手宽）",
          abs(left_after_collapse - FP.COLLAPSE_HANDLE_W) <= 2
          and left_after_expand > FP.COLLAPSE_HANDLE_W,
          (left_after_collapse, left_after_expand))

    # ---- ⑤ 幂等 ----
    host.toggle()                      # 先折起来，再连点两次复位
    app.processEvents()
    FP.reset_splitters(mw)
    app.processEvents()
    s1 = list(splitter.sizes())
    FP.reset_splitters(mw)
    app.processEvents()
    s2 = list(splitter.sizes())
    check("⑤复位幂等：连点两次 handle 结果一致", s1 == s2, (s1, s2))

    # ---- ⑥ 未折叠时复位无副作用 ----
    before6 = list(splitter.sizes())
    vis6 = panel.isVisible()
    FP.reset_splitters(mw)
    app.processEvents()
    after6 = list(splitter.sizes())
    check("⑥未折叠时双击复位无副作用（sizes 不变 · 面板仍可见 · _closed False）",
          after6 == before6 and panel.isVisible() == vis6
          and getattr(host, "_closed", None) is False,
          (before6, after6, vis6))
    check("⑥b 基线本身就是「展开且可见」（拿它当对照才有意义）",
          base_visible and baseline[0] > FP.COLLAPSE_HANDLE_W,
          (base_visible, baseline))

    # ---- ⑦ 双击真实事件路径 ----
    host.toggle()                      # 折叠
    app.processEvents()
    reset_host = getattr(mw, "_splitter_reset_host", None)
    fired = False
    if reset_host is not None and splitter.count() > 1:
        handle = splitter.handle(1)
        if handle is not None:
            ev = QMouseEvent(QEvent.MouseButtonDblClick, handle.rect().center(),
                                       handle.mapToGlobal(handle.rect().center()),
                                       Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
            reset_host.eventFilter(handle, ev)
            app.processEvents()
            fired = True
    check("⑦双击真实事件路径（_SplitterResetHost.eventFilter）能触发复位",
          fired and list(splitter.sizes()) == baseline
          and panel.isVisible() and getattr(host, "_closed", None) is False,
          (fired, list(splitter.sizes()), baseline, panel.isVisible()))

    # ---------------- 退出前清理（防 0xC0000409） ----------------
    try:
        win.main_window.close()
        win.main_window.deleteLater()
    except Exception:
        pass
    app.processEvents()

    print("")
    print("通过 %d 项，失败 %d 项" % (PASS, FAIL))
    if FAILS:
        print("失败项：")
        for f in FAILS:
            print("  - " + f)
    sys.stdout.flush()
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
