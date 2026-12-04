# -*- coding: utf-8 -*-
"""第 80 套：批次7 目标1-M1a 第 14 次修改（第 2 轮 · 2a）的判据。

★ 修的问题（用户 2026.12.4 实拍截图报的）：
  「对框选的区域进行缩放后，**原本 ROI 的区域还在**，而且缩小后的部分叠在上面，
    即生成了两幅一样的 ROI 区域，只是大小不一样」

★ 真因：`core/ImageOps.apply_local_roi()` 原实现是「ROI 内不足的部分**保持原图**」
  ⇒ 缩小时小块比 ROI 小 ⇒ 四周还是旧图 ⇒ 两层叠着。
★ 修法：贴回前**先把 ROI 清成背景色**（默认黑）；新增参数「ROI 背景」= 黑 / 保留原图。

★ 判据口径：用 100×100 纯白图，断言**具体像素值**（0=黑 / 255=白），不写"不为空"。
"""
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, PROJ)

import numpy as np  # noqa: E402
import cv2  # noqa: E402

import ops.process.ZoomOps as Z  # noqa: E402
import ops.process.RotateOps as R  # noqa: E402
from core.ImageOps import apply_local_roi  # noqa: E402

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


def white(w=100, h=100):
    return np.full((h, w, 3), 255, dtype=np.uint8)


def px(im, x, y):
    return tuple(int(v) for v in im[y, x][:3])


ROI = (20, 20, 60, 60)      # x, y, w, h —— 60x60 居中
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)


def main():
    img = white()

    # ---------- 一、★ 缩放 0.5 + 背景黑（默认）：ROI 内四周必须是黑 ----------
    out = Z.zoom(img, ROI, {"zoom_scale": 0.5, "zoom_interp": "最近邻"})
    check("① 缩放 0.5（默认背景=黑）：输出尺寸 = 原图 100x100", out.shape[:2] == (100, 100), out.shape[:2])
    corners = [(22, 22), (77, 22), (22, 77), (77, 77)]
    vals = [px(out, x, y) for x, y in corners]
    check("② ★ 缩放 0.5：ROI 内四角都变黑（原来残留旧图的 255）",
          all(v == BLACK for v in vals), vals)
    check("③ 缩放 0.5：ROI 中心仍是白（缩放后的块确实贴上去了）",
          px(out, 50, 50) == WHITE, px(out, 50, 50))
    check("④ ★ ROI 之外的像素一个都没动（(10,10) 仍白）",
          px(out, 10, 10) == WHITE and px(out, 90, 90) == WHITE,
          (px(out, 10, 10), px(out, 90, 90)))

    # ---------- 二、背景 = 保留原图：ROI 内四周仍是旧图（白） ----------
    out2 = Z.zoom(img, ROI, {"zoom_scale": 0.5, "zoom_interp": "最近邻",
                             "roi_background": "保留原图"})
    vals2 = [px(out2, x, y) for x, y in corners]
    check("⑤ ★ 背景=保留原图：ROI 内四角**保持旧图**（255，旧行为可回退）",
          all(v == WHITE for v in vals2), vals2)
    check("⑥ 背景=保留原图：输出尺寸仍是原图 100x100", out2.shape[:2] == (100, 100), out2.shape[:2])

    # ---------- 三、★ 旋转 + 背景黑：四角必须是黑 ----------
    out3 = R.rotate(img, ROI, {"rot_angle": 30, "rot_keep_size": True, "rot_border": "黑"})
    vals3 = [px(out3, x, y) for x, y in corners]
    check("⑦ ★ 旋转 30°（默认背景=黑）：ROI 四角变黑",
          all(v == BLACK for v in vals3), vals3)
    check("⑧ 旋转：输出尺寸 = 原图 100x100", out3.shape[:2] == (100, 100), out3.shape[:2])
    check("⑨ ★ 旋转：ROI 之外不动（(10,10) 仍白）", px(out3, 10, 10) == WHITE, px(out3, 10, 10))
    out3b = R.rotate(img, ROI, {"rot_angle": 30, "rot_keep_size": True, "rot_border": "黑",
                                "roi_background": "保留原图"})
    # ★ 判据修正（写判据时的假设错了，如实记）：`keep_size=True` 时旋转后的块**尺寸 = ROI**，
    #   而且 warpAffine 已经把块内四角填黑了 ⇒ 它本来就覆盖满 ROI ⇒ 「保留原图」档看不出差别。
    #   所以这里不该断言"四角是白"，而应断言「两档结果完全一致」= 清底对旋转无副作用。
    same = (out3.shape == out3b.shape) and bool(np.array_equal(out3, out3b))
    check("⑩ 旋转（keep_size）时「保留原图」与「黑」结果一致（块本身覆盖满 ROI，清底无副作用）",
          same, (px(out3b, 22, 22), px(out3, 22, 22)))

    # ---------- 四、★ apply_local_roi 的 background 参数本体 ----------
    shrink = lambda p: cv2.resize(p, (30, 30), interpolation=cv2.INTER_NEAREST)  # noqa: E731
    a = apply_local_roi(img, ROI, shrink)                      # 默认 black
    b = apply_local_roi(img, ROI, shrink, background="keep")   # 旧行为
    check("⑪ apply_local_roi 默认 background='black' ⇒ ROI 左上变黑",
          px(a, 22, 22) == BLACK, px(a, 22, 22))
    check("⑫ apply_local_roi background='keep' ⇒ ROI 左上保持原图",
          px(b, 22, 22) == WHITE, px(b, 22, 22))
    check("⑬ apply_local_roi 两种背景都不改输出尺寸",
          a.shape == img.shape and b.shape == img.shape, (a.shape, b.shape))

    # ---------- 五、裁出模式不受影响（那块本来就不贴回） ----------
    out4 = Z.zoom(img, ROI, {"zoom_scale": 0.5, "zoom_interp": "最近邻",
                             "zoom_roi_mode": "裁出", "roi_background": "黑"})
    check("⑭ 裁出模式：输出 = 那块 × 系数（60×0.5 = 30×30）",
          out4.shape[:2] == (30, 30), out4.shape[:2])
    check("⑮ 裁出模式：内容是白（源图全白）", px(out4, 15, 15) == WHITE, px(out4, 15, 15))

    # ---------- 六、未启用 ROI（继承=全图）：整图变换，零回归 ----------
    full = (0, 0, 0, 0)      # 引擎对"继承"给的是"整图"，这里用 0 尺寸模拟"未启用"
    out5 = Z.zoom(img, (0, 0, 100, 100), {"zoom_scale": 0.5, "zoom_interp": "最近邻"})
    check("⑯ 未启用 ROI（roi 覆盖整图）：整图缩放 ⇒ 50×50，不受清底影响",
          out5.shape[:2] == (50, 50), out5.shape[:2])
    check("⑰ 未启用 ROI：整块都是白（无黑边残留）",
          px(out5, 25, 25) == WHITE and px(out5, 2, 2) == WHITE,
          (px(out5, 25, 25), px(out5, 2, 2)))

    # ---------- 七、参数存在性（两个算子都要有 roi_background，默认「黑」） ----------
    for spec_name, specs in (("图像缩放", Z.ZOOM_SPECS), ("图像旋转", R.ROTATE_SPECS)):
        entry = None
        for e in specs:
            if e.get("name") == spec_name:
                entry = e
                break
        ps = (entry or {}).get("param_specs") or []
        keys = [row[0] for row in ps]
        bg = None
        for row in ps:
            if row[0] == "roi_background":
                bg = row
        check("⑱ %s：param_specs 里有 roi_background" % spec_name, "roi_background" in keys, keys)
        check("⑲ %s：roi_background 默认 = 黑，选项 = [黑, 保留原图]" % spec_name,
              bg is not None and bg[3].get("default") == "黑"
              and bg[3].get("options") == ["黑", "保留原图"],
              None if bg is None else bg[3])

    # ---------- 八、零回归：其它节点窗口照常 ----------
    try:
        from PySide2.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        from ui.GenericProcessDialog import GenericProcessDialog

        class FakeNode(object):
            def __init__(self, nm):
                self.name = nm
                self.params = {}
                self.input_source = None
                self._undo_uid = 1

        for nm in ("图像缩放", "图像旋转", "图像平移", "图像镜像", "滤波"):
            d = GenericProcessDialog(None, FakeNode(nm))
            d.deleteLater()
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        print("  通用窗口异常：%r" % (e,))
    check("⑳ 零回归：5 个通用窗口都能构造（含两个新改的）", ok, None)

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
