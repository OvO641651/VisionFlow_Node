# -*- coding: utf-8 -*-
"""批次6 目标7-M3「顶部 8 个按钮改透明底」判据（第 66 套）。

用户要求（2026.12.2 原话）：
  「把**顶部的按钮区也改成和工具栏按钮一样背景透明的形式，去除灰色的按钮背景**。」

★ 关键事实：`QPushButton` **没有 `autoRaise`**（那是 `QToolButton` 的属性）
  ⇒ 只能走 `setStyleSheet`，且必须**自己补 hover / pressed / disabled** 反馈。

修法（`7.3.1`）：
  · `main.py` 新增 `TOP_BTN_QSS`（配色与 `widgets/gallery_icons.py::BTN_QSS` 同一套：
    hover `#e6e6e6` / pressed `#d8d8d8` / 圆角 4px）
  · `_apply_top_button_size()` 循环里每个按钮 `setStyleSheet(TOP_BTN_QSS)`

判据（7 项，★ 全部引用常量，不写死 55 / 30）：
  ① 8 个按钮的 styleSheet 都含 `transparent` 与 `hover`（引用 `main.TOP_BTN_QSS`）
  ② 基础态无实心背景（`QPushButton{background:#...}` 不出现）
  ③ 尺寸 / iconSize / text / tooltip 不变（引用 `TOP_BUTTON_W/H`、`TOP_ICON_SIZE`、`TOP_BUTTON_TEXTS`）
  ④ 8 个按钮都存在且可找到（功能入口没被 QSS 影响）
  ⑤ 顶部栏不裁切：8 × `TOP_BUTTON_W` ≤ 窗口宽（纯算术）
  ⑥ `:disabled` 规则存在（撤销 / 重做被禁用时仍是透明底）
  ⑦ 图标未被 QSS 压变形：pixmap 宽高 == `TOP_ICON_SIZE`
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2 import QtWidgets                            # noqa: E402
from PySide2.QtCore import QTimer, QSize                  # noqa: E402

import main as m                                          # noqa: E402

NAMES = (
    "menu_button", "open_button", "btn_step_execute", "btn_continuous_execute",
    "save_project_button", "open_project_button", "btn_undo", "btn_redo",
)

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

    mw = win.main_window
    QTimer.singleShot(0, app.quit)
    app.exec_()
    app.processEvents()

    qss = getattr(m, "TOP_BTN_QSS", "")
    btns = {}
    for nm in NAMES:
        b = mw.findChild(QtWidgets.QPushButton, nm)
        if b is not None:
            btns[nm] = b

    check("①前置：8 个按钮都能找到（%d/8）" % len(btns), len(btns) == 8, sorted(btns.keys()))

    # ① styleSheet 都含 transparent / hover（引用常量里出现的标记串）
    has_tr = "transparent" in qss
    has_hv = "hover" in qss
    ok1 = bool(qss) and has_tr and has_hv and all(
        ("transparent" in (b.styleSheet() or "")) and ("hover" in (b.styleSheet() or ""))
        for b in btns.values())
    check("① 8 个按钮 styleSheet 都含 transparent 与 hover（引用 TOP_BTN_QSS）",
          ok1, [b.styleSheet()[:40] for b in btns.values()])

    # ② 基础态无实心背景（QPushButton{...} 段里只有 transparent）
    ok2 = ("QPushButton{background:transparent" in qss) and ("QPushButton{background:#" not in qss)
    check("② 基础态无实心背景（QPushButton{background:# 不出现）", ok2, qss[:60])

    # ③ 尺寸 / iconSize / text / tooltip 不变
    size_ok = all(b.width() == m.TOP_BUTTON_W and b.height() == m.TOP_BUTTON_H
                  for b in btns.values())
    check("③尺寸 == TOP_BUTTON_W/H（引用常量）", size_ok,
          [(b.width(), b.height()) for b in btns.values()])

    isz_ok = all(b.iconSize() == QSize(m.TOP_ICON_SIZE, m.TOP_ICON_SIZE)
                 for b in btns.values())
    check("③b iconSize == TOP_ICON_SIZE（引用常量）", isz_ok,
          [b.iconSize().width() for b in btns.values()])

    text_ok = all(b.text() == "" for b in btns.values())
    check("③c 8 个按钮 text 都为空（只显示图标）", text_ok,
          [b.text() for b in btns.values()])

    # ★ tooltip：**只看启用的按钮** —— `services/undo_service.py:447`
    #   `widget.setToolTip(tip if enabled else "")` 是既有设计（撤销/重做不可用时 tooltip 主动清空），
    #   属批次5 目标4 的行为、不在 M3 范围 ⇒ 判据不拿禁用态说事。
    tip_bad = [nm for nm in m.TOP_BUTTON_TEXTS
               if nm in btns and btns[nm].isEnabled()
               and (m.TOP_BUTTON_TEXTS.get(nm) or "") != (btns[nm].toolTip() or "")]
    check("③d 启用中的按钮 tooltip == TOP_BUTTON_TEXTS（引用常量；禁用态 tooltip 允许空）",
          not tip_bad, tip_bad)

    # ④ 8 个按钮都存在（功能入口不受 QSS 影响）+ 有图标的仍有图标
    icon_ok = all(not b.icon().isNull() for b in btns.values())
    check("④ 8 个按钮都存在且有图标（功能入口未受 QSS 影响）",
          len(btns) == 8 and icon_ok,
          [(nm, b.icon().isNull()) for nm, b in btns.items()])

    # ⑤ 顶部栏不裁切：8 × TOP_BUTTON_W ≤ 窗口宽（纯算术）
    need = len(NAMES) * m.TOP_BUTTON_W
    check("⑤ 顶部栏不裁切：8×TOP_BUTTON_W=%d ≤ 窗口宽 %d" % (need, mw.width()),
          need <= mw.width(), (need, mw.width()))

    # ⑥ :disabled 规则存在
    ok6 = ":disabled" in qss
    check("⑥ :disabled 规则存在（撤销/重做禁用时仍透明底）", ok6, qss[-60:])

    # ⑦ 图标未被 QSS 压变形：pixmap 宽高 == TOP_ICON_SIZE
    bad = []
    for nm, b in btns.items():
        pm = b.icon().pixmap(b.iconSize())
        if pm is None or pm.width() != m.TOP_ICON_SIZE or pm.height() != m.TOP_ICON_SIZE:
            bad.append((nm, None if pm is None else (pm.width(), pm.height())))
    check("⑦ 图标未被 QSS 压变形（pixmap == TOP_ICON_SIZE）", not bad, bad)

    # ---------------- 退出前清理（防 0xC0000409） ----------------
    try:
        for b in btns.values():
            b.setIcon(QtWidgets.QPushButton().icon())   # 放掉 QIcon 引用
    except Exception:
        pass
    try:
        from widgets import node_visuals as NV
        getattr(NV, "_ICON_CACHE", {}).clear()
    except Exception:
        pass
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
