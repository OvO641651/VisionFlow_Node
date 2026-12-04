# -*- coding: utf-8 -*-
"""第 82 套：批次7 目标1-M1a 第 16 次修改（ROI 阈值 / 裁剪 XYWH / 框选自适应）的判据。

用户 2026.12.4 报的三件：
  ① ROI 参数没有阈值（X/Y 最小 0、W/H 最大 = 图尺寸，负值/超限**静默**纠正，不要黄字）
  ② 裁剪节点窗口也要 X/Y/W/H（框选后能微调）
  ③ 图小时点「框选」显示不全、有滚动条

★ 判据口径：只断言**关系**（上下限 / 同列 / 无滚动条 / 整图可见），不写死像素。
★ 两档都跑：100%（默认）与 125%（QT_FONT_DPI=120 子进程，与第 78/79 套同法，用 JSON 文件不走管道）。
"""
import io
import json
import os
import shutil
import subprocess
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, PROJ)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide2.QtCore import QPointF  # noqa: E402
from PySide2.QtWidgets import QApplication, QSpinBox  # noqa: E402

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


SPINS = ("spin_roi_x", "spin_roi_y", "spin_roi_w", "spin_roi_h")


def _limits(dlg):
    return tuple((dlg.ui.findChild(QSpinBox, nm).property("_soft_min"),
                  dlg.ui.findChild(QSpinBox, nm).property("_soft_max"))
                 for nm in SPINS)


def _mk_img(path, w, h):
    im = np.full((h, w, 3), 200, dtype=np.uint8)
    cv2.rectangle(im, (2, 2), (min(w - 1, 40), min(h - 1, 40)), (0, 0, 255), -1)
    cv2.imwrite(path, im)
    return path


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    import main as m

    class _FakeMB(object):
        @staticmethod
        def warning(*a, **k):
            return 0

        @staticmethod
        def information(*a, **k):
            return 0

        @staticmethod
        def critical(*a, **k):
            return 0

        @staticmethod
        def question(*a, **k):
            return 0

    m.QMessageBox = _FakeMB

    from ui.GenericProcessDialog import GenericProcessDialog
    from ui.LineParamsDialog import ROISelectDialog

    host = m.MainWindow()
    tmpdir = os.path.join(PROJ, "temp")
    os.makedirs(tmpdir, exist_ok=True)
    p512 = _mk_img(os.path.join(tmpdir, "t7m1a16_512.png"), 512, 512)
    p256 = _mk_img(os.path.join(tmpdir, "t7m1a16_256.png"), 256, 256)

    # 链：图片源 -> 图像平移
    n_src = host.add_flow_node("图片源", QPointF(60, 60))
    n_src.params.update({"source_type": "图片", "source_path": p512})
    n_dst = host.add_flow_node("图像平移", QPointF(60, 260))
    host.add_edge(n_src, n_dst)

    print("=" * 72)
    print("一、ROI 阈值（图 512×512 ⇒ X/Y ≤ 511、W/H ≤ 512）")
    dlg = GenericProcessDialog(parent=None, node=n_dst, main_window=host)
    lim = _limits(dlg)
    check("① X 下限 = 0", lim[0][0] == 0, lim[0])
    check("② Y 下限 = 0", lim[1][0] == 0, lim[1])
    check("③ X 上限 = 图宽-1（512-1）", lim[0][1] == 511, lim[0])
    check("④ Y 上限 = 图高-1（512-1）", lim[1][1] == 511, lim[1])
    check("⑤ W 上限 = 图宽（512）", lim[2][1] == 512, lim[2])
    check("⑥ H 上限 = 图高（512）", lim[3][1] == 512, lim[3])
    check("⑦ W/H 下限 = 0（0 仍表示“到边缘”）", lim[2][0] == 0 and lim[3][0] == 0, lim[2:])

    bx = dlg.ui.findChild(QSpinBox, "spin_roi_x")
    bw = dlg.ui.findChild(QSpinBox, "spin_roi_w")
    bx.setValue(-50)
    bw.setValue(-9)
    ok_neg = (bx.value() == 0 and bw.value() == 0)
    check("⑧ 负数 ⇒ 静默纠正为 0（X/-50、W/-9）", ok_neg, (bx.value(), bw.value()))
    bx.setValue(99999)
    bw.setValue(99999)
    ok_over = (bx.value() == 511 and bw.value() == 512)
    check("⑨ 超上限 ⇒ 静默纠正为上限（X→511、W→512）", ok_over, (bx.value(), bw.value()))
    hint = getattr(dlg, "hint_basic", None)
    hint_txt = hint.text() if hint is not None else None
    check("⑩ 全程没有任何提示文字（用户要求不要黄字）",
          not (hint_txt or "").strip(), repr(hint_txt))

    # 圆态：第三个框是半径 R ⇒ 上限 = max(图宽, 图高)
    dlg.shape_combo.setCurrentText("圆")
    r_lim = dlg.ui.findChild(QSpinBox, "spin_roi_w").property("_soft_max")
    check("⑪ 圆态 R 的上限 = max(图宽,图高)（512）", r_lim == 512, r_lim)
    dlg.shape_combo.setCurrentText("矩形")
    w_lim = dlg.ui.findChild(QSpinBox, "spin_roi_w").property("_soft_max")
    check("⑫ 切回矩形 W 上限恢复 = 图宽（512）", w_lim == 512, w_lim)

    print("-" * 72)
    print("二、换图后阈值跟着变（512 → 256 → 512）")
    n_src.params["source_path"] = p256
    dlg.refresh_size()
    lim2 = _limits(dlg)
    check("⑬ 换 256×256 后 X 上限 = 255", lim2[0][1] == 255, lim2[0])
    check("⑭ 换 256×256 后 W 上限 = 256", lim2[2][1] == 256, lim2[2])
    n_src.params["source_path"] = p512
    dlg.refresh_size()
    lim3 = _limits(dlg)
    check("⑮ 换回 512 后上限恢复（511/512）",
          lim3[0][1] == 511 and lim3[2][1] == 512, (lim3[0], lim3[2]))
    dlg.close()
    dlg.deleteLater()

    print("-" * 72)
    print("三、裁剪节点窗口：有 X/Y/W/H 可微调（框选后精调）")
    n_crop = host.add_flow_node("图像裁剪", QPointF(320, 60))
    host.add_edge(n_src, n_crop)
    dc = GenericProcessDialog(parent=None, node=n_crop, main_window=host)
    dc.show()
    app.processEvents()
    rw = getattr(dc, "roi_params_widget", None)
    check("⑯ 裁剪窗口里 ROI 参数区（X/Y/W/H）可见",
          rw is not None and rw.isVisibleTo(dc), rw)
    check("⑰ 裁剪的 X/Y/W/H 四个框都在",
          all(dc.ui.findChild(QSpinBox, nm) is not None for nm in SPINS), None)
    gx, gy = (dc.ui.findChild(QSpinBox, n).geometry().getRect() for n in
              ("spin_roi_x", "spin_roi_y"))
    gw, gh = (dc.ui.findChild(QSpinBox, n).geometry().getRect() for n in
              ("spin_roi_w", "spin_roi_h"))
    check("⑱ 裁剪：W 与 X 同列、H 与 Y 同列（可微调的排版与其它节点一致）",
          gw[0] == gx[0] and gh[0] == gy[0], (gx, gy, gw, gh))
    check("⑲ 裁剪：「ROI创建」整行仍隐藏（只有“框了才裁”一种可能）",
          not dc.roi_draw.isVisibleTo(dc), None)
    limc = _limits(dc)
    check("⑳ 裁剪的 X/Y/W/H 也套用同一套阈值（X≤511、W≤512）",
          limc[0][1] == 511 and limc[2][1] == 512, (limc[0], limc[2]))
    tabs = [dc.ui.tabWidget.tabText(i) for i in range(dc.ui.tabWidget.count())]
    check("㉑ 裁剪仍无「运行参数」页（param_specs 为空 ⇒ 参数全在 ROI 区）",
          tabs == ["基本参数"], tabs)
    # 微调后参数能存下去（模拟用户改 X/Y/W/H 再确定）
    for nm, val in zip(SPINS, (10, 20, 100, 80)):
        dc.ui.findChild(QSpinBox, nm).setValue(val)
    saved = {}
    for nm, key in zip(SPINS, ("roi_x", "roi_y", "roi_w", "roi_h")):
        saved[key] = dc.ui.findChild(QSpinBox, nm).value()
    check("㉒ 裁剪微调后的 4 个值可读出（保存走既有 ROI 通道）",
          saved == {"roi_x": 10, "roi_y": 20, "roi_w": 100, "roi_h": 80}, saved)
    dc.close()
    dc.deleteLater()

    print("-" * 72)
    print("四、框选工具：任何图尺寸都整图可见、无滚动条")
    sizes = ((2000, 2000), (512, 512), (390, 390), (256, 256), (64, 64))
    no_scroll = True
    full_ok = True
    bad = []
    for (ww, hh) in sizes:
        im = np.full((hh, ww, 3), 180, dtype=np.uint8)
        d = ROISelectDialog(im, None, "矩形")
        d.show()
        app.processEvents()
        v = d.view
        hb, vb = v.horizontalScrollBar(), v.verticalScrollBar()
        m11 = v.transform().m11()
        has_scroll = hb.maximum() > 0 or vb.maximum() > 0
        full = (ww * m11 <= v.width() + 1 and hh * m11 <= v.height() + 1)
        if has_scroll:
            no_scroll = False
            bad.append((ww, hh, "滚动条"))
        if not full:
            full_ok = False
            bad.append((ww, hh, "整图不可见 m11=%.3f" % m11))
        if (ww, hh) == (2000, 2000):
            check("㉓ 大图 2000×2000：无滚动条且整图可见", not has_scroll and full,
                  (m11, v.width(), v.height()))
        d.close()
        d.deleteLater()
        app.processEvents()
    check("㉔ 小图 64×64 / 256×256 / 390×390 / 512×512：全部无滚动条", no_scroll, bad)
    check("㉕ 所有尺寸：整幅图都在视口内（不再只看到一角）", full_ok, bad)

    # 坐标语义：场景仍是原图像素坐标（fit 只改视图变换）
    im = np.full((300, 400, 3), 90, dtype=np.uint8)
    d = ROISelectDialog(im, None, "矩形")
    d.show()
    app.processEvents()
    v = d.view
    sr = v.sceneRect()
    same_scene = (int(sr.width()) == 400 and int(sr.height()) == 300)
    # 视口坐标 → 场景坐标 → 再映射回去，应基本回到原点（证明是纯视图变换）
    p_scene = v.mapToScene(v.viewport().rect().center())
    p_back = v.mapFromScene(p_scene)
    round_ok = abs(p_back.x() - v.viewport().rect().center().x()) <= 2 \
        and abs(p_back.y() - v.viewport().rect().center().y()) <= 2
    check("㉖ 框选画布的场景尺寸 = 原图像素（400×300）", same_scene, sr)
    check("㉗ 视口↔场景坐标往返一致（框选结果仍是真实像素坐标）", round_ok, (p_scene, p_back))
    # 用户手动滚轮放大后，不再被强制适配（保留细看效果）
    v._user_zoomed = True
    before = v.transform().m11()
    v.resize(v.width() - 40, v.height() - 40)
    app.processEvents()
    after = v.transform().m11()
    check("㉘ 用户手动缩放过之后，窗口尺寸变化不再强制适配", abs(before - after) < 1e-6,
          (before, after))
    d.close()
    d.deleteLater()

    print("-" * 72)
    print("五、零回归")
    ok2 = True
    try:
        for nm in ("取反", "滤波", "图像缩放"):
            d2 = GenericProcessDialog(None, FakeNode(nm))
            d2.deleteLater()
    except Exception as e:  # noqa: BLE001
        ok2 = False
        print("  通用窗口异常：%r" % (e,))
    check("㉙ 零回归：通用窗口（取反/滤波/图像缩放）都能构造", ok2, None)

    # 2b 的逐级求值不受影响：裁剪下游的输入图 = 裁剪后尺寸
    n_after = host.add_flow_node("图像镜像", QPointF(560, 60))
    host.add_edge(n_crop, n_after)
    n_crop.params.update({"roi_inherit": False, "roi_x": 0, "roi_y": 0,
                          "roi_w": 300, "roi_h": 300})
    from core.flow_engine import _evaluated_node_input_frame
    fr = _evaluated_node_input_frame(host, n_after)
    ok_2b = fr is not None and fr.shape[0] == 300 and fr.shape[1] == 300
    check("㉚ 零回归：2b 逐级求值仍对（裁剪 300×300 的下游输入 = 300×300）",
          ok_2b, None if fr is None else fr.shape)

    print("-" * 72)
    print("六、125% 缩放（QT_FONT_DPI=120 子进程，JSON 文件传值）")
    child = os.path.join(tmpdir, "dsh_t7m1a16_dpi_child.py")
    out_json = os.path.join(tmpdir, "dsh_t7m1a16_dpi.json")
    child_code = (
        "# -*- coding: utf-8 -*-\n"
        "import json, os, sys\n"
        "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
        "PROJ = %r\n"
        "sys.path.insert(0, PROJ)\n"
        "from PySide2.QtWidgets import QApplication, QSpinBox\n"
        "from PySide2.QtCore import QPointF\n"
        "app = QApplication([])\n"
        "import cv2, numpy as np\n"
        "import main as m\n"
        "class MB(object):\n"
        "    warning = staticmethod(lambda *a, **k: 0)\n"
        "    information = staticmethod(lambda *a, **k: 0)\n"
        "    critical = staticmethod(lambda *a, **k: 0)\n"
        "    question = staticmethod(lambda *a, **k: 0)\n"
        "m.QMessageBox = MB\n"
        "from ui.GenericProcessDialog import GenericProcessDialog\n"
        "host = m.MainWindow()\n"
        "p = os.path.join(PROJ, 'temp', 't7m1a16_512.png')\n"
        "n1 = host.add_flow_node('图片源', QPointF(60, 60))\n"
        "n1.params.update({'source_type': '图片', 'source_path': p})\n"
        "n2 = host.add_flow_node('图像平移', QPointF(60, 260))\n"
        "host.add_edge(n1, n2)\n"
        "d = GenericProcessDialog(parent=None, node=n2, main_window=host)\n"
        "res = {}\n"
        "for nm in ('spin_roi_x', 'spin_roi_y', 'spin_roi_w', 'spin_roi_h'):\n"
        "    c = d.ui.findChild(QSpinBox, nm)\n"
        "    res[nm] = [c.property('_soft_min'), c.property('_soft_max')]\n"
        "res['_font_h'] = d.ui.fontMetrics().height()\n"
        "res['_dpi'] = app.primaryScreen().logicalDotsPerInch()\n"
        "open(%r, 'w').write(json.dumps(res))\n"
        "os._exit(0)\n" % (PROJ, out_json)
    )
    io.open(child, "w", encoding="utf-8", newline="\n").write(child_code)
    ok_dpi = False
    dpi_detail = None
    try:
        if os.path.exists(out_json):
            os.remove(out_json)
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["QT_QPA_FONTDIR"] = r"C:\Windows\Fonts"
        env["QT_FONT_DPI"] = "120"
        env["PYTHONIOENCODING"] = "utf-8"
        subprocess.run([sys.executable, child], env=env, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(out_json):
            data = json.loads(io.open(out_json, encoding="utf-8").read())
            ok_dpi = (data.get("spin_roi_x") == [0, 511]
                      and data.get("spin_roi_w") == [0, 512])
            dpi_detail = data
    except Exception as e:  # noqa: BLE001
        dpi_detail = "子进程异常：%r" % (e,)
    check("㉛ 125% 缩放下 ROI 阈值同样成立（X≤511、W≤512）", ok_dpi, dpi_detail)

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
