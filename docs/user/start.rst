安装与第一个项目
=======================

安装 Windows 测试版
--------------------------

#. 登录 GitHub，打开 `构建记录 <https://github.com/wangtianxiang/EndoResearch/actions/workflows/ci.yml?query=branch%3Amain>`_ ，选择 main 上成功的运行。
   在页面底部 **Artifacts** 下载名称以 ``EndoResearch-Windows-x64`` 开头的压缩包。制品保留 14 天，过期后请选择更新的成功运行。
#. 解压，在解压目录的 PowerShell 中执行下列命令。将第一行输出的 SHA-256 与第二行文件中同名安装程序的摘要逐字核对。

   .. code-block:: powershell

      Get-FileHash .\*-setup.exe -Algorithm SHA256
      Get-Content .\SHA256SUMS.txt

#. 核对来源和摘要后，运行名称以 ``-setup.exe`` 结尾的程序，按提示安装到当前用户。应用带有本地计算服务，无需另装 Python。离线设备请预先安装 `Microsoft Edge WebView2 Runtime <https://developer.microsoft.com/microsoft-edge/webview2/>`_ 。

.. warning::

   当前测试包没有代码签名。来源不明、校验失败或系统阻止运行时请暂停并联系维护者，保留系统防护。

第一次保存
----------------

#. 启动应用，选择 :guilabel:`普通模式` ，在 :guilabel:`项目名称` 填入“练习一”，点 :guilabel:`新建项目` 。
#. 填写 :guilabel:`实验名称` 。等到项目栏显示“已保存 · 修订 …”，记下修订号。尚未关联项目的临时草稿可能在关窗后丢失。
#. 关闭并重新打开应用，核对项目名和实验名。:guilabel:`打开项目` 优先列出最近五个项目，同名项目可用 ID 前缀区分。
#. 有数据时点 :guilabel:`快捷导入` 。想调整设计时点 :guilabel:`继续实验` 。已有结果时点 :guilabel:`查看分析历史` 。

项目文件在哪里
-------------------

将下面的路径粘贴到 Windows 文件资源管理器地址栏。项目以完整 UUID 为文件夹名。

.. code-block:: text

   %LOCALAPPDATA%\com.wangtianxiang.endoresearch\projects

在项目的 ``exports`` 目录查看导出结果。复制、迁移或卸载前，请按 :doc:`help` 备份整个项目目录。
