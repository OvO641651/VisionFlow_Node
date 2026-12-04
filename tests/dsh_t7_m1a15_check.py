# -*- coding: utf-8 -*-
"""第 81 套：批次7 目标1-M1a 第 15 次修改（第 2 轮 · 2b）的判据。

★ 用户报的问题（原话）：
  「对于缩放也会出现上述黄框坐标错误的问题，**缩放后由于图像变小，但是框选的黄框坐标不变**，
    所以会导致原本想要截取的区域变成的其他区域。这个问题和裁剪节点的问题差不多，
    都是**图像尺寸发生改变导致的 ROI 区域与预想的不符合**」

★ 真因：`_node_input_frame()` 沿绑定**追到起点就停**（老假设：「处理类不改图像尺寸」）。
  批次7 的裁剪 / 缩放 / 旋转（不保持尺寸）**会改图像尺寸** ⇒ 老假设已不成立
  ⇒ 下游节点的预览图 / ROI 默认宽高仍按"原图"算 ⇒ 框的位置与实际作用区域对不上。

★ 修法：新增**模块级** `_evaluated_node_input_frame()` / `_evaluated_node_output_frame()`
  —— 把中间每个 `KIND_PROCESS` 节点**真的跑一遍**（只算不显示）：
      · `KIND_SINK`   不跑（**不写文件**）
      · `KIND_DETECT` 不跑（**不做检测、不绘制**）
      · 活源**不推进帧游标**
  ★ **老的 `_node_input_frame()` 一个字未改** —— 单步执行靠它实现"只跑本节点"的语义，
    改它会让单步偷偷跑上游（严重回归）。参数窗口改用 `_node_preview_frame()`（见 LineParamsDialog）。

★ 判据口径：用真图建流程，断言**具体宽高数字**（不是"不为空"）；缓存用 spy 计数证明。
"""
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, PROJ)

from PySide2.QtWidgets import QApplication, QMessageBox  # noqa: E402
from PySide2.QtCore import QPointF  # noqa: E402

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


class FakeMB(object):
    """无头下 QMessageBox 会崩（0xC0000005）⇒ 一律替换成假的。"""

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: QMessageBox.Ok


def _shape(frame):
    return None if frame is None else (frame.shape[1], frame.shape[0])


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    import main as m  # noqa: E402
    from core.flow_engine import (  # noqa: E402
        _evaluated_node_input_frame, _evaluated_node_output_frame, clear_node_frame_cache)
    from core.NodeRegistry import NODE_SPECS  # noqa: E402

    # ★ 无头下挡弹窗（LPD / GPD 两个模块都要打）
    m.QMessageBox = FakeMB
    import ui.LineParamsDialog as LPD  # noqa: E402
    import ui.GenericProcessDialog as GPD  # noqa: E402
    LPD.QMessageBox = FakeMB
    GPD.QMessageBox = FakeMB

    host = m.MainWindow()

    IMG = os.path.join(PROJ, "image", "lena.png")
    src = host.add_flow_node("图片源", QPointF(80, 80))
    src.params["source_type"] = "图片"
    src.params["source_path"] = IMG
    frame0, _r = NODE_SPECS["图片源"].run(host.detector, None, (0, 0, 0, 0), src.params)
    host.current_static_image = frame0
    W0, H0 = frame0.shape[1], frame0.shape[0]

    # ---- 链 A：图片源 → 图像裁剪(300×300) → 图像镜像 ----
    crop = host.add_flow_node("图像裁剪", QPointF(80, 200))
    flip = host.add_flow_node("图像镜像", QPointF(80, 320))
    host.add_edge(src, crop)
    host.add_edge(crop, flip)
    crop.params["roi_inherit"] = False
    crop.params["roi_shape"] = "矩形"
    crop.params["roi_x"], crop.params["roi_y"] = 0, 0
    crop.params["roi_w"], crop.params["roi_h"] = 300, 300

    # ---- 链 B：图片源 → 图像缩放(0.5) → 图像平移 ----
    zoom = host.add_flow_node("图像缩放", QPointF(300, 200))
    move = host.add_flow_node("图像平移", QPointF(300, 320))
    host.add_edge(src, zoom)
    host.add_edge(zoom, move)
    zoom.params["zoom_scale"] = 0.5

    clear_node_frame_cache(host)

    # ===== 一、输入图正确（逐级求值）=====
    f_crop_in = _evaluated_node_input_frame(host, crop)
    f_crop_out = _evaluated_node_output_frame(host, crop)
    f_flip_in = _evaluated_node_input_frame(host, flip)
    check("① 裁剪的输入图 = 原图尺寸", _shape(f_crop_in) == (W0, H0), _shape(f_crop_in))
    check("② 裁剪的输出图 = 裁剪框尺寸（300×300）", _shape(f_crop_out) == (300, 300),
          _shape(f_crop_out))
    check("③ ★ 镜像（裁剪下游）的输入图 = 300×300（改前是原图尺寸）",
          _shape(f_flip_in) == (300, 300), _shape(f_flip_in))

    f_zoom_out = _evaluated_node_output_frame(host, zoom)
    f_move_in = _evaluated_node_input_frame(host, move)
    check("④ 缩放(0.5) 的输出图 = 原图一半",
          _shape(f_zoom_out) == (int(W0 * 0.5), int(H0 * 0.5)), _shape(f_zoom_out))
    check("⑤ ★ 平移（缩放下游）的输入图 = 缩放后的尺寸", _shape(f_move_in) == _shape(f_zoom_out),
          (_shape(f_move_in), _shape(f_zoom_out)))

    # 多级链：图片源 → 裁剪(300) → 缩放(0.5) → 镜像
    zoom2 = host.add_flow_node("图像缩放", QPointF(80, 440))
    flip2 = host.add_flow_node("图像镜像", QPointF(80, 560))
    host.add_edge(crop, zoom2)
    host.add_edge(zoom2, flip2)
    zoom2.params["zoom_scale"] = 0.5
    clear_node_frame_cache(host)
    check("⑥ 多级链（裁剪300 → 缩放0.5 → 镜像）输入图 = 150×150",
          _shape(_evaluated_node_input_frame(host, flip2)) == (150, 150),
          _shape(_evaluated_node_input_frame(host, flip2)))

    # 全局图像源 ⇒ 原图（不受上游处理影响）
    flip2.input_source = "__global__"
    from core.NodeRegistry import SOURCE_KEY  # noqa: E402
    flip2.input_source = SOURCE_KEY
    clear_node_frame_cache(host)
    check("⑦ 图像源绑「全局图像源」⇒ 输入图 = 主窗口当前图（原图，不跑上游）",
          _shape(_evaluated_node_input_frame(host, flip2)) == (W0, H0),
          _shape(_evaluated_node_input_frame(host, flip2)))

    # 起点节点自己
    f_src_in = _evaluated_node_input_frame(host, src)
    check("⑧ 起点节点（图片源）的输入图 = 它自己要来的那张图",
          _shape(f_src_in) == (W0, H0), _shape(f_src_in))

    # ===== 二、★ 严格无副作用 =====
    outdir = os.path.join(PROJ, "image")
    before_files = set(os.listdir(outdir)) if os.path.isdir(outdir) else set()

    advanced = {"n": 0}
    orig_advance = getattr(host, "_advance_video_cursor", None)

    def _spy_advance(*a, **k):
        advanced["n"] += 1
        if orig_advance is not None:
            return orig_advance(*a, **k)
        return None

    host._advance_video_cursor = _spy_advance
    clear_node_frame_cache(host)
    for _ in range(3):
        _evaluated_node_input_frame(host, flip)
        _evaluated_node_input_frame(host, move)
    after_files = set(os.listdir(outdir)) if os.path.isdir(outdir) else set()
    check("⑨ ★ 求值不写文件（image/ 目录文件集合不变）", before_files == after_files,
          (len(before_files), len(after_files)))
    check("⑩ ★ 求值不推进视频帧游标（_advance_video_cursor 调用 0 次）", advanced["n"] == 0,
          advanced)
    host._advance_video_cursor = orig_advance

    # detect / sink 不跑：spy 掉它们的 run，调用次数必须 0
    face = host.add_flow_node("人脸识别", QPointF(560, 200))
    host.add_edge(src, face)
    calls = {"detect": 0, "sink": 0}
    spec_face = NODE_SPECS["人脸识别"]
    orig_face_run = spec_face.run

    def _spy_face(*a, **k):
        calls["detect"] += 1
        return orig_face_run(*a, **k)

    spec_face.run = _spy_face
    out_node = host.add_flow_node("输出图像", QPointF(560, 320))
    host.add_edge(face, out_node)
    spec_out = NODE_SPECS["输出图像"]
    orig_out_run = spec_out.run

    def _spy_out(*a, **k):
        calls["sink"] += 1
        return orig_out_run(*a, **k)

    spec_out.run = _spy_out
    clear_node_frame_cache(host)
    _evaluated_node_input_frame(host, out_node)
    _evaluated_node_input_frame(host, face)
    spec_face.run = orig_face_run
    spec_out.run = orig_out_run
    check("⑪ ★ detect 类不跑（人脸 run 调用 0 次）", calls["detect"] == 0, calls)
    check("⑫ ★ sink 类不跑（输出图像 run 调用 0 次，不写文件）", calls["sink"] == 0, calls)

    # ===== 三、回退（不崩）=====
    clear_node_frame_cache(host)
    solo = host.add_flow_node("图像平移", QPointF(760, 200))   # 没有任何上游
    host.current_static_image = None
    solo_ok, solo_ret = True, "?"
    try:
        solo_ret = _evaluated_node_input_frame(host, solo)
    except Exception as e:  # noqa: BLE001
        solo_ok = False
        print("  无上游求值异常：%r" % (e,))
    check("⑬ 无上游 + 没有当前图 ⇒ 不抛异常（回退到页面上图片源那张，拿不到才是 None）",
          solo_ok and (solo_ret is None or _shape(solo_ret) == (W0, H0)),
          (_shape(solo_ret) if solo_ok else "EXC"))
    host.current_static_image = frame0
    check("⑭ 无上游 + 有当前图 ⇒ 用当前图（不崩）",
          _shape(_evaluated_node_input_frame(host, solo)) == (W0, H0),
          _shape(_evaluated_node_input_frame(host, solo)))

    # ===== 四、缓存（spy 计数）=====
    spec_crop = NODE_SPECS["图像裁剪"]
    orig_crop_run = spec_crop.run
    crop_calls = {"n": 0}

    def _spy_crop(*a, **k):
        crop_calls["n"] += 1
        return orig_crop_run(*a, **k)

    spec_crop.run = _spy_crop
    clear_node_frame_cache(host)
    _evaluated_node_output_frame(host, crop)
    first = crop_calls["n"]
    _evaluated_node_output_frame(host, crop)
    second = crop_calls["n"]
    check("⑮ ★ 缓存生效：连续两次求值，第二次不再跑算子", first == 1 and second == 1,
          (first, second))
    clear_node_frame_cache(host)
    _evaluated_node_output_frame(host, crop)
    check("⑯ 清缓存后会重新求值（结果仍正确）",
          crop_calls["n"] == 2 and _shape(_evaluated_node_output_frame(host, crop)) == (300, 300),
          crop_calls)
    spec_crop.run = orig_crop_run

    # ===== 五、★ 不破坏既有用途 =====
    check("⑰ ★ 老 `_node_input_frame()` 行为未变（仍追到起点 = 原图尺寸，单步语义保住）",
          _shape(host._node_input_frame(flip)) == (W0, H0), _shape(host._node_input_frame(flip)))

    from ui.LineParamsDialog import _node_preview_frame  # noqa: E402
    clear_node_frame_cache(host)
    check("⑱ ★ 参数窗口用的 `_node_preview_frame()` = 逐级求值结果（300×300）",
          _shape(_node_preview_frame(host, flip)) == (300, 300),
          _shape(_node_preview_frame(host, flip)))
    check("⑲ 预览图对起点节点也能拿到（= 原图）",
          _shape(_node_preview_frame(host, src)) == (W0, H0),
          _shape(_node_preview_frame(host, src)))

    # 窗口层：裁剪下游节点开窗不报错，且 ROI 默认宽高 = 300
    ok, got_wh = True, None
    try:
        dlg = LPD.LineParamsDialog(host.main_window, node=flip, main_window=host)
        got_wh = (dlg.spin_roi_w.value(), dlg.spin_roi_h.value())
        dlg.deleteLater()
    except Exception as e:  # noqa: BLE001
        ok = False
        print("  裁剪下游窗口异常：%r" % (e,))
    check("⑳ ★ 裁剪下游节点开窗不报错，且 ROI 默认宽高 = 输入图尺寸（300×300）",
          ok and got_wh == (300, 300), got_wh)

    # ===== 六、跨文件一致性 =====
    check("㉑ 两个求值函数是**模块级函数**、不是 MainWindow 的方法"
          "（否则 dsh_t5g2_api_check 会判「新增方法」）",
          callable(_evaluated_node_input_frame)
          and callable(_evaluated_node_output_frame)
          and not hasattr(m.MainWindow, "_evaluated_node_input_frame")
          and not hasattr(m.MainWindow, "_evaluated_node_output_frame"),
          (hasattr(m.MainWindow, "_evaluated_node_input_frame"),
           hasattr(m.MainWindow, "_evaluated_node_output_frame")))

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
