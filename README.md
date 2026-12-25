# EndoResearch

面向内分泌与代谢研究的 Windows 桌面工作站，支持实验分组、孔板设计、qPCR 数据处理、统计绘图及可选智能助手。

[使用手册](https://wangtianxiang.github.io/EndoResearch/) · [开发者指南](docs/DEVELOPMENT.md) · [手册源码](docs/user/index.rst)

[下载 Windows 64 位安装包](https://github.com/wangtianxiang/EndoResearch/releases/download/v0.1.0-alpha.2/EndoResearch-Windows-x64-setup.exe) · [所有版本](https://github.com/wangtianxiang/EndoResearch/releases)

当前为 [v0.1.0-alpha.2](https://github.com/wangtianxiang/EndoResearch/releases/tag/v0.1.0-alpha.2) 未签名测试版。详见[安装、备份与离线验收手册](apps/desktop/src-tauri/Windows.txt)。所有公开样例应使用合成数据。请勿在问题报告中上传真实患者、供体或未发表实验数据。

## 检查

在仓库根目录执行 `python ci/check_public.py`。该脚本检查常见受限路径与部分凭据格式，不能替代人工审查。Windows 安装包工作流由 ci/desktop.ready 启用。

## 开发与验证

当前版本提供普通模式和 Agent 模式的离线窗口。桌面端使用打包的本地计算服务，外部模型连接可选。浏览器预览仅支持临时草稿。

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

构建生成未签名的 `out/installers/*-setup.exe`。重复构建前移走该目录及 `apps/desktop/src-tauri/target/x86_64-pc-windows-msvc/release/bundle/nsis/` 中的旧产物。启动检查运行本次编译的应用，等待前端就绪并验证正常退出。CI 成功后会上传安装包及 SHA256SUMS.txt。托管 Windows CI 还会在临时目录静默安装，限制应用 PATH 后验证 CLI、MCP、桌面启动、迁移备份、卸载及项目保留。完整的干净 Windows 11 离线验收需要独立机器。缺少 WebView2 的设备安装时可能需要联网。

## 本地项目

Windows 桌面端输入项目名称后点击“新建项目”。未关联项目时，新建会保留当前输入。已打开项目时，新建从空白开始。通过“打开项目”选择已有项目。实验名称与问题草稿停止编辑 400 毫秒后自动保存，状态显示最新修订。撤销将上次保存前的内容写入新修订。并发修改冲突时可另存为新项目。

应用启动时打开上次项目，并尝试从 WebView 本地缓存恢复未提交的输入。请等到显示“已保存”再退出。缓存和 SQLite 历史均未加密，清空输入不会擦除历史。

项目库位于 `%LOCALAPPDATA%\com.wangtianxiang.endoresearch\projects`。每个项目使用独立 UUID 目录，含 `project.sqlite`、`raw`、`derived`、`figures`、`exports`。关闭应用后备份整个目录。数据库使用 WAL，升级前会创建 SQLite 备份。项目目录应由当前用户独占。

### 命令行

在仓库的 `python` 目录使用 Python 3.12。以下 PowerShell 命令在临时项目库创建示例并重新打开。

```powershell
$library = Join-Path $env:TEMP 'EndoDemo'
$item = '{"op":"create","title":"Demo"}' | python -m endo.cli $library | ConvertFrom-Json
@{op='open';id=$item.id} | ConvertTo-Json -Compress | python -m endo.cli $library
```

每次调用通过标准输入接收一个 UTF-8 JSON 对象，格式见 [请求定义](contracts/project.schema.json)。新建、打开、保存和撤销返回项目及实验 ID、标题、修订、实验名称和问题草稿。list 返回 projects 列表。index_raw 首次登记 raw 目录中普通文件的 SHA-256，返回 hashes，后续检测到文件修改或缺失会报错。调用方应检查返回的 error 字段。STALE_REVISION 附带 current 最新快照，PROJECT_ERROR 表示输入、文件或存储异常。

## 实验设计与样本清单

在 Windows 桌面端新建或打开项目后，普通模式会显示实验设计表单。可以填写细胞来源、干预期和批次，增删分组，设置组名、终浓度、单位、每组独立样本数、技术重复数、培养板规格和每孔体积。示例数据仅用于演示。切换单位会保留原数值。

每个组使用相同的独立样本数（1–100），每个样本的技术重复数为 1–12，最多支持 32 组。每个技术重复占一个孔。默认四组各 6 个独立样本、每个样本占一孔，合计 24 个样本，需 2 块 12 孔板。每组改为 7 个时需 3 块。保存后自动生成培养板孔位。

服务在保存后自动生成清单。组名变化不会改变样本 ID 或顺序。输入不完整时保存草稿并显示校验问题，修正后重新生成清单。撤销会还原上一修订的整个设计。旧版项目在首次打开时备份并升级到数据库版本 4。

命令行 create、open、save 和 undo 的响应包含 [design 草稿](contracts/design.schema.json) 与 roster。修改草稿时保留组 UUID，新增组时分配新的 UUID。save 省略 design 会保留原设计。roster.samples 中每个样本包含 id、group_id 和组内序号 index。roster.errors 为空时还会返回占用孔数 wells、培养板数 plates 和空余孔数 spare。

## GitHub 自动合并配置

首次引入工作流的 PR 需按现有流程审核合并。待 CI 完成后，在 GitHub 仓库设置中配置以下选项。

1. 在 **Rules → Rulesets** 为 `main` 启用 Active 分支规则集。开启 **Require a pull request before merging** 和 **Require status checks to pass**。将 GitHub Actions 提供的 **`CI acceptance`** 设为必需检查，建议要求分支保持最新。不要给自动化账号设置绕过权限。
2. 在 **General → Pull Requests** 中启用 **Allow squash merging** 和 **Allow auto-merge**。保留现有审核要求。
3. 自动合并工作流使用 GitHub 托管的令牌，仅处理同仓库作者为 `wangtianxiang`、目标为 `main`、来源分支以 `codex/` 或 `feature/` 开头的非草稿 PR。新建、重新打开、转为可审核、更新提交或编辑 PR 时会重新核对。未检测到上述规则时拒绝启用。它只请求 GitHub 原生 squash 自动合并，不代替审核或直接合并。

统一检查要求 verify、windows 和 Windows 构建与启动测试均成功。失败、取消、跳过或缺失结果均无法通过。桌面构建已启用，删除就绪标记会导致 CI 失败。请保护工作流文件的修改权限，并审核对 CI 和自动合并规则的变更。

## 培养板

普通模式在设计表单下方显示 6、12、24、48 或 96 孔板。默认均衡排板依次向各板分配同组样本。顺序排板按样本与技术重复顺序逐板填充。每个技术重复只占一个孔。颜色搭配组号，孔内显示组号、组内序号和终浓度，选孔可查看完整信息。可以缩放并在板内滚动。

- 同板拖放两个孔可以交换，也可用 Tab 和 Enter 选孔。跨板时选中起点，点击“设为交换起点”，切换板号，选择目标并确认交换。允许与空孔交换。
- 锁定孔位后不能交换，重新排板也保留锁定的内容，包括空孔。修改设计导致手动布局不兼容时，需要确认重排或撤销设计修改。
- 每次交换、锁定和重新排板都写入完整项目修订。撤销会回退整个项目的上一次操作，可连续使用。选中位置和板号保存在本机。

命令行请求使用项目 id 和当前 revision。plate.arrange 接受 mode 为 balanced 或 sequential，仅在布局失效后显式传 reset=true 才会丢弃旧布局。plate.lock 切换 source 的锁定状态。plate.swap 原子交换 source 与 target。位置从 0 开始，按板号、行、列依次递增。12 孔板的第一板 A1 为 0，第二板 A1 为 12。响应 layout 中 rows、cols 表示板型，locked 为锁孔位置数组，wells 中每个位置存储样本 UUID 与技术重复序号组成的二元数组或 null。布局不可用时 layout 为 null。can_undo 表示是否可撤销。

## 配液与用量

在实验设计中展开“配液参数”，核对示例值后编辑。当前支持单一化合物和一种溶剂，假设母液与稀释液的溶剂比例相同。零浓度组用等体积稀释液匹配载体。终体积包含加样体积。实际加药次数用于累计相同设计的用量，范围为 1–999 次，不根据干预期推算。

培养板下方可查看本板单次、全部板单次和全部板累计用量。每组按实际占用孔数汇总，空孔不计，母液与稀释液构成加样液。超出母液浓度或终溶剂比例上限时阻止导出。低于最小移液量时提示预混或扩大批量，提示随 CSV 一起导出。界面与导出共用 Python 服务的十进制计算结果，用量显示最多 10 位有效数字。请在使用前独立核对参数与精度。

CSV 保存在当前项目的 exports 目录，文件名带修订号及唯一标识。命令行使用 mix.calculate 或 mix.export，并指定项目 id、当前 revision、从 1 开始的 plate 和 scope（plate、all 或 events）。返回 rows 分组明细、total 总体积、solvent 终溶剂百分比及 warnings。校验失败时返回 errors，成功导出另返回 filename。

## 限定项目的科研工具

在 python 目录中，宿主可用 `python -m endo.cli <项目库目录> --project-id <项目UUID>` 启动单次 JSON 调用。Windows 打包服务使用相同参数。宿主固定目录和项目 ID，默认只读。只有经授权的写入调用才附加 `--allow-write`。不要将启动参数或未限定项目的兼容 CLI 交给不可信调用方。此接口不提供操作系统级隔离。

- `plate_get` 对应 `plate.get`，返回指定板的布局与项目修订。板号从 plate01 开始，锁孔下标在板内从零开始。
- `plate_move` 对应 `plate.move`，参数包含起点、终点、可选的目标板和 swap 模式。它与桌面 plate.swap 共用同一事务。传入当前项目修订号和项目内唯一的请求 ID。重试同一请求返回首次提交时的源板快照。同 ID 不同参数返回 REQUEST_ID_REUSED。新请求版本过期返回 STALE_REVISION，应重新读取后再决定是否修改。
- 既有未限定 CLI 为受信任本地入口，兼容旧请求。plate.swap 传入 request_id 时启用重放保护。旧数据库需要先在普通工作台打开升级。

每次调用都传入 `tool` 和 `project_id`。所有写操作还需 `expected_revision` 和唯一的 `request_id`。同一请求重试复用原 ID，修改参数时使用新 ID。成功时返回 `object_id`、`revision`、`warnings` 和 `artifact_refs`，孔板详情沿用原有顶层字段，其他结果在 `data` 中。失败时检查 `error`、`field`、`message` 和 `retryable`。

| 工具 | 权限 | 参数和结果 |
| --- | --- | --- |
| `project_open`、`project_get_context` | 读 | 项目摘要，后者另含实验设计。两者均省略名称和问题草稿 |
| `sample_list` | 读 | 实验 ID、样本清单及校验信息 |
| `project_changes` | 读 | 从 `after: 0` 开始，后续传回上次的 `cursor`，每页最多 100 条事件 |
| `experiment_update` | 写 | 项目级授权仅适用于现有实验。新建由桌面或可信本地 CLI 的 create 执行，MCP 不授予库级创建权限。提交完整 `design`，保留原实验名称和问题草稿 |
| `plate_design`、`plate_lock` | 写 | 用 `mode` 排板，或用 `object_id` 和 `well` 切换锁孔。丢弃失效布局需要在桌面确认 |
| `plate_export` | 写 | `plate.export` 按 `plate`（从 1 开始）导出同一修订的 layout.svg、layout.pdf 与 summary.csv，返回相对路径 `artifact_refs`。需 `expected_revision` 和 `request_id` |
| `mix_calculate`、`mix_export` | 读、写 | 指定 `expected_revision`、`scope` 和 `plate`，导出时返回 CSV 文件名 |
| `raw_index` | 写 | 核验原始文件，仅返回文件数量 |
| `history_undo` | 写 | 撤销上次项目修订，包含该修订中的文本修改 |

项目创建与库列表由宿主管理。修订写入、导出和原始文件索引会产生事件。后两项不递增项目修订。旧项目从启用记录后的首次写入开始提供事件。桌面窗口可见时每两秒检查当前项目的修订，恢复焦点时也会检查。无未保存修改时自动载入最新版本。有草稿冲突时暂停自动保存，可输入新项目名称另存表单内容，或二次确认放弃草稿。另存会生成新的实验，不复制原始文件、手动排板和历史。

参见[输入格式](contracts/tool.schema.json)与[结果格式](contracts/tool-result.schema.json)。独立 MCP 服务使用相同的工具注册表。tools/list 提供每项工具的输入和成功结果 schema，业务错误使用 isError。

## qPCR 实验设计与排板

打开项目后展开「qPCR 实验设计与排板」。检测参数随实验设计保存，可撤销。PCR 与培养板共用样本 ID，独立排板。默认数值仅供演示，请按实际实验核对。

- 支持 96 / 384 孔板、一个内参和最多 32 个逗号分隔的目标。每板可覆盖全部样本的内参，或仅覆盖本板出现的样本。技术复孔保持相邻，不增加独立样本量。
- 按样本顺序分批，每批尽可能放入完整的目标组。每个基因（含内参）在所在板预留指定数量的 NTC。容量不足时拆板，连一组目标复孔都放不下时提示调整内参范围或板型。孔图按行显示已使用的位置。
- Master Mix 按板、按基因列出各组分用量，包含配制余量。每样本孔水量为总体积减预混液、引物合计与模板量。NTC 用额外等体积水代替模板，另列补水量。余额按相同的初始库存逐样本扣减全部板的实际模板用量。负水量阻止计算，负余额显示缺口。

在「CSV / XLSX 导入预览」选择 UTF-8 CSV 或 XLSX 的第一张工作表。上限 1 MiB、表头后 10000 行、64 列、单元格 256 字符。XLSX 解压后最多 8 MiB，不接受公式。使用唯一非空表头。映射样本、基因和 Ct，可附加组别、板号及孔位。单板缺省板号为 1。双复孔宽表可映射 ct1 和 ct2，分别保留源列和行号，此时不能共用一个孔位列。

预览按板号和规范化孔位检查重复，保留未扩增和缺失记录。未提供孔位时无法判断重复孔。相同文件在当前项目窗口内再次选择会按 SHA-256 提醒。此步骤只预览，不写入数据集、不覆盖原文件，也不执行正式质控或表达量分析。

限定项目接口通过 `experiment_update` 保存 `design.qpcr`。只读工具 `qpcr_plan` 和 `qpcr_import` 均要求 `expected_revision`，分别对应本地 `qpcr.plan` 和 `qpcr.import`。前者按从 1 开始的 `plate` 返回本板孔位、配方及全局余额。后者接受 `file`（`format` 为 csv 或 xlsx，`content` 为 Base64 文件内容）与 `mapping`（字段到表头的映射，空对象自动识别）。详见[字段契约](contracts/qpcr.schema.json)。

## 复核与表达量分析

导入时映射组别和独立样本 ID。可映射 pair、batch 和 role（sample、ntc、calibrator），未映射角色时按样本处理。点击「运行质控」按板、样本、基因、角色检查复孔。极差超过 0.50 标记。未扩增及缺失不补零，熔解曲线未评估。核对每个标记，按表中行号和来源列排除记录（例如 `3:ct1,5:ct2`），记录理由后确认。使用跨板数据须先核对校准与可比性。

仅在目标和内参扩增效率相近且接近倍增时使用。每个独立样本的目标和内参有效技术复孔各自取均值后相减得到 ΔCt，再减去对照组平均 ΔCt，得到 ΔΔCt。相对量为 2 的负 ΔΔCt 次方。分组展示相对量的算术均值、样本 SD 及 SEM，n 小于 2 时不提供误差。缺少有效目标或内参的样本单列。

在「分析历史与统计」按版本打开结果。两组独立样本可选 Welch，配对 t 要求配对 ID 一一匹配。3–16 组独立、正态且同方差时可选 ANOVA 与 Dunnett 对照比较，Dunnett 使用固定种子的数值近似。效应量为组间 ΔCt 均值差，显示双侧 p 值和 95% 区间。多批次、重复测量和复杂设计请另行建模。

限定工具均要求预期项目修订。只读 `qpcr_qc` 使用预览的 file、mapping。写入 `qpcr_analyze` 需请求 ID 及 [options](contracts/analysis.schema.json)，不可变分析版本在项目数据库保留源文件、哈希、映射、复核决定及结果，不修改设计修订。只读 `analysis_list` 列出版本，`analysis_get` 和 `stats_run` 接受 run_id，后者按 method 重新计算统计。

## 科研图与导出

展开已保存分析的「科研图与导出」。选择散点、柱叠散点或具有完整配对 ID 的连线图，设置组序、标题、点颜色、字号和尺寸。预览中的点可定位样本及原始孔或行列。横线为相对量均值，误差为 SD 或 SEM，n 小于 2 的组不画误差线。

保存新图或追加版本后，可将相同版本的 SVG、PNG、PDF 和图源 CSV 一起导出至项目 exports 下的独立目录。历史图形绑定原分析版本。编辑旧版时如已有更新版本，请先载入新版。中文显示依赖系统中文字体，建议安装 Microsoft YaHei。

限定工具均传 run_id 和 expected_revision。figure_list、figure_preview 只读。figure_create 和 figure_update 保存 [spec](contracts/figure.schema.json)，后者还需 figure_id 与 version。figure_export 按 figure_id 和 version 导出，返回相对路径。写操作需授权及唯一请求 ID。

## 独立 MCP 与外部 Codex

使用安装目录的 `engine\endo\endo.exe`，可关闭桌面应用。项目库目录包含按项目 UUID 命名的子目录。先用桌面打开一次旧项目完成迁移。以下 PowerShell 示例中的路径和 UUID 请换成已授权的本地项目。源码环境可在 python 目录中用 `python -m endo.cli` 代替打包程序。

```powershell
$engine = 'C:\Apps\EndoResearch\engine\endo\endo.exe'
$library = 'D:\Research\projects'
$key = '00000000-0000-0000-0000-000000000001'
& $engine $library --project-id $key --diagnose
& $engine $library --project-id $key --mcp-config
```

诊断返回修订号、授权状态及注册工具总数。核对配置生成器输出后加入本地 Codex 的 config.toml，重启客户端。配置指向带 `--mcp` 参数的 stdio 子进程。通过客户端的工具列表找到 project_open、plate_get，调用时提供相同的 project_id 和所需对象 ID。服务端返回 structuredContent 与文本摘要，业务错误标记 isError。遇到 STALE_REVISION 时重新读取后再决定。

默认仅列出并允许只读工具。如需写权限，仅在受信任的项目和客户端上为配置生成命令显式追加 `--allow-write`，重启后复查授权。该权限允许修改整个指定项目。不要把未限定 CLI 交给模型。只读权限也可读取项目科研数据，请先确认外部客户端的数据处理范围。本地服务不监听网络端口，远程会话无法自动连接本机进程。

## 项目导航与图形草稿

打开项目列表优先显示最近五个项目。快捷操作可直接定位实验、文件选择区或历史分析。助手中的工作区可收起或放大，返回对话会保留草稿。项目设计变更后，历史分析仍引用原始数据。

图形草稿按项目、分析和图形版本缓存在当前窗口，刷新页面可恢复。关闭窗口前请显式保存图形版本。外部写入新版后，可查看新版或把旧草稿另存为独立图形。导出使用已保存版本。

## 离线研究助手

创建或打开项目后进入 Agent 模式。离线模拟按所选示例运行，问题草稿仅作为本地会话说明。可读取样本数、查看指定板首孔、提议交换孔位，或为最近分析的最新图形创建蓝色版本。提交前核对操作对象和修订，取消不会写入科研对象。已提交的操作可从工作台查看，旧消息保留当时的修订。新会话与历史保存在当前项目数据库，普通工作台与助手复用编辑器。只读授权与写操作白名单由共享服务检查。

## 可选模型连接

默认离线。外部模型需要独立的 API 权限，可能产生费用。Windows「凭据管理器 → Windows 凭据 → 添加普通凭据」中，地址使用 `EndoResearch/codex` 或 `EndoResearch/deepseek`，用户名填写本地标识，密码填写对应的 OpenAI 或 DeepSeek API 密钥。移除对应凭据即可断开。请勿在对话中粘贴密钥。

- Codex 使用官方 CLI 的 App Server（开发测试版本 0.180.0）。请把可信的原生 codex.exe 所在目录加入 PATH 后重启。每次发送开启隔离的临时只读线程，通过 OpenAI Responses API 使用 gpt-5.4，禁用 shell、应用和网页搜索。不读取现有 Codex 登录和项目配置。
- DeepSeek 使用固定 HTTPS 端点的 deepseek-v4-flash 和 JSON 响应。需要相应模型权限。
- 切换会话、提供方、问题、修订或范围后重新确认。请求进行中可点击「停止请求」，收到结果或停止后可切换项目与模式。发送内容为当前问题和必要的系统提示，不附加项目文件、原始数据或历史。可授权模型请求一次独立样本总数或培养板总数。仅回传数量，不开放写操作。最多两轮，75 秒超时。停止后无法撤回已发送的数据。
- 本地会话保存问题、最终回复、提供方、使用范围和版本。真实服务是否可用须用相应账号单独验证。无密钥仍可使用离线模拟与普通工作台。
