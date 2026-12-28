EndoResearch 使用手册
================================

.. container:: download-windows

   `前往 GitHub 发布页查看 v0.1.0-alpha.3 <https://github.com/wangtianxiang/EndoResearch/releases/tag/v0.1.0-alpha.3>`_

   Windows 64 位 · 未签名测试版 · :doc:`安全与校验 <security>` · :doc:`privacy`

.. container:: intro

   **Windows x64 · 中文桌面版**

   用一个合成项目练习分组、排板、数据复核和绘图。普通模式可以离线完成整个流程，无需模型账号。

.. note::

   v0.1.0-alpha.3 新增 :ref:`Agent 自然语言排板 <agent-plan>` 、批量选孔和 :doc:`配液与浓度核对 <formulation>` 。可跟随 :ref:`排板录屏 <video-studio>` 练习。

.. container:: routes

   :doc:`start`
   安装应用，创建第一个项目，确认数据保存在哪里。

   :doc:`videos`
   跟着带字幕的短片练习，随时暂停对照。

   :doc:`reports`
   用已有结果生成报告、论文初稿和组会幻灯片。

   :doc:`agent`
   用自然语言提问，了解哪些操作需要批准，在哪里核对结果。

   :doc:`plates`
   让 Agent 生成多因素方案，核对样本与孔位，批量调整并导出板图。

   :doc:`formulation`
   查看库存余额、溶解度和实测浓度，打印单板操作清单。

   :doc:`qpcr`
   导入示例文件，检查列映射、异常标记和归一化结果。

   :doc:`omics`
   复用供应商表格模板，查看差异倍数、质控、PCA、火山图和热图。

   :doc:`statistics`
   选择统计方法，查看效应量，保存和导出图形版本。

   :doc:`help`
   处理冲突、恢复草稿、备份项目、排查常见问题。

从一份示例开始
------------------------

已安装应用？下载 :download:`合成数据 CSV <examples/demo.csv>` ，
新建项目后点 :guilabel:`快捷导入` 。按 :doc:`qpcr` 完成复核，
再到 :guilabel:`查看分析历史` 核对两组均值 **1.25** 和 **2.50** 。
示例只有四个独立样本，用于熟悉软件和核对计算，不能支持实际科研结论。

.. toctree::
   :hidden:
   :maxdepth: 2

   安装入门 <start>
   Agent <agent>
   操作录屏 <videos>
   报告与论文 <reports>
   文献与投稿 <literature>
   板孔设计 <plates>
   配液与浓度核对 <formulation>
   qPCR <qpcr>
   组学分析 <omics>
   统计与绘图 <statistics>
   帮助 <help>
   安全与校验 <security>
   隐私政策 <privacy>
