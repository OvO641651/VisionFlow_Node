# -*- coding: utf-8 -*-
"""新建节点的**默认参数物化**（批次7 目标3-M2，2026.12.13）。

为什么要它（用户实测问题）：
    新建「直线查找」时 `node.params` 是**空 dict**，运行 / 编辑层各自用"缺省值"解释
    （编辑层还会把空参数判成"矩形"，画成顶点查找的样子）⇒ 卡尺形态不对、拖了也不生效、
    检测线还跑到别处。这里在**建节点那一刻**把与图尺寸相关的默认值写进 params，
    运行与编辑层从此读同一套键。

只对声明了 `ui["new_defaults"] = "line_find"` 的节点生效（目前只有「直线查找」）；
老工程/其它节点一行不动（已存参数的节点直接跳过）。
"""
from core.NodeRegistry import get_spec


def _image_size(host):
    img = getattr(host, "current_static_image", None)
    try:
        if img is not None:
            return int(img.shape[1]), int(img.shape[0])
    except Exception:
        pass
    return 640, 480


def apply_new_node_defaults(host, node):
    """按节点能力声明写默认参数（幂等：params 里已有该前缀的键就跳过）。

    ★ 2026.12.14 用户要求：`lf_*` 默认值以**参数表（spec）为唯一真源**（读 param_specs 的 default），
      不再硬编码数量/高度/宽度；基准线按当前图尺寸给一条可见的中部水平线。
    """
    if node is None:
        return
    spec = get_spec(getattr(node, "name", ""))
    ui = getattr(spec, "ui", None) or {}
    kind = str(ui.get("new_defaults") or "")
    prefix = {"line_find": "lf_", "circle_find": "cf_"}.get(kind)
    if not prefix:
        return
    params = getattr(node, "params", None)
    if params is None:
        return
    if any(str(k).startswith(prefix) for k in params):
        return                       # 老工程 / 已存值：不动
    for entry in (getattr(spec, "param_specs", None) or []):
        try:
            key, options = entry[0], entry[3]
        except Exception:
            continue
        if isinstance(options, dict) and "default" in options:
            params.setdefault(key, options["default"])
    # ★ 用户 2026.12.14：基准线**不再写死坐标** —— 保持 -1（自动），
    #   由编辑器 / 算法按**当前图**统一算「y=50%、x=0→图宽/2（左半）」，
    #   这样"无图时创建 / 换图"都不会再出现越界或跑到图外的管线。
    params.setdefault("lf_shape", "矩形+基准线")
