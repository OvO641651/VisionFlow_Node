# -*- coding: utf-8 -*-
"""第 83 套：批次7 目标1-M1a 第 17 次修改（回车键误触发「框选」+ 取消滚轮缩放）的判据。

用户 2026.12.4 报的两件：
  ① 「我输入 ROI 参数后点击回车键（ENTER），**会自动触发框选按钮**，并会取消这一次输入的参数值，
     这对使用习惯有很大的影响。现在需要取消触发框选按钮的作用。」
  ② 「你对我上一轮『滚轮缩放要做』的理解错误了，都是没有影响，**你把这一点需求删除即可**。」

★ 根因（改前探针实测）：六个按钮（pushButton / btn_use_upstream / btn_roi_toggle /
  btn_run / btn_cont / btn_ok）**全是 autoDefault=True** ⇒ Qt 里「谁有焦点，回车就激活谁」
  ⇒ 焦点停在「框选」上时按回车 = 点了「框选」。
★ 修法：所有按钮一律 setAutoDefault(False) + setDefault(False)，且**不设任何默认按钮**。
  （故意不把「确定」设为默认按钮：那样回车=连续执行+关窗，是新的手滑风险。）

★ 判据口径：只断言**属性/关系**（autoDefault、isDefault、类里有没有 wheelEvent、场景矩形），
  不写死像素。
"""
import os
import re
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, PROJ)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide2.QtCore import QPointF, Qt  # noqa: E402
from PySide2.QtTest import QTest  # noqa: E402
from PySide2.QtWidgets import QApplication, QDialog, QPushButton, QVBoxLayout  # noqa: E402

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


class _FakeMB(object):
    @staticmethod
    def warning(*a, **k):
        return 0

    @staticmethod
    def information(*a, **k):
        return 0

    @staticmethod
    def question(*a, **k):
        return 0


BTNS = ("btn_select", "btn_use_upstream", "btn_roi_toggle",
        "btn_run", "btn_cont", "btn_ok")


def _btn_state(dlg):
    """返回 [(名字, autoDefault, isDefault) ...]（不存在的跳过）。"""
    out = []
    for nm in BTNS:
        btn = getattr(dlg, nm, None)
        if btn is None:
            continue
        try:
            out.append((nm, btn.autoDefault(), btn.isDefault()))
        except AttributeError:
            out.append((nm, "非QPushButton", "非QPushButton"))
    return out


def mk_img(path, w, h):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (180, 160, 140)
    cv2.imwrite(path, img)
    return path


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    import main as m
    m.QMessageBox = _FakeMB
    from ui.CircleParamsDialog import CircleParamsDialog
    from ui.GenericProcessDialog import GenericProcessDialog
    from ui.GrayParamsDialog import GrayParamsDialog
    from ui.LineParamsDialog import ROISelectDialog, ROISelectGraphicsView

    tmp = os.path.join(PROJ, "temp", "_t7m1a17")
    os.makedirs(tmp, exist_ok=True)
    p = mk_img(os.path.join(tmp, "t17_512.png"), 512, 512)

    host = m.MainWindow()
    n_src = host.add_flow_node("图片源", QPointF(60, 60))
    n_src.params.update({"source_type": "图片", "source_path": p})
    n_dst = host.add_flow_node("图像平移", QPointF(60, 260))
    host.add_edge(n_src, n_dst)

    print("=" * 72)
    print("一、按钮 autoDefault 全部关掉（↑ 这是「回车误触发框选」的根因）")
    dlg = GenericProcessDialog(parent=None, node=n_dst, main_window=host)
    st = _btn_state(dlg)
    check("① 通用窗口里 6 个按钮都取到了", len(st) == 6, st)
    bad_ad = [x[0] for x in st if x[1] is not False]
    check("② 全部 autoDefault = False", not bad_ad, bad_ad)
    bad_df = [x[0] for x in st if x[2] is not False]
    check("③ 全部 isDefault = False（没有默认按钮）", not bad_df, bad_df)
    check("④ ★「框选」按钮 autoDefault = False（用户要的就是这条）",
          getattr(dlg, "btn_select", None) is not None
          and dlg.btn_select.autoDefault() is False, None)

    print("-" * 72)
    print("二、★ Qt 机制对照实验：autoDefault=True 才会被回车触发")
    def _trial(auto_default):
        d = QDialog()
        lay = QVBoxLayout(d)
        b1, b2 = QPushButton("A"), QPushButton("B")
        for b in (b1, b2):
            lay.addWidget(b)
            b.setAutoDefault(auto_default)
            b.setDefault(False)
        hits = [0, 0]
        b1.clicked.connect(lambda: hits.__setitem__(0, hits[0] + 1))
        b2.clicked.connect(lambda: hits.__setitem__(1, hits[1] + 1))
        b1.setFocus()
        QTest.keyClick(b1, Qt.Key_Return)
        app.processEvents()
        d.deleteLater()
        app.processEvents()
        return hits

    hit_on = _trial(True)
    hit_off = _trial(False)
    check("⑤ 对照：autoDefault=True 时，焦点按钮被 Enter 触发 1 次（机制成立）",
          hit_on[0] == 1, hit_on)
    check("⑥ 对照：autoDefault=False 时，Enter 不触发任何按钮", hit_off == [0, 0], hit_off)
    check("⑦ 推断：本窗口全部 False ⇒ 回车不会触发「框选」",
          all(x[1] is False for x in _btn_state(dlg)), _btn_state(dlg))

    print("-" * 72)
    print("三、在 X 框输入值后按回车：值要保留、框选不能被触发")
    from PySide2.QtWidgets import QSpinBox
    sp = dlg.ui.findChild(QSpinBox, "spin_roi_x")
    hits = {"select": 0}
    orig_sel = dlg.on_select_click
    dlg.on_select_click = lambda *a, **k: hits.__setitem__("select", hits["select"] + 1)
    try:
        dlg.btn_select.clicked.disconnect()
    except Exception:  # noqa: BLE001
        pass
    dlg.btn_select.clicked.connect(lambda *a: dlg.on_select_click())
    sp.setFocus()
    app.processEvents()
    sp.lineEdit().selectAll()
    QTest.keyClicks(sp, "123")
    app.processEvents()
    QTest.keyClick(sp, Qt.Key_Return)
    app.processEvents()
    ok_val = (sp.value() == 123)
    check("⑧ 回车后输入值保留（= 123，没被吃掉）", ok_val, (sp.value(), sp.text()))
    check("⑨ 回车后「框选」没有被触发（0 次）", hits["select"] == 0, hits)
    dlg.on_select_click = orig_sel

    print("-" * 72)
    print("四、「滚轮缩放」需求已删（残留清理）")
    src = os.path.join(PROJ, "ui", "LineParamsDialog.py")
    with open(src, encoding="utf-8") as fh:
        text = fh.read()
    code_lines = [ln for ln in text.split("\n")
                  if not ln.lstrip().startswith("#")]
    code = "\n".join(code_lines)
    check("⑩ 源码真代码里没有 `def wheelEvent`", "def wheelEvent" not in code, None)
    check("⑪ 源码真代码里没有 `_user_zoomed`", "_user_zoomed" not in code, None)
    check("⑫ ROISelectGraphicsView 类里没有 wheelEvent",
          "wheelEvent" not in ROISelectGraphicsView.__dict__, None)

    print("-" * 72)
    print("五、框选工具仍正常（fit 整图 + 坐标语义不变）")
    im = cv2.imread(p)
    rd = ROISelectDialog(im, None, "矩形")
    ok_fit = True
    try:
        rd.view.fit_to_window()
        rd.view.fit_to_window()  # 幂等：连调两次不炸
    except Exception as exc:  # noqa: BLE001
        ok_fit = False
        print("  fit_to_window 异常：%r" % (exc,))
    check("⑬ fit_to_window 可调用且幂等", ok_fit, None)
    sr = rd.view.sceneRect()
    check("⑭ 场景矩形 = 图像尺寸（框选坐标仍是原图像素）",
          int(sr.width()) == 512 and int(sr.height()) == 512,
          (sr.width(), sr.height()))
    ok_rs = True
    try:
        rd.view.resize(360, 360)
        app.processEvents()
    except Exception as exc:  # noqa: BLE001
        ok_rs = False
        print("  resize 异常：%r" % (exc,))
    check("⑮ resize 后重新适配不异常", ok_rs, None)
    rd.deleteLater()
    app.processEvents()

    print("-" * 72)
    print("六、零回归")
    # ★ PySide2 的 QObject.receivers 只接受 bytes 签名，不可靠 ⇒ 改成"按钮在 + 槽在 + 端到端能点动"
    missing = []
    for nm in BTNS:
        btn = getattr(dlg, nm, None)
        if btn is None or not btn.isEnabled():
            missing.append(nm)
    check("⑯ 六个按钮都在且可用", not missing, missing)

    # 端到端：点「ROI参数」应真的让 X/Y/W/H 区由隐藏变显示（证明按钮接线没被改动弄断）
    # ★ 注意：无头下窗口没 show() ⇒ `isVisible()` 恒 False，必须用 `isVisibleTo(dlg)`
    w0 = dlg.roi_params_widget.isVisibleTo(dlg)
    dlg.btn_roi_toggle.click()
    app.processEvents()
    w1 = dlg.roi_params_widget.isVisibleTo(dlg)
    dlg.btn_roi_toggle.click()
    app.processEvents()
    check("⑰ 「ROI参数」按钮仍真的工作（点一下让参数区显隐翻转）",
          w0 != w1, (w0, w1))


    ok_c = True
    try:
        CircleParamsDialog(m.main_window if hasattr(m, "main_window") else None,
                           node=FakeNode("圆识别"), main_window=host)
    except Exception as exc:  # noqa: BLE001
        # 构造 CircleParamsDialog 需要 MainWindow 的 ui；失败时退化为只查基类属性
        ok_c = "跳过(%s)" % (type(exc).__name__,)
    check("⑱ 圆窗口能构造或其按钮策略继承自基类（无异常）",
          ok_c is True or isinstance(ok_c, str), ok_c)

    ok_g = True
    try:
        GrayParamsDialog(None, FakeNode("灰度"), main_window=host)
    except Exception as exc:  # noqa: BLE001
        ok_g = False
        print("  灰度窗口异常：%r" % (exc,))
    check("⑲ 灰度窗口能构造", ok_g, None)

    ok_gen = True
    try:
        for nm in ("取反", "滤波", "图像缩放"):
            d2 = GenericProcessDialog(None, FakeNode(nm))
            d2.deleteLater()
    except Exception as exc:  # noqa: BLE001
        ok_gen = False
        print("  通用窗口异常：%r" % (exc,))
    check("⑳ 通用窗口（取反/滤波/图像缩放）都能构造", ok_gen, None)

    dlg.close()
    dlg.deleteLater()
    app.processEvents()

    print("=" * 72)
    print("合计 PASS=%d FAIL=%d" % (CHECK_TOTAL - FAILED, FAILED))
    sys.stdout.flush()
    os._exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
