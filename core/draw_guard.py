# -*- coding: utf-8 -*-
"""显示层安全守卫（批次7 目标3-M1 修复，2026.12.12）—— **零 Qt 纯函数**。

为什么需要（真因，用户实测）：
    `draw()` 和 `run()` 共用同一份 results。`run()` 出错时返回的是
    `{"__note__": "…", "__error__": True}`（**没有几何键**），而 draw 里直接
    `info["测量点1X"]` 就会 `KeyError` —— 用户点一下按钮就崩
    （`KeyError: '测量点1X'` 在 `PointToPointOps._draw_point_to_point`）。
    门禁过去只断言 `run()` 的返回值，**从没把错误结果送进 draw**，所以一直是盲区。

本模块只提供三个纯函数，算子侧改一两行即可（不改 run 的返回结构）：
    · `display_ok(display)`          显示图可用吗（None / 没有 shape ⇒ 不画）；
    · `tuple_items(results, n)`      只产出「tuple/list 且长度 = n」的几何元素；
    · `info_dict(results, *required)` 取第一个可用 dict（跳过 `__error__`，且必须含 required 全部键）。

★ 为什么不做成装饰器：装饰器会换掉 `spec.draw` 的函数身份，`dsh_t5g2_api_check` 之类
  按函数对象/名字做的断言容易被误伤；纯函数最稳、也最好写判据。
"""


def display_ok(display):
    """显示图能不能画（None / 空对象 ⇒ False）。"""
    return display is not None and hasattr(display, "shape")


def tuple_items(results, size):
    """只产出「tuple/list 且长度 = size」的元素（dict / 数字 / 字符串一律跳过）。

    ★ 老的直线/圆/人脸 draw 直接 `len(item)` —— 传进来一个 dict 时 `len(dict)` 是键数，
      可能正好等于 4/3，于是会把 `{"a":1,...}` 当成坐标元组去拆 ⇒ 抛异常。
    """
    out = []
    if not isinstance(results, (list, tuple)):
        return out
    for item in results:
        if isinstance(item, (list, tuple)) and len(item) == size:
            out.append(item)
    return out


def info_dict(results, *required):
    """取第一个「能画」的结果 dict。

    跳过：非 dict、带 `__error__` 的（错误结果不是数据）、缺 required 任一键的。
    找不到 ⇒ None（调用方直接 return，什么都不画）。
    """
    if not isinstance(results, (list, tuple)):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        if item.get("__error__"):
            continue
        if all(key in item for key in required):
            return item
    return None
