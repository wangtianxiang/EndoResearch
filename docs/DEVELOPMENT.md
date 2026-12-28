# EndoResearch 开发指南

面向第一次贡献代码的开发者、负责维护接口的工程师，以及在仓库中协作的编程 Agent。先阅读根目录 [AGENTS.md](../AGENTS.md)，再对照 [用户手册](user/index.rst) 确认用户看到的行为。本文描述当前实现。字段以 [JSON Schema](../contracts/) 和可执行测试为准。

## 1. 在本机跑通一条路径

目标平台是 Windows x64。开发和浏览器回归也可以在 Linux 上运行。使用 Python 3.12、Node.js 22 和根目录 package.json 指定的 pnpm 10。以下 PowerShell 命令从仓库根目录执行。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r ci/requirements.txt
pnpm install --frozen-lockfile
python ci/check_public.py
pnpm check
python -m pytest -q
pnpm exec playwright install chromium
pnpm test:e2e
```

Linux 激活命令为 `source .venv/bin/activate`。端到端测试会在 5173 端口启动 Vite，运行前关闭手动预览。已有 Chromium 时可设置 `CHROMIUM_PATH`。单独运行 `pnpm dev:web` 只能看到浏览器草稿界面。Playwright 在浏览器中替换 Tauri IPC，再调用真实 Python CLI，无法证明 WebView2 或安装包正常。

**第一个可验证改动**　例如增加一个只读摘要字段，先写一个失败的合成夹具测试，再改服务返回值、结果契约和展示。运行 `python -m pytest tests/test_tools.py tests/test_protocol.py -q`，接着跑上面的完整检查。不要依赖本机已有项目或在线模型。

## 2. 架构和调用边界

```mermaid
flowchart TD
  UI[普通工作台和助手共享编辑器] --> IPC[Tauri project IPC]
  IPC --> CLI[本地 JSON CLI]
  CLI --> Host[项目服务 handle]
  CLI --> Tools[限定工具 call_tool]
  External[外部 MCP 客户端] --> MCP[独立 stdio Server]
  MCP --> Tools
  Host --> Assistant[助手授权与 Provider]
  Assistant --> Tools
  Tools --> Core[项目事务与领域模块]
  Host --> Core
  Core --> DB[(SQLite 项目库)]
  Core --> Files[项目导出目录]
```

| 修改点 | 先读的文件 | 应保持的边界 |
|---|---|---|
| 项目窗口、保存和外部变更 | [main.tsx](../apps/desktop/src/main.tsx)、[projects.ts](../apps/desktop/src/projects.ts)、[service.ts](../apps/desktop/src/service.ts) | React 处理输入、选中、焦点、草稿和显示。正式计算留在 Python |
| 进程与资源路径 | [main.rs](../apps/desktop/src-tauri/src/main.rs)、[cli.py](../python/endo/cli.py) | 宿主决定库路径。IPC 传 UTF-8 JSON，模型不得构造进程参数 |
| 项目事务、迁移、重放 | [projects.py](../python/endo/projects.py)、[audit.py](../python/endo/audit.py) | 一份项目一个 SQLite 数据库。写入、版本检查和事件记录保持一致 |
| 工具与协议 | [tools.py](../python/endo/tools.py)、[plate_tools.py](../python/endo/plate_tools.py)、[protocol.py](../python/endo/protocol.py) | 工具注册表声明别名、必填字段、读写和版本要求。MCP 使用官方 Python SDK |
| 设计与布局 | [design.py](../python/endo/design.py)、[plates.py](../python/endo/plates.py)、[mix.py](../python/endo/mix.py)、[qpcr.py](../python/endo/qpcr.py) | 保留样本身份，坐标只在相应板内有意义 |
| 导入与结果 | [preview.py](../python/endo/preview.py)、[analysis.py](../python/endo/analysis.py)、[inference.py](../python/endo/inference.py) | 原始字节、摘要、映射、来源、复核决定及分析版本共同追溯 |
| 输出 | [figures.py](../python/endo/figures.py)、[plate_report.py](../python/endo/plate_report.py) | 图形绑定分析 ID 与版本。导出使用受控相对路径，完整生成后再对外可见 |
| 对话 | [Assistant.tsx](../apps/desktop/src/Assistant.tsx)、[assistant.py](../python/endo/assistant.py)、[providers.py](../python/endo/providers.py) | 模拟操作与远程问答分开。模型不可执行任意命令、SQL 或文件操作 |

项目服务是一套可由多个进程加载的实现。关闭桌面后 CLI 和 MCP 仍可运行，无需常驻 HTTP 服务。科学计算不依赖模型、网络或凭据。不要把公式、舍入、统计推断或权限判断复制到新客户端。

## 3. 选择 API

### 可信本地入口

宿主管理项目库，使用 [project.schema.json](../contracts/project.schema.json) 的 `op`。例如 `list`、`create`、`open`、`save`、`undo`。创建项目时一并创建实验。不要把这个入口原样暴露给外部 Agent。

下面在临时目录中创建合成项目并读取第一块板。命令在已激活 Python 环境的 PowerShell 中执行。

```powershell
$library = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
Push-Location python
try {
  $p = '{"op":"create","title":"Demo"}' | python -m endo.cli $library | ConvertFrom-Json
  $id = $p.id
  $read = @{tool='plate_get'; project_id=$id; object_id='plate01'}
  $read | ConvertTo-Json -Compress | python -m endo.cli $library --project-id $id
  python -m endo.cli $library --project-id $id --diagnose
  python -m endo.cli $library --project-id $id --mcp-config
} finally { Pop-Location }
```

检查读取结果包含 `revision`、`rows`、`cols`、`wells` 和 `locked`。诊断结果中的 `registered` 是注册总数。只读会话实际能发现的工具更少。Windows 安装版用安装目录下的 `engine\endo\endo.exe` 代替 `python -m endo.cli`。

### 项目级 CLI 和 MCP

限定 CLI 每次从 stdin 接收一个 JSON 对象，包含 `tool` 和 `project_id`。MCP 使用 `--mcp` 启动 stdio 子进程，客户端先 initialize，再 tools/list，最后 tools/call。下面仅展示调用的 params，实际 UUID 从宿主授权中获取。

```json
{
  "name": "plate_get",
  "arguments": {
    "project_id": "00000000-0000-0000-0000-000000000001",
    "object_id": "plate01"
  }
}
```

MCP 的 arguments 不再传 `tool`。客户端读取 `structuredContent` 并检查 `isError`，不要解析文本摘要。stdout 只允许协议帧。服务在 stdio 开始读取前加载统计依赖，避免 Windows 首次统计请求阻塞。远程环境不会自动获得访问本地进程的能力。

### 工具速查

每项使用同一项目 ID。下表“版本读”要求 `expected_revision`。全部写操作还要求 `request_id`、预期修订和宿主授予的写权限。对照 [工具请求](../contracts/tool.schema.json)、[工具响应](../contracts/tool-result.schema.json)、[板请求](../contracts/plate-tool.schema.json) 和 [板响应](../contracts/plate-result.schema.json)。

| 工具 | 权限 | 附加参数或用途 |
|---|---|---|
| `project_open`、`project_get_context`、`sample_list` | 读 | 项目摘要、含设计的上下文、样本清单 |
| `project_changes` | 读 | `after` 为事件游标，按返回的 cursor 继续 |
| `experiment_update` | 写 | 完整 design。授权范围限已有项目 |
| `plate_preview`、`plate_apply` | 版本读、写 | proposal，写入另需预览 digest |
| `plate_templates`、`plate_template` | 版本读、写 | 项目模板目录，另存时提供 template |
| `plate_batch` | 写 | batch，整批校验后写入一个修订 |
| `plate_get` | 读 | object_id |
| `plate_design`、`plate_lock`、`plate_move` | 写 | 分别传 mode、object_id 与 well、object_id 与 args |
| `mix_calculate`、`mix_export` | 版本读、写 | scope、plate |
| `plate_export` | 写 | plate，返回 SVG、PDF、CSV 相对路径 |
| `omics_inspect`、`omics_preview` | 版本读 | file 和 sheet 或 rules |
| `omics_template`、`omics_analyze` | 写 | file、rules 和 template 或 comparison |
| `omics_catalog`、`omics_get` | 版本读 | 模板及历史列表无需额外字段，查看结果传 run_id |
| `omics_export` | 写 | run_id |
| `qpcr_plan` | 版本读 | plate |
| `qpcr_import`、`qpcr_qc` | 版本读 | file、mapping |
| `qpcr_analyze` | 写 | file、mapping、options |
| `analysis_list`、`analysis_get`、`stats_run` | 版本读 | 列出版本、按 run_id 读取、按 run_id 和 method 统计 |
| `figure_list`、`figure_preview` | 版本读 | run_id，预览另需 spec |
| `figure_create`、`figure_update`、`figure_export` | 写 | 均需 run_id。创建和更新需 spec，更新和导出需 figure_id 与 version |
| `raw_index`、`history_undo` | 写 | 核验原始文件、补偿上一项目修订 |

成功返回对象 ID、修订、警告和制品引用。多数结果在 `data` 中，孔板操作直接返回布局。校验失败检查 `error`、`field`、`message`、`retryable`。可信本地接口的错误结构可能不同，不要向外转发完整项目快照。

### 培养板提案与确认

在 [studio.py](../python/endo/studio.py) 中处理 [排板契约](../contracts/studio.schema.json)。例如在项目授权范围内调用 `plate_preview`，附带当前 expected_revision 和以下 proposal 值。

```json
{"prompt":"按浓度0、5、10 μM和时间6、24 h交叉分组，每组3个样本，2个复孔，96孔板，随机种子42，避开边缘孔"}
```

也可传入结构化参数，例如 `{"mode":"random","seed":42,"edge":true,"distribution":"separate"}`，或单独传 `{"template":"A"}`。离线语言规则在 plate_language.py 中维护。在线改写只返回待解析文字，采用单次授权和空工具范围。严禁把模型回复直接作为命令分派。展示设计、位置、notes 与 issues。用户确认且无阻断问题后，用相同项目、修订、proposal、返回的 data.digest 及新 request_id 调用 `plate_apply`。服务在写事务内重新计算并核对摘要，旧预览失效时请重新读取。摘要用于绑定方案，写授权由宿主独立检查。

`plate_batch` 的 batch 例如 `{"action":"swap","sources":[0,1],"targets":[12,13]}`。位置为跨板连续的零基行优先索引。lock、unlock 仅传 sources。swap、assign 还需等长 targets。保留锁孔、边缘和复孔分布限制，禁止前端另算配比。mix_calculate 的 quality 返回库存估算与核对状态，只有单板且无警告时才会有 steps。测量数据由用户提供，校准不得外推。

### 组学矩阵和复现

[矩阵契约](../contracts/omics.schema.json) 描述模板、比较及结果。将文件按 file 的 format 和 base64 content 传给 omics_inspect，sheet 传空字符串选择第一张表。以 [示例](user/examples/omics.csv) 为例，给 omics_preview 传入以下 rules。编号从 1 开始。

```json
{"layout":"features","sheet":"CSV","header":1,"id":1,"group":2,"first":2}
```

复核预览后，写入时指定新的 request_id。给 omics_template 增加 template 名称，复用时从 omics_catalog 读取含结构签名的 rules。只保存映射规则，不保留手动分组。给 omics_analyze 增加以下 comparison。

```json
{"kind":"metabolite","scale":"linear","control":"Control","case":"GroupB","qc":"QC","blank":"Blank","fold":2,"fdr":0.05}
```

未指定 QC 或空白时相应字段用空字符串。已归一化表达矩阵选择 expression。服务在独立快照中保存原始文件、解析矩阵、比较参数和结果。用返回的 run_id 读回或导出。写入会产生项目事件，无需修改实验设计修订。

仅在可信环境中审查后运行导出的脚本。使用 ci/requirements.txt 对应 Python 3.12 环境，在新导出目录执行 `python -I analyze.py` 复算得到 analysis-recomputed.json。执行 `python -I replay.py` 从 figure-data.json 和 figure-spec.json 生成 replay 子目录。两个脚本互相独立，均拒绝覆盖。输入表格、模板和项目数据不得作为脚本执行。

## 4. 修改数据而不覆盖其他人的工作

1. 从项目服务读取目标对象及当前修订。用宿主启动参数绑定项目和权限。默认只读，`--allow-write` 只给受信任的本地客户端。调用参数不能扩大权限。
2. 生成一次请求 ID 并与操作参数一起保留。以 `plate_move` 为例，传入 `object_id`、`expected_revision`、`request_id` 和 `args`，服务检查版本和锁孔。操作审计与提交在同一事务内完成。
3. 丢失回执时先查提交状态。完整重放同一请求应得到原结果；复用 ID 更改参数会返回 `REQUEST_ID_REUSED`。收到 `STALE_REVISION` 后重新读取并让用户检查差异，不自动覆盖新状态。
4. 项目修订、事件游标和图形版本分别维护。分析、导出或图形事件未必改变项目修订。轮询要消费事件，图形更新另验 version。遇到 `STALE_FIGURE` 保留旧稿，允许查看新版或另存独立副本。
5. 迁移旧库前先备份。原始数据只读，导入内容不可信，拒绝越界路径、链接逃逸和公式。缺失值不可补零，不静默删除异常，技术重复不可当作独立 n。

## 5. 扩展一个工具或 Agent

- 先写出输入、输出、权限、版本和失败条件。检查现有领域模块能否复用。新增字段同步修改对应的 [设计](../contracts/design.schema.json)、[qPCR](../contracts/qpcr.schema.json)、[分析](../contracts/analysis.schema.json) 或 [图形](../contracts/figure.schema.json) 契约。
- 在 Python 服务实现行为，再更新 `TOOLS`、`translate`、`view` 以及 `protocol.schemas` 的结果映射。检查 CLI、MCP 和 GUI 用同一合成项目得到一致结果。新增本地写命令还需检查前端请求 ID 生成。
- 加入内置助手前，按最小权限审查读写白名单。对话中的文本不是授权。只读外部查询、离线模拟和真实 Provider 分别验证。写提议显示对象、修订和具体变化，得到明确批准后再执行。
- 在线 Provider 需按本次问题、会话、项目修订及范围确认。当前最多两轮、一次指定汇总读取，超时 75 秒。凭据只通过 Windows 凭据管理器获取。会话和日志不要记录密钥；诊断不得泄露原始输入、本地绝对路径或其他项目的内容。
- 测试成功、输入错误、拒绝授权、旧版本竞争、重复提交、取消、超时及断线。模型回环测试只验证适配器，不能写成已通过真实服务认证。

## 6. 交付与审核规则

| 核对目标 | 对应证据 |
|---|---|
| 工具权限、结果结构和重放 | [test_tools.py](../tests/test_tools.py)、[test_plate_tools.py](../tests/test_plate_tools.py) |
| 真实协议和跨进程一致性 | [test_protocol.py](../tests/test_protocol.py)、[test_transports.py](../tests/test_transports.py) |
| 助手授权和连接 | [test_assistant.py](../tests/test_assistant.py)、[test_providers.py](../tests/test_providers.py) |
| 桌面交互和恢复 | [projects.spec.ts](../e2e/projects.spec.ts)、[workspace.spec.ts](../e2e/workspace.spec.ts) |
| Windows 打包、启动、安装与卸载 | [desktop.py](../ci/desktop.py)、[smoke.ps1](../ci/smoke.ps1)、[install_check.ps1](../ci/install_check.ps1) |

Windows 构建需 Visual Studio 2022 C++ 桌面工具、Windows SDK、Rust stable MSVC、PowerShell 7 和 WebView2。依次运行 `pnpm desktop:build` 和 `pnpm desktop:smoke`。检查 `out/installers/` 中新生成的安装包。安装与卸载自动测试只在一次性托管 Windows runner 上运行。发布判断应分开记录源码测试、打包测试、干净机实测与签名状态。

使用独立任务分支和英文 PR 标题、正文。只暂存明确路径，审查整个差异、依赖和新增资源，执行 `git diff --cached --check` 和 `python ci/check_public.py`。示例仅用合成数据。不得提交个人资料、密钥、本地环境、未发表数据或运行日志。不要直推 main、强推、绕过规则或在特权工作流中执行 PR 的代码。

等待 `verify`、`windows` 和 `CI acceptance` 成功。不得为通过验收而跳过 Windows、删除就绪标记或弱化断言。只有符合仓库规则的非草稿同仓库维护者 PR 可登记原生 squash 自动合并。外部贡献者照常提交 PR 供审核。

## 7. 维护使用手册

使用手册位于 [docs/user](user/)，使用 Sphinx、PyData 和中文分词。网站仅从该目录构建。开发指南保留在 GitHub 上。

```sh
python -m pip install -r docs/requirements.txt
python -m sphinx -W --keep-going -b html -d build/doctrees docs/user build/html
python -m http.server --directory build/html 8000
```

修改 UI 文字或 API 时核对示例、链接和结果。手册只引用公开资源，严禁将整个仓库复制到静态站点。合入 main 后发布工作流更新 gh-pages 根目录。不要直接编辑生成的 HTML。手册首页引导读者进入安装页，只有安装页提供版本链接。发布用校验和比对内容，避免时间戳相同且长度相同的文件漏更新。

[手册策略](handbook_policy.py) 在 Sphinx 构建结束时检查表单、脚本和下载链接，按页加入 CSP。GitHub Pages 使用 HTML meta 策略，不能替代 HTTP 响应头中的框架嵌入限制。升级主题时逐项核对脚本和中文翻译逻辑，验证搜索、主题切换和录屏播放。不要为修复报错启用任意内联脚本或动态代码求值。

## 8. 发布 Windows 版本

获得发布授权后，在任务分支同步 package.json、Tauri 配置、Cargo.toml 和 Cargo.lock 的版本。等 PR 自动合入并核对 main 验收后，给该提交推送版本标签。创建任何远端标签都会触发 [Windows release](../.github/workflows/release.yml)，含连字符的标签标为预发布。不要推送临时标签或移动已发布标签。

工作流重新运行完整 CI，在 Windows 构建和冒烟测试通过后才处理该次制品。发布任务只接收扫描通过的安装包，再次核对清单和扫描返回的 SHA-256 后生成附件。发布成功后先下载校验，再通过 PR 将 README、手册安装页指向具体版本的 GitHub Release 页面。请勿从手册直接链接 EXE 或使用不包含预发布版的 latest。保留手册根目录下的 Google 站点验证文件。

### 发布前扫描

[扫描工作流](../.github/workflows/scan.yml) 从同次运行读取唯一的 NSIS 安装包。ClamAV 官方容器更新病毒库时不挂载安装包，扫描时关闭容器网络并通过标准输入读取文件。扫描结果异常、超限、病毒库超过七天或校验失败均阻止发布。更新失败仅允许使用仍在有效期内的库。扫描无法证明软件没有漏洞或恶意行为，也不代表 Google 已解除站点警告。

修改扫描或发布工作流的 PR 以及手动运行 Windows malware scan 时，用固定摘要的公开 alpha.2 安装包测试扫描器，不创建发布、不执行安装包。遇到警告时检查引擎版本、库日期、扫描上限和具体检测名称。不要跳过扫描或将文件加入排除列表。

### 可选的 Windows 安装包签名

默认不设置仓库变量 `WINDOWS_SIGNING`，工作流会明确标注未签名。此接口只签最终安装包，不单独签署内含程序。启用前需完成以下配置。

1. 在 Microsoft Artifact Signing 完成公共信任身份验证，创建 Public Trust 证书配置。为专用 Entra 应用仅在该配置范围分配 Artifact Signing Certificate Profile Signer 角色。
2. 在 GitHub 创建受保护的环境 `windows-signing`，限制为受信任的发布标签，配置独立审核者。审核时检查提交来自已验收的 main。按 [官方 OIDC 指南](https://github.com/Azure/artifact-signing-action/blob/v2.0.0/docs/OIDC.md) 将联合身份绑定到本仓库的该环境，使用 GitHub Actions 颁发者及 Azure 令牌交换受众。不要保存私钥、PFX、密码或长期客户端密钥。
3. 在该环境的 Variables 中设置 `AZURE_CLIENT_ID`、`AZURE_TENANT_ID`、`AZURE_SUBSCRIPTION_ID`、`SIGNING_ENDPOINT`（区域 HTTPS 地址，保留末尾斜杠）、`SIGNING_ACCOUNT`、`SIGNING_PROFILE` 和 `SIGNING_SUBJECT`（与 Windows 证书 Subject 完整字符串一致）。
4. 最后在仓库 Actions Variables 中将 `WINDOWS_SIGNING` 设为 `enabled`。签名任务使用 OIDC、SHA-256 和 RFC 3161 时间戳。配置错误、签名无效、发布者不符或缺少时间戳均不能回退至未签名发布。签名后重算摘要并扫描签名后的文件。首次启用时用获准发布的版本复核证书链、发布者和时间戳，并在手册中公布核实过的发布者信息。

## 9. 报告、论文和复核

[文档契约](../contracts/document.schema.json) 对应 [项目服务](../python/endo/documents.py)。所有下列工具需要项目 ID 和 expected_revision。写入还需 request_id 和宿主写权限。

| 工具 | 权限 | 输入与返回 |
|---|---|---|
| document_catalog | 版本读 | 返回可选来源和历史版本 |
| document_preview | 版本读 | selection 生成 document 和 digest |
| document_create | 写 | 同一 selection、digest，经二次核对后返回 document_id、version |
| document_get、document_check | 版本读 | document_id、version，返回文稿或核对清单 |
| document_update | 写 | document_id、version、changes，返回新版本 |
| document_diff | 版本读 | document_id、version、previous，比较两个保存版本 |
| document_extract | 版本读 | content 为 DOCX 的 base64，只提取正文 |
| document_export | 写 | document_id、version，返回导出目录及相对文件名 |

从目录中选取真实 run_id，项目设计使用项目 ID。例如给 preview 传入以下 selection，替换占位符。

```json
{"style":"paper","language":"en","method":"none","sources":[{"kind":"project","run_id":"PROJECT_UUID"}]}
```

更新章节使用 `{"section":{"index":0,"heading":"Abstract","text":"Planned n = [[1:samples]].","locked":false}}` 作为 changes。章节下标从零开始，证据来源从一开始。索引等于当前章节数可追加章节。解锁不得同时更改已锁定正文。版本冲突时取回最新版本并展示差异，不自动重试覆盖。文档写入产生项目事件，不改变实验修订号。

[证据服务](../python/endo/evidence.py) 从真实记录生成表格、文字、图注、摘要和受限指标。检验失败保留警告。切勿将已生成片段误认为经过同行审核。预览确认依赖文稿和证据快照摘要，历史导出按冻结的结果、图形和指标渲染。检查会提示设计或图形版本变化，不按创建时间猜测哪项独立分析应当替换旧稿。

在线撰写复用 assistant.model 的单次 consent 与取消机制，scope_model 固定为 none。只发送用户已预览的提示正文，禁止隐式追加文件或调用写工具。模型返回值进入候选区，采纳后也须显式保存。集成测试应覆盖权限、重复写入、过期摘要、锁定、HTML 转义、恶意文件拒绝及打包后的五种格式导出。

### 文献与投稿接口

`reference_parse` 输入 encoding（csl、ris、bibtex、endnote）和 bibliography 文本，返回 records。
`reference_format` 接受同一 encoding、records 和 citation_style（numeric、author-year），返回 bibliography 和 citations。
二者在本地执行，均需指定项目和 expected_revision。题录字段是 CSL JSON 的子集，保留题名、作者、刊物、编号和摘要等，详见 formats.py。

默认隐藏并拒绝 `reference_search` 和 `reference_verify`。在项目限定的 CLI 或 MCP 进程启动时显式指定
`--allow-literature` 才能开放这两个只读网络工具。它与 `--allow-write` 独立。宿主必须先让用户核对外发信息，再传 consent=true。
前者接收 database、query，返回 matches。后者接收 identifier，返回 metadata。使用固定服务地址，禁止由检索结果触发任意 URL 请求。请用模拟响应测试。

`document_update` 的 changes 支持 library 和 profile，字段见 contracts/reference.schema.json。
library 采用完整列表追加，已保存题录不能被替换或重排，允许修订作者登记的 status、locator。
`[[ref:1]]` 绑定第一条题录。profile 约束由用户填写，保存模板来源与核对日期。
`document_check` 检查漏引、复核状态、篇幅与必需章节，不对论断作真实性认证。导出时记录题录与版本对应关系。

### 文献服务网络配置

桌面、CLI 和 MCP 共用题录服务。默认直连。仅由受信任的宿主进程设置 `ENDORESEARCH_LITERATURE_NETWORK=system`，按机构要求配置 HTTPX 环境变量 `HTTPS_PROXY`、`NO_PROXY`、`SSL_CERT_FILE`。部分 MCP 客户端会过滤环境变量，需要显式传入配置。禁止从工具参数或项目文件读取网络设置。这项配置不改变模型服务网络设置。每次查询仍须确认，CLI 和 MCP 还须显式授予 `--allow-literature`。

仅向 OpenAlex works 接口提交可选 Windows 普通凭据 `EndoResearch/openalex`。避免记录请求 URL、请求头或联系信息。自动化测试使用 MockTransport 和模拟凭据。获准联网后可核对 PMID 28792871 与 DOI 10.1056/nejmc1708004。额度耗尽时由用户决定是否改用其他服务，禁止自动转发查询。
