# -*- coding: utf-8 -*-
"""图库：导入 / 删除 / 切换 / 运行范围

批次5 目标2「拆 `MainWindow`」：**v1 只是把 main.py 里的代码原样搬出来**（方法体一字未改），
由 `main.py` 的 `MainWindow` 多重继承本 Mixin —— `self` 仍是主窗口，方法之间照旧 `self.xxx` 互调。
"""

import os
from PySide2.QtCore import QTimer    # ★ 批次5 目标3：分片执行要在片与片之间把控制权还给事件循环
from core.ImageIO import read_image  # 图片读取统一入口（支持中文路径，2026.10.12）
from core.NodeRegistry import KIND_SOURCE, get_spec
from core.host_contract import MainHost   # ★ 宿主契约（只为静态检查；运行时是空类），见《批次5 技术方案》§11.6
from core.result_cache import touch as _touch_result_cache  # ★ 目标4：命中缓存 = "用过一次"（真 LRU）
from core.flow_engine import _results_have_error   # ★ M2 第 5 轮：批量汇总要判"这一轮有没有节点级错误"


def _first_error_note(results):
    """这一轮结果里第一条错误的**原因文本**（没有错误返回空串）。

    ★ 模块级函数（不是 MainWindow 方法）：`dsh_t5g2_api_check` 冻结了 117 个方法名。
    """
    for item in (results or []):
        if isinstance(item, dict) and item.get("__error__"):
            note = item.get("__note__") or item.get("text") or "执行出错"
            text = str(note).strip()
            # 去掉过长尾巴（示例尺寸之类的括号说明保留，但整体截断，免得污染汇总行）
            return text if len(text) <= 60 else text[:60] + "…"
    return ""


def _batch_end_hint(state, total):
    """「运行全部」正常结束时的收尾文案：全成功保持**原文案**，有失败才带成功/失败数。

    ★ 用户 2026.12.6：满屏红字里看不出整批废了 ⇒ 结尾必须给出成功/失败张数。
    """
    done = int(state.get("done") or 0)
    ok = int(state.get("ok") or 0)
    failed = int(state.get("failed") or 0)
    if failed <= 0:
        return "运行全部结束：共执行 {0}/{1} 张".format(done, total)
    return "运行全部结束：共执行 {0}/{0} 张（成功 {1}，失败 {2}）".format(
        total, ok, failed)


class GalleryMixin(MainHost):
    """图库：导入 / 删除 / 切换 / 运行范围（批次5 目标2 从 main.py 拆出）"""

    def _is_playing(self):
        """
        当前是不是正在播**视频 / 相机**（批次5目标5-M1 新增，2026.10.16）。

        两个标志任一为真即算"正在播"：`_video_playing`（视频）与 `_camera_playing`（相机）。
        M1 用它挡"播放中点图库"，M2 的"删除 / 连续执行"优先级也会复用同一个判据。
        """
        return bool(getattr(self, "_video_playing", False) or getattr(self, "_camera_playing", False))

    def _on_gallery_image_selected(self, img_bgr):
        """
        当用户点击图库中的图片时，切换主画面显示
        这张图片以前执行过 -> 直接显示它上一次的检测结果（不用再点执行按钮）；
        这张图片没执行过   -> 只显示原图，不显示检测结果。
        同时，每个节点在这张图片上设置过的运行参数（ROI + 算法参数）会被恢复。

        ★ 例外（批次5目标5-M1，用户 2026.10.16 拍板"甲"）：**视频 / 相机正在播时，点图库只改选中项，
          不碰画面、也不碰参数**。为什么（这条是三个现象的共同根因）：
            `_show_static_image()` 一次做三件事 —— ① 记住"当前图" ② 按图切换节点参数
            ③ 用**静态图的 key** 把画面画上去。而播放定时器每 30~60ms 会把视频帧盖回画布 ⇒
            · 静态图被显示**一帧**就消失 = 用户报的"**闪现**"（视频源时代修过一次，点图库这条支路没被纳入）；
            · 画布的缩放被切到那张静态图的记录，而视频帧不带 key（= 保持当前缩放）
              ⇒ **视频画面按静态图的缩放显示** = 用户报的"缩放串扰"；
            · 节点参数被换成那张静态图的那一份 ⇒ 视频槽 / 相机槽的参数被污染。
          选中高亮由 QListWidget 自己处理（"图像源 (n/N)"照旧正确）；另一条信号
          `image_path_selected`（同步图片源节点路径）**照旧走**——它是数据同步、不是画面。
        """
        if self._is_playing():
            return
        if img_bgr is not None:
            self._show_static_image(img_bgr)

    def _on_gallery_path_selected(self, path):
        """
        点图库缩略图时，如果这张图来自某个文件，就把当前页"图片源"节点的路径同步过去
        （用户 2026.10.5 的要求：图库列表和图片源节点是统一的——点哪张图，图片源就吃哪张）。
        """
        self._sync_source_nodes_to_path(path)

    # ------------------------------------------------------------------
    # 图像列表工具栏（控件在 main.ui 里、由 ImageGalleryWidget 收编，这里负责干活）
    # ------------------------------------------------------------------
    def add_folder_to_gallery(self):
        """工具栏"＋文件夹"：弹系统原生的"选择文件夹"，把里面的图片静默导进图库"""
        folder = self._ask_dir()
        if not folder:
            return
        self.import_folder_path(folder)
        if hasattr(self, "gallery_widget"):
            self.gallery_widget.refresh_count()

    def delete_gallery_item(self, item):
        """
        删除图库里的一个条目：**连它的参数存档 / 结果缓存 / 缩放记录一起清掉**
        （用户 2026.10.6 定的规则）——不清的话，图片标识被后面的图复用时会把参数串过去。
        """
        gallery = getattr(self, "gallery_widget", None)
        if gallery is None:
            return
        # ★ 批次5目标5-M2 轮2（2026.10.16，用户口径）：「删除」要**一次见效**，不要"先停播、再点一次才删"。
        #   语义 = **删掉"当前画布上显示的那个东西"**：
        #     · 活源（视频在播 / 流程是视频·相机源流程 / 相机开着）⇒ 停播（如需）+ 关相机 +
        #       **清画布 + 清视频源路径**，**一次完成**（用户 2026.10.6 定的"删除能清掉画布上的视频"）；
        #     · 静态图（画布上是图库里的某张图）⇒ 删掉那一条图库条目（老逻辑，连带清参数 / 缓存 / 缩放）。
        #   用户原话："我想要的是**直接删除视频，不需要停止**，如果需要停止直接点**停止按钮**即可。"
        #   （"停止"按钮 = 只停播；"删除" = 真把视频/相机这一路清掉。）
        playing = self._is_playing()
        camera = self._camera_source_node()
        camera_open = camera is not None and (self.cap is not None and self.cap.isOpened())
        video_node = self._video_source_node()
        live_video = video_node is not None and (video_node.params.get("video_path") or "")
        # ★ 2026.10.16 轮3（用户实测报的第 ② 条）：「画布上当前是谁」要**看图片标识** ——
        #   活源执行的帧其标识 = "视频路径#帧号"（带 `#`，见 core/param_store.py::_image_key_of）；
        #   图库静态图的标识 = 文件路径（不带 `#`）。之前这里只看 `current_static_image is None`，
        #   而活源执行会把那一帧记成"当前图"⇒ 判据不成立 ⇒ 点删除跑去删图库条目
        #   （用户原话："再点击删除就会把该图片删除，而不是把画布中的视频帧清除"）。
        on_live_frame = getattr(self, "_canvas_shows_live", False) or "#" in (self.current_image_key or "")
        if playing or camera_open or on_live_frame or (live_video and self.current_static_image is None):
            if playing:
                self._stop_video_playback("相机已关闭" if self._camera_playing else "视频已停止")
            if camera_open:
                # 相机源（M4）：保留用户 2026.10.7 定的"停止不关、**删除才关**"；
                #   相机源节点里的参数（编号 / 分辨率）**不动**，下次执行会重新打开。
                self._release_camera_device()
                self._append_log_hint("已关闭相机（相机源节点里的参数保留）")
            self.current_static_image = None
            self.current_image_key = None
            view = getattr(self, "image_view", None)
            if view is not None:
                view.set_image(None)
            video = self._video_source_node()
            if video is not None and (video.params.get("video_path") or ""):
                video.params["video_path"] = ""
            # 文案同时保留老用例认的"已清除画布内容"这个说法（`dsh_m3_delete_check` 会读日志）
            self._append_log_hint("已清除画布内容")
            return
        if item is None:
            # 列表里**没有可删的条目**（典型场景：画布上放的是"视频源"的帧，帧不进图库）⇒
            # 退化成"清空画布"：顺便把视频源节点里的路径也清掉，免得下次执行又把它跑出来
            # （用户 2026.10.6 实测："点击删除按钮无法清除画布上的视频"）。
            self.current_static_image = None
            self.current_image_key = None
            view = getattr(self, "image_view", None)
            if view is not None:
                view.set_image(None)
            video = self._video_source_node()
            if video is not None:
                video.params["video_path"] = ""
            self._append_log_hint("已清除画布内容")
            return
        frame = gallery.item_frame(item)
        path = gallery.item_path(item)
        key = path if path else (id(frame) if frame is not None else None)

        gallery.remove_item(item)          # 先从列表移除

        # ★ 这张图的路径如果正是某个"图片源"节点的路径，也要一并清空。
        # 否则图库删了图、点执行时流程还会按图片源里那条路径把这张图跑出来
        # （用户实测："图像列表清空后画布确实没了，但点执行图片又出现了"）。
        if path:
            self._clear_source_nodes_path(path)

        if key is not None:
            # 1、参数存档（每个节点里"这张图那一份"）
            for node in list(self.flow_nodes):
                store = getattr(node, "params_per_image", None)
                if isinstance(store, dict):
                    store.pop(key, None)
            # 2、结果缓存（这张图在所有页面、两种执行方式下的记录）
            for cache_key in [k for k in self.result_cache if k and k[0] == key]:
                self.result_cache.pop(cache_key, None)
            # 3、显示层的缩放记录
            view = getattr(self, "image_view", None)
            states = getattr(view, "_zoom_states", None)
            if isinstance(states, dict):
                states.pop(key, None)

        # 记住"用户删过的图"：以后执行时别再把这张图自动加回图库（用户实测报过"删了又回来"）
        if path:
            self._removed_paths.add(self._path_key(path))

        # 图库空了：**不管删的是不是"当前图"，画布一律清空**
        # （用户实测报过"图像列表里的图全删了，画布上还留着图片"）
        if gallery.count() == 0:
            self.current_static_image = None
            self.current_image_key = None
            view = getattr(self, "image_view", None)
            if view is not None:
                view.set_image(None)
        # 删掉的是"当前图"（但列表里还有别的图）：把画面切到最后一张
        elif frame is not None and self.current_static_image is frame:
            self.current_static_image = None
            self.current_image_key = None
            items = gallery.items()
            if items:
                self._show_static_image(items[-1][1])
        gallery.refresh_count()

    def run_all_images(self, mode="continuous"):
        """
        "运行全部"：把图像列表里的图**逐张**跑一遍（用户 2026.10.6 定的规则）。

        ★ 批次5 目标3（2026.10.15）改成**分片执行**：一张图 = 一个分片，片与片之间用
        `QTimer.singleShot(0, …)` 把控制权还给事件循环。原来是**一个同步 for 循环** ——
        整个批量期间事件循环被占死 ⇒ 界面不刷新、连"停止"按钮的点击都排不上队
        （用户实测："批量跑图时界面卡住，点了也停不下来"）。分片之后：
          · 界面不卡（分片边界 = 事件循环回到 Qt，重绘 / 点击 / 其它 QTimer 都在那时跑）；
          · **"停止"真的能中断**（`stop_batch()` 置的标志在下一片开头被读到，见 `_batch_step`）；
          · 执行日志**逐张实时**冒出来（原来要等整批跑完才刷新一次）。
        真实进度与"到底跑了多少张"看结尾那一行日志。

        · 开始时**先清空执行日志**，之后每张图的日志**逐张累积**；
        · 某张图出错 -> **跳过继续**跑下一张，不弹任何提示；
        · 如果"自动切换"在执行过程中**被关掉** -> 立刻停（开始时就是关着的，则跑完全部）。

        :return: **计划执行的张数**（0 = 没得跑 / 已经有批量在跑）。
                 ★ 与旧版的区别：旧版返回"真正跑了多少张"，分片是异步的 ——
                 返回时一张都还没跑，所以真实张数只写在结尾那行日志里；
                 调用方（`on_continuous_execute`）本来也不看返回值。
        """
        gallery = getattr(self, "gallery_widget", None)
        if gallery is None or gallery.count() == 0:
            return 0
        if self._batch_state is not None:
            # 分片之后界面是活的，批量跑着的时候"连续执行"还能被点到；
            # 再开一批会跟正在跑的那一批打架 ⇒ 直接忽略并写一行提示
            # （旧版事件循环被占死，第二次点击会排到整批跑完之后才执行）
            self._append_log_hint("批量执行中，本次忽略")
            return 0
        items = gallery.items()
        # 进来时"运行全部"是不是勾着：只有一开始就勾着，才把"中途取消勾选"当成急停
        started_with_scope = gallery.scope_all()
        # 记下开始时的选中项与画面：不勾"自动切换"（不跟随）时，跑完要还原回去
        start_index = gallery.current_index()
        start_path = gallery.item_path(items[start_index][0]) if 0 <= start_index < len(items) else ""
        self._batch_stop = False

        # 清空旧日志（用户要求：运行全部开始时先清空）
        if self.execution_log is not None:
            self.execution_log.setRowCount(0)

        self._log_accumulate = True
        self._batch_state = {
            "mode": mode,
            "items": items,
            "index": 1,                   # 下一个要跑的（1 起算，和日志里"第 n 张"一致）
            "done": 0,                    # 真正跑成功的张数
            "started_with_scope": started_with_scope,
            "start_index": start_index,
            "start_frame": self.current_static_image,
            "start_path": start_path,
            # ★ "自动切换"在**批量开始时定格**（用户 2026.10.15 再报的问题：开始不勾、跑到一半拨上，
            #   后半程就开始"半途跟随"、画布一路播到最后、收尾还不还原）。
            #   语义按用户原话 —— "只有选择了自动切换…把处理后的图片**从头播放到尾**"：
            #   半途拨动不可能"从头播"，所以整批统一按**开始那一刻**的开关走。
            "follow": gallery.auto_switch(),
            # ★ M2 第 5 轮：成功/失败计数 + 第一条失败原因（给收尾汇总用）
            "ok": 0,
            "failed": 0,
            "first_fail_note": "",
        }
        QTimer.singleShot(0, self._batch_step)    # 第一片马上排上；本函数立刻返回（不阻塞）
        return len(items)

    def _batch_step(self):
        """跑"运行全部"的**一个分片**（一张图），跑完把下一片排上（批次5 目标3）。"""
        state = self._batch_state
        if state is None:
            return
        gallery = getattr(self, "gallery_widget", None)
        items = state["items"]

        # 两条急停路径（用户 2026.10.6 定）：菜单"停止"、或批量运行中取消勾选"运行全部"
        if self._batch_stop:
            self._batch_finish("用户停止，批量执行中断")
            return
        if state["index"] > 1 and state["started_with_scope"] and not gallery.scope_all():
            self._batch_finish("已取消“运行全部”，批量执行中断")
            return
        if state["index"] > len(items):
            self._batch_finish(_batch_end_hint(state, len(items)))
            return

        index = state["index"]
        item, frame, path = items[index - 1]
        try:
            # "自动切换"= 是否跟随：★ 用**批开始时定格**的 `state["follow"]`（中途拨开关不影响这一批）；
            # 勾着才把图库选中项切到正在跑的那张
            if state["follow"]:
                gallery.set_current_index(index - 1)
            # 只切"当前图 + 它的参数"（**画面**由下面 _execute_static 按 show 决定刷不刷）：
            # 这里**不能**用 _show_static_image()——它会把这张图上一次的缓存结果
            # 也重新写进日志，批量执行时日志就会重复两遍。
            self.current_static_image = frame
            self._switch_image_params(self._image_key_of(frame))
            # **关键**：流程里若有"图片源"节点，它才是那一轮的取图处——必须把它也切到
            # 这一张，否则批量执行会一直用图片源原来那张图（用户实测："每次处理的都是同一幅图"）
            if path:
                self._sync_source_nodes_to_path(path)
            # ★ 画布跟不跟：**只有批开始时勾了「自动切换」才刷画面**（用户 2026.10.15 报的问题 ——
            #   不勾时画布也会"自动播放处理后的图片、跑完再切回选中那张"；后来又报了"跑到一半拨开关也会播"）。
            #   不跟随 => show=False：只算不显示；结果照旧进缓存（切回那张图仍看得到）+ 日志逐张写。
            # ★ 用户 2026.12.14：**只有 1 张图**时，"运行全部 / 运行选中"没有区别，
            #   且用户点执行就是要看结果 ⇒ 强制 show=True（不再被「自动切换」关掉）。
            #   多图行为保持 §15.2 现状（跟随关 = 只算不显示）。
            _show = True if len(items) == 1 else bool(state["follow"])
            data = self._execute_static(frame, state["mode"], show=_show)
            state["done"] += 1
            # ★ M2 第 5 轮：节点级错误**不抛异常**（走 __error__ 通道）⇒ 要主动判，否则
            #   "失败"永远数不到，收尾只会说"共执行 N/N 张"。
            if _results_have_error(data):
                state["failed"] = int(state.get("failed") or 0) + 1
                if not state.get("first_fail_note"):
                    state["first_fail_note"] = _first_error_note(data)
            else:
                state["ok"] = int(state.get("ok") or 0) + 1
        except Exception as exc:                             # 单张出错不中断整批（用户要求继续）
            state["failed"] = int(state.get("failed") or 0) + 1
            if not state.get("first_fail_note"):
                state["first_fail_note"] = str(exc)
            self._append_log_hint("第 {0} 张出错已跳过：{1}".format(index, exc))
        state["index"] += 1
        # ★ 分片边界：到这里才把控制权还给 Qt（界面重绘 / "停止"点击 / 其它定时器都在之后的空隙里跑）
        QTimer.singleShot(0, self._batch_step)

    def _batch_finish(self, hint):
        """
        "运行全部"收尾：还原因"不勾自动切换"而临时改掉的选中项 / 图片源 / 画面（用户 2026.10.6 定），
        写收尾日志、清掉分片上下文、复位"停止"标志（下一次批量 / 下一次播放都是干净起点）。
        :param hint: 收尾那行提示（正常结束 / 用户停止 / 取消勾选 三种文案由调用方给）

        ★ 2026.10.15 起：判断"要不要还原"用的是**批开始时定格的 `state["follow"]`**（不是当下的开关）——
        因为"开始不勾、跑到一半拨上"时，这一批的语义仍然是"不跟随" ⇒ 收尾照样还原，
        画布不会停在最后一张（用户当天第二次报的问题）。
        另外：不跟随时**画布全程都没动过**（`_batch_step` 传了 `show=False`）
        ⇒ 下面那段"恢复画面"退化成**兜底**，正常情况下它重画的就是原来那张、用户看不到任何变化。
        """
        state = self._batch_state
        self._batch_state = None
        self._log_accumulate = False
        self._batch_stop = False
        try:
            gallery = getattr(self, "gallery_widget", None)
            if state is None or gallery is None or state["follow"]:
                return
            items = state["items"]
            if 0 <= state["start_index"] < len(items):
                gallery.set_current_index(state["start_index"])
            # 图片源节点也要还原成开始时那一张，否则下次"运行选中"会按它跑上一张
            if state["start_path"]:
                self._sync_source_nodes_to_path(state["start_path"])
            if state["start_frame"] is not None:
                # 注意这里只恢复画面、**不动执行日志**（不走 _show_static_image，它会把缓存日志重放一遍）
                # （不勾自动切换时画布本来就没动过 ⇒ 这里是兜底，见本函数 docstring）
                self.current_static_image = state["start_frame"]
                key = self._image_key_of(state["start_frame"])
                self._switch_image_params(key)
                mode = state["mode"]
                cached = (self.result_cache.get(self._result_cache_key(key, mode))
                          or self.result_cache.get(self._result_cache_key(key, "step")))
                # ★ 批次5 目标4：这里也算"用过一次" ⇒ 移到最新（真 LRU；否则刚还原的那张图
                #   会被当成最旧的、下一步就被淘汰掉）。
                _touch_result_cache(self.result_cache, self._result_cache_key(key, mode))
                _touch_result_cache(self.result_cache, self._result_cache_key(key, "step"))
                self._display_image(cached["frame"] if cached is not None
                                    else state["start_frame"].copy(), key)
        finally:
            self._append_log_hint(hint)
            # ★ M2 第 5 轮：正常结束且确有失败 ⇒ **只补一行**主要原因（逐张红行保留作排查依据）
            note = (state or {}).get("first_fail_note") or ""
            if note and hint.startswith("运行全部结束") and "失败" in hint:
                self._append_log_hint("失败主要原因：{0}".format(note))

    def _on_auto_switch_changed(self, checked):
        """「自动切换」开关被拨动（`widgets/ImageGalleryWidget` 发出的信号）。

        ★ 批次5 目标3 修正：这个开关**在批量开始时定格**（`_batch_state["follow"]`）——
        批量跑着的时候拨它**不影响正在跑的这一批**（否则会"跑到一半开始吐画面、最后停在最后一张"，
        用户 2026.10.15 报的正是这个）。这里只在"批量进行中 + 与定格值不一致"时写一行短提示，
        免得用户以为开关坏了。
        """
        state = getattr(self, "_batch_state", None)
        if state is None or bool(checked) == state["follow"]:
            return
        self._append_log_hint("批量执行中改动「自动切换」：本批仍按开始时的设置（{0}）"
                              .format("跟随" if state["follow"] else "不跟随"))

    def stop_batch(self):
        """
        菜单 / 工具栏"停止"：中断正在跑的批量执行；视频正在自动播放也一起停掉；
        **顺手收尾正在录制的视频文件**（用户 2026.10.7："停止"就是结束录制、把文件收好）。

        ★ 批次5 目标3：分片之后这个"停止"**真的能中断批量了** —— 标志在**下一片开头**被读到
        （分片之间事件循环是通的，点击才排得上队；旧版同步循环里点击要等整批跑完才生效）。
        已经跑完的那几张：**结果与日志都保留**，只追加一行"用户停止，批量执行中断"。
        """
        self._batch_stop = True
        if self._video_playing:
            self._stop_video_playback("用户停止")
        else:
            # 没在播放（例如一帧一帧点着录）也要能收尾，否则用户点了"停止"文件还是打不开
            self._close_recordings("用户停止")

    def _sync_source_nodes_to_path(self, path):
        """
        把当前页面里所有"图片源"节点的路径改成 path（图库点选后调用）。

        :param path: 图片文件路径；空字符串 / None 表示这张图没有对应文件（摄像头帧、测试图），忽略。
        """
        if not path:
            return
        changed = 0
        for node in list(self.flow_nodes):
            spec = get_spec(node.name)
            if spec is None or spec.kind != KIND_SOURCE:
                continue
            # ★ M2 第 3 次修改：取消勾选「跟随图库」的图片源**不跟着换图**
            #   （多输入场景要两个图片源各拿一张不同的图，就必须能锁住其中一个）。
            if node.params.get("follow_gallery", True) is False:
                continue
            if node.params.get("source_type") == "图片" and node.params.get("source_path") == path:
                continue
            node.params["source_type"] = "图片"
            node.params["source_path"] = path
            changed += 1
        if changed:
            # 参数被改了，这一页要标成"有改动"，免得用户关页时丢东西
            self.flow_page_mgr.mark_dirty()
            # ★ M2 第 3 次修改（可见性）：本页有多个图片源都被同时切换时，日志里说一声
            if changed >= 2:
                self._append_log_hint(
                    "本页 {0} 个图片源都跟随图库，已同时切换".format(changed))

    def _clear_source_nodes_path(self, path):
        """
        把当前页"图片源"节点里路径正好等于 path 的那些清空（这张图被用户从图库里删掉时调用）。

        为什么必须清：图库删了图之后，如果图片源节点里还留着那条路径，点执行时流程照样会把
        这张图跑出来（用户实测："图像列表清空后画布确实没了，但点执行图片又出现了"）。
        """
        key = self._path_key(path)
        if not key:
            return
        for node in list(self.flow_nodes):
            spec = get_spec(node.name)
            if spec is None or spec.kind != KIND_SOURCE:
                continue
            if self._path_key(node.params.get("source_path") or "") == key:
                node.params["source_path"] = ""
            # 视频源节点用的是 video_path，也要一起清（用户要求：删掉这段视频就别再拿它跑）
            if self._path_key(node.params.get("video_path") or "") == key:
                node.params["video_path"] = ""

    def _ensure_source_images_in_gallery(self):
        """
        把当前页"图片源"节点用的那张图也加进图库列表（已经有的不重复加）。

        这样"图片源指定的图"和"打开文件导入的图"一样，都能在图库里看到、点选。
        """
        if not hasattr(self, 'gallery_widget') or self.gallery_widget is None:
            return
        # ★ 批次5目标5-M1（2026.10.16）：导入方案末尾的那次自动重画**不补图库**
        #   （它只是把当前图按新页面重算一遍，用户没在执行"图片源"那张图；
        #     正常执行时这个标志是 False ⇒ 源图照旧进图库，保住 2026.10.5 的需求）
        if getattr(self, "_no_source_gallery_sync", False):
            return
        for node in list(self.flow_nodes):
            spec = get_spec(node.name)
            if spec is None or spec.kind != KIND_SOURCE:
                continue
            path = node.params.get("source_path") or ""
            if not path:
                continue
            # 用户在图库里**主动删掉**过的图不要再自动加回来（否则"删了又出现"，用户实测报过）
            if self._is_removed_path(path):
                continue
            if node.params.get("source_type") == "文件夹":
                # 文件夹来源：把里面所有图片都放进图库（内部按路径去重、坏文件静默跳过），
                # 这样点图库缩略图就能在同一个文件夹的图片之间切换
                self.import_folder_path(path)
                continue
            if self.gallery_widget.has_path(path):
                continue
            frame, _results = spec.run(self.detector, None, (0, 0, 0, 0), node.params)
            # ★ 这张图也要登记"来自哪个文件"：否则它的图片标识会退化成 id(原图)，
            # 一旦那张图对象被重建（重新导入、重开方案），id 就变了 ——
            # 单步 / 连续的结果缓存键跟着变，表现就是"换图再切回来结果没了"。
            if path:
                self._frame_paths[id(frame)] = path
            if frame is not None:
                self.gallery_widget.add_image(frame, path)

    def import_image_path(self, path):
        """
        把一个图片文件加进图库（已经有的不重复加）。

        用户要求：读不出来的**直接跳过、不弹任何提示**。
        :return: [(frame, path)]；失败返回 []
        """
        if not path or not os.path.isfile(path):
            return []
        frame = read_image(path)
        if frame is None:
            return []                      # 读不出来就跳过，不提示
        # 记住"这张图来自哪个文件"：参数 / 结果 / 缩放都用它当标识（见 _image_key_of）
        self._frame_paths[id(frame)] = path
        # 用户主动导入的图，从"删过的图"名单里放出来（重新导入就是想要它）
        self._removed_paths.discard(self._path_key(path))
        if not (hasattr(self, 'gallery_widget') and self.gallery_widget.has_path(path)):
            if hasattr(self, 'gallery_widget'):
                self.gallery_widget.add_image(frame, path)
        return [(frame, path)]

    def import_folder_path(self, folder):
        """
        把一个文件夹里的图片全部加进图库（不递归子目录；坏文件自动跳过、不弹提示）。
        :return: [(frame, path), ...]，按文件名排序
        """
        if not folder or not os.path.isdir(folder):
            return []
        exts = ('.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff')
        loaded = []
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith(exts):
                loaded.extend(self.import_image_path(os.path.join(folder, name)))
        return loaded

    def import_paths(self, paths):
        """
        统一导入入口：传进来的每一项可能是**图片文件**也可能是**文件夹**。
        图片 → 导入这一张；文件夹 → 导入里面所有图片。失败自动跳过，**全程不弹任何提示**（用户要求）。

        :return: 成功导入的 [(frame, path), ...]（不切换主画面，切画面由调用方决定）
        """
        if not paths:
            return []
        loaded = []
        for path in paths:
            if os.path.isdir(path):
                loaded.extend(self.import_folder_path(path))
            else:
                loaded.extend(self.import_image_path(path))
        return loaded
