# -*- coding: utf-8 -*-
"""批次6 目标7-M1「右键菜单只认左键」判据（第 64 套）。

用户报的现象（2026.12.1 原话）：
  「右键节点弹出的『删除节点』按钮中，**鼠标右键点击『删除节点』也会把节点删除**，
   我现在需要把左右键点击都执行的方式改成**只有左键点击才能删除，右键无效**。
   **点击鼠标中键也会出现上述问题**。」

根因：`QMenu` 默认**不区分"用哪个鼠标键选中菜单项"** ⇒ 右键 / 中键落在某一项上也会发出
`QAction.triggered`；而 `triggered` **不携带鼠标键信息** ⇒ 只能在菜单层拦。
修法：`widgets/menu_helpers.LeftOnlyMenu`（覆盖 `mousePressEvent` / `mouseReleaseEvent`，
非左键 `ignore`），四处右键菜单统一换掉（节点 / 连线 / 画布空白 / 页面标签）。

判据（7 项）：
  ① LeftOnlyMenu 是 QMenu 子类
  ② 对照实验：普通 QMenu 右键点也会触发（证明"机制"确实如此，不是我们自造）
  ③ LeftOnlyMenu 左键 ⇒ 触发
  ④ LeftOnlyMenu 右键 ⇒ **不触发**
  ⑤ LeftOnlyMenu 中键 ⇒ **不触发**
  ⑥ 键盘 ↓ + Enter ⇒ 仍能触发（只拦鼠标）
  ⑦ 四处菜单都换成了它（节点菜单 / 画布菜单 = 实例断言；连线 / 标签栏 = 源码断言）
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2 import QtWidgets                          # noqa: E402
from PySide2.QtCore import QPoint, QPointF, Qt         # noqa: E402
from PySide2.QtTest import QTest                       # noqa: E402

from widgets.menu_helpers import LeftOnlyMenu, submenus_of          # noqa: E402
from widgets import FlowChart as FC                    # noqa: E402
from widgets import FlowPages as FP                    # noqa: E402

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


def click_item(menu_cls, button, app):
    """弹出菜单 + 鼠标点到第一项中心，返回 (triggered 是否发出)。"""
    menu = menu_cls()
    act = QtWidgets.QAction("删除节点", menu)
    menu.addAction(act)
    fired = []
    act.triggered.connect(lambda *_: fired.append(1))
    menu.popup(QPoint(200, 200))
    app.processEvents()
    pos = menu.actionGeometry(act).center()
    QTest.mouseMove(menu, pos)
    app.processEvents()
    QTest.mouseClick(menu, button, Qt.NoModifier, pos)
    app.processEvents()
    menu.close()
    menu.deleteLater()
    app.processEvents()
    return bool(fired)


def keyboard_item(menu_cls, app):
    """键盘 ↓ + Enter 是否仍能触发。"""
    menu = menu_cls()
    act = QtWidgets.QAction("删除节点", menu)
    menu.addAction(act)
    fired = []
    act.triggered.connect(lambda *_: fired.append(1))
    menu.popup(QPoint(200, 200))
    app.processEvents()
    QTest.keyClick(menu, Qt.Key_Down)
    app.processEvents()
    QTest.keyClick(menu, Qt.Key_Enter)
    app.processEvents()
    menu.close()
    menu.deleteLater()
    app.processEvents()
    return bool(fired)


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    # ① 子类关系
    check("① LeftOnlyMenu 是 QMenu 的子类",
          issubclass(LeftOnlyMenu, QtWidgets.QMenu), LeftOnlyMenu.__mro__)

    # ② 对照：普通 QMenu 右键也会触发（机制证据）
    plain_right = click_item(QtWidgets.QMenu, Qt.RightButton, app)
    check("② 对照实验：普通 QMenu 右键点菜单项**会**触发（证明 bug 机制真实）",
          plain_right is True, plain_right)

    # ③ 左键仍能触发
    left = click_item(LeftOnlyMenu, Qt.LeftButton, app)
    check("③ LeftOnlyMenu 左键点菜单项 ⇒ 触发（删除照常）", left is True, left)

    # ④ 右键不触发
    right = click_item(LeftOnlyMenu, Qt.RightButton, app)
    check("④ ★ LeftOnlyMenu 右键点菜单项 ⇒ **不触发**（节点不会被删）",
          right is False, right)

    # ⑤ 中键不触发
    middle = click_item(LeftOnlyMenu, Qt.MiddleButton, app)
    check("⑤ ★ LeftOnlyMenu 中键点菜单项 ⇒ **不触发**", middle is False, middle)

    # ⑥ 键盘照常
    kb = keyboard_item(LeftOnlyMenu, app)
    check("⑥ 键盘 ↓ + Enter 仍能触发（只拦鼠标，不拦键盘）", kb is True, kb)

    # ⑦ 四处菜单都换掉了
    ok_struct = True
    detail = []

    # 节点菜单（真对象，安全；NodeItem(name, pos) 两参）
    node = FC.NodeItem("灰度", QPointF(0, 0))
    nm, _acts = node._make_context_menu()
    if not isinstance(nm, LeftOnlyMenu):
        ok_struct = False
        detail.append("节点菜单=%r" % (type(nm),))
    nm.deleteLater()

    # 连线 / 标签栏 / 画布：源码断言（它们都在局部建菜单，抓实例要真弹或改结构）
    src_fc = inspect.getsource(FC)
    edge_fn = inspect.getsource(FC.EdgeItem.contextMenuEvent)
    if "LeftOnlyMenu(" not in edge_fn:
        ok_struct = False
        detail.append("连线菜单未换")
    page_fn = inspect.getsource(FP.FlowPageManager._on_tab_context_menu)
    if "LeftOnlyMenu(" not in page_fn:
        ok_struct = False
        detail.append("标签栏菜单未换")
    if "menu = LeftOnlyMenu(self)" not in src_fc:
        ok_struct = False
        detail.append("画布菜单未换")
    check("⑦ 四处右键菜单都换成了 LeftOnlyMenu（节点/连线/画布/标签栏）",
          ok_struct, detail)

    # ---------------- M1b（7.1.2）：**子菜单**也必须只认左键 ----------------
    # 用户 2026.12.2 报：「右键画布弹出选择节点的窗口中，**中键和右键仍然可以选择创建节点**。」
    # 根因：`QMenu.addMenu("名字")` 返回普通 QMenu ⇒ 只换顶层不够。
    view = FC.FlowchartView()
    cm = view.build_create_menu(QPointF(100.0, 100.0))
    subs = submenus_of(cm)
    bad = [(m.title(), type(m).__name__) for m in subs
           if not isinstance(m, LeftOnlyMenu)]
    check("⑧ ★ 画布「添加节点」菜单的**子菜单**也全是 LeftOnlyMenu（共 %d 个）" % len(subs),
          bool(subs) and not bad, bad)

    def submenu_click(button):
        """在「图像处理」子菜单里点第一项，返回是否触发了 `node_create_requested`。"""
        got = []
        view.node_create_requested.connect(lambda n, p: got.append(n))
        target = None
        for m in subs:
            if m.title() == "图像处理":
                target = m
                break
        target = target or (subs[0] if subs else None)
        acts = [a for a in target.actions() if a.text()] if target is not None else []
        if not acts:
            return None
        act = acts[0]
        target.popup(QPoint(200, 200))
        app.processEvents()
        pos = target.actionGeometry(act).center()
        QTest.mouseMove(target, pos)
        app.processEvents()
        QTest.mouseClick(target, button, Qt.NoModifier, pos)
        app.processEvents()
        target.close()
        app.processEvents()
        return bool(got)

    sub_right = submenu_click(Qt.RightButton)
    sub_middle = submenu_click(Qt.MiddleButton)
    sub_left = submenu_click(Qt.LeftButton)
    check("⑨ ★★ 子菜单里**右键/中键**点节点项 ⇒ **不创建节点**",
          sub_right is False and sub_middle is False,
          {"右键": sub_right, "中键": sub_middle})
    check("⑩ 子菜单里**左键**点节点项 ⇒ 照常创建（只拦非左键）",
          sub_left is True, sub_left)
    cm.deleteLater()
    view.deleteLater()
    app.processEvents()

    # ---------------- 退出前清理（防 0xC0000409） ----------------
    try:
        node.deleteLater()
    except Exception:
        pass
    app.processEvents()

    print("")
    print("通过 %d 项，失败 %d 项" % (PASS, FAIL))
    if FAILS:
        print("失败项：")
        for f in FAILS:
            print("  - " + f)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
