# -*- coding: utf-8 -*-
"""批次6 目标6-P1「活源资源联动」判据（第 63 套）。

用户报的现象（2026.10.27）：
  · 撤销相机源后**相机还开着**、画布留一帧、点删除也关不掉；
  · 视频源撤销→重做后路径消失、画面残留。

本批（P1）只验"资源联动"四件事：
  P1-a 活源节点被真正移除（删除 / 撤销删除）⇒ 停播 + 释放 + 清画布
  P1-b 先查再用：本页还有别的活源 ⇒ 只停播、**不释放**
  P1-c 图库删除按钮在"无选中 / 选中不是活源"时也能收尾活源
  P1-d 重做重建活源 ⇒ **不自动播** + 一行日志提示
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

QT = os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide2 import QtWidgets                      # noqa: E402
from PySide2.QtCore import QPointF                 # noqa: E402

import main as m                                   # noqa: E402
from services import live_source_service as LSS     # noqa: E402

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


def cap_open(w):
    cap = getattr(w, "cap", None)
    return cap is not None and cap.isOpened()


def log_text(w):
    """执行日志里所有可见文本（用来断言'有一行提示'）"""
    table = w.main_window.findChild(QtWidgets.QTableWidget, "execution_log")
    if table is None:
        return ""
    items = []
    for r in range(table.rowCount()):
        for c in range(table.columnCount()):
            it = table.item(r, c)
            if it is not None and it.text():
                items.append(it.text())
    return "\n".join(items)


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    w = m.MainWindow()
    w.main_window.show()
    app.processEvents()

    # 用一个假的 cap 模拟"相机开着"更安全？—— 真开会占用真实设备，但本机之前都这么测
    # ------------------------------------------------------------------ ① 删唯一活源
    n1 = w.add_flow_node("相机源", QPointF(100, 100))
    w._open_camera_device(0, quiet=True)
    check("前置：相机确实开着", cap_open(w), getattr(w, "cap", None))
    w.delete_flow_node(n1)
    app.processEvents()
    check("① 删除唯一活源 ⇒ 相机已释放（cap 不再打开）", not cap_open(w), getattr(w, "cap", None))
    check("①b 删除唯一活源 ⇒ 不在播放", not getattr(w, "_camera_playing", False)
          and not getattr(w, "_video_playing", False))

    # ------------------------------------------------------------------ ② 撤销删除（重建）
    n2 = w.add_flow_node("相机源", QPointF(120, 120))
    w._open_camera_device(0, quiet=True)
    w.delete_flow_node(n2)
    app.processEvents()
    after_delete = cap_open(w)
    w.undo()
    app.processEvents()
    check("② 删除活源后相机是关的（为下一步做基线）", not after_delete)
    check("②b 撤销删除（重建活源）⇒ 相机**不会**被自动打开", not cap_open(w))
    check("②c 撤销删除 ⇒ 节点回来了", any(getattr(n, "name", "") == "相机源" for n in w.flow_nodes),
          [getattr(n, "name", "") for n in w.flow_nodes])

    # ------------------------------------------------------------------ ③ 先查再用
    for n in list(w.flow_nodes):
        w.delete_flow_node(n)
    app.processEvents()
    a = w.add_flow_node("相机源", QPointF(140, 140))
    b = w.add_flow_node("相机源", QPointF(340, 140))
    w._open_camera_device(0, quiet=True)
    check("前置：两个活源 + 相机开着", cap_open(w) and len(w.flow_nodes) >= 2, len(w.flow_nodes))
    w.delete_flow_node(a)
    app.processEvents()
    check("③ ★ 先查再用：本页还有别的活源 ⇒ 相机**仍然开着**", cap_open(w), getattr(w, "cap", None))
    check("③b 但仍要停播", not getattr(w, "_camera_playing", False))
    w.delete_flow_node(b)
    app.processEvents()
    check("③c 删掉最后一个活源 ⇒ 相机才释放", not cap_open(w), getattr(w, "cap", None))

    # ------------------------------------------------------------------ ④ 图库删除按钮
    btn = w.main_window.findChild(QtWidgets.QToolButton, "gallery_delete_button")
    check("④ 图库删除按钮存在且在'无选中'时仍可点（不再被禁用）",
          btn is not None and btn.isEnabled(), None if btn is None else btn.isEnabled())
    n4 = w.add_flow_node("相机源", QPointF(160, 160))
    w._open_camera_device(0, quiet=True)
    check("前置：相机再次打开", cap_open(w))
    if btn is not None:
        btn.click()
        app.processEvents()
    check("④b ★ 无选中时点删除按钮 ⇒ 活源被收尾（相机释放）", not cap_open(w), getattr(w, "cap", None))

    # ------------------------------------------------------------------ ⑤ 重建后不自动播 + 日志提示
    for n in list(w.flow_nodes):
        w.delete_flow_node(n)
    app.processEvents()
    n5 = w.add_flow_node("视频源", QPointF(180, 180))
    n5.params["video_path"] = "dummy.mp4"
    w.delete_flow_node(n5)
    app.processEvents()
    before = log_text(w)
    w.undo()
    app.processEvents()
    check("⑤ 重建视频源 ⇒ 节点回来了", any(getattr(n, "name", "") == "视频源" for n in w.flow_nodes),
          [getattr(n, "name", "") for n in w.flow_nodes])
    check("⑤b ★ 重建活源 ⇒ 不自动播（未运行）",
          not getattr(w, "_camera_playing", False) and not getattr(w, "_video_playing", False))
    after = log_text(w)
    check("⑤c ★ 重建后有日志提示'未自动播放'", "未自动播放" in after and after != before,
          after[-80:] if after else "")

    # ------------------------------------------------------------------ ⑥ 工具函数自检
    check("⑥ is_live_source 认相机源/视频源、不认其它",
          LSS.is_live_source(type("N", (), {"name": "相机源"})())
          and LSS.is_live_source(type("N", (), {"name": "视频源"})())
          and not LSS.is_live_source(type("N", (), {"name": "灰度"})()))

    # ================================================================== P2 组
    # 批次6 目标6-P2：撤销 / 重做后 **input_source** 与 **节点状态** 要还原
    # 起因：探针实测 `capture_node` 原本只存 (名字, 坐标, params)
    #       ⇒ 撤销后 `input_source` 整个丢、节点状态被重置成 idle。
    def _find_by_uid(w, uid):
        for n in w.flow_nodes:
            if getattr(n, "_undo_uid", None) == uid:
                return n
        return None

    # ⑦ input_source（字符串）撤销后还原
    n7 = w.add_flow_node("灰度", QPointF(200, 400))
    n7.params["mode"] = "bgr2gray"
    n7.input_source = "global"
    uid7 = n7._undo_uid
    w.delete_flow_node(n7)
    app.processEvents()
    w.undo()
    app.processEvents()
    a7 = _find_by_uid(w, uid7)
    check("⑦ 撤销后 input_source（字符串 global）已还原",
          a7 is not None and getattr(a7, "input_source", None) == "global",
          None if a7 is None else getattr(a7, "input_source", "<无属性>"))

    # ⑧ input_source（绑到另一个节点）撤销后仍指向**活着的那个节点**
    src8 = w.add_flow_node("图片源", QPointF(200, 500))
    n8 = w.add_flow_node("取反", QPointF(200, 620))
    n8.input_source = src8
    uid8 = n8._undo_uid
    w.delete_flow_node(n8)
    app.processEvents()
    w.undo()
    app.processEvents()
    a8 = _find_by_uid(w, uid8)
    b8 = None if a8 is None else getattr(a8, "input_source", None)
    check("⑧ 撤销后 input_source（绑到另一节点）解析回活对象（不是僵尸）",
          b8 is src8 and getattr(b8, "name", None) == "图片源",
          (type(b8).__name__, getattr(b8, "name", None)))

    # ⑨ 状态还原：normal（绿）⇒ 撤销后仍 normal
    n9 = w.add_flow_node("二值化", QPointF(400, 400))
    n9.params["thresh"] = 128
    n9.set_state("normal")
    uid9 = n9._undo_uid
    w.delete_flow_node(n9)
    app.processEvents()
    w.undo()
    app.processEvents()
    a9 = _find_by_uid(w, uid9)
    check("⑨ ★ 状态还原：撤销前 normal ⇒ 撤销后仍 normal（不冒充 idle）",
          a9 is not None and a9.state() == "normal",
          None if a9 is None else a9.state())

    # ⑩ 状态还原：idle（灰）⇒ 撤销后仍 idle（不许变成"刚跑过"）
    n10 = w.add_flow_node("边缘提取", QPointF(400, 520))
    n10.set_state("idle")
    uid10 = n10._undo_uid
    w.delete_flow_node(n10)
    app.processEvents()
    w.undo()
    app.processEvents()
    a10 = _find_by_uid(w, uid10)
    check("⑩ ★ 状态还原：撤销前 idle ⇒ 撤销后仍 idle",
          a10 is not None and a10.state() == "idle",
          None if a10 is None else a10.state())

    # ⑪ 状态还原：error（红）⇒ 撤销后仍 error
    n11 = w.add_flow_node("形态学", QPointF(400, 640))
    n11.set_state("error")
    uid11 = n11._undo_uid
    w.delete_flow_node(n11)
    app.processEvents()
    w.undo()
    app.processEvents()
    a11 = _find_by_uid(w, uid11)
    check("⑪ 状态还原：撤销前 error ⇒ 撤销后仍 error",
          a11 is not None and a11.state() == "error",
          None if a11 is None else a11.state())

    # ⑫ params 与状态「双还原」同时成立（视频源：路径 + 绿态）
    n12 = w.add_flow_node("视频源", QPointF(600, 400))
    n12.params["video_path"] = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "image", "lena.png")
    n12.input_source = "global"
    n12.set_state("normal")
    uid12 = n12._undo_uid
    p12 = dict(n12.params)
    w.delete_flow_node(n12)
    app.processEvents()
    w.undo()
    app.processEvents()
    a12 = _find_by_uid(w, uid12)
    check("⑫ 视频源：撤销后 params（含 video_path）+ input_source + normal 三样同时还原",
          a12 is not None and dict(a12.params) == p12
          and getattr(a12, "input_source", None) == "global"
          and a12.state() == "normal",
          None if a12 is None else (dict(a12.params), getattr(a12, "input_source", None), a12.state()))

    # ---------------- ⑬~⑯ 批次6 目标6-P3（6.1.3）：帧号越界与如实提示 ----------------
    _VIDEO = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "image", "cup.mp4")
    if os.path.isfile(_VIDEO):
        from ops.source import VideoSourceOps as _VSO
        # ★ 前面的用例可能已经关掉了缓存里的 VideoCapture ⇒ 先清缓存，让这里能真读到帧数
        try:
            for _hit in list(_VSO._VIDEO_CACHE.values()):
                try:
                    _hit["cap"].release()
                except Exception:
                    pass
            _VSO._VIDEO_CACHE.clear()
        except Exception:
            pass
        _count, _fps = _VSO.video_info(_VIDEO)
        check("前置：cup.mp4 能读出总帧数（> 0）", int(_count or 0) > 0, _count)

        # ★ 测试里可能已经有好几个视频源节点 ⇒ 复用 `_video_source_node()` 返回的那个，
        #   否则改的是"自己新建的节点"，而引擎取的是另一个 ⇒ 断言会假失败。
        v13 = w._video_source_node()
        if v13 is None:
            v13 = w.add_flow_node("视频源", QPointF(700, 700))
        v13.params["video_path"] = _VIDEO
        v13.params["loop"] = False

        # ⑬ 播放到末尾（未勾循环）⇒ 停播时帧号夹回最后一帧（不越界）
        v13.params["frame_index"] = int(_count)
        w._video_playing = True
        w._video_tick(v13, "step")
        _fi13 = int(v13.params.get("frame_index") or 0)
        check("⑬ 播放到末尾停播后 frame_index 不越界（<= 总帧数-1）",
              _fi13 <= int(_count) - 1 and not w._video_playing,
              (_fi13, _count, w._video_playing))

        # ⑭ 上述状态能取到源帧（不再"请先导入图片/视频"）
        _fr14, _msg14, _ = w._flow_source_frame()
        check("⑭ 停播于最后一帧时仍能取到源帧（不再弹'请先导入图片/视频'）",
              _fr14 is not None and "请先导入图片" not in (_msg14 or ""),
              ("None" if _fr14 is None else "有帧", (_msg14 or "")[:30]))

        # ⑮ 人为越界 ⇒ 诊断函数给出"具体原因"，不再误报"请先导入图片/视频"
        #    ★ 直接断言诊断函数本身：页里可能还有别的图像源节点能出图，
        #      `_flow_source_frame()` 会先被它们满足，根本走不到诊断分支。
        v13.params["frame_index"] = int(_count)
        from core import flow_engine as _FE
        _msg15 = _FE._source_node_failure_detail(w)
        check("⑮ 帧号越界时诊断提示含'超出范围'且不含'请先导入图片/视频'",
              "超出范围" in (_msg15 or "") and "请先导入图片" not in (_msg15 or ""),
              (_msg15 or "")[:60])

        # ⑯ 视频参数缓存：路径为空时清缓存（防"有路径却说不载"）
        w._video_params_path = "旧路径占位.mp4"
        v13.params["video_path"] = ""
        w._maybe_load_video_params()
        check("⑯ 视频参数路径为空时清掉 _video_params_path（不挡住后续重载）",
              getattr(w, "_video_params_path", "x") is None,
              getattr(w, "_video_params_path", None))
        # 复原
        v13.params["video_path"] = _VIDEO
        v13.params["frame_index"] = 0
        w._maybe_load_video_params()
    else:
        check("前置：image/cup.mp4 存在", False, _VIDEO)

    # ---------------- 退出前清理（防 0xC0000409） ----------------
    try:
        w._release_camera_device()
    except Exception:
        pass
    ui = getattr(w, "main_window", None)
    if ui is not None:
        try:
            ui.deleteLater()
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
