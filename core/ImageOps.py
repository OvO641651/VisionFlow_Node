# -*- coding: utf-8 -*-
"""
图像处理的**公共零件**（处理类算子共用的"通用外壳"）。

2026.10.14（批次5 目标1）：原先它是处理类大类文件 `ops/process/ProcessOps.py` 里
`class ProcessOps` 的三个静态方法；"一个节点一个文件"之后被 6 个处理类节点 +
颜色提取（`ops/color/ColorExtractOps.py`）共用，所以提到 `core/` 当公共零件
（与 `ParamRules.py` / `ImageIO.py` 同类 —— 都是"零 GUI 依赖的纯逻辑"）。

三条硬规矩（沿用原来的注释，处理类算子都守）：
    1、**绝不就地改传进来的 img** —— 先 copy 一份再改。就地改会污染数据层，
       下游节点就会"看见"上游处理过的像素（历史上被绿线污染坑过一次）；
    2、输出必须是 **3 通道 BGR**：下游 cv2.line / cv2.circle / HoughCircles 都要求 3 通道，
       单通道图会把后面的算子弄崩，所以 `apply_to_roi()` 统一兜一层 `to_bgr()`；
    3、只处理 **ROI 那一块**，ROI 以外保持原样（"所见即所算"）。
"""
import cv2


def to_bgr(img):
    """保证是 3 通道 BGR（处理类算子的输出必须是 3 通道）"""
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    return img


def apply_to_roi(img, roi, func):
    """
    处理类通用外壳：copy 出新图 → 只在 ROI 上做变换 → 回填 → 保证 3 通道。

    :param func: func(patch) -> patch；patch 是 ROI 的视图（可以就地改），
                 返回值会被写回 ROI
    """
    out = to_bgr(img).copy()          # ① copy：绝不改传进来的 img
    x, y, w, h = roi
    if w <= 0 or h <= 0:
        # ROI 越界被裁成 0 尺寸时，原样返回（引擎已经按整图兜过一层，这里只防崩）
        return out
    patch = out[y:y + h, x:x + w]
    out[y:y + h, x:x + w] = to_bgr(func(patch))   # ② 回填时保证 3 通道
    return out


# ★ 批次7 目标1-M1b（2026.12.5）：把"边界填充名 → cv2 模式/填充值"和"插值名 → cv2 标志"
#   收成公共零件 —— 旋转 / 平移 / 缩放 / 仿射 / 透视五处共用一份（原来是 RotateOps 与
#   TranslateOps 各抄一份，再抄第三份就是"新修法盖在旧修法上"的老毛病）。
#   ★ 填充值必须给**三通道元组**：3 通道图传单值 255 只会填到 B 通道（变成纯蓝，M1a 踩过）。
_BORDER_MODES = {
    "黑": cv2.BORDER_CONSTANT,
    "白": cv2.BORDER_CONSTANT,
    "边缘复制": cv2.BORDER_REPLICATE,
    "镜像": cv2.BORDER_REFLECT,
}

_INTERP_FLAGS = {
    "最近邻": cv2.INTER_NEAREST,
    "线性": cv2.INTER_LINEAR,
    "立方": cv2.INTER_CUBIC,
}


def border_mode(name):
    """边界填充名 → (cv2 边框模式, 填充值三通道元组)。认不出来的名字按「黑」。"""
    value = (255, 255, 255) if name == "白" else (0, 0, 0)
    return _BORDER_MODES.get(name, cv2.BORDER_CONSTANT), value


def interp_flag(name):
    """插值名 → cv2 插值标志。认不出来 / 没给 按「线性」。"""
    return _INTERP_FLAGS.get(name, cv2.INTER_LINEAR)


def odd_kernel(value, low, high):
    """把值夹进 [low, high] 并强制成奇数（卷积核尺寸必须奇数）"""
    value = max(low, min(high, int(value)))
    if value % 2 == 0:
        value = value + 1 if value < high else value - 1
    return max(low, min(high, value))

def apply_local_roi(img, roi, func, background="black"):
    """★ 批次7 目标1-M1a 第 3 次修改：「局部型」ROI 变换（缩放 / 旋转用）。

    语义：**只改 ROI 那一块，四周保持原图不变，输出尺寸 = 原图尺寸**。
    做法：
        1. 从 img 裁出 ROI 那块 patch；
        2. patch = func(patch)   —— 允许变尺寸（缩放 / 旋转会变）；
        3. ★★ 批次7 目标1-M1a 第 14 次修改（用户 2026.12.4）：
           **贴回前先把 ROI 区域清成背景色**（默认黑）。
           为什么必须清：清之前是「ROI 内不足的部分保持原图」⇒ **缩小时小块比 ROI 小，
           四周还是旧图** ⇒ 用户看到"两幅一样的图、一大一小叠着"（有实拍截图），
           他要的是"ROI 内除了缩放画面之外变成黑色"。
        4. **以 ROI 中心为锚点**把变换结果贴回 ROI 原位：
           结果中心对齐 ROI 中心，**超出 ROI 的部分裁掉**、ROI 内不足的部分是**背景色**。
           （用户 2026.12.4 的诉求：关心的是"缩放的中心那块"，用左上锚点会把中心裁掉。）
        5. ROI 之外的区域一个像素都不动。

    :param roi:         (x, y, w, h)，由引擎算好（已裁进图像范围）
    :param func:        接受 BGR patch、返回 BGR 图像的函数（尺寸可变）
    :param background:  ★ "black"（默认）= 贴回前把 ROI 清成黑；
                        "keep" = 保留原图（旧行为，给"要保留底层"的场景留的口子）
    :return: 与 img 同尺寸的图像
    """
    src = to_bgr(img)
    out = src.copy()
    x, y, w, h = [int(v) for v in roi]
    ih, iw = src.shape[:2]
    if w <= 0 or h <= 0 or x >= iw or y >= ih:
        return out
    w = min(w, iw - x)
    h = min(h, ih - y)
    # ★ patch 取自 src（原图），所以下面清 out 不会影响 patch 的内容
    patch = src[y:y + h, x:x + w]
    newp = to_bgr(func(patch))
    nh, nw = newp.shape[:2]
    if nw <= 0 or nh <= 0:
        return out
    # ★★ 贴回前清底：ROI 内先填背景色，再贴变换结果
    if background != "keep":
        out[y:y + h, x:x + w] = 0
    # 中心锚点：newp 的左上角在 ROI 局部坐标里的位置（可为负 = 向左/上溢出）
    ox = (w - nw) // 2
    oy = (h - nh) // 2
    # 求交集（ROI 局部坐标）
    sx0 = max(0, -ox)
    sy0 = max(0, -oy)
    dx0 = max(0, ox)
    dy0 = max(0, oy)
    cw = min(nw - sx0, w - dx0)
    ch = min(nh - sy0, h - dy0)
    if cw > 0 and ch > 0:
        out[y + dy0:y + dy0 + ch, x + dx0:x + dx0 + cw] = newp[sy0:sy0 + ch, sx0:sx0 + cw]
    return out
