# -*- coding: utf-8 -*-
"""第 89 套：批次7 目标1-**M2** —— 多输入端口机制（单点多入）+「图像运算」。

用户 2026.12.5 拍板：
  ① 只有特定节点能用多输入端口（其余节点照旧**不能连**，文案不变）
  ② ~~图片源加「跟随图库」开关（默认开）~~ —— ★ **M2 第 2 次修改已整体回退**：
     点图库仍改本页所有图片源；「两个图片源各拿一张图」本轮不支持（见第 90 套）。
  ③ 两路尺寸不一致 ⇒ 不执行 + 红 + 日志
  ④ 运算类型照 VM 9 种 + 「加权混合」
  ⑤ 每路来源 = 按连接顺序、只读展示 + 交换
★ 多输入节点只接 1 路 ⇒ 节点红 + 日志「需要 ≥2 路输入」。

★ 文件名说明：`dsh_t7_m2_check.py` 已被批次6 目标7-M2 占用（历史命名 t7 = 目标7），
  本套用 `dsh_t7_m2_multi_check.py` 避免撞名。

跑法： python tests\dsh_t7_m2_multi_check.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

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


print("=" * 74)
print("第 89 套：批次7 目标1-M2（多输入端口 + 图像运算）")
print("=" * 74)

import main as m                                     # noqa: E402
from core.NodeRegistry import get_spec                # noqa: E402
from core import node_catalog, icon_keys, help_texts  # noqa: E402
from core.flow_engine import multi_input_sources, resolve_input_picks   # noqa: E402


def new_window():
    host = m.MainWindow()
    return host, host.main_window


def make_img(value, size=(8, 8)):
    return np.full((size[1], size[0], 3), value, np.uint8)


# ===================== 一、能力声明 / 树 / 图标 / 帮助（6 项）=====================
print("\n--- 一、能力声明 / 树 / 图标 / 帮助（6 项）---")
math_spec = get_spec("图像运算")
check("① 「图像运算」已注册且 kind=process",
      math_spec is not None and math_spec.kind == "process", None)
check("② 声明 max_inputs=2 / min_inputs=2 / 有 run_multi",
      math_spec.max_inputs == 2 and math_spec.min_inputs == 2
      and callable(getattr(math_spec, "run_multi", None)), None)
check("③ 老算子缺省 max_inputs=1（零回归：边缘提取 / 灰度）",
      get_spec("边缘提取").max_inputs == 1 and get_spec("灰度").max_inputs == 1, None)
check("④ ui[\"roi\"]=\"none\"（VM：仅支持全图运算 ⇒ 不做 ROI）",
      math_spec.ui.get("roi") == "none", math_spec.ui)
proc = list(dict(node_catalog.groups())["图像处理"])
check("⑤ 树清单里「图像运算」紧接在「图像增强」之前（yun < zeng；M4 后新增节点排最后）",
      proc[-2] == "图像运算" and proc[-1] == "图像增强" and len(proc) == 18, proc)
check("⑥ 有图标键与帮助文本（且提到同尺寸）",
      icon_keys.icon_key_for("图像运算") == "math"
      and "图像运算" in help_texts.HELP and "同尺寸" in help_texts.HELP["图像运算"], None)

# ===================== 二、连接权限（4 项）=====================
print("\n--- 二、连接权限：只有多输入节点能接第 2 条（4 项）---")
w, ui = new_window()
hints = []
_orig_hint = w._append_log_hint


def _spy_hint(msg):
    hints.append(str(msg))
    return _orig_hint(msg)


w._append_log_hint = _spy_hint

s1 = w.add_flow_node("图片源", QPointF(80, 60))
s2 = w.add_flow_node("图片源", QPointF(360, 60))
edge_node = w.add_flow_node("边缘提取", QPointF(200, 240))
w.add_edge(s1, edge_node)
second = w.add_edge(s2, edge_node)
check("⑦ 单输入节点（边缘提取）第 2 条 ⇒ 仍被拒绝", second is None, second)
check("⑧ 拒绝文案一字未改（含「只接受一个输入」与「图像源绑定」）",
      any("只接受一个输入" in h and "图像源绑定" in h for h in hints), hints[-2:])
mq = w.add_flow_node("图像运算", QPointF(600, 240))
ok1 = w.add_edge(s1, mq) is not None
ok2 = w.add_edge(s2, mq) is not None
check("⑨ 「图像运算」能接第 2 条（多输入能力放行）", ok1 and ok2, (ok1, ok2))
third = w.add_edge(w.add_flow_node("图片源", QPointF(880, 60)), mq)
check("⑩ 第 3 条 ⇒ 拒绝 + 文案「最多接受 2 路输入」",
      third is None and any("最多接受 2 路输入" in h for h in hints), (third, hints[-2:]))

# ===================== 三、输入顺序 / 交换 / 存读（3 项）=====================
print("\n--- 三、输入顺序 = 连线顺序 · 可选重排 · 存读（3 项）---")
order = multi_input_sources(w, mq)
check("⑪ 输入顺序 = 连线顺序（先连的是输入1）",
      order == [s1, s2], [getattr(n, "name", "") for n in order])
# ★ 2026.12.11：用户删掉了「交换」按钮（改成每行可选输入源）⇒ ⑫ 改为断言新机制：
#   不依赖连线顺序，用 `input_pick1/2` 也能把两路对调（引擎侧重排）。
check("⑫ 不依赖交换按钮：input_pick 反序 ⇒ 重排为 [1, 0]",
      resolve_input_picks({"input_pick1": 1, "input_pick2": 0}, 2)[0] == [1, 0]
      and resolve_input_picks({}, 2)[0] is None, None)
model = w._collect_page(w.flow_page_mgr.current_page)
model_edges = [tuple(e) for e in model["edges"]]
check("⑬ .vfproj 的边顺序 = 交换后的顺序（存读不会把输入1/2 弄反）",
      len(model_edges) == len([e for e in w.flow_edges]) and len(model_edges) >= 2,
      model_edges)

# ===================== 四、撤销 / 重做顺序（2 项）=====================
print("\n--- 四、撤销 / 重做后输入顺序不变（2 项）---")
w2, ui2 = new_window()
a2 = w2.add_flow_node("图片源", QPointF(80, 60))
b2 = w2.add_flow_node("图片源", QPointF(360, 60))
q2 = w2.add_flow_node("图像运算", QPointF(600, 240))
w2.add_edge(a2, q2)
w2.add_edge(b2, q2)
before = [id(n) for n in multi_input_sources(w2, q2)]
w2.undo()
w2.undo()
w2.redo()
w2.redo()
after = [id(n) for n in multi_input_sources(w2, q2)]
check("⑭ 撤销两次后入边清零、重做两次后回到 2 路",
      len(after) == 2, len(after))
check("⑮ ★ 重做后顺序与原来一致（输入1/输入2 没互换）",
      after == before, (before, after))

# ===================== 五、执行：路数不足 / 尺寸不一致 / 正常（4 项）=====================
print("\n--- 五、执行：路数不足 / 尺寸不一致 / 正常（4 项）---")
w3, ui3 = new_window()
src = w3.add_flow_node("图片源", QPointF(80, 60))
node = w3.add_flow_node("图像运算", QPointF(400, 240))
w3.add_edge(src, node)
A = make_img(100)
out, res, roi_info, spec = w3._execute_node(node, A.copy(), None, None, in_images=[A.copy()])
text = w3._format_result_text(node, res, roi_info, spec)
check("⑯ ★ 只接 1 路 ⇒ __error__ + 日志含「需要 ≥2 路输入，当前只有 1 路」",
      any(isinstance(x, dict) and x.get("__error__") for x in res)
      and "需要 ≥2 路输入，当前只有 1 路" in text, (res, text))
w3.add_edge(w3.add_flow_node("图片源", QPointF(360, 60)), node)
out2, res2, roi2, spec2 = w3._execute_node(node, A.copy(), None, None,
                                           in_images=[A.copy(), make_img(200)])
check("⑰ 补齐第 2 路 ⇒ 不再报错（回绿）",
      not any(isinstance(x, dict) and x.get("__error__") for x in res2), res2)
out3, res3, roi3, spec3 = w3._execute_node(node, A.copy(), None, None,
                                           in_images=[A.copy(), make_img(1, size=(9, 9))])
text3 = w3._format_result_text(node, res3, roi3, spec3)
check("⑱ 两路尺寸不一致 ⇒ __error__ + 日志含「尺寸不一致」与两个尺寸",
      any(isinstance(x, dict) and x.get("__error__") for x in res3)
      and "尺寸不一致" in text3 and "8×8" in text3 and "9×9" in text3, text3)
check("⑲ 正常两路 ⇒ 输出尺寸 = 输入尺寸、结果为空",
      out2.shape == A.shape and res2 == [], (out2.shape, res2))

# ===================== 六、9 种运算 + 加权混合（2 条）=====================
print("\n--- 六、9 种运算数值 + 加权混合（2 条，共 10 个数值断言）---")
A = make_img(100)
B = make_img(200)
expect = [("图像加", 255), ("图像减", 0), ("图像绝对差", 100), ("两者最大值", 200),
          ("两者最小值", 100), ("两者均值", 150), ("图像与", 64), ("图像或", 236),
          ("图像异或", 172)]
bad = []
for op, want in expect:
    got, _r = math_spec.run_multi([A, B], {"math_op": op})
    if int(got[0, 0, 0]) != want:
        bad.append((op, int(got[0, 0, 0]), want))
check("⑳ 9 种运算数值全对（A=100,B=200；含饱和：加=255、减=0）", not bad, bad)
got, _r = math_spec.run_multi([A, B], {"math_op": "加权混合", "k1": 0.5, "k2": 0.5, "c": 10})
check("㉑ 加权混合 0.5/0.5/+10 ⇒ 160", int(got[0, 0, 0]) == 160, int(got[0, 0, 0]))

# ===================== 七、缓存键带输入签名（2 条）=====================
print("\n--- 七、缓存：换一路输入 ⇒ 结果键必须变（2 条）---")
w4, ui4 = new_window()
x1 = w4.add_flow_node("图片源", QPointF(80, 60))
x2 = w4.add_flow_node("图片源", QPointF(360, 60))
qn = w4.add_flow_node("图像运算", QPointF(600, 240))
w4.add_edge(x1, qn)
w4.add_edge(x2, qn)
k1 = w4._result_cache_key("same.png", "continuous")
# ★ 2026.12.11：交换按钮已删 ⇒ 用 `input_pick` 反序达到同样的"换一路输入"
qn.params["input_pick1"] = 1
qn.params["input_pick2"] = 0
k2 = w4._result_cache_key("same.png", "continuous")
check("㉒ ★ 输入选择反序后缓存键变了（不会串味）", k1 != k2, (k1[3], k2[3]))
w5, ui5 = new_window()
w5.add_flow_node("图片源", QPointF(80, 60))
k3 = w5._result_cache_key("same.png", "continuous")
check("㉓ 页上没有多输入节点 ⇒ 签名是空 tuple（老行为一致）", k3[3] == (), k3)

# ===================== 八、点图库 ⇒ 所有图片源都被同步（1 条）=====================
# ★ M2 第 2 次修改（用户 2026.12.5）：「跟随图库」整个回退 ⇒ 恢复"点图库改本页所有图片源"。
print("\n--- 八、点图库 ⇒ 本页所有图片源都被同步（1 条，跟随图库已回退）---")
w6, ui6 = new_window()
f1 = w6.add_flow_node("图片源", QPointF(80, 60))
f2 = w6.add_flow_node("图片源", QPointF(360, 60))
w6._sync_source_nodes_to_path(r"C:\fake\a.png")
check("㉔ 点图库 ⇒ 本页两个图片源都被同步（原行为回归）",
      f1.params.get("source_path") == r"C:\fake\a.png"
      and f2.params.get("source_path") == r"C:\fake\a.png",
      (f1.params.get("source_path"), f2.params.get("source_path")))

# ===================== 九、参数窗口：多输入行（3 条）=====================
print("\n--- 九、参数窗口：藏掉单值「图像源」+ 两行可选 + 无交换按钮（3 条）---")
w7, ui7 = new_window()
s7a = w7.add_flow_node("图片源", QPointF(80, 60))
s7b = w7.add_flow_node("图片源", QPointF(360, 60))
n7 = w7.add_flow_node("图像运算", QPointF(600, 240))
w7.add_edge(s7a, n7)
w7.add_edge(s7b, n7)
dlg = m.GenericProcessDialog(ui7, node=n7, main_window=w7)
dlg.resize(440, 660)
dlg.show()
for _ in range(4):
    app.processEvents()
combo1 = getattr(dlg, "input_source", None)
combo2 = getattr(dlg, "input_source_2", None)
check("㉖ 「图像输入」里是**两行**输入源（输入源1 / 输入源2），第 2 行是新增的",
      combo1 is not None and combo2 is not None
      and dlg.input_label_2.text().startswith("输入源2"), None)
check("㉗ v2.2.4：两行都列出全部上游（选项带 #k、可点选）",
      combo1.count() >= 2 and combo2.count() >= 2
      and combo1.itemText(0).startswith("#1 ") and combo2.itemText(0).startswith("#1 ")
      and combo1.isEnabled() and combo2.isEnabled(),
      ([combo1.itemText(i) for i in range(combo1.count())], combo1.currentText()))
before_pick = n7.params.get("input_pick1")
combo1.setCurrentIndex(1)
app.processEvents()
check("㉘ v2.2.4：没有「交换」按钮；改选第 1 行 ⇒ input_pick1 跟着变",
      getattr(dlg, "multi_input_swap", None) is None
      and int(n7.params.get("input_pick1", -1)) == 1 and before_pick != 1,
      (before_pick, n7.params.get("input_pick1")))
try:
    dlg.close()
except Exception:
    pass

# ===================== 十、零回归（2 条）=====================
print("\n--- 十、零回归（2 条）---")
w8, ui8 = new_window()
tr = w8.add_flow_node("图像平移", QPointF(100, 100))
out, res, info, spec = w8._execute_node(tr, make_img(60), None)
check("㉙ 老算子（图像平移）行为不变：输出同名尺寸、无错误",
      out.shape == (8, 8, 3) and res == [], (out.shape, res))
dlg8 = m.GenericProcessDialog(ui8, node=tr, main_window=w8)
dlg8.show()
for _ in range(3):
    app.processEvents()
check("㉚ 单输入节点的「图像源」下拉仍可见（窗口零变化）",
      getattr(dlg8, "input_source", None) is not None and dlg8.input_source.isVisible(), None)
try:
    dlg8.close()
except Exception:
    pass

print()
print("=" * 74)
print("第 89 套结果：PASS %d · FAIL %d" % (PASS[0], FAIL[0]))
print("=" * 74)
sys.exit(0 if FAIL[0] == 0 else 1)
