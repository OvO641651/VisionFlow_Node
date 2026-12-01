# -*- coding: utf-8 -*-
"""活源（相机源 / 视频源）的资源联动 —— 批次6 目标6-P1。

用户报的三个现象里，与"活源资源"相关的两条：
  · 撤销相机源后**相机还开着**、画布留一帧、点删除也关不掉；
  · 视频源撤销→重做后**画面残留**、且重做后不该自动播放。

三条约定（用户 2026.11.30 拍板）：
  1. **先查再用**：只用"当前页还有没有别的活源节点"来决定要不要真的释放设备；
     有别的活源 ⇒ **只停播不释放**（否则会把别人的相机也关了）。
  2. **收尾一次做完**：停播 + 释放（按 1 的判定）+ 清画布，由同一个函数负责。
  3. **重做重建活源不自动播**（保持未运行灰态），并补一行日志告诉用户"需点执行才播放"。

★ 本模块刻意做成**模块级函数**（不挂到 MainWindow 上）—— 避免改动
  `tests\dsh_t5g2_api_check.py` 的方法白名单。
"""
from __future__ import annotations

from core.NodeRegistry import get_spec

#: 算作"活源"的节点名（会占用相机 / 视频播放这类长生命周期资源）
LIVE_SOURCE_NAMES = ("相机源", "视频源")

#: 重建活源节点后的日志提示（用户拍板：要提示）
RESTORE_HINT = "已重建「{0}」节点（未自动播放）——需要时点执行按钮开始"


def is_live_source(node):
    """这个节点是不是活源（相机源 / 视频源）。"""
    if node is None:
        return False
    name = getattr(node, "name", "")
    return name in LIVE_SOURCE_NAMES


def _node_of(host):
    """当前页的节点列表（`flow_nodes` 就是"当前页"的节点集合）。"""
    return list(getattr(host, "flow_nodes", None) or [])


def other_live_source_present(host, exclude=None):
    """当前页是否**还有别的**活源节点在用（★ "先查再用"的"查"）。

    :param exclude: 刚被移除的那个节点 / 或它的 uid；传节点对象或 None
    """
    exclude_uid = None
    if exclude is not None:
        exclude_uid = getattr(exclude, "_undo_uid", None) if not isinstance(exclude, int) else exclude
    for node in _node_of(host):
        if not is_live_source(node):
            continue
        if exclude is node:
            continue
        if exclude_uid is not None and getattr(node, "_undo_uid", None) == exclude_uid:
            continue
        return True
    return False


def _clear_canvas(host):
    """把画布上的画面清空（复用既有入口，不新造）"""
    host.current_static_image = None
    host.current_image_key = None
    try:
        host._canvas_shows_live = False
    except Exception:
        pass
    view = getattr(host, "image_view", None)
    if view is not None:
        try:
            view.set_image(None)
        except Exception:
            pass


def stop_playback(host, reason="活源节点已移除"):
    """只停播（不动设备）：视频定时器 + 相机播放标志 + 帧游标"""
    try:
        if getattr(host, "_video_playing", False) or getattr(host, "_camera_playing", False):
            host._stop_video_playback(reason)
    except Exception:
        # 停播失败不能影响删除流程，但要留痕
        import traceback
        traceback.print_exc()
    for attr in ("_camera_playing", "_video_playing", "_video_tick_running"):
        try:
            setattr(host, attr, False)
        except Exception:
            pass


def release_device(host, reason="活源节点已移除"):
    """真释放相机设备（★ 只在确认没有别的活源时调用）"""
    cap = getattr(host, "cap", None)
    if cap is None:
        return False
    try:
        host._release_camera_device()
        host._append_log_hint(reason)
        return True
    except Exception:
        import traceback
        traceback.print_exc()
        return False


def on_node_removed(host, node, reason="活源节点已移除"):
    """★ P1-a / P1-b：活源节点被**真正移除**（删除 或 撤销删除）后的统一收尾。

    顺序：先停播（一定要做）→ 再判"还有没有别的活源" → 没有才释放 → 清画布。
    """
    if not is_live_source(node):
        return False
    stop_playback(host, reason)
    if not other_live_source_present(host, exclude=node):
        release_device(host, "已关闭相机（该页已没有其它活源）")
    _clear_canvas(host)
    return True


def on_node_restored(host, node):
    """★ P1-d：重做重建活源节点后 —— 不自动播 + 一行日志提示。"""
    if not is_live_source(node):
        return False
    stop_playback(host, "重建活源节点（不自动播放）")
    _clear_canvas(host)
    try:
        host._append_log_hint(RESTORE_HINT.format(getattr(node, "name", "节点")))
    except Exception:
        import traceback
        traceback.print_exc()
    return True
