# -*- coding: utf-8 -*-
"""第 100 套：批次7 目标1-M7 —— 形态学 +4 / 滤波 +3 / 边缘 +1 扩档（旧档零回归）。

只测算法函数与声明表（不启动主窗口）：直接 import 三个节点的 `*_SPECS`。
"""
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

import cv2
import numpy as np

from ops.process.BlurOps import BLUR_SPECS, blur
from ops.process.EdgeExtractOps import EDGE_SPECS, edge
from ops.process.MorphologyOps import MORPHOLOGY_SPECS, morphology

PASS = 0
FAIL = 0
FAILED = []


def check(name, ok, detail=None):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("PASS  " + name)
    else:
        FAIL += 1
        FAILED.append(name)
        print("FAIL  " + name + ("" if detail is None else "  -> " + str(detail)))


def full(img):
    h, w = img.shape[:2]
    return (0, 0, w, h)


def spec_params(spec, overrides=None):
    out = {}
    for row in spec["param_specs"]:
        out[row[0]] = row[3].get("default")
    out.update(overrides or {})
    return out


def opt_names(spec, key):
    for row in spec["param_specs"]:
        if row[0] == key:
            return list(row[3]["options"])
    return []


MORPH = MORPHOLOGY_SPECS[0]
BLUR = BLUR_SPECS[0]
EDGE = EDGE_SPECS[0]


def run_morph(img, **kw):
    return morphology(img, full(img), spec_params(MORPH, kw))


def run_blur(img, **kw):
    return blur(img, full(img), spec_params(BLUR, kw))


def run_edge(img, **kw):
    return edge(img, full(img), spec_params(EDGE, kw))


def gray3(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


# ---------------- 测试图 ----------------
rng = np.random.RandomState(7)
BASE = rng.randint(0, 256, (48, 64, 3), dtype=np.uint8)
BASE = cv2.GaussianBlur(BASE, (5, 5), 0)          # 加点结构，边缘/滤波更有意义
LINE = np.zeros((40, 40, 3), np.uint8)
LINE[18:22, 4:36] = 255                            # 4 像素粗的白线（骨架用）

# ================= 1~3 零回归：旧档逐像素 =================
def ref_morph(gray_or_bgr, op, shape, ksize, iters):
    kernel = cv2.getStructuringElement(shape, (ksize, ksize))
    return cv2.morphologyEx(gray_or_bgr, op, kernel, iterations=iters)


kernel_rect = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
OPS = {"腐蚀": cv2.MORPH_ERODE, "膨胀": cv2.MORPH_DILATE, "开运算": cv2.MORPH_OPEN,
       "闭运算": cv2.MORPH_CLOSE, "梯度": cv2.MORPH_GRADIENT, "顶帽": cv2.MORPH_TOPHAT,
       "黑帽": cv2.MORPH_BLACKHAT}
ok = True
for name, opcode in OPS.items():
    got = run_morph(BASE, morph_op=name)
    want = cv2.morphologyEx(BASE, opcode, kernel_rect, iterations=1)
    if not np.array_equal(got, want):
        ok = False
        break
check("① 零回归：形态学旧 7 档逐像素与 cv2 一致", ok)

ok = True
for name, func in (("均值", lambda p: cv2.blur(p, (3, 3))),
                   ("中值", lambda p: cv2.medianBlur(p, 3)),
                   ("高斯", lambda p: cv2.GaussianBlur(p, (3, 3), 0.0))):
    got = run_blur(BASE, blur_type=name)
    want = func(BASE)
    if not np.array_equal(got, want):
        ok = False
        break
check("② 零回归：滤波旧 3 档逐像素与 cv2 一致", ok)

gray_base = gray3(BASE)
gx = cv2.convertScaleAbs(cv2.Sobel(gray_base, cv2.CV_16S, 1, 0, ksize=3))
gy = cv2.convertScaleAbs(cv2.Sobel(gray_base, cv2.CV_16S, 0, 1, ksize=3))
want_sobel = cv2.addWeighted(gx, 0.5, gy, 0.5, 0)
want_lap = cv2.convertScaleAbs(cv2.Laplacian(gray_base, cv2.CV_16S, ksize=3))
want_canny = cv2.Canny(gray_base, 50, 150)
ok = (np.array_equal(run_edge(BASE, edge_method="Sobel"), cv2.cvtColor(want_sobel, cv2.COLOR_GRAY2BGR))
      and np.array_equal(run_edge(BASE, edge_method="Laplacian"), cv2.cvtColor(want_lap, cv2.COLOR_GRAY2BGR))
      and np.array_equal(run_edge(BASE, edge_method="Canny"), cv2.cvtColor(want_canny, cv2.COLOR_GRAY2BGR)))
check("③ 零回归：边缘旧 3 档逐像素与 cv2 一致", ok)

# ================= 4 骨架 =================
skel = run_morph(LINE, morph_op="骨架")
sg = gray3(skel) > 0
# 2×2 全白块 = 四个平移版本**同时**为真（用 &= 求交，不能用 |=）
block = np.ones((sg.shape[0] - 1, sg.shape[1] - 1), bool)
for dy in (0, 1):
    for dx in (0, 1):
        block &= sg[dy:dy + sg.shape[0] - 1, dx:dx + sg.shape[1] - 1]
has_2x2 = bool(block.any())
check("④ 骨架：输出无 2×2 全白块（单像素宽）且线仍在",
      (not has_2x2) and int(sg.sum()) > 0, (has_2x2, int(sg.sum())))

# ================= 5 开-闭 / 闭-开 =================
oc = run_morph(BASE, morph_op="开-闭")
want_oc = ref_morph(ref_morph(BASE, cv2.MORPH_OPEN, cv2.MORPH_RECT, 3, 1),
                    cv2.MORPH_CLOSE, cv2.MORPH_RECT, 3, 1)
co = run_morph(BASE, morph_op="闭-开")
want_co = ref_morph(ref_morph(BASE, cv2.MORPH_CLOSE, cv2.MORPH_RECT, 3, 1),
                    cv2.MORPH_OPEN, cv2.MORPH_RECT, 3, 1)
check("⑤ 开-闭 = 闭(开)；闭-开 = 开(闭)（逐像素）",
      np.array_equal(oc, want_oc) and np.array_equal(co, want_co))

# ================= 6 击中击不中 =================
DOT = np.zeros((15, 15, 3), np.uint8)
DOT[7, 7] = 255
hm = gray3(run_morph(DOT, morph_op="击中击不中"))
hits = np.argwhere(hm > 0)
check("⑥ 击中击不中：黑底孤立白点 ⇒ 只命中该点", len(hits) == 1 and tuple(hits[0]) == (7, 7), hits.tolist())

PLAIN = np.zeros((15, 15, 3), np.uint8)
check("⑥b 击中击不中：无孤立点 ⇒ 全黑", int(gray3(run_morph(PLAIN, morph_op="击中击不中")).max()) == 0)

# ================= 7 双边 =================
bil = run_blur(BASE, blur_type="双边")
want_bil = cv2.bilateralFilter(BASE, 9, 75, 75)
check("⑦ 双边：与 cv2.bilateralFilter 逐像素一致", np.array_equal(bil, want_bil),
      int(np.abs(bil.astype(int) - want_bil.astype(int)).max()))

# ================= 8 非局部均值 =================
nlm = run_blur(BASE, blur_type="非局部均值")
want_nlm = cv2.fastNlMeansDenoisingColored(BASE, None, 10, 10, 7, 21)
check("⑧ 非局部均值：与 cv2.fastNlMeansDenoisingColored 一致", np.array_equal(nlm, want_nlm),
      int(np.abs(nlm.astype(int) - want_nlm.astype(int)).max()))


# ================= 9 导向滤波 =================
def ref_guided(img, r, eps):
    out = img.astype(np.float32)
    res = np.empty_like(out)
    for c in range(3):
        I = out[..., c]
        k = 2 * r + 1
        mean = cv2.boxFilter(I, -1, (k, k))
        var = cv2.boxFilter(I * I, -1, (k, k)) - mean * mean
        a = var / (var + eps)
        b = mean - a * mean
        ma = cv2.boxFilter(a, -1, (k, k))
        mb = cv2.boxFilter(b, -1, (k, k))
        res[..., c] = ma * I + mb
    return np.clip(res, 0, 255).astype(np.uint8)


gd = run_blur(BASE, blur_type="导向滤波")
want_gd = ref_guided(BASE, 8, 0.01)
check("⑨ 导向滤波：与 boxFilter 版手算差 ≤1",
      int(np.abs(gd.astype(int) - want_gd.astype(int)).max()) <= 1)
gd_big = run_blur(BASE, blur_type="导向滤波", blur_eps=0.1)
check("⑨b 导向滤波：eps 变大 ⇒ 更平滑（方差变小）",
      float(gd_big.var()) < float(gd.var()), (float(gd.var()), float(gd_big.var())))

# ================= 10 Scharr =================
sch = run_edge(BASE, edge_method="Scharr")
sgx = cv2.convertScaleAbs(cv2.Scharr(gray_base, cv2.CV_16S, 1, 0))
sgy = cv2.convertScaleAbs(cv2.Scharr(gray_base, cv2.CV_16S, 0, 1))
want_sch = cv2.addWeighted(sgx, 0.5, sgy, 0.5, 0)
check("⑩ Scharr：与 cv2.Scharr 合成逐像素一致",
      np.array_equal(sch, cv2.cvtColor(want_sch, cv2.COLOR_GRAY2BGR)))

# ================= 11 参数显隐 =================
def vw(spec, key):
    for row in spec["param_specs"]:
        if row[0] == key:
            return row[3].get("visible_when")
    return None


check("⑪ 形态学：骨架 / 击中击不中 隐藏核形状·核大小·迭代；开-闭 保留",
      vw(MORPH, "morph_ksize") is not None
      and "骨架" not in vw(MORPH, "morph_ksize")[1]
      and "击中击不中" not in vw(MORPH, "morph_ksize")[1]
      and "开-闭" in vw(MORPH, "morph_ksize")[1]
      and "开-闭" in opt_names(MORPH, "morph_op"))
check("⑪b 滤波：三个新档都有 visible_when（只在自己的档显示）",
      vw(BLUR, "blur_d") is not None and vw(BLUR, "blur_h") is not None
      and vw(BLUR, "blur_radius") is not None)
check("⑪c 边缘：低/高阈值仅 Canny，核大小仅 Sobel/Laplacian",
      vw(EDGE, "edge_low")[1] == ["Canny"] and set(vw(EDGE, "edge_ksize")[1]) == {"Sobel", "Laplacian"})

# ================= 12 下拉顺序 / 帮助 =================
check("⑫ 下拉顺序：旧档在前、新档追加",
      opt_names(MORPH, "morph_op")[:7] == ["腐蚀", "膨胀", "开运算", "闭运算", "梯度", "顶帽", "黑帽"]
      and opt_names(MORPH, "morph_op")[7:] == ["骨架", "开-闭", "闭-开", "击中击不中"]
      and opt_names(BLUR, "blur_type")[:3] == ["均值", "高斯", "中值"]
      and opt_names(BLUR, "blur_type")[3:] == ["双边", "非局部均值", "导向滤波"]
      and opt_names(EDGE, "edge_method") == ["Canny", "Sobel", "Laplacian", "Scharr"])

from core.help_texts import HELP as HELP_TEXTS

mh = HELP_TEXTS.get("形态学", "")
bh = HELP_TEXTS.get("滤波", "")
eh = HELP_TEXTS.get("边缘提取", "")
check("⑫b 帮助文本写清新档（骨架/开-闭/闭-开/击中击不中 · 双边/非局部均值/导向 · Scharr）",
      all(k in mh for k in ("骨架", "开-闭", "闭-开", "击中击不中"))
      and all(k in bh for k in ("双边", "非局部均值", "导向滤波"))
      and "Scharr" in eh)

print("\n合计：PASS %d  FAIL %d" % (PASS, FAIL))
if FAILED:
    print("失败项：")
    for name in FAILED:
        print("  - " + name)
sys.exit(0 if FAIL == 0 else 1)
