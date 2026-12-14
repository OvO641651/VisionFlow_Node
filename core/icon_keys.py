# -*- coding: utf-8 -*-
"""算子名 → 图标键（**零 Qt**，批次6 目标1-M2a）。

为什么放 core/ 且只放"名字 → 键"的映射：
    · 项目落点规则：**零 Qt 的逻辑进 `core/`**、碰 Qt 的进 `widgets/`（见方案 §八）；
    · 图标**本批不用任何图片素材**（用户 2026.10.17 定"先占位"），画法在
      `widgets/node_visuals.py::draw_icon()`；
    · 将来（M5）换成真图标时，**只改这一张映射表 + 那个画法函数**，节点代码不动。

键名用英文，避免中文键在别的平台/编码下出幺蛾子。
"""

# 19 个已注册业务算子 + M2b 的测试用节点（批次7-M1a 加了 5 个几何变换）
ICON_KEYS = {
    "图片源": "image",
    "视频源": "video",
    "相机源": "camera",
    "输出图像": "save",
    "灰度": "gray",
    "取反": "invert",
    "滤波": "blur",
    "二值化": "threshold",
    "形态学": "morph",
    "边缘提取": "edge",
    # ★ 批次7 目标1-M1a：几何变换 5 个（svg 素材未到位 ⇒ 缺文件时自动灰方块兜底）
    "图像缩放": "zoom",
    "图像旋转": "rotate",
    "图像平移": "translate",
    "图像镜像": "flip",
    "图像裁剪": "crop",
    # ★ 批次7 目标1-M1b：仿射 / 透视（同样先走灰方块兜底）
    "仿射变换": "affine",
    "透视变换": "perspective",
    # ★ 批次7 目标1-M2：多输入节点
    "图像运算": "math",
    # ★ 批次7 目标1-M3：拼接 / 叠加（svg 未到位 ⇒ 缺文件自动灰方块）
    "图像拼接": "stitch",
    "图像叠加": "blend",
    # ★ 批次7 目标1-M4：图像增强（svg 未到位 ⇒ 缺文件自动灰方块）
    "图像增强": "enhance",
    # ★ 批次7 目标1-M5：图像归一化（svg 未到位 ⇒ 缺文件自动灰方块）
    "图像归一化": "normalize",
    "直线识别": "line",
    "圆识别": "circle",
    "人脸识别": "face",
    "颜色提取": "color",
    # ★ 批次7 目标2-M1：颜色空间转换（svg 未到位 ⇒ 缺文件自动灰方块）
    "颜色空间转换": "colorspace",
    # ★ 批次7 目标2-M2：通道合并（svg 未到位 ⇒ 缺文件自动灰方块）
    "通道合并": "channelmerge",
    "通道运算": "channelmath",
    # ★ 批次7 目标3-M1：顶点查找 / 点点测量（svg 未到位 ⇒ 缺文件自动灰方块）
    "顶点查找": "vertexfind",
    "直线查找": "linefind",
    "点线测量": "point2line",
    "圆查找": "circlefind",
    "卡尺工具": "caliper",
    "点圆测量": "point2circle",
    "点点测量": "point2point",
    "警告（测试用）": "warn",
    # 树上的四个分组（分组本身不画在节点上，但留着供将来用）
    "采集": "group_source",
    "图像处理": "group_process",
    "检测识别": "group_detect",
    "颜色处理": "group_color",
    "定位": "group_locate",
    "测量": "group_measure",
    # ★ 批次6 目标2-M2：树里另外两项也给它图标（测试分组 / 「新建项目」占位项）
    "测试": "group_test",
    "新建项目": "add",
}

# 没登记的算子（将来新加的）= 通用方块，保证"永远画得出来"
GENERIC = "generic"


def icon_key_for(name):
    """算子名 → 图标键；没登记的一律返回 GENERIC（画通用方块兜底）。"""
    return ICON_KEYS.get(str(name), GENERIC)
