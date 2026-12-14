# -*- coding: utf-8 -*-
"""
节点能力注册表（数据流引擎的"节点契约"）。

为什么要单独拎一个文件出来：
    以前 main.py 里靠 `if node.name == "直线": ... elif node.name == "圆": ...`
    一边判断节点类型、一边跑算法、一边拼日志文案。加一个算子要改好几处，
    而且日志里的"检测到N条直线"是写死的（用户 2026.8 提过这个问题）。
    现在每个算子只在这里登记一次，主引擎、参数窗口、执行日志就都认识它。

数据流引擎的两条铁律，都在这里体现：

    1、数据层与渲染层分离
       run()  负责改"数据"（图像 + 结果数据）
       draw() 负责画"显示"（绿线、红圆……）
       draw() 画的东西永远不会回到数据层，所以下游模块不可能"看见"上游画的线。

    2、影响必须由算子声明
       kind = process（处理类，比如灰度）：输出图像和输入不一样，下游看得见；
       kind = detect （检测类，比如直线/圆）：输出图像就是输入图像（原样透传），
                                            只多产出一份结果数据。
       检测类想影响下游，只有一条合法通道：下游节点把"ROI创建"选成"继承"，
       引擎用 result_bbox() 把上游结果算成包围盒，当作下游的 ROI。

新增一个算子要做的事：
    1、写 run(detector, img, roi, params) -> (out_img, results)
       处理类必须返回一张新图（绝不能就地改传进来的 img，否则会污染上游）；
       检测类原样 `return img, results` 就行，连副本都不用建。
    2、写 draw(display_img, results, params)（只有检测类需要）
    3、写 format_result(results) 供执行日志用
    4、在 NODE_SPECS 里登记一行
"""


# 参数校验的公共零件（夹取 / 取奇数 / 读数字）：规则表本身写在下面各自的算子里，
# 零件抽出去是因为窗口层（LineParamsDialog）与引擎层（main.py::_execute_node）
# 都要用，而且各"分类 / 节点模块"不能反向 import 本文件（会循环导入）。

# ★ 批次6 目标3-M2：节点说明文本的集中文案表（纯数据、零依赖 ⇒ 不会引起循环导入）
from core import help_texts as _help_texts

# 全局图像源的标识：流程图的起点（就是用户导入的那一帧原图）
SOURCE_KEY = "__global_source__"# "图像源"参数 = 自动（沿连线继承上游的图像输出）
AUTO_SOURCE = "__auto__"


def is_bound_node(binding):
    """
    这个"图像源绑定值"是不是**某个上游节点对象**。

    绑定值只有三种：`None`（= 自动）· 字符串键（`SOURCE_KEY` / `AUTO_SOURCE` 这类）· 节点对象。
    为什么不写 `isinstance(binding, NodeItem)`：`NodeItem` 住在 `widgets/FlowChart.py`，
    那会让 `core/` **反向依赖 `widgets/`**（批次5 目标2 收尾时改掉，见《批次5 技术方案》§5.6）；
    按"节点对象一定带 name 与 params"来判断，效果一样、依赖方向干净。
    """
    return hasattr(binding, "name") and hasattr(binding, "params")

# 算子类型
KIND_PROCESS = "process"    # 处理类：会改写数据层图像
KIND_DETECT = "detect"      # 检测类：图像透传，只产出结果
KIND_SOURCE = "source"      # 图像源类：流程的起点，自己"造"图（读文件 / 当前图像 / 测试图），没有上游
KIND_SINK = "sink"          # 输出类：图像**原样透传**，只把结果送出去（写磁盘等）——M5「输出图像」


class NodeSpec(object):
    """一个算子的能力声明"""

    def __init__(self, name, kind, run, draw=None, format_result=None, whole_image_param=None,
                 param_specs=None, validate=None, help_text="", ui=None,
                 max_inputs=1, min_inputs=1, run_multi=None, wants_geo=False):
        """
        :param name: 算子名字（和左侧树、流程图上方框里的文字一致）
        :param kind: KIND_PROCESS 或 KIND_DETECT
        :param run: run(detector, img, roi, params) -> (out_img, results)
                    roi 是 (x, y, w, h)，都是原图坐标
        :param draw: draw(display_img, results, params)，只画显示层；处理类不需要
        :param format_result: format_result(results) -> str，执行日志"结果数据"那一列
        :param whole_image_param: 参数名。该参数为真时这个算子忽略 ROI、作用于整幅图，
                                  引擎会把它的 ROI 当成整图（做到"所见即所算"）。
                                  目前只有灰度用它（gray_full_image）。
        :param validate: 参数校验规则（批次4 目标4）：
                                 validate(params) -> (fixed_params, corrections, errors)
                                 与 param_specs 一起声明在这个算子里；None = 还没有规则（直接放行）。
                                 同一张规则表会被跑**两遍**：参数窗口一次（纠正 + 提示）、
                                 引擎 _execute_node 一次（纠正 + 挡住非法值），零件见 ParamRules.py。
        :param param_specs: 参数声明表（决定"参数窗口"长什么样），每一项是
                            (参数名, 界面中文名, 控件类型, 附加选项)；
                            int / float / combo / bool / file 五种控件类型。
                            · None = 这个算子走"专用参数窗口"（直线 / 圆 / 灰度）
                            · []   = 走通用窗口，但没有可调参数（取反）
                            · 有内容 = 通用窗口按这张表自动生成控件（决策 b）
        """
        self.name = name
        self.kind = kind
        self.run = run
        self.draw = draw
        self.format_result = format_result
        self.whole_image_param = whole_image_param
        # ★ 批次7 目标1-M1a 第 2 次修改：参数窗口的「UI 能力声明」（数据驱动，不在 dialog 里堆 if）
        #   ui["roi"] 取值：
        #     "full"      绘制 + 继承上游 + X/Y/W/H（缺省，老算子全是这个）
        #     "draw_only" 只显示「绘制」（去掉「继承上游」）
        #     "draw_sync" 只显示「绘制 / 框选」，X/Y/W/H 与「继承上游」都藏起来（图像裁剪用）
        #     "none"      整块「ROI 区域」隐藏
        self.ui = dict(ui or {})
        self.param_specs = param_specs
        self.validate = validate
        # ★ 批次6 目标3-M2：节点说明文本（帮助页用）。内容集中在 core/help_texts.py，
        #   这里只存"已经取到的那一段"，NodeSpec 的字段结构不变。
        self.help_text = help_text
        # ★ 批次7 目标1-M2：多输入端口的**能力声明**（缺省都是 1 = 老的「单输入」语义）
        #   · max_inputs：这个节点的输入点**最多**能接几条线（>1 = 允许连多路；
        #     main.py::_add_edge_to_page 按它决定「拒接还是放行」）
        #   · min_inputs：执行时**至少**要几路才算能算（不足 ⇒ 不执行 + 节点红 + 日志说明）
        #   · run_multi：多输入算子的执行入口 `run_multi(images, params) -> (out_img, results)`；
        #     为 None 时仍走老的 `run(detector, img, roi, params)`（20 个老算子一个字都不用改）
        self.max_inputs = int(max_inputs or 1)
        self.min_inputs = int(min_inputs or 1)
        self.run_multi = run_multi
        # ★ 批次7 目标3-M1：几何数据流内核的**能力声明**
        #   wants_geo=True ⇒ 引擎执行前把上游节点产出的 `geo` 包（点/线/圆）传进
        #   `run(detector, img, roi, params, geo=None)`；False（缺省）⇒ 老签名四参数，零改动。
        self.wants_geo = bool(wants_geo)

    @property
    def modifies_image(self):
        """
        这个算子的输出图像会不会和输入不一样。
        处理类 = True；图像源类 = True（它读出来的是新图）；检测类 = False（原样透传）；
        输出类（KIND_SINK）= False（**原样透传**，它只是把结果送出去）。
        main.py 在多上游时用它挑"真正产出新图像"的那一支当默认图像源
        —— 输出类必须算 False，否则"中间插一个输出节点"会被误当成真正改图的那一支。
        """
        return self.kind in (KIND_PROCESS, KIND_SOURCE)

    @property
    def is_flow_level(self):
        """
        这个节点的参数是不是**流程级配置**（不按图片归档）。

        起点节点（图片源 / 视频源 / 相机源）的"来源 / 路径"属于流程图本身；
        输出类节点（输出图像）的"输出目录 / 文件名"同理 —— 它们都不该跟着"当前是哪张图"变。
        必须跳过按图归档，否则用户换一张图之后这些参数会被清掉（见 main.py）。
        """
        return self.kind in (KIND_SOURCE, KIND_SINK)


# ----------------------------------------------------------------------
# 处理类算子
#
# 处理类（灰度 / 取反 / 滤波 / 二值化 / 形态学 / 边缘提取）的算法、参数表、
# 结果文案都放在各自节点文件里，本文件只在下面把它们的声明汇总成 NodeSpec
# （这样"加一个处理类算子"= 加一个节点文件 + main.ui 树里加一项，不用动引擎）。
# 检测类算子（直线 / 圆）同样"一个节点一个文件"：见 ops/detect/ 下的两个文件。
# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# 检测类算子：直线 / 圆（2026.10.14 起也是"一个节点一个文件"）
#
# 算法、引擎入口、显示层绘制、日志文案、参数校验、声明表都在各自文件里：
#     ops/detect/LineDetectOps.py    （LineDetector  + LINE_SPECS）
#     ops/detect/CircleDetectOps.py  （CircleDetector + CIRCLE_SPECS）
# 本文件只在下面把它们登记进注册表 —— 这样"改一个算子只动一个文件"。
# ----------------------------------------------------------------------
NODE_SPECS = {}


def _register_category(entries, kind):
    """
    把某个"分类模块"导出的声明表组装成 NodeSpec 登记进注册表。
    分类模块（各 `ops/*/` 下的节点文件）只导出声明、
    **不 import 本文件**，所以"注册表 ←→ 分类模块"不会循环导入。

    `draw` 也照传：检测类算子（人脸）要往显示层画框，2026.10.12 起允许分类模块声明它
    （原来是写死 None，只有本文件里手写的直线 / 圆能画）。
    """
    for entry in entries:
        NODE_SPECS[entry["name"]] = NodeSpec(
            name=entry["name"],
            kind=kind,
            run=entry["run"],
            draw=entry.get("draw"),
            format_result=entry.get("format_result"),
            whole_image_param=entry.get("whole_image_param"),
            param_specs=entry.get("param_specs"),
        ui=entry.get("ui"),   # ★ 参数窗口的 UI 能力声明（缺省 = full）
            max_inputs=entry.get("max_inputs", 1),   # ★ M2：多输入端口的能力声明
            min_inputs=entry.get("min_inputs", 1),
            run_multi=entry.get("run_multi"),
            wants_geo=entry.get("wants_geo", False),  # ★ 目标3-M1：几何数据流消费方
            validate=entry.get("validate"),      # 参数校验规则（批次4 目标4），没有就 None
            # ★ 批次6 目标3-M2：说明文本从核心文案表取（节点没写说明就是空串，不崩）
            help_text=_help_texts.HELP.get(entry["name"], ""),
        )


# 放在文件末尾 import：避免循环导入（注册表 ←→ 分类模块）
# 处理类 6 个节点（2026.10.14 起"一个节点一个文件"）
from ops.process.GrayOps import GRAY_SPECS
from ops.process.InvertOps import INVERT_SPECS
from ops.process.BlurOps import BLUR_SPECS
from ops.process.ThresholdOps import THRESHOLD_SPECS
from ops.process.MorphologyOps import MORPHOLOGY_SPECS
from ops.process.EdgeExtractOps import EDGE_SPECS
# ★ 批次7 目标1-M1a：5 个几何变换算子（一个节点一个文件）
from ops.process.ZoomOps import ZOOM_SPECS            # noqa: E402
from ops.process.RotateOps import ROTATE_SPECS        # noqa: E402
from ops.process.TranslateOps import TRANSLATE_SPECS  # noqa: E402
from ops.process.FlipOps import FLIP_SPECS            # noqa: E402
from ops.process.CropOps import CROP_SPECS            # noqa: E402
# ★ 批次7 目标1-M1b：仿射 / 透视（需点选交互，同样一节点一文件）
from ops.process.AffineOps import AFFINE_SPECS           # noqa: E402
from ops.process.PerspectiveOps import PERSPECTIVE_SPECS  # noqa: E402
# ★ 批次7 目标1-M2：多输入节点（两路图像运算）
from ops.process.ImageMathOps import IMAGE_MATH_SPECS      # noqa: E402
# ★ 批次7 目标1-M3：图像拼接（多输入 2~8 路）+ 图像叠加（固定 2 路）
from ops.process.StitchOps import STITCH_SPECS            # noqa: E402
from ops.process.BlendOps import BLEND_SPECS              # noqa: E402
from ops.process.EnhanceOps import ENHANCE_SPECS          # noqa: E402
from ops.process.NormalizeOps import NORMALIZE_SPECS      # noqa: E402
# ★ 批次6 目标1-M2b：「警告（测试用）」—— 只用于验证"出错变红 + 错误传播一跳"，不是业务算子
from ops.process.WarnOps import WARN_SPECS
# 图像源类（"采集"分组）：2026.10.14 起**一个节点一个文件**
from ops.source.ImageSourceOps import IMAGE_SOURCE_SPECS      # noqa: E402
from ops.source.VideoSourceOps import VIDEO_SOURCE_SPECS      # noqa: E402
from ops.source.CameraSourceOps import CAMERA_SOURCE_SPECS    # noqa: E402
from ops.sink.OutputOps import OUTPUT_SPECS    # noqa: E402
# 检测 / 识别类（树里合并成"检测识别"分组）：2026.10.12 目标5-M2 起**一个节点一个文件**
from ops.detect.FaceDetectOps import FACE_SPECS       # noqa: E402
from ops.color.ColorExtractOps import COLOR_SPECS     # noqa: E402
from ops.color.ColorSpaceOps import COLOR_SPACE_SPECS  # noqa: E402
from ops.color.ChannelMergeOps import CHANNEL_MERGE_SPECS  # noqa: E402
from ops.color.ChannelMathOps import CHANNEL_MATH_SPECS  # noqa: E402
# 检测类算子（直线 / 圆）：2026.10.14 起各自一个文件
from ops.detect.LineDetectOps import LINE_SPECS        # noqa: E402
from ops.detect.CircleDetectOps import CIRCLE_SPECS    # noqa: E402
# ★ 批次7 目标3-M1：定位（顶点查找）+ 配对测量（点点测量）
from ops.locate.VertexFindOps import VERTEX_FIND_SPECS      # noqa: E402
from ops.measure.PointToPointOps import POINT_TO_POINT_SPECS  # noqa: E402
# ★ 批次7 目标3-M2：直线查找（定位）
from ops.locate.LineFindOps import LINE_FIND_SPECS           # noqa: E402
# ★ 批次7 目标3-M2：点线测量（测量）
from ops.measure.PointLineOps import POINT_LINE_SPECS        # noqa: E402
# ★ 批次7 目标3-M3：圆查找（定位）+ 点圆测量（测量）
from ops.locate.CircleFindOps import CIRCLE_FIND_SPECS       # noqa: E402
from ops.locate.CaliperToolOps import CALIPER_TOOL_SPECS     # noqa: E402
from ops.measure.PointCircleOps import POINT_CIRCLE_SPECS     # noqa: E402

_register_category(GRAY_SPECS, KIND_PROCESS)         # 处理类：灰度
_register_category(INVERT_SPECS, KIND_PROCESS)       # 取反
_register_category(BLUR_SPECS, KIND_PROCESS)         # 滤波
_register_category(THRESHOLD_SPECS, KIND_PROCESS)    # 二值化
_register_category(MORPHOLOGY_SPECS, KIND_PROCESS)   # 形态学
_register_category(EDGE_SPECS, KIND_PROCESS)         # 边缘提取
# ★ 批次7 目标1-M1a：几何变换 5 个（都改图 ⇒ KIND_PROCESS）
_register_category(ZOOM_SPECS, KIND_PROCESS)         # 图像缩放
_register_category(ROTATE_SPECS, KIND_PROCESS)       # 图像旋转
_register_category(TRANSLATE_SPECS, KIND_PROCESS)    # 图像平移
_register_category(FLIP_SPECS, KIND_PROCESS)         # 图像镜像
_register_category(CROP_SPECS, KIND_PROCESS)         # 图像裁剪
# ★ 批次7 目标1-M1b：仿射变换 / 透视变换（都改图、都改尺寸 ⇒ KIND_PROCESS；不用 ROI）
_register_category(AFFINE_SPECS, KIND_PROCESS)       # 仿射变换
_register_category(PERSPECTIVE_SPECS, KIND_PROCESS)  # 透视变换
# ★ 批次7 目标1-M2：图像运算（max_inputs=2 / min_inputs=2 / run_multi）
_register_category(IMAGE_MATH_SPECS, KIND_PROCESS)   # 图像运算（多输入）
# ★ 批次7 目标1-M3：图像拼接 / 图像叠加（都改图 ⇒ KIND_PROCESS）
_register_category(STITCH_SPECS, KIND_PROCESS)       # 图像拼接（多输入 2~8）
_register_category(BLEND_SPECS, KIND_PROCESS)        # 图像叠加（多输入 2）
_register_category(ENHANCE_SPECS, KIND_PROCESS)      # 图像增强（四档一个节点，M4）
_register_category(NORMALIZE_SPECS, KIND_PROCESS)    # 图像归一化（三档一个节点，M5；要求灰度输入）
_register_category(WARN_SPECS, KIND_PROCESS)         # 警告（测试用，M2b 夹具）
_register_category(IMAGE_SOURCE_SPECS, KIND_SOURCE)    # 图片源
_register_category(VIDEO_SOURCE_SPECS, KIND_SOURCE)    # 视频源
_register_category(CAMERA_SOURCE_SPECS, KIND_SOURCE)   # 相机源
_register_category(OUTPUT_SPECS, KIND_SINK)       # 输出类：输出图像（M5）
# 识别类的 kind 由"它到底改不改图"决定（分组是功能心智，kind 是引擎语义，两者不必一致）：
_register_category(FACE_SPECS, KIND_DETECT)       # 人脸：不改图，只产出人脸框（检测类）
_register_category(COLOR_SPECS, KIND_PROCESS)     # 颜色提取：改图（阈值外置黑），下游看得见（处理类）
_register_category(COLOR_SPACE_SPECS, KIND_PROCESS)  # 颜色空间转换（批次7 目标2-M1）
_register_category(CHANNEL_MERGE_SPECS, KIND_PROCESS)  # 通道合并（批次7 目标2-M2，3 路输入）
_register_category(CHANNEL_MATH_SPECS, KIND_PROCESS)   # 通道运算（批次7 目标2-M3，同图通道间）
_register_category(LINE_SPECS, KIND_DETECT)      # 直线：不改图，只出线段（检测类）
_register_category(CIRCLE_SPECS, KIND_DETECT)    # 圆：不改图，只出圆（检测类）
# ★ 批次7 目标3-M1：定位/测量两个新树干（都不改图 ⇒ KIND_DETECT）
#   · 顶点查找：内置卡尺找边缘点 → 顶点；同时输出 geo（供下游测量）
#   · 点点测量：消费上游 geo（wants_geo=True）
_register_category(VERTEX_FIND_SPECS, KIND_DETECT)     # 顶点查找（定位）
_register_category(POINT_TO_POINT_SPECS, KIND_DETECT)  # 点点测量（测量）
_register_category(LINE_FIND_SPECS, KIND_DETECT)      # 直线查找（定位，M2）
_register_category(POINT_LINE_SPECS, KIND_DETECT)     # 点线测量（测量，M2）
_register_category(CIRCLE_FIND_SPECS, KIND_DETECT)    # 圆查找（定位，M3）
_register_category(CALIPER_TOOL_SPECS, KIND_DETECT)   # 卡尺工具（定位，M4）
_register_category(POINT_CIRCLE_SPECS, KIND_DETECT)   # 点圆测量（测量，M3）


def node_level_param_keys(spec):
    """
    这个算子声明了哪些"**节点级参数**"（不按图片归档：换图 / 换视频 / 换页都保持不变）。

    声明方式：`param_specs` 里那一项 options 写 `"per_node": True`。
    现在只有「人脸」的级联文件用它 —— 用户 2026.10.12 实测报："更换图片后级联文件需要重新导入，
    可能是每幅图片的参数设置会重置导致……我希望这个人脸识别节点的级联文件每幅图都可以使用，
    不会更换图片后就重置。但是其他的节点的参数需要保持原样，每幅图片独立参数。"

    为什么级联文件该是节点级：它是"**这个节点用哪个模型文件**"的配置，
    跟"当前打开的是哪张图"没有任何关系；而缩放步长 / 邻居数 / 最小尺寸那些**调参**参数，
    用户明确要求"其他参数保持原样、每幅图独立" ⇒ 它们照旧按图片归档。

    :return: set（键名集合）；没有声明就返回空集合
    """
    keys = set()
    for entry in getattr(spec, "param_specs", None) or []:
        try:
            key, _label, _kind, options = entry
        except (TypeError, ValueError):
            # 声明表写坏了一项：跳过它，不要让参数窗口 / 引擎跟着崩
            continue
        if isinstance(options, dict) and options.get("per_node"):
            keys.add(key)
    return keys


def get_spec(name):
    """
    取算子的能力声明。
    :return: NodeSpec；返回 None 表示这个模块还没实现
             （引擎会原样透传图像、并在日志里如实写"模块未实现"，不再假装成功）
    """
    return NODE_SPECS.get(name)


def is_implemented(name):
    """
    这个模块实现了吗？
    （2026.10.12 目标5-M2 起："识别"分组的人脸 / 颜色提取都实现了 —— 树上每一项都有算子）
    """
    return name in NODE_SPECS


def result_bbox(results):
    """
    把一串结果算成"原图坐标"下的包围盒，供下游节点"ROI 继承"使用。

    支持两种结果格式（和 Detector 的输出一致）：
        直线：(x1, y1, x2, y2)  端点
        圆：  (cx, cy, r)       圆心 + 半径

    :return: (x, y, w, h)；没有任何可用结果时返回 None
    """
    xs = []
    ys = []
    for item in results or []:
        if not isinstance(item, (tuple, list)):
            continue
        if len(item) == 4:
            x1, y1, x2, y2 = item
            xs.extend([x1, x2])
            ys.extend([y1, y2])
        elif len(item) == 3:
            cx, cy, r = item
            xs.extend([cx - r, cx + r])
            ys.extend([cy - r, cy + r])
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
