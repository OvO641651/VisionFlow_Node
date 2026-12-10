# -*- coding: utf-8 -*-
"""颜色空间转换（处理类算子）—— **一个节点一个文件**，树里归「颜色处理」。

★ 批次7 目标2-M1（2026.12.10，用户拍板）：照 VisionMaster「颜色转换」模块落地。

语义（处理类 `KIND_PROCESS`，与灰度 / 二值化同一条口径）：
    · 输入彩色图像，按「转换类型」转到指定颜色空间，**输出指定通道的灰度图**；
    · 只处理 **ROI 那一块**，ROI 以外保持原样（"所见即所算"）；
    · 输出必须是 3 通道 BGR（灰度内容 = 三通道同值）；**绝不就地改传进来的 img**。

四种转换类型：
    · **RGB→灰度**：9 种灰度方式（VM 的"转换比例"）—— 通用加权 / 平均 / 自设比例 /
      通道最小值 / 通道最大值 / R 通道 / G 通道 / B 通道 / 无约束加权和；
    · **RGB→HSV**：OpenCV 的 H 是 0~179，本节点把它乘 255/179 **统一到 0~255**；
    · **RGB→HSI**：OpenCV 没有 HSI ⇒ 自实现（I=(R+G+B)/3、S=1-3·min/(R+G+B)、H 度数），
      H 再乘 255/360 统一到 0~255；
    · **RGB→YUV**：`cv2.cvtColor(BGR2YUV)`，Y/U/V 本来就是 0~255。

★ 与老「灰度」节点的关系（用户 2026.12.10 定）：**老节点原样保留、不改不删**；
  只要标准灰度用「灰度」节点，要比较多方式 / 换颜色空间用本节点。
"""
import cv2
import numpy as np

from core.ImageOps import apply_to_roi, to_bgr
from core.ParamRules import clamp_float, read_float

CS_TYPES = ["RGB→灰度", "RGB→HSV", "RGB→HSI", "RGB→YUV"]
GRAY_MODES = ["通用加权", "平均", "自设比例", "通道最小值", "通道最大值",
              "R通道", "G通道", "B通道", "无约束加权和"]
# ★ v2.1.2：通道下拉按颜色空间分开（用户 2026.12.10：第一/第二/第三不直观）
CHANNELS_HSV = ["H（色相）", "S（饱和度）", "V（明度）"]
CHANNELS_HSI = ["H（色相）", "S（饱和度）", "I（强度）"]
CHANNELS_YUV = ["Y（亮度）", "U（色度）", "V（色度）"]

COLOR_ERROR = ("输入不是彩色图（是灰度图）：颜色空间转换需要彩色输入；灰度图请直接用「灰度」节点（已跳过）")


def _is_color_image(img):
    """是不是「彩色图」：2D / 单通道 / 三通道但**逐像素全灰** ⇒ 都不算彩色。

    ★ 只按整幅图判断 —— 照片里局部灰色区域不算（逐像素的 H 无定义是正常的）。
    ★ v2.1.3（用户 2026.12.10）：灰度图进来再算 RGB→HSV，会得到 H=0/S=0 的黑灰结果、
      却没有任何提示 ⇒ 改为**直接不执行 + 标红 + 日志**（与「图像归一化」要求灰度输入对称）。
    """
    if img is None:
        return False
    if getattr(img, "ndim", 0) == 2:
        return False
    if img.shape[2] == 1:
        return False
    if img.shape[2] >= 3:
        return not (np.array_equal(img[..., 0], img[..., 1])
                    and np.array_equal(img[..., 1], img[..., 2]))
    return False


_WEIGHT_MODES = ("自设比例", "无约束加权和")
_CHANNEL_TYPES = ("RGB→HSV", "RGB→HSI", "RGB→YUV")
_CHANNEL_KEY = {"RGB→HSV": "cs_channel_hsv",
                "RGB→HSI": "cs_channel_hsi",
                "RGB→YUV": "cs_channel_yuv"}
_CHANNEL_OPTS = {"RGB→HSV": CHANNELS_HSV,
                 "RGB→HSI": CHANNELS_HSI,
                 "RGB→YUV": CHANNELS_YUV}
_OLD_CHANNELS = ["第一通道", "第二通道", "第三通道"]   # 老 .vfproj 迁移用

_HINT_GRAY = ("cs_type", ["RGB→灰度"])
_HINT_WEIGHT = ("cs_gray_mode", list(_WEIGHT_MODES))
_HINT_HSV = ("cs_type", ["RGB→HSV"])
_HINT_HSI = ("cs_type", ["RGB→HSI"])
_HINT_YUV = ("cs_type", ["RGB→YUV"])


def _channel_index(cs_type, params):
    """取通道下标：新参数优先；老项目里的 cs_channel（第一/二/三通道）按序号迁移。"""
    opts = _CHANNEL_OPTS.get(cs_type) or CHANNELS_HSV
    key = _CHANNEL_KEY.get(cs_type)
    value = params.get(key) if key else None
    if value in opts:
        return opts.index(value)
    old = params.get("cs_channel")
    if old in _OLD_CHANNELS:
        return _OLD_CHANNELS.index(old)
    return 0


def _channel_text(cs_type, params):
    return (_CHANNEL_OPTS.get(cs_type) or CHANNELS_HSV)[_channel_index(cs_type, params)]


def _weights(params):
    """三通道权重（0~1；默认是通用加权的系数）。"""
    notes = []
    wr = clamp_float(read_float(params, "cs_wr", 0.299, "R 权重", notes), 0.0, 1.0, "R 权重", notes)
    wg = clamp_float(read_float(params, "cs_wg", 0.587, "G 权重", notes), 0.0, 1.0, "G 权重", notes)
    wb = clamp_float(read_float(params, "cs_wb", 0.114, "B 权重", notes), 0.0, 1.0, "B 权重", notes)
    return wr, wg, wb


def _to_u8(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def _gray_by_mode(bgr, params):
    """RGB→灰度：9 种方式（都返回单通道 uint8）。"""
    mode = str(params.get("cs_gray_mode", "通用加权") or "通用加权")
    if mode == "通用加权":
        # OpenCV 内部就是 0.114b + 0.587g + 0.299r（判据用手算对照）
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    b = bgr[..., 0].astype(np.float64)
    g = bgr[..., 1].astype(np.float64)
    r = bgr[..., 2].astype(np.float64)

    if mode == "平均":
        return _to_u8((r + g + b) / 3.0)
    if mode == "通道最小值":
        return _to_u8(np.minimum(np.minimum(b, g), r))
    if mode == "通道最大值":
        return _to_u8(np.maximum(np.maximum(b, g), r))
    if mode == "R通道":
        return _to_u8(r)
    if mode == "G通道":
        return _to_u8(g)
    if mode == "B通道":
        return _to_u8(b)

    wr, wg, wb = _weights(params)
    if mode == "无约束加权和":
        return _to_u8(wr * r + wg * g + wb * b)
    # 自设比例：除以权重和（和为 0 已在 _run_colorspace 里拦掉）
    total = wr + wg + wb
    if total <= 0:
        return _to_u8(r * 0.0)
    return _to_u8((wr * r + wg * g + wb * b) / total)


def _hsv_channel(bgr, index):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    if index == 0:                      # H：0~179 → 0~255
        return _to_u8(hsv[..., 0].astype(np.float64) * 255.0 / 179.0)
    if index == 1:
        return _to_u8(hsv[..., 1])
    return _to_u8(hsv[..., 2])


def _hsi_channel(bgr, index):
    """HSI（OpenCV 没有 ⇒ 自实现）：I=(R+G+B)/3、S=1-3·min/(R+G+B)、H=度数。"""
    b = bgr[..., 0].astype(np.float64)
    g = bgr[..., 1].astype(np.float64)
    r = bgr[..., 2].astype(np.float64)
    total = r + g + b
    mn = np.minimum(np.minimum(b, g), r)
    mx = np.maximum(np.maximum(b, g), r)
    delta = mx - mn

    i_ = total / 3.0
    s_ = np.where(total > 0, 1.0 - 3.0 * mn / np.where(total > 0, total, 1.0), 0.0)

    safe_delta = np.where(delta > 0, delta, 1.0)
    h_r = np.mod(60.0 * (g - b) / safe_delta, 360.0)
    h_g = 60.0 * (b - r) / safe_delta + 120.0
    h_b = 60.0 * (r - g) / safe_delta + 240.0
    h_ = np.where(delta <= 0, 0.0, np.where(mx == r, h_r, np.where(mx == g, h_g, h_b)))

    if index == 0:
        return _to_u8(h_ * 255.0 / 360.0)
    if index == 1:
        return _to_u8(s_ * 255.0)
    return _to_u8(i_)


def _yuv_channel(bgr, index):
    yuv = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV)
    return _to_u8(yuv[..., index])


def colorspace(img, roi, params):
    """颜色空间转换：ROI 内转到指定颜色空间并取指定通道的灰度；ROI 外原样。

    :return: (新图, [结果 dict])
    """
    cs_type = str(params.get("cs_type", "RGB→灰度") or "RGB→灰度")
    channel = _channel_text(cs_type, params)
    gray_mode = str(params.get("cs_gray_mode", "通用加权") or "通用加权")

    def _do(patch):
        bgr = to_bgr(patch)
        if cs_type == "RGB→灰度":
            gray = _gray_by_mode(bgr, params)
        elif cs_type == "RGB→HSV":
            gray = _hsv_channel(bgr, _channel_index(cs_type, params))
        elif cs_type == "RGB→HSI":
            gray = _hsi_channel(bgr, _channel_index(cs_type, params))
        else:                                   # RGB→YUV
            gray = _yuv_channel(bgr, _channel_index(cs_type, params))
        return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    out = apply_to_roi(img, roi, _do)
    info = {"转换类型": cs_type}
    if cs_type == "RGB→灰度":
        info["灰度方式"] = gray_mode
    else:
        info["通道"] = channel
    return out, [info]


def _run_colorspace(detector, img, roi, params):
    """引擎入口：硬性非法的输入/参数在这里**不执行**并给出红色日志（`__error__`）。"""
    if not _is_color_image(img):
        return img, [{"__note__": COLOR_ERROR, "__error__": True}]
    cs_type = str(params.get("cs_type", "RGB→灰度") or "RGB→灰度")
    mode = str(params.get("cs_gray_mode", "通用加权") or "通用加权")
    if cs_type == "RGB→灰度" and mode == "自设比例":
        wr, wg, wb = _weights(params)
        if wr + wg + wb <= 0:
            return img, [{"__note__": "自设比例的权重和不能为 0，已跳过本节点",
                          "__error__": True}]
    return colorspace(img, roi, params)


def _format_colorspace(results):
    """执行日志"结果数据"列的文案（短：这一列会截断）。"""
    info = results[0] if results and isinstance(results[0], dict) else {}
    cs_type = str(info.get("转换类型", ""))
    tail = str(info.get("灰度方式") or info.get("通道") or "")
    return "颜色空间转换：{0}".format(cs_type if not tail else cs_type + " / " + tail)


def validate_colorspace(params):
    """颜色空间转换：权重夹到 0~1；自设/无约束的权重和为 0 判为非法。

    ★ 协议是 `(fixed, notes, errors)` 三元组（v2.1.2 修：原来只返回 fixed ⇒
      `run_validation` 解包失败，把异常当"校验规则异常"显示在窗口里）。
    """
    fixed, notes, errors = dict(params), [], []
    defaults = {"cs_wr": 0.299, "cs_wg": 0.587, "cs_wb": 0.114}
    labels = {"cs_wr": "R 权重", "cs_wg": "G 权重", "cs_wb": "B 权重"}
    for key in ("cs_wr", "cs_wg", "cs_wb"):
        fixed[key] = clamp_float(read_float(fixed, key, defaults[key], labels[key], notes),
                                 0.0, 1.0, labels[key], notes)
    mode = str(fixed.get("cs_gray_mode", "通用加权") or "通用加权")
    if mode in _WEIGHT_MODES and (fixed["cs_wr"] + fixed["cs_wg"] + fixed["cs_wb"]) <= 0:
        errors.append("自设比例的权重和不能为 0")
    return fixed, notes, errors


COLOR_SPACE_SPECS = (
    {
        "name": "颜色空间转换",
        "run": _run_colorspace,
        "format_result": _format_colorspace,
        "validate": validate_colorspace,
        "ui": {"roi": "full"},
        "param_specs": [
            ("cs_type", "转换类型", "combo",
             {"options": CS_TYPES, "default": "RGB→灰度"}),
            ("cs_gray_mode", "灰度方式", "combo",
             {"options": GRAY_MODES, "default": "通用加权", "visible_when": _HINT_GRAY}),
            ("cs_wr", "R 权重", "float",
             {"min": 0.0, "max": 1.0, "step": 0.01, "decimals": 2, "default": 0.299,
              "visible_when": _HINT_WEIGHT}),
            ("cs_wg", "G 权重", "float",
             {"min": 0.0, "max": 1.0, "step": 0.01, "decimals": 2, "default": 0.587,
              "visible_when": _HINT_WEIGHT}),
            ("cs_wb", "B 权重", "float",
             {"min": 0.0, "max": 1.0, "step": 0.01, "decimals": 2, "default": 0.114,
              "visible_when": _HINT_WEIGHT}),
            ("cs_channel_hsv", "显示通道", "combo",
             {"options": CHANNELS_HSV, "default": CHANNELS_HSV[0], "visible_when": _HINT_HSV}),
            ("cs_channel_hsi", "显示通道", "combo",
             {"options": CHANNELS_HSI, "default": CHANNELS_HSI[0], "visible_when": _HINT_HSI}),
            ("cs_channel_yuv", "显示通道", "combo",
             {"options": CHANNELS_YUV, "default": CHANNELS_YUV[0], "visible_when": _HINT_YUV}),
        ],
    },
)
