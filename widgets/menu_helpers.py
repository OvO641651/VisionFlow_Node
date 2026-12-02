# -*- coding: utf-8 -*-
"""右键菜单的小工具（批次6 目标7-M1，2026.12.2）。

`LeftOnlyMenu` —— **只认左键**的 `QMenu` 子类。

为什么需要它（根因）：`QMenu` 默认**不区分"用哪个鼠标键选中菜单项"** —— 右键 / 中键
落在某一项上时，Qt 同样会把 hover 项当作"选中"并发出 `QAction.triggered`（实测：左键
/ 右键 / 中键三路都会触发 ⇒ 用户报「右键点『删除节点』也会删」）。而 `triggered` 信号
**不携带鼠标键信息**（只有 `checked` 参数），所以**没法在 action 的槽里判断**
⇒ 只能在菜单这一层拦。

做法：覆盖 `mousePressEvent` / `mouseReleaseEvent`，**非左键一律 `event.ignore()` 后返回**
（★ Press 与 Release 都要拦 —— 只拦一个仍会被另一路触发，本项目在
`gallery_icons._SwitchClickFilter` 上踩过同款）。★ **键盘（↑↓ + Enter）不受影响**，
因为只覆盖了鼠标事件。
"""

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QMenu


class LeftOnlyMenu(QMenu):
    """只接受**鼠标左键**的右键菜单（右键 / 中键/其它键一律忽略；键盘操作照常）。"""

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        super().mouseReleaseEvent(event)


def submenus_of(menu):
    """递归收集 `menu` 下的**所有子菜单**（给门禁用例核对"子菜单也只认左键"用）。

    为什么用 `findChildren` 而不用 `action.menu()`：`QAction.menu()` 在 PySide2 里会新建
    一个包装器（所有权归属不稳定，实测遍历后出现 `Internal C++ object already deleted`），
    而 `findChildren(QMenu)` 走父子树、不转移所有权，安全。

    ★ 教训（目标7-M1b）：`QMenu.addMenu("名字")` 返回的是**普通 QMenu** ⇒ 只把顶层换成
    `LeftOnlyMenu` 是不够的，**子菜单必须自己建成 `LeftOnlyMenu`**。
    """
    return list(menu.findChildren(QMenu))
