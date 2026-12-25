# EndoResearch

面向内分泌与代谢研究的 Windows 桌面工作站，规划支持实验分组、孔板设计、qPCR 数据处理、统计绘图及可选智能助手。

当前处于工程初始化阶段，尚无正式安装版本。所有公开样例应使用合成数据。请勿在问题报告中上传真实患者、供体或未发表实验数据。

## 检查

在仓库根目录执行 `python ci/check_public.py`。该脚本检查常见受限路径与部分凭据格式，不能替代人工审查。Windows 安装包工作流由 ci/desktop.ready 启用。

## 开发与验证

当前版本提供普通模式和 Agent 模式的离线窗口。实验名称与问题草稿仅在窗口内保留，尚未接入模型、持久化或科学计算。

使用 Node.js 22.12+、pnpm 10 和 Python 3.12，在仓库根目录执行以下命令。

```sh
pnpm install --frozen-lockfile
python -m pip install -r ci/requirements.txt
python ci/check_public.py
pnpm check
python -m pytest
pnpm exec playwright install chromium
pnpm test:e2e
```

运行 `pnpm dev:web` 可在浏览器预览。若使用已安装的 Chromium，可通过 `CHROMIUM_PATH` 指定可执行文件。端到端测试会自行启动预览，请先释放 5173 端口。

## Windows x64 安装包

使用 Windows x64、PowerShell 7、Visual Studio 2022 C++ 桌面开发工具、Windows SDK、Rust stable MSVC 和 WebView2 Runtime。首次构建需要联网下载依赖及 NSIS 工具。完成上述依赖安装后执行以下命令。

```powershell
rustup default stable-x86_64-pc-windows-msvc
pnpm desktop:build
pnpm desktop:smoke
```

构建生成未签名的 `out/installers/*-setup.exe`。重复构建前移走该目录及 `apps/desktop/src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/` 中的旧产物。启动检查运行本次编译的应用，等待前端就绪并验证正常退出。CI 成功后会上传安装包及 SHA256SUMS.txt。安装、卸载及无开发工具的干净系统验收需另行进行。缺少 WebView2 的设备安装时可能需要联网。
