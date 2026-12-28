安装与第一个项目
=======================

安装 Windows 测试版
--------------------------

请先核对 :doc:`软件来源和维护者 <about>` 。以下链接前往项目在 GitHub 上的版本说明，点击后不会直接下载安装包。无需在本手册输入任何凭据。

.. container:: download-windows

   `前往 GitHub 发布页查看 v0.1.0-alpha.3 <https://github.com/wangtianxiang/EndoResearch/releases/tag/v0.1.0-alpha.3>`_

   Windows 64 位 · 未签名测试版 · :doc:`安全与校验 <security>` · :doc:`privacy`

本版新增 :doc:`板孔工作台 <plates>` 和 :ref:`Agent 自然语言排板 <agent-plan>` 。可跟着 :ref:`排板录屏 <video-studio>` 练习。

#. 在 Windows 的 **设置 → 系统 → 系统信息** 中查看“系统类型”。请使用基于 x64 的 64 位 Windows 电脑。单位管理的电脑请先确认安装权限。
#. 若浏览器或安全软件显示风险警告，请停止下载和安装。确认可访问后，在 GitHub 发布页核对仓库和版本，在 **Assets（附件）** 中找到 **EndoResearch-Windows-x64-setup.exe** 和 **SHA256SUMS.txt** 。无需下载源代码。
#. 按 :doc:`security` 核对文件并进行病毒扫描。先关闭旧版、备份项目。确认机构允许且无安全警告后，双击安装包并按提示操作。首次安装可能需要联网获取 WebView2。
#. 在 Windows 开始菜单搜索 **EndoResearch** 并启动。看到“普通模式”和“Agent 模式”后，先用普通模式练习，无需注册模型账号。

.. warning::

   测试版尚未签名。若 Windows 提示发布者未知、文件被拦截或单位限制安装，请暂停并联系信息部门，保留系统防护。
   更新已有版本前请先 :doc:`备份项目 <help>` 。离线电脑请让信息部门预装 `Microsoft Edge WebView2 Runtime <https://developer.microsoft.com/microsoft-edge/webview2/>`_ 。

第一次保存
----------------

#. 启动应用，选择 :guilabel:`普通模式` ，在 :guilabel:`项目名称` 填入“练习一”，点 :guilabel:`新建项目` 。
#. 填写 :guilabel:`实验名称` 。等到项目栏显示“已保存 · 修订 …”，记下修订号。尚未关联项目的临时草稿可能在关窗后丢失。
#. 关闭并重新打开应用，核对项目名和实验名。:guilabel:`打开项目` 优先列出最近五个项目，同名项目可用 ID 前缀区分。
#. 有数据时点 :guilabel:`快捷导入` 。想调整设计时点 :guilabel:`继续实验` 。已有结果时点 :guilabel:`查看分析历史` 。

.. figure:: images/workbench.png
   :alt: 练习一已保存，项目下方有继续实验、快捷导入、查看分析历史三个入口
   :width: 100%

   先看右上角的“已保存”，再选择下一步。第一次用示例文件时，点中间的“快捷导入”。

项目文件在哪里
-------------------

将下面的路径粘贴到 Windows 文件资源管理器地址栏。项目以完整 UUID 为文件夹名。

.. code-block:: text

   %LOCALAPPDATA%\com.wangtianxiang.endoresearch\projects

在项目的 ``exports`` 目录查看导出结果。复制、迁移或卸载前，请按 :doc:`help` 备份整个项目目录。
