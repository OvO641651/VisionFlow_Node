# -*- coding: utf-8 -*-
"""仿射变换（处理类算子，批次7 目标1-M1b）—— 一个节点一个文件。

**仿射 = 2×3 矩阵、6 个自由度**（平移 2 + 旋转 1 + 缩放 2 + 错切 1）
⇒ **3 组对应点**（每组点给 2 个方程，3×2 = 6 恰好定解）。
几何性质：保直线、保平行、保直线上的比例 ⇒ 正方形只能变**平行四边形**（要变梯形请用「透视变换」）。

★ 方向（用户 2026.12.5 拍板 ①；第 2 次修改把两档摆正）—— `<前缀>_dir` 两档，**默认「摆正」**：
    · **摆正**：点选 / 手填的是**源点**（图上的特征点，比如二维码的角点），目标点**自动算**：
        - `keep_size=True`  ⇒ 目标点 = 图像四角 `(0,0)(W-1,0)(W-1,H-1)(0,H-1)`；
        - `keep_size=False` ⇒ 目标点 = `(0,0)(w,0)(w,h)(0,h)`，
          w / h = 源点集**相邻两边的实际边长**（取整，下限 1）。
    · **整图映射**：目标点来自 `*_dst1..N`（用户点选 / 手填），源点来自 `*_src1..N`。
    ★ 用户原话：「我点击参数窗口的"点选对应点"按钮后自动填充的就是目标点，并不是我输入的，
      源点才是我输入的……我决定是你代码的逻辑反了。」
★ 源点**没有勾选框**（用户 2026.12.5 拍板 ②）：数值常显，语义 =「缺省 = 图像四角，可直接改」。
★ 交互：参数窗口「基本参数」页的「点选对应点」按钮（`ui/PointSelectDialog.py`）。
★ 本节点**不用 ROI**（`ui["roi"] = "none"`）：3 个对应点已经界定了"哪块变成哪块"，
   再套一个 ROI 框就是同一件事的两种说法。所以 `run()` 里**直接忽略 roi 参数**。
★ 日志（第 2 次修改）：错误结果统一成 `{"__note__": …, "__error__": True}` ——
   引擎的 `_result_note()` **只认 `__note__`**，只写 `text` 会「节点红 + 日志写执行成功」（实测复现过）。

坐标约定：`cv2.warpAffine` 用的是 `dst = M · src` —— **源点是图上现在的位置，目标点是它要落到的位置**。
"""
import math

import cv2
import numpy as np

from core.ImageOps import border_mode, interp_flag, to_bgr
from core.ParamRules import clamp_float, clamp_int, read_float, read_int

PREFIX = "aff"          # 参数前缀（aff_mode / aff_scale / aff_dir / aff_src1x …）
COUNT = 3               # 仿射 = 3 组对应点
UNSET = -1              # 点坐标默认 -1 = "还没设置 / 用默认"（0 是合法坐标，不能拿来当哨兵）
COORD_MIN = -99999      # 校验层只挡离谱值（哨兵 -1 必须能过，否则"缺省"就被夹成 0 了）
COORD_MAX = 99999

# ★ 第 5 次修改（用户 2026.12.5）：`变换类型` 四档 —— 前三档用**仿射矩阵**实现
#   （缩放 / 镜像 / 平移），第四档「自定义」= 原来的 3 组对应点映射（一个字没改）。
MODE_KEY = PREFIX + "_mode"
MODE_SCALE = "缩放"        # 自算缩放矩阵 → warpAffine（区别于「图像缩放」节点的 cv2.resize）
MODE_MIRROR = "镜像"       # 负行列式矩阵 → warpAffine（区别于「图像镜像」节点的 cv2.flip）
MODE_SHIFT = "平移"        # 纯平移矩阵 → warpAffine（区别于「图像平移」节点的 ROI 外壳）
MODE_CUSTOM = "自定义"     # 3 组对应点（原语义：摆正 / 整图映射 + 点选 + 自由度约束）
MODE_OPTIONS = [MODE_SCALE, MODE_MIRROR, MODE_SHIFT, MODE_CUSTOM]
SCALE_KEY = PREFIX + "_scale"
ASPECT_KEY = PREFIX + "_aspect"
MIRROR_KEY = PREFIX + "_mirror"
SHIFT_X_KEY = PREFIX + "_shift_x"
SHIFT_Y_KEY = PREFIX + "_shift_y"
MAX_SIDE = 16384           # 输出边长上限（16 倍缩放 + 大图会把内存打爆，防一手）

DIR_KEY = PREFIX + "_dir"
DIR_FIX = "摆正"          # 默认：点 / 填的是**源点**，目标点自动算（把拍歪的东西摆正）
DIR_MAP = "整图映射"      # 老语义：源点缺省 = 图四角，目标点 = 用户点 / 填
DIR_OPTIONS = [DIR_FIX, DIR_MAP]

SRC_BASE = PREFIX + "_src"
DST_BASE = PREFIX + "_dst"
SRC_TITLE_KEY = PREFIX + "_title_src"
# ★ 第 3 次修改（用户 2026.12.5）：源点 = 需要变换的目标（物件）的坐标点
SRC_TITLE = "源点（需要仿射变换的目标的坐标点）："
DST_TITLE_KEY = PREFIX + "_title_dst"
DST_TITLE = "目标点（默认 = 图像四角）："

# 三个点的方位（与 default_corners(count=3) 的顺序一一对应）
CORNER_NAMES = ["左上", "右上", "左下"]


# ----------------------------------------------------------------------
# 读点 / 默认角点 / 判退化
# ----------------------------------------------------------------------
def _num(params, key, default=UNSET):
    """把参数读成 float；方案文件被手改坏了也别崩（读不出来就用哨兵）"""
    try:
        return float(params.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _point(params, base, index):
    """读第 index 组点（x, y）；两个都缺 ⇒ (UNSET, UNSET)"""
    return (_num(params, "%s%dx" % (base, index)),
            _num(params, "%s%dy" % (base, index)))


def points_of(params, base, count=COUNT):
    return [_point(params, base, index) for index in range(1, count + 1)]


def is_unset(points):
    """一组点都没设置（默认态：刚拖出来的节点）"""
    return all(p[0] == UNSET and p[1] == UNSET for p in points)


def is_partial(points):
    """有的填了、有的没填（用户填漏了 ⇒ 报错，不许猜）"""
    return any(p[0] == UNSET or p[1] == UNSET for p in points)


def default_corners(width, height, count=COUNT):
    """缺省角点 = 输入图的角点（**统一用 W-1 / H-1**，别再出现 W / H）。

    count=3 ⇒ 左上 / 右上 / 左下；count=4 ⇒ 左上 / 右上 / 右下 / 左下（顺时针）。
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
    """读一组点：全缺 ⇒ 默认角点；**半对缺失 ⇒ (None, 错误文案)**；全填 ⇒ 实际值（已夹进图内）。

    :return: (点列表 或 None, 错误文案 或 None)
    """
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


def mode_of(params):
    """变换类型：缩放 / 镜像 / 平移 / 自定义（认不出来 ⇒ 按「自定义」走 = 老行为）"""
    value = str(params.get(MODE_KEY, MODE_CUSTOM) or MODE_CUSTOM)
    return value if value in MODE_OPTIONS else MODE_CUSTOM


def build_matrix(params, width, height):
    """★ 第 5 次修改：前三档（缩放 / 镜像 / 平移）的**仿射矩阵 + 输出尺寸**。

    这三档全都用 `cv2.warpAffine` 实现，**不调用** `cv2.resize` / `cv2.flip` ——
    与「图像缩放」「图像镜像」「图像平移」三个专用节点在算法路径上区分开
    （镜像 / 平移是整数映射，结果与那两个节点逐像素相同；缩放因插值与取整约定
    不同，只保证尺寸精确、内容 ±1px）。

    :return: (matrix, (out_w, out_h), 填充名, 插值名, 错误文案 或 None)
    """
    mode = mode_of(params)
    wide, high = int(width), int(height)

    if mode == MODE_SCALE:
        scale = _num(params, SCALE_KEY, 1.0)
        if scale <= 0:
            scale = 1.0
        out_w = max(1, int(round(wide * scale)))
        aspect = _num(params, ASPECT_KEY, 0.0)
        if aspect > 0:
            out_h = max(1, int(round(out_w / aspect)))
        else:
            out_h = max(1, int(round(high * scale)))
        if out_w > MAX_SIDE or out_h > MAX_SIDE:
            return None, None, None, None, \
                "缩放后的尺寸 %d×%d 太大（上限 %d），请把尺度调小" % (out_w, out_h, MAX_SIDE)
        matrix = np.array([[out_w / float(wide), 0.0, 0.0],
                           [0.0, out_h / float(high), 0.0]], dtype=np.float64)
        # 缩放档会露出边界（放大不露、缩小按 keep 语义也不露；留着是为了与自定义一致）
        return (matrix, (out_w, out_h),
                str(params.get(PREFIX + "_border", "黑") or "黑"),
                str(params.get(PREFIX + "_interp", "线性") or "线性"), None)

    if mode == MODE_MIRROR:
        direction = str(params.get(MIRROR_KEY, "水平") or "水平")
        if direction == "垂直":
            matrix = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, float(high - 1)]])
        elif direction == "水平垂直":
            matrix = np.array([[-1.0, 0.0, float(wide - 1)], [0.0, -1.0, float(high - 1)]])
        else:
            matrix = np.array([[-1.0, 0.0, float(wide - 1)], [0.0, 1.0, 0.0]])
        # 镜像填满画布、不露边界 ⇒ 固定黑 + 最近邻（整数映射，逐像素精确）
        return matrix, (wide, high), "黑", "最近邻", None

    if mode == MODE_SHIFT:
        dx = int(_num(params, SHIFT_X_KEY, 0))
        dy = int(_num(params, SHIFT_Y_KEY, 0))
        matrix = np.array([[1.0, 0.0, float(dx)], [0.0, 1.0, float(dy)]])
        # 平移会露边（移出去的部分补黑，与专用节点同口径）⇒ 固定黑 + 最近邻
        return matrix, (wide, high), "黑", "最近邻", None

    return None, None, None, None, "变换类型未识别"


def adjacent_sides(points, count=COUNT):
    """源点集**相邻两边**的实际边长（取整，下限 1）= (宽, 高)。

    摆正档 keep_size=False 时用：宽 = 第 1↔第 2 点的距离（上边），
    高 = 4 点的第 2↔第 3 点（右边）/ 3 点的第 1↔第 3 点（左边）—— 都是与原点相邻的那条边。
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
            if src is None:                       # 源点自己都填漏了：用角点算个占位，错误由 resolve 报
                src = [tuple(p) for p in default_corners(width, height, count)]
        if params.get(PREFIX + "_keep_size", True):
            return [tuple(p) for p in default_corners(width, height, count)], None
        wide, high = adjacent_sides(src, count)
        return dst_from_size(wide, high, count), None
    return _read_points(params, DST_BASE, width, height, count, "目标点")


def _same_points(left, right, tol=1e-6):
    """两组点是否逐点相同（容差比较：参数里可能是 3.0 这种 float）"""
    if len(left) != len(right):
        return False
    for (ax, ay), (bx, by) in zip(left, right):
        if abs(float(ax) - float(bx)) > tol or abs(float(ay) - float(by)) > tol:
            return False
    return True


def resolve(params, width, height):
    """把两档方向统一成 (源点, 目标点, note, error) —— 仿射 / 透视各写一份（不互相 import）。

    · error ⇒ 点填漏了（节点标红 + 日志写原因）；
    · note  ⇒ 恒等情形（源点与目标点都是图像四角，输出 = 原图），**不标红**；
    · 两个都 None ⇒ 正常，把 src / dst 交给算法。
    """
    src, error = src_points(params, width, height)
    if error:
        return None, None, None, error
    dst, error = dst_points(params, width, height, src=src)
    if error:
        return src, None, None, error
    # ★ 第 3 次修改：几何语义校验（顺序）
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
    """多边形面积（鞋带公式）—— 判「三点共线 / 四点退化」用"""
    total = 0.0
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


# ----------------------------------------------------------------------
# 算法
# ----------------------------------------------------------------------
def check_corners(points, count=COUNT, label="源点"):
    """★ 第 3 次修改：三点必须按「左上→右上→左下」摆（顺序错 ⇒ 报准确原因）。

    退化（三点共线 / 面积≈0）**不在这里报** —— 交给 `polygon_area` 那条，文案更准确。
    """
    pts = [(float(p[0]), float(p[1])) for p in (points or [])][:int(count)]
    if len(pts) < int(count):
        return None
    if polygon_area(pts) < 1e-6:
        return None
    tl, tr, bl = pts[0], pts[1], pts[2]
    if not (tl[0] < tr[0] and tl[1] < bl[1]):
        return "%s顺序不对（应为 左上→右上→左下）" % label
    return None


def affine(img, roi, params):
    """仿射变换，按 `变换类型` 分派：

    · 缩放 / 镜像 / 平移 ⇒ 自算 2×3 矩阵 + `warpAffine`（`build_matrix()`）；
    · 自定义 ⇒ 原来的 3 组对应点 → `getAffineTransform` → `warpAffine`（**逻辑一字未改**）。

    ROI 不参与（见文件头）；自定义档 `keep_size=True` ⇒ 输出与输入同尺寸；
    False ⇒ 输出 = 目标点的外接框（内容全保留，画布可能变大 / 变小）。
    """
    src_img = to_bgr(img)
    height, width = src_img.shape[:2]

    # ★ 第 5 次修改：前三档（缩放 / 镜像 / 平移）在这里就地返回；自定义继续往下走。
    if mode_of(params) != MODE_CUSTOM:
        matrix, size, border_name, interp_name, error = build_matrix(params, width, height)
        if error:
            return src_img.copy(), [{"__note__": error, "__error__": True}]
        border, border_value = border_mode(border_name)
        out = cv2.warpAffine(src_img, matrix, size,
                             flags=interp_flag(interp_name),
                             borderMode=border, borderValue=border_value)
        return out, []

    src, dst, note, error = resolve(params, width, height)
    if error:
        # ★ 第 2 次修改：`__note__` + `__error__` **两个都要**（引擎的 _result_note 只认前者）
        return src_img.copy(), [{"__note__": error, "__error__": True}]
    if note:
        return src_img.copy(), [{"__note__": note}]
    # 开头把点裁进图内（resolve 里已经夹过，这里幂等：也挡住手改方案文件写进来的越界值）
    src = _clamp_to_image(src, width, height)
    dst = _clamp_to_image(dst, width, height)
    if polygon_area(src) < 1e-6 or polygon_area(dst) < 1e-6:
        return src_img.copy(), [{"__note__": "对应点退化（三点共线），已跳过", "__error__": True}]

    matrix = cv2.getAffineTransform(np.float32(src), np.float32(dst))
    if not np.all(np.isfinite(matrix)):
        return src_img.copy(), [{"__note__": "对应点算不出有效矩阵，已跳过", "__error__": True}]
    det = float(matrix[0, 0]) * float(matrix[1, 1]) - float(matrix[0, 1]) * float(matrix[1, 0])
    if abs(det) < 1e-9:
        return src_img.copy(), [{"__note__": "对应点退化（矩阵不可逆），已跳过", "__error__": True}]

    size = (width, height)
    if not params.get(PREFIX + "_keep_size", True):
        xs = [p[0] for p in dst]
        ys = [p[1] for p in dst]
        x0, y0 = min(xs), min(ys)
        size = (max(1, int(round(max(xs) - x0))), max(1, int(round(max(ys) - y0))))
        # 目标点整体挪到画布左上（外接框之外的负坐标会被裁掉）
        matrix[0, 2] -= x0
        matrix[1, 2] -= y0

    border, border_value = border_mode(params.get(PREFIX + "_border", "黑"))
    out = cv2.warpAffine(src_img, matrix, size,
                         flags=interp_flag(params.get(PREFIX + "_interp")),
                         borderMode=border, borderValue=border_value)
    return out, []


def _run_affine(detector, img, roi, params):
    return affine(img, roi, params)


def format_affine(results):
    """日志文案（与 `ops/process/CropOps.py::format_crop` 同写法）：
    有 `__note__` 就返回它（出错 / 恒等提示都靠它），否则照旧「执行成功」。
    """
    for item in results or []:
        if isinstance(item, dict):
            if item.get("__note__"):
                return str(item["__note__"])
            if item.get("__error__"):
                return str(item.get("text", "仿射变换失败"))
    return "执行成功（图像已处理，下游可见）"


def validate_affine(params):
    """按 `变换类型` 校验：

    · 缩放 ⇒ 尺度 [0.01, 16]、宽高比 [0, 100]；· 平移 ⇒ 位移 [-4096, 4096]；
    · 镜像 / 自定义 ⇒ 走原来的"对应点"校验（夹进 [COORD_MIN, COORD_MAX]）。

    ★ 第 2 次修改：**没写过的点键不再补成 -1**（"键缺失 = 用默认角点"是窗口层的判据）。
    """
    fixed, notes = dict(params), []
    mode = mode_of(fixed)
    if mode == MODE_SCALE:
        fixed[SCALE_KEY] = clamp_float(
            read_float(fixed, SCALE_KEY, 1.0, "尺度", notes), 0.01, 16.0, "尺度", notes)
        fixed[ASPECT_KEY] = clamp_float(
            read_float(fixed, ASPECT_KEY, 0.0, "宽高比", notes), 0.0, 100.0, "宽高比", notes)
        return fixed, notes, []
    if mode == MODE_SHIFT:
        fixed[SHIFT_X_KEY] = clamp_int(
            read_int(fixed, SHIFT_X_KEY, 0, "X移动距离", notes), -4096, 4096, "X移动距离", notes)
        fixed[SHIFT_Y_KEY] = clamp_int(
            read_int(fixed, SHIFT_Y_KEY, 0, "Y移动距离", notes), -4096, 4096, "Y移动距离", notes)
        return fixed, notes, []
    for base in (DST_BASE, SRC_BASE):
        for index in range(1, COUNT + 1):
            for axis in ("x", "y"):
                key = "%s%d%s" % (base, index, axis)
                if key not in fixed:
                    continue
                fixed[key] = clamp_int(read_int(fixed, key, UNSET, "对应点", notes),
                                       COORD_MIN, COORD_MAX, "对应点", notes)
    return fixed, notes, []


def _point_specs(base, count, title, visible_when=None, enabled_when=None):
    """生成 count 组点的声明（每组 X / Y 两行）；标签写方位，一眼看出"哪个先摆"。

    :param visible_when: 行显隐条件（`GenericProcessDialog` 的 `visible_when`）
    :param enabled_when: 行**可编辑性**条件（第 5 次修改新增：自定义+摆正时目标点自动，
                         行仍显示但灰掉，避免"改了却不生效"的误导）
    """
    specs = []
    for index in range(1, count + 1):
        corner = CORNER_NAMES[index - 1] if index <= len(CORNER_NAMES) else str(index)
        for axis, axis_name in (("x", "X"), ("y", "Y")):
            options = {"min": 0, "max": COORD_MAX, "default": UNSET}
            if visible_when is not None:
                options["visible_when"] = visible_when
            if enabled_when is not None:
                options["enabled_when"] = enabled_when
            specs.append(("%s%d%s" % (base, index, axis),
                          "%s%d（%s）%s" % (title, index, corner, axis_name),
                          "int", options))
    return specs


AFFINE_SPECS = [
    {
        "name": "仿射变换",
        "run": _run_affine,
        # ★ 不用 ROI（整块「ROI区域」在参数窗口里不显示）。
        # ★ 第 5 次修改：「点选对应点」只在「自定义」档显示 —— mode_key / mode_value 由
        #   `ui\LineParamsDialog.py::_pick_mode_ok()` 读（其它档给的是参数，不需要点选）。
        "ui": {"roi": "none",
               "pick": {"count": COUNT, "src": SRC_BASE, "dst": DST_BASE,
                        "mode_key": MODE_KEY, "mode_value": MODE_CUSTOM}},
        "format_result": format_affine,
        "validate": validate_affine,
        "param_specs": (
            # ① 变换类型（★ 默认「自定义」= 老行为，老方案文件打开后完全不变）
            [(MODE_KEY, "变换类型", "combo",
              {"options": list(MODE_OPTIONS), "default": MODE_CUSTOM})]
            # ② 缩放档（尺度 + 宽高比，照 VM 表 1）
            + [(SCALE_KEY, "尺度", "float",
                {"min": 0.01, "max": 16.0, "default": 1.0, "decimals": 2,
                 "visible_when": (MODE_KEY, [MODE_SCALE])}),
               (ASPECT_KEY, "宽高比（0=自动）", "float",
                {"min": 0.0, "max": 100.0, "default": 0.0, "decimals": 3,
                 "visible_when": (MODE_KEY, [MODE_SCALE])})]
            # ③ 镜像档（照 VM 表 2）
            + [(MIRROR_KEY, "镜像方向", "combo",
                {"options": ["水平", "垂直", "水平垂直"], "default": "水平",
                 "visible_when": (MODE_KEY, [MODE_MIRROR])})]
            # ④ 平移档（照 VM 表 3；★ 正负号按本项目「图像平移」= 正 = 右 / 下，
            #    与 VM 相反，帮助文本已注明）
            + [(SHIFT_X_KEY, "X移动距离（正=右）", "int",
                {"min": -4096, "max": 4096, "default": 0,
                 "visible_when": (MODE_KEY, [MODE_SHIFT])}),
               (SHIFT_Y_KEY, "Y移动距离（正=下）", "int",
                {"min": -4096, "max": 4096, "default": 0,
                 "visible_when": (MODE_KEY, [MODE_SHIFT])})]
            # ⑤ 自定义档：方向 + 源点 + 目标点 + 保持原尺寸（原有那套，一字未改）
            + [(DIR_KEY, "变换方向", "combo",
                {"options": list(DIR_OPTIONS), "default": DIR_FIX,
                 "visible_when": (MODE_KEY, [MODE_CUSTOM])}),
               (SRC_TITLE_KEY, "源点", "label",
                {"text": SRC_TITLE, "visible_when": (MODE_KEY, [MODE_CUSTOM])})]
            + _point_specs(SRC_BASE, COUNT, "源点", visible_when=(MODE_KEY, [MODE_CUSTOM]))
            + [(DST_TITLE_KEY, "目标点", "label",
                {"text": DST_TITLE, "visible_when": (MODE_KEY, [MODE_CUSTOM]),
                 "enabled_when": (DIR_KEY, [DIR_MAP])})]
            # ★ 目标点：自定义档恒显示；但「摆正」时目标点是算子自动算的 ⇒ 灰掉不可改
            + _point_specs(DST_BASE, COUNT, "目标点",
                           visible_when=(MODE_KEY, [MODE_CUSTOM]),
                           enabled_when=(DIR_KEY, [DIR_MAP]))
            + [(PREFIX + "_keep_size", "保持原尺寸", "bool",
                {"default": True, "visible_when": (MODE_KEY, [MODE_CUSTOM])})]
            # ⑥ 跨档共用：插值 / 边界填充（缩放 + 自定义）
            + [(PREFIX + "_interp", "插值方式", "combo",
                {"options": ["最近邻", "线性", "立方"], "default": "线性",
                 "visible_when": (MODE_KEY, [MODE_SCALE, MODE_CUSTOM])}),
               (PREFIX + "_border", "边界填充", "combo",
                {"options": ["黑", "白", "边缘复制", "镜像"], "default": "黑",
                 "visible_when": (MODE_KEY, [MODE_SCALE, MODE_CUSTOM])})]
        ),
    },
]
