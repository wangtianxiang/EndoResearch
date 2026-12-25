安装与第一个项目
=======================

安装 Windows 测试版
--------------------------

.. container:: download-windows

   `下载 Windows 64 位安装包 <https://github.com/wangtianxiang/EndoResearch/releases/download/v0.1.0-alpha.2/EndoResearch-Windows-x64-setup.exe>`_

   `v0.1.0-alpha.2 <https://github.com/wangtianxiang/EndoResearch/releases/tag/v0.1.0-alpha.2>`_ · 未签名测试版 · `查看所有版本 <https://github.com/wangtianxiang/EndoResearch/releases>`_

本版新增 :doc:`omics` 、 :doc:`reports` 和 :doc:`literature` 。可跟着 :doc:`videos` 练习。

#. 在 Windows 的 **设置 → 系统 → 系统信息** 中查看“系统类型”。请使用基于 x64 的 64 位 Windows 电脑。单位管理的电脑请先确认安装权限。
#. 点击上方下载按钮。浏览器没有开始下载时，点击上方版本号进入发布页，展开 **Assets（附件）** ，点击 **EndoResearch-Windows-x64-setup.exe** 。无需登录、下载源代码或解压。
#. 在浏览器按 **Ctrl + J** 打开下载列表。确认文件来自本项目的 GitHub 发布页，双击安装包，按提示完成安装。首次安装建议联网，软件已包含计算所需组件。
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
