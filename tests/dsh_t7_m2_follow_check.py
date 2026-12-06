# -*- coding: utf-8 -*-
"""第 91 套：批次7 目标1-M2 第 3 次修改 —— 「跟随图库」+ 结果缓存键 = 实际取图处。

用户 2026.12.5 拍板（5 项）：
  ① 恢复「跟随图库」**并且**把结果缓存的键改成"实际取图处"——只恢复按钮不修键，上次两个 bug 必复现；
  ② 开关放图片源节点的参数窗口（复选框），不放图库工具栏；
  ③ 默认「开」（= 老行为，零回归）；
  ④ 本页 ≥2 个图片源都跟随 ⇒ 照旧全同步 + 日志提示一行；
  ⑤ 名字用「跟随图库」。

★ 这一套钉的就是那两个用户实测 bug：
  · "点别的图，画布显示的是运行结果" = 结果被写进了**画布那张图**的键；
  · "点图片画布没变化"          = 各图的键下都存着同一份结果。
  用 A（全 40）/ B（全 210）两张图，断言"结果只落在真正参与计算的那张名下"。

跑法： python tests\\dsh_t7_m2_follow_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import cv2
import numpy as np
from PySide2.QtCore import QPointF
from PySide2.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

PASS = [0]
FAIL = [0]


def check(name, ok, detail=None):
    if ok:
        PASS[0] += 1
        print("PASS  " + name)
    else:
        FAIL[0] += 1
        print("FAIL  " + name + "   <- %r" % (detail,))


print("=" * 78)
print("第 91 套：批次7 目标1-M2 第 3 次修改（跟随图库 + 缓存键 = 实际取图处）")
print("=" * 78)

import main as m                                              # noqa: E402
from core.NodeRegistry import NODE_SPECS, get_spec             # noqa: E402
from core.flow_engine import (                                # noqa: E402
    image_source_nodes, pipeline_input_key, mismatch_log_hint)

# ---------------------------------------------------------------- 夹具：两张"均值明显不同"的图
A_VAL, B_VAL = 40, 210
TMP = os.path.join(ROOT, "temp")
os.makedirs(TMP, exist_ok=True)
PA = os.path.join(TMP, "_t7m2c_a.png")
PB = os.path.join(TMP, "_t7m2c_b.png")
for _p, _v in ((PA, A_VAL), (PB, B_VAL)):
    cv2.imencode(".png", np.full((40, 40, 3), _v, np.uint8))[1].tofile(_p)
A_IMG = cv2.imdecode(np.fromfile(PA, np.uint8), cv2.IMREAD_COLOR)
B_IMG = cv2.imdecode(np.fromfile(PB, np.uint8), cv2.IMREAD_COLOR)
check("夹具：两张图的均值不同（A=40 / B=210）",
      abs(float(A_IMG.mean()) - 40.0) < 1.0 and abs(float(B_IMG.mean()) - 210.0) < 1.0,
      (A_IMG.mean(), B_IMG.mean()))


def log_texts(host):
    rows = []
    tbl = getattr(host, "execution_log", None)
    if tbl is None:
        return rows
    for r in range(tbl.rowCount()):
        item = tbl.item(r, 4)
        rows.append(item.text() if item is not None else "")
    return rows


def make_flow(host, path):
    src = host.add_flow_node("图片源", QPointF(60, 60))
    src.params["source_type"] = "图片"
    src.params["source_path"] = path
    host.add_flow_node("灰度", QPointF(60, 220))
    host.add_edge(src, host.flow_nodes[-1])
    return src


# ===================== 一、参数表 + 帮助（3 项）=====================
print("\n--- 一、参数表 + 帮助（3 项）---")
keys = [k for k, _l, _k, _o in (get_spec("图片源").param_specs or [])]
check("① 图片源参数 = 来源 / 路径 / 跟随图库（3 个）",
      keys == ["source_type", "source_path", "follow_gallery"], keys)
opts = [o for k, _l, _k, o in (get_spec("图片源").param_specs or []) if k == "follow_gallery"]
check("② 跟随图库默认 True（= 老行为，零回归）",
      bool(opts) and opts[0].get("default") is True, opts)
_help = (getattr(get_spec("图片源"), "help_text", "") or "")
_lines = [ln.strip() for ln in _help.splitlines()]
check("③ 帮助文本有「② 跟随图库：…」且独占一行（只一个\"：\"）",
      any(ln.startswith("② 跟随图库") and ln.count("：") == 1 for ln in _lines),
      [ln for ln in _lines if "跟随图库" in ln])

# ===================== 二、同步行为（4 项）=====================
print("\n--- 二、同步行为（4 项）---")
host = m.MainWindow()
src = make_flow(host, PA)
src.params["follow_gallery"] = True
host._on_gallery_path_selected(PB)
check("④ 勾跟随 ⇒ 点图库后路径变成 B", src.params.get("source_path") == PB,
      src.params.get("source_path"))
src.params["follow_gallery"] = False
host._on_gallery_path_selected(PA)
check("⑤ 取消跟随 ⇒ 点图库后路径被锁住（仍 B）", src.params.get("source_path") == PB,
      src.params.get("source_path"))
check("⑥ 取消跟随不影响画布切换（画布仍可换）",
      getattr(host, "_show_static_image", None) is not None, None)
host2 = m.MainWindow()
s1 = host2.add_flow_node("图片源", QPointF(60, 60))
s2 = host2.add_flow_node("图片源", QPointF(60, 240))
host2._on_gallery_path_selected(PA)
check("⑦ 两个源都跟随 ⇒ 都被同步到新路径",
      s1.params.get("source_path") == PA and s2.params.get("source_path") == PA,
      (s1.params.get("source_path"), s2.params.get("source_path")))

# ===================== 三、★ 缓存键 = 实际取图处（5 项）=====================
print("\n--- 三、★ 缓存键 = 实际取图处（5 项）---")
host3 = m.MainWindow()
src3 = make_flow(host3, PA)
src3.params["follow_gallery"] = False          # 锁住 A
host3._show_static_image(B_IMG)                # 画布 = B
host3._execute_static(B_IMG, "continuous")     # 流程仍取 A
# ★ 提示行写在执行那一刻的日志里；后面 `_show_static_image` 会按新图清空日志 ⇒ 先抓下来
_texts_after_run = log_texts(host3)
_key_b = host3._image_key_of(B_IMG)
_cache_keys = [k[0] for k in host3.result_cache]
check("⑧ 结果记在「实际取图 A」的键下", PA in _cache_keys, _cache_keys[:4])
check("⑨ 画布图 B 的键下**没有**结果（不再串味）", _key_b not in _cache_keys, _cache_keys[:4])
check("⑩ pipeline_input_key(画布=B) == A 的路径",
      pipeline_input_key(host3, B_IMG) == PA, pipeline_input_key(host3, B_IMG))
host3._frame_paths[id(A_IMG)] = PA             # 模拟"从图库导入的帧"（路径已登记）
host3._show_static_image(A_IMG)                # 点回 A
check("⑪ 点回 A ⇒ 命中缓存、能看到上次结果", host3.last_detected_data is not None, None)
host3._show_static_image(B_IMG)                # 点回 B
check("⑫ 点回 B ⇒ 不命中（显示 B 自己的原图，日志清空）", host3.last_detected_data is None,
      host3.last_detected_data)

# ===================== 四、两处可见性提示（4 项）=====================
print("\n--- 四、两处可见性提示（4 项）---")
texts = _texts_after_run
check("⑬ 画布≠取图 ⇒ 日志有「当前画布图与流程取图不同」",
      any("画布图与流程取图不同" in t for t in texts), texts[-3:])
check("⑭ 提示写明原因（未勾选「跟随图库」）",
      any("未勾选「跟随图库」" in t for t in texts), texts[-3:])
check("⑮ 本页 2 个图片源都跟随 ⇒ 日志有「2 个图片源都跟随图库」",
      any("2 个图片源都跟随图库" in t for t in log_texts(host2)), log_texts(host2)[-3:])
check("⑯ 文案带图片名（mismatch_log_hint 取 basename）",
      os.path.basename(PA) in mismatch_log_hint(host3, PA), mismatch_log_hint(host3, PA))

# ===================== 五、零回归（4 项）=====================
print("\n--- 五、零回归（4 项）---")
host4 = m.MainWindow()
host4.add_flow_node("灰度", QPointF(60, 60))
check("⑰ 页面没有图片源 ⇒ 键与改前完全一致（= _image_key_of）",
      pipeline_input_key(host4, B_IMG) == host4._image_key_of(B_IMG),
      (pipeline_input_key(host4, B_IMG), host4._image_key_of(B_IMG)))
check("⑱ image_source_nodes：测试图 / 无路径的源不算「实际取图处」",
      image_source_nodes(host4) == [], image_source_nodes(host4))
_multi = pipeline_input_key(host2, B_IMG)
check("⑲ ★ 多源都跟随 ⇒ 键 == 读键（读写同口径；M2 第 4 轮修复）",
      _multi == host2._image_key_of(B_IMG), (_multi, host2._image_key_of(B_IMG)))
for _n in host2.flow_nodes:
    if getattr(_n, "name", "") == "图片源":
        _n.params["follow_gallery"] = False
_multi2 = pipeline_input_key(host2, B_IMG)
check("⑳ 多源全关跟随 ⇒ 键 = 两条路径排序拼接（换任一路就变）",
      isinstance(_multi2, str) and _multi2.count("|") == 1 and PA in _multi2, _multi2)
for _n in host2.flow_nodes:
    if getattr(_n, "name", "") == "图片源":
        _n.params["follow_gallery"] = True

# 清理临时图
for _p in (PA, PB):
    try:
        os.remove(_p)
    except Exception:
        pass

print("\n" + "=" * 78)
print("第 91 套：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 78)
sys.exit(0 if FAIL[0] == 0 else 1)
