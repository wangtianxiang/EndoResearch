视频教程
====================

每段都是带中文字幕的无声操作录屏。橙色圆圈指示鼠标位置。点击播放，建议全屏观看。可随时暂停，照着下方文字练习。

录屏使用合成数据和本地计算服务。首次使用请先 :ref:`创建练习项目 <video-projects>` 。不同版本的界面可能略有差异。若缺少录屏中的功能，请按 :doc:`start` 更新软件。

.. contents:: 选择要练习的任务
   :local:
   :depth: 1

.. _video-studio:

用自然语言生成多因素排板
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="用自然语言生成多因素排板" poster="_static/videos/studio.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/studio.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/studio.mp4" download>下载本段 MP4</a> · 0:24</p>

开发版演示，v0.1.0-alpha.2 暂未包含此功能。在问题草稿中选“浓度 × 时间”示例。核对 6 组、18 个独立样本和 36 个占用孔，再确认应用。见 :ref:`自然语言示例 <agent-plan>` 。

.. _video-stock:

从母液库存到单板清单
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="从母液库存到单板清单" poster="_static/videos/stock.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/stock.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/stock.mp4" download>下载本段 MP4</a> · 0:26</p>

开发版演示，v0.1.0-alpha.2 暂未包含此功能。新建练习项目，按 :doc:`formulation` 中的第一段示例填写库存和上限。预览后核对预计余量，应用并展开单板清单。

.. _video-bulk:

整行锁孔和双板对比
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="整行锁孔和双板对比" poster="_static/videos/bulk.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/bulk.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/bulk.mp4" download>下载本段 MP4</a> · 0:16</p>

开发版演示，v0.1.0-alpha.2 暂未包含此功能。在默认的 12 孔板上批量选择 A 行，锁定后检查 4 个锁孔。跨板调整方法见 :doc:`plates` 。

.. _video-report:

Agent 生成英文论文初稿
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="Agent 生成英文论文初稿" poster="_static/videos/report.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/report.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/report.mp4" download>下载本段 MP4</a> · 0:47</p>

先完成下方的 :ref:`qPCR 练习 <video-qpcr>` 。切换到 :guilabel:`Agent 模式` ，在问题草稿中写下你的目标。

   根据当前项目生成英文论文初稿

点击 :guilabel:`根据问题准备报告或论文` ，确认“论文初稿”和“English”，勾选已保存的 qPCR 分析。示例选择独立 Welch t，点击 :guilabel:`本地生成预览` ，查看 Results，再确认保存初稿。
点击 :guilabel:`核对证据` ，展开来源修订和表格，对照原分析。点击 :guilabel:`导出 Word、PDF 与幻灯片` ，按提示查找文件。

录屏中保存问题后，项目修订从 1 变为 2，分析仍引用修订 1。看到版本或质控提示时，请核对原始分析和设计是否适用于当前文稿。

本段使用本地草稿功能，没有向在线模型发送材料。请作者补充背景、伦理、解释和参考文献，并逐项核实结论。

.. _video-citations:

Agent 工作台插入文献
--------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="导入并核对引文" poster="_static/videos/citations.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/citations.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/citations.mp4" download>下载本段 MP4</a> · 0:22</p>

打开已保存的英文初稿，选中 Introduction。从 :doc:`literature` 下载练习文件，导入、核对并加入文献库。
插入引文后保存新版本，点击“核对证据”。练习条目没有真实原文，保留未核对提示。此操作不会发送材料给模型。

.. _video-agent:

Agent 离线查样本和批准操作
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="Agent 离线查样本和批准操作" poster="_static/videos/agent.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/agent.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/agent.mp4" download>下载本段 MP4</a> · 0:38</p>

没有模型账号也可以练习。切换到 :guilabel:`Agent 模式` ，输入“请查看当前项目有多少个独立样本”。在“离线模拟”下手动选择 :guilabel:`查看样本数` 并运行。对话框会显示 **24 个独立样本** 和对应修订号。

接着在练习项目中选择 :guilabel:`交换孔位` ，将起点和终点设为 A1、B2。核对待批准提示，批准后查看“已执行”回执。点击 :guilabel:`在工作台打开` ，检查 A1 的样本编号。离线模拟由所选工具决定操作，问题文字用于记录意图。

.. _video-ask:

Agent 在线提问前的检查
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="Agent 在线提问前的检查" poster="_static/videos/ask.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/ask.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/ask.mp4" download>下载本段 MP4</a> · 0:19</p>

在问题中写明要查什么、希望如何回答。例如“请查当前项目的独立样本数，说明来源。不能核实时请直接说明。”
选择已配置的服务，核对 :guilabel:`允许发送的项目数据` 。提问涉及样本总数时，可选“本次问题与独立样本总数”。

演示停在发送前。真实发送可能产生费用，请遵循机构规定，切勿输入身份信息或密钥。配置方式和回复核对见 :doc:`agent` 。

.. _video-projects:

新建项目与重新打开
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="新建项目与重新打开" poster="_static/videos/projects.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/projects.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/projects.mp4" download>下载本段 MP4</a> · 0:17</p>

在普通模式输入项目名称，点击 :guilabel:`新建项目` 。在实验工作台填写实验名称，等右上角出现“已保存”和修订号。下次从 :guilabel:`打开项目` 选择同一项目。有设计要修改时点“继续实验”，有仪器数据时点“快捷导入”。详见 :doc:`start` 。

.. _video-plates:

读懂板孔并交换位置
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="读懂板孔并交换位置" poster="_static/videos/plates.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/plates.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/plates.mp4" download>下载本段 MP4</a> · 0:27</p>

点击 :guilabel:`继续实验` ，核对分组、独立样本数、技术重复和板型，在样本清单确认 24 个样本与 2 块板。选中 A1，记下板下方的样本 ID，点 :guilabel:`设为交换起点` ，再选 B2 并确认交换。
观察 G1-1 是否移动到 B2，点击 :guilabel:`撤销上次操作` 恢复。详见 :doc:`plates` 。

.. _video-qpcr:

qPCR 导入与人工复核
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="qPCR 导入与人工复核" poster="_static/videos/qpcr.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/qpcr.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/qpcr.mp4" download>下载本段 MP4</a> · 0:33</p>

下载 :download:`qPCR 练习文件 demo.csv <examples/demo.csv>` ，点击 :guilabel:`快捷导入` 选取文件。核对列映射后运行质控，查看 B02 的 Target 行。极差为 0.8，来源是第 9 行的两个复孔。

练习中内参填 Ref、目标填 Target、对照填 Control。仅为核对练习计算才保留全部合成值。填写理由并确认保存分析。实际研究应按预设质控标准处理。详见 :doc:`qpcr` 。

.. _video-statistics:

统计检验与图形导出
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="统计检验与图形导出" poster="_static/videos/statistics.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/statistics.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/statistics.mp4" download>下载本段 MP4</a> · 0:34</p>

接续 qPCR 练习，点击 :guilabel:`查看分析历史` ，核对两组均值 1.25 和 2.50。选择独立 Welch t 后运行统计，GroupB 减 Control 的 ΔCt 差为 −1，95% 置信区间跨过零。

展开 :guilabel:`科研图与导出` ，生成预览，点击 C01 对应的点追查读数。先保存图形版本，再导出图形和源数据。详见 :doc:`statistics` 。

.. _video-omics:

组学表格模板、差异分析与绘图
---------------------------------------------------

.. raw:: html

   <video controls playsinline preload="none" aria-label="组学表格模板、差异分析与绘图" poster="_static/videos/omics.webp"
          style="display:block;width:100%;aspect-ratio:1080/806;border-radius:.6rem;background:#0e2b42">
     <source src="_static/videos/omics.mp4" type="video/mp4">
   </video>
   <p><a href="_static/videos/omics.mp4" download>下载本段 MP4</a> · 1:09</p>

下载 :download:`组学练习文件 omics.csv <examples/omics.csv>` ，点击 :guilabel:`组学分析` 。按行列号指定表头、特征编号、组别和首个数值列，依次填 1、1、2、2。预览确认 **6 个特征、9 个样本** ，保存模板，在同一项目复用时重新预览。

选线性丰度，指定 Control、GroupB、QC、Blank。核对阈值和分组后运行分析。F01 的 FC 为 2，F02 为 0.5。展开样本质控，切换 PCA、火山图和热图，检查图形参数，再导出图表与脚本。详见 :doc:`omics` 。
