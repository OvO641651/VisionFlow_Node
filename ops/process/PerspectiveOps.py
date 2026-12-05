# -*- coding: utf-8 -*-
"""透视变换（处理类算子，批次7 目标1-M1b）—— 一个节点一个文件。

**透视 = 3×3 齐次矩阵、8 个自由度**（h33 归一为 1）⇒ **4 组对应点**（4×2 = 8）。
几何性质：保直线，但**不保平行**（平行线可以交于消失点）⇒ 正方形可以变**任意凸四边形**。
典型用途：拍歪的平面摆正（把图上的四角搬到同一个矩形）、把一张图贴到另一张图的一个四边形象限里。

★ 方向（用户 2026.12.5 拍板 ①；第 2 次修改把两档摆正）—— `<前缀>_dir` 两档，**默认「摆正」**：
    · **摆正**：点选 / 手填的是**源点**（图上的特征点，比如二维码的四个角点），目标点**自动算**：
        - `keep_size=True`  ⇒ 目标点 = 图像四角 `(0,0)(W-1,0)(W-1,H-1)(0,H-1)`；
        - `keep_size=False` ⇒ 目标点 = `(0,0)(w,0)(w,h)(0,h)`，
          w / h = 源点集**相邻两边的实际边长**（取整，下限 1）。
    · **整图映射**：目标点来自 `*_dst1..N`（用户点选 / 手填），源点来自 `*_src1..N`。
    ★ 用户原话：「我点击参数窗口的"点选对应点"按钮后自动填充的就是目标点，并不是我输入的，
      源点才是我输入的……我决定是你代码的逻辑反了。」
★ 源点**没有勾选框**（用户 2026.12.5 拍板 ②）：数值常显，语义 =「缺省 = 图像四角，可直接改」。
★ 交互：参数窗口「基本参数」页的「点选对应点」按钮（`ui/PointSelectDialog.py`）。
★ 本节点**不用 ROI**（`ui["roi"] = "none"`）：4 个对应点已经界定了"哪块变成哪块"，
   `run()` 里**直接忽略 roi 参数**。

退化：任意三点共线 / 四点面积≈0 / 矩阵奇异 ⇒ OpenCV **不报错**，会静默输出全黑或乱码
⇒ 这里必须自己判，走 `__error__` 通道（节点标红 + 日志写明原因 —— 日志文案靠 `__note__`，
   引擎的 `_result_note()` 只认它，只写 `text` 会「节点红 + 日志写执行成功」，第 2 次修改已修）。
"""
import math

import cv2
import numpy as np

from core.ImageOps import border_mode, interp_flag, to_bgr
from core.ParamRules import clamp_int, read_int

PREFIX = "per"          # 参数前缀（per_dir / per_src1x / per_dst1x …）
COUNT = 4               # 透视 = 4 组对应点
UNSET = -1              # 点坐标默认 -1 = "还没设置 / 用默认"
COORD_MIN = -99999      # 校验层只挡离谱值（哨兵 -1 必须能过）
COORD_MAX = 99999

DIR_KEY = PREFIX + "_dir"
DIR_FIX = "摆正"          # 默认：点 / 填的是**源点**，目标点自动算
DIR_MAP = "整图映射"      # 老语义：源点缺省 = 图四角，目标点 = 用户点 / 填
DIR_OPTIONS = [DIR_FIX, DIR_MAP]

SRC_BASE = PREFIX + "_src"
DST_BASE = PREFIX + "_dst"
SRC_TITLE_KEY = PREFIX + "_title_src"
# ★ 第 3 次修改（用户 2026.12.5）：「之前理解错了源点和目标点的语义」⇒
#   源点 = **需要透视的目标（物件）的坐标点**；目标点 = 它要落到的位置（缺省 = 图像四角）。
SRC_TITLE = "源点（需要透视的目标的坐标点）："
DST_TITLE_KEY = PREFIX + "_title_dst"
DST_TITLE = "目标点（默认 = 图像四角）："

# 四个点的方位（与 default_corners(count=4) 的顺序一一对应：顺时针）
CORNER_NAMES = ["左上", "右上", "右下", "左下"]


def _num(params, key, default=UNSET):
    try:
        return float(params.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _point(params, base, index):
    return (_num(params, "%s%dx" % (base, index)),
            _num(params, "%s%dy" % (base, index)))


def points_of(params, base, count=COUNT):
    return [_point(params, base, index) for index in range(1, count + 1)]


def is_unset(points):
    return all(p[0] == UNSET and p[1] == UNSET for p in points)


def is_partial(points):
    return any(p[0] == UNSET or p[1] == UNSET for p in points)


def default_corners(width, height, count=COUNT):
    """缺省角点 = 输入图的四角（**统一用 W-1 / H-1**，别再出现 W / H）。

    count=4 ⇒ 左上 / 右上 / 右下 / 左下（顺时针）；count=3 ⇒ 左上 / 右上 / 左下。
    """
    w = max(0, int(width) - 1)
    h = max(0, int(height) - 1)
    if int(count) == 4:
        return [(0, 0), (w, 0), (w, h), (0, h)]
    return [(0, 0), (w, 0), (0, h)]


def _clamp_to_image(points, width, height):
    """把点夹进输入图内（X ∈ [0, W-1]、Y ∈ [0, H-1]）—— 负数自动变 0"""
    w = max(0, int(width) - 1)
    h = max(0, int(height) - 1)
    return [(max(0.0, min(float(w), float(x))), max(0.0, min(float(h), float(y))))
            for x, y in points]


def _read_points(params, base, width, height, count=COUNT, label="源点"):
    """读一组点：全缺 ⇒ 默认角点；**半对缺失 ⇒ (None, 错误文案)**；全填 ⇒ 实际值（已夹进图内）。"""
    raw = points_of(params, base, count)
    if is_unset(raw):
        return [tuple(p) for p in default_corners(width, height, count)], None
    if is_partial(raw):
        return None, "%s未填全（需要 %d 组，每组 X / Y 都要填）" % (label, count)
    return _clamp_to_image(raw, width, height), None


def direction_of(params):
    """方向：只有「摆正 / 整图映射」两档（方案文件被手改坏了 ⇒ 按默认「摆正」走）"""
    value = str(params.get(DIR_KEY, DIR_FIX) or DIR_FIX)
    return DIR_MAP if value == DIR_MAP else DIR_FIX


def adjacent_sides(points, count=COUNT):
    """源点集**相邻两边**的实际边长（取整，下限 1）= (宽, 高)。

    宽 = 第 1↔第 2 点的距离（上边）；高 = 4 点的第 2↔第 3 点（右边）/ 3 点的第 1↔第 3 点（左边）。
    """
    pts = list(points)
    if len(pts) < 3:
        return 1, 1

    def _dist(a, b):
        return math.hypot(float(b[0]) - float(a[0]), float(b[1]) - float(a[1]))

    wide = int(round(_dist(pts[0], pts[1])))
    if int(count) >= 4 and len(pts) >= 3:
        high = int(round(_dist(pts[1], pts[2])))
    else:
        high = int(round(_dist(pts[0], pts[2])))
    return max(1, wide), max(1, high)


def dst_from_size(wide, high, count=COUNT):
    """按"宽 × 高"给出目标点（摆正档 keep_size=False 用）"""
    wide, high = max(1, int(wide)), max(1, int(high))
    if int(count) == 4:
        return [(0.0, 0.0), (float(wide), 0.0), (float(wide), float(high)),
                (0.0, float(high))]
    return [(0.0, 0.0), (float(wide), 0.0), (0.0, float(high))]


def src_points(params, width, height, count=COUNT):
    """源点：`*_src1..N` 全缺 ⇒ 默认角点；半对缺失 ⇒ (None, 文案)。"""
    return _read_points(params, SRC_BASE, width, height, count, "源点")


def dst_points(params, width, height, src=None, count=COUNT):
    """目标点：**摆正档 = 自动算（忽略 `*_dst` 键）**；整图映射档 = 读 `*_dst`（全缺 = 默认角点）。"""
    if direction_of(params) == DIR_FIX:
        if src is None:
            src, err = src_points(params, width, height, count)
            if src is None:                       # 源点自己填漏了：用角点占位，错误由 resolve 报
                src = [tuple(p) for p in default_corners(width, height, count)]
        if params.get(PREFIX + "_keep_size", True):
            return [tuple(p) for p in default_corners(width, height, count)], None
        wide, high = adjacent_sides(src, count)
        return dst_from_size(wide, high, count), None
    return _read_points(params, DST_BASE, width, height, count, "目标点")


def _same_points(left, right, tol=1e-6):
    if len(left) != len(right):
        return False
    for (ax, ay), (bx, by) in zip(left, right):
        if abs(float(ax) - float(bx)) > tol or abs(float(ay) - float(by)) > tol:
            return False
    return True


def resolve(params, width, height):
    """把两档方向统一成 (源点, 目标点, note, error) —— 仿射 / 透视各写一份（不互相 import）。"""
    src, error = src_points(params, width, height)
    if error:
        return None, None, None, error
    dst, error = dst_points(params, width, height, src=src)
    if error:
        return src, None, None, error
    # ★ 第 3 次修改：几何语义校验（顺序 / 自交），报「原因」而不是让「未填全」背锅
    bad = check_corners(src, COUNT, "源点")
    if bad:
        return src, dst, None, bad
    bad = check_corners(dst, COUNT, "目标点")
    if bad:
        return src, dst, None, bad
    corners = default_corners(width, height, COUNT)
    if _same_points(src, corners) and _same_points(dst, corners):
        return src, dst, "对应点都是默认值，输出与原图相同", None
    return src, dst, None, None


def polygon_area(points):
    total = 0.0
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _three_collinear(points):
    """任意三点共线 ⇒ 透视无解（OpenCV 只会在内部除零、返回垃圾矩阵）"""
    count = len(points)
    for i in range(count):
        for j in range(i + 1, count):
            for k in range(j + 1, count):
                ax, ay = points[i]
                bx, by = points[j]
                cx, cy = points[k]
                cross = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
                if abs(cross) < 1e-6:
                    return True
    return False


def check_corners(points, count=COUNT, label="源点"):
    """★ 第 3 次修改：四点（三点）必须按「左上→右上→右下→左下」顺时针、且**不自交**。

    用户 2026.12.5 实测：把右上填成 (627,627)、右下填成 (628,625)，节点报的却是
    「源点未填全」——**原因完全不对**。这里补上几何语义校验，让错误文案说人话。
    :return: 错误文案 or None（退化情况交给 polygon_area / _three_collinear 报，避免抢它的台词）
    """
    pts = [(float(p[0]), float(p[1])) for p in (points or [])][:int(count)]
    if len(pts) < int(count):
        return None
    if polygon_area(pts) < 1e-6 or _three_collinear(pts):
        return None                      # 退化 ⇒ 让「退化」那几条报（文案更准确）
    if int(count) >= 4:
        tl, tr, br, bl = pts[0], pts[1], pts[2], pts[3]
        if not (tl[0] < tr[0] and tl[1] < bl[1] and br[0] > bl[0] and br[1] > tr[1]):
            return "%s顺序不对（应为 左上→右上→右下→左下）" % label
        signs = []
        for index in range(4):
            ax, ay = pts[index]
            bx, by = pts[(index + 1) % 4]
            cx, cy = pts[(index + 2) % 4]
            signs.append((bx - ax) * (cy - by) - (by - ay) * (cx - bx))
        if not (all(s > 0 for s in signs) or all(s < 0 for s in signs)):
            return "%s四点自交（顺序不对，应为 左上→右上→右下→左下）" % label
        return None
    tl, tr, bl = pts[0], pts[1], pts[2]
    if not (tl[0] < tr[0] and tl[1] < bl[1]):
        return "%s顺序不对（应为 左上→右上→左下）" % label
    return None


def perspective(img, roi, params):
    """透视变换：4 组对应点 → M(3×3) → warpPerspective。

    `keep_size=True` ⇒ 输出与输入同尺寸；False ⇒ 输出 = 目标点的外接框。
    """
    src_img = to_bgr(img)
    height, width = src_img.shape[:2]

    src, dst, note, error = resolve(params, width, height)
    if error:
        return src_img.copy(), [{"__note__": error, "__error__": True}]
    if note:
        return src_img.copy(), [{"__note__": note}]
    # 开头把点裁进图内（resolve 里已经夹过，这里幂等）
    src = _clamp_to_image(src, width, height)
    dst = _clamp_to_image(dst, width, height)
    if polygon_area(src) < 1e-6 or polygon_area(dst) < 1e-6:
        return src_img.copy(), [{"__note__": "对应点退化（四点面积≈0），已跳过", "__error__": True}]
    if _three_collinear(src) or _three_collinear(dst):
        return src_img.copy(), [{"__note__": "对应点退化（有三点共线），已跳过", "__error__": True}]

    matrix = cv2.getPerspectiveTransform(np.float32(src), np.float32(dst))
    if not np.all(np.isfinite(matrix)) or abs(float(matrix[2, 2])) < 1e-12:
        return src_img.copy(), [{"__note__": "对应点算不出有效矩阵，已跳过", "__error__": True}]

    size = (width, height)
    if not params.get(PREFIX + "_keep_size", True):
        xs = [p[0] for p in dst]
        ys = [p[1] for p in dst]
        x0, y0 = min(xs), min(ys)
        size = (max(1, int(round(max(xs) - x0))), max(1, int(round(max(ys) - y0))))
        # 齐次矩阵平移：H' = T(-x0,-y0) · H
        shift = np.array([[1.0, 0.0, -x0],
                          [0.0, 1.0, -y0],
                          [0.0, 0.0, 1.0]], dtype=np.float64)
        matrix = shift.dot(matrix.astype(np.float64))

    border, border_value = border_mode(params.get(PREFIX + "_border", "黑"))
    out = cv2.warpPerspective(src_img, matrix, size,
                              flags=interp_flag(params.get(PREFIX + "_interp")),
                              borderMode=border, borderValue=border_value)
    return out, []


def _run_perspective(detector, img, roi, params):
    return perspective(img, roi, params)


def format_perspective(results):
    """日志文案（与 `ops/process/CropOps.py::format_crop` 同写法）：有 `__note__` 就返回它。"""
    for item in results or []:
        if isinstance(item, dict):
            if item.get("__note__"):
                return str(item["__note__"])
            if item.get("__error__"):
                return str(item.get("text", "透视变换失败"))
    return "执行成功（图像已处理，下游可见）"


def validate_perspective(params):
    """对应点夹进 [COORD_MIN, COORD_MAX]；**没写过的键不再补成 -1**（见 AffineOps 同函数说明）。"""
    fixed, notes = dict(params), []
    for base in (DST_BASE, SRC_BASE):
        for index in range(1, COUNT + 1):
            for axis in ("x", "y"):
                key = "%s%d%s" % (base, index, axis)
                if key not in fixed:
                    continue
                fixed[key] = clamp_int(read_int(fixed, key, UNSET, "对应点", notes),
                                       COORD_MIN, COORD_MAX, "对应点", notes)
    return fixed, notes, []


def _point_specs(base, count, title, visible_when=None):
    """生成 count 组点的声明（每组 X / Y 两行）；标签写方位（左上 / 右上 / 右下 / 左下）。"""
    specs = []
    for index in range(1, count + 1):
        corner = CORNER_NAMES[index - 1] if index <= len(CORNER_NAMES) else str(index)
        for axis, axis_name in (("x", "X"), ("y", "Y")):
            options = {"min": 0, "max": COORD_MAX, "default": UNSET}
            if visible_when is not None:
                options["visible_when"] = visible_when
            specs.append(("%s%d%s" % (base, index, axis),
                          "%s%d（%s）%s" % (title, index, corner, axis_name),
                          "int", options))
    return specs


PERSPECTIVE_SPECS = [
    {
        "name": "透视变换",
        "run": _run_perspective,
        # ★ 第 2 次修改：pick 改成 {count, src, dst}
        "ui": {"roi": "none", "pick": {"count": COUNT, "src": SRC_BASE, "dst": DST_BASE}},
        "format_result": format_perspective,
        "validate": validate_perspective,
        "param_specs": [
            (DIR_KEY, "变换方向", "combo", {"options": list(DIR_OPTIONS), "default": DIR_FIX}),
            (SRC_TITLE_KEY, "源点", "label", {"text": SRC_TITLE}),
        ] + _point_specs(SRC_BASE, COUNT, "源点")
          # ★ 第 3 次修改：目标点段标题（只在「整图映射」档显示，跟随目标点行显隐）
          + [(DST_TITLE_KEY, "目标点", "label",
              {"text": DST_TITLE, "visible_when": (DIR_KEY, [DIR_MAP])})]
          + _point_specs(DST_BASE, COUNT, "目标点", visible_when=(DIR_KEY, [DIR_MAP]))
          + [
            (PREFIX + "_keep_size", "保持原尺寸", "bool", {"default": True}),
            (PREFIX + "_interp", "插值方式", "combo",
             {"options": ["最近邻", "线性", "立方"], "default": "线性"}),
            (PREFIX + "_border", "边界填充", "combo",
             {"options": ["黑", "白", "边缘复制", "镜像"], "default": "黑"}),
        ],
    },
]
