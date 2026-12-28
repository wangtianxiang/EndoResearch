import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

function client(library: string) {
  return (request: string) => execFileSync("python", ["-m", "endo.cli", library], {
    cwd: resolve("python"), input: request, encoding: "utf8",
  });
}

test.beforeEach(async ({ page }, info) => {
  await page.exposeFunction("projectRequest", client(info.outputPath("library")));
  await page.addInitScript(() => {
    Object.assign(window, {
      isTauri: true,
      __TAURI_INTERNALS__: {
        invoke: (cmd: string, args: { request: string }) => {
          if (cmd === "frontend_ready") return;
          if (cmd !== "project") throw Error(cmd);
          return Reflect.get(window, "projectRequest")(args.request);
        },
      },
    });
  });
  await page.goto("/");
});

test("SQLite autosave, recovery, conflict and project switching", async ({ page }, info) => {
  const send = client(info.outputPath("library"));
  const title = page.getByLabel("项目名称");
  const name = page.getByLabel("实验名称");
  await title.fill("测试一");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  await name.fill("实验一");
  await expect(page.getByRole("status")).toContainText("修订 2");
  await page.getByText("Agent 模式").click();
  await page.getByLabel("问题草稿").fill("未完成");
  await page.reload();
  await expect(page.getByRole("status")).toContainText("修订 3");
  await expect(name).toHaveValue("实验一");
  await page.getByText("Agent 模式").click();
  await expect(page.getByLabel("问题草稿")).toHaveValue("未完成");
  await page.getByText("普通模式").click();
  await page.getByText("撤销上次保存").click();
  await expect(page.getByRole("status")).toContainText("修订 4");
  const id = JSON.parse(send('{"op":"list"}')).projects[0].id;
  const external = { op: "save", id, revision: 4, name: "其他修改", draft: "" };
  await name.fill("保留此修改");
  expect(JSON.parse(send(JSON.stringify(external))).revision).toBe(5);
  await expect(page.getByRole("alert")).toContainText("其他窗口");
  await title.fill("测试二");
  await page.getByText("另存为新项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  await expect(name).toHaveValue("保留此修改");
  await page.getByLabel("打开项目").selectOption(id);
  await expect(name).toHaveValue("其他修改");
});

test("design changes, validation and sample identity", async ({ page }) => {
  await page.setViewportSize({ width: 760, height: 620 });
  await page.getByLabel("项目名称").fill("设计演示");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByText("24 个独立样本")).toBeVisible();
  await expect(page.getByText("2 块培养板")).toBeVisible();
  await page.getByText("查看样本清单").click();
  const first = await page.locator(".samples code").first().innerText();
  await page.getByLabel("每组独立样本数 n").fill("7");
  await page.getByLabel("第 1 组名称").fill("更名");
  await expect(page.getByText("3 块培养板")).toBeVisible();
  await expect(page.locator(".design-diff")).toContainText("每组样本数 6 → 7");
  await expect(page.locator(".samples code")).toHaveCount(28);
  await expect(page.locator(".samples code").first()).toHaveText(first);
  await page.getByText("添加组").click();
  await expect(page.getByRole("alert")).toContainText("第 5 组");
  await expect(page.locator(".samples code")).toHaveCount(0);
  await page.getByLabel("删除第 5 组").click();
  await page.getByLabel("每个样本技术重复数").fill("2");
  await page.getByText("Agent 模式").click();
  await page.reload();
  await expect(page.getByText("28 个独立样本")).toBeVisible();
  await expect(page.getByText("5 块培养板")).toBeVisible();
  await expect(page.getByLabel("第 1 组名称")).toHaveValue("更名");
  await expect(page.locator(".samples code").first()).toHaveText(first);
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(760);
});

test("swap across plates, reopen, lock, undo and drag", async ({ page }, info) => {
  await page.getByLabel("项目名称").fill("培养板测试");
  await page.getByText("新建项目", { exact: true }).click();
  const plate = page.getByLabel("切换培养板");
  const wells = page.locator(".well");
  const id = page.locator(".well-info code");
  await expect(wells).toHaveCount(12);
  const first = await id.innerText();
  await page.getByText("设为交换起点").click();
  await plate.selectOption("1");
  await wells.nth(3).press("Enter");
  const other = await id.innerText();
  expect(other).not.toBe(first);
  await page.getByText("确认交换").click();
  await expect(id).toHaveText(first);
  await page.reload();
  await expect(plate).toHaveValue("1");
  await expect(id).toHaveText(first);
  const library = info.outputPath("library");
  const projectId = JSON.parse(client(library)('{"op":"list"}')).projects[0].id;
  const snapshot = JSON.parse(execFileSync("python",
    ["-m", "endo.cli", library, "--project-id", projectId], {
      cwd: resolve("python"), encoding: "utf8",
      input: JSON.stringify({ tool: "plate_get", project_id: projectId, object_id: "plate02" }),
    }));
  expect(snapshot.wells[3][0]).toEqual(first);
  expect(snapshot.revision).toBe(2);
  await page.getByText("锁定选中孔").click();
  await expect(page.getByText("设为交换起点")).toBeDisabled();
  await page.getByText("撤销上次操作").click();
  await expect(page.getByText("设为交换起点")).toBeEnabled();
  await page.getByText("撤销上次操作").click();
  await expect(id).toHaveText(other);
  await plate.selectOption("0");
  await wells.first().dragTo(wells.nth(2));
  await expect(wells.nth(2)).toHaveAttribute("aria-pressed", "true");
  await expect(id).toHaveText(first);
  await page.getByText("顺序排板", { exact: true }).click();
  await expect(page.getByText("顺序排板 · 0 个锁孔")).toBeVisible();
  await page.getByLabel("培养板规格").selectOption("96");
  await page.getByText("确认重新排板").click();
  await expect(wells).toHaveCount(96);
  await page.setViewportSize({ width: 760, height: 600 });
  await wells.last().click();
  await expect(page.locator(".well-info")).toContainText("H12 · 空孔");
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(760);
});

test("mix summary follows plate scope, rejects invalid inputs and exports", async ({ page }) => {
  await page.getByLabel("项目名称").fill("合成示例");
  await page.getByText("新建项目", { exact: true }).click();
  const summary = page.locator(".mix-summary");
  await expect(summary).toContainText("总量 13200 μL");
  await page.getByText("导出本板 SVG / PDF / CSV").click();
  await expect(summary).toContainText("exports/plate-1-r1-", { timeout: 15000 });
  await page.getByLabel("配液汇总范围").selectOption("all");
  await expect(summary).toContainText("总量 26400 μL");
  await page.getByText("配液参数", { exact: true }).click();
  await page.getByLabel("实际加药次数").fill("3");
  await expect(page.getByRole("status")).toContainText("已保存");
  await page.getByLabel("配液汇总范围").selectOption("events");
  await expect(summary).toContainText("总量 79200 μL");
  await page.getByText("导出配液单 CSV").click();
  await expect(summary).toContainText(/exports\/mix-r\d+-.*\.csv/);
  await page.getByLabel("母液浓度 (mM)").fill("10");
  await expect(summary.getByRole("alert")).toContainText("无法稀释");
  await expect(summary.getByRole("button")).toHaveCount(0);
  await page.reload();
  await expect(summary.getByRole("alert")).toContainText("无法稀释");
});

test("external updates refresh clean views and never overwrite a late edit", async ({ page }, info) => {
  const send = client(info.outputPath("library"));
  const name = page.getByLabel("实验名称");
  await page.getByLabel("项目名称").fill("同步测试");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  const id = JSON.parse(send('{"op":"list"}')).projects[0].id;
  const save = (revision: number, name: string) =>
    JSON.parse(send(JSON.stringify({ op: "save", revision, id, name, draft: "" })));
  expect(save(1, "外部版本").revision).toBe(2);
  await expect(name).toHaveValue("外部版本", { timeout: 10000 });
  await expect(page.getByText("已同步外部修改 · 修订 2")).toBeVisible();

  // Hold the refresh snapshot until after the user starts typing.
  await page.evaluate(() => {
    const ipc = Reflect.get(window, "__TAURI_INTERNALS__");
    const invoke = ipc.invoke;
    ipc.invoke = async (cmd: string, args: { request: string }) => {
      const result = await invoke(cmd, args);
      if (JSON.parse(args.request).op === "open") {
        await new Promise<void>(resolve => Reflect.set(window, "releaseSnapshot", resolve));
      }
      return result;
    };
  });
  expect(save(2, "磁盘版本").revision).toBe(3);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page.waitForFunction(() => Reflect.has(window, "releaseSnapshot"));
  await name.fill("本地版本");
  await page.evaluate(() => Reflect.get(window, "releaseSnapshot")());
  await expect(page.getByRole("status")).toHaveText("版本冲突");
  await expect(name).toHaveValue("本地版本");
  await page.reload();
  await expect(page.getByRole("status")).toHaveText("版本冲突");
  await expect(name).toHaveValue("本地版本");
  await page.getByText("放弃草稿并刷新").click();
  await page.getByText("取消", { exact: true }).click();
  await expect(name).toHaveValue("本地版本");
  await page.getByText("放弃草稿并刷新").click();
  await page.getByText("确认放弃本地草稿").click();
  await expect(name).toHaveValue("磁盘版本");
  await page.reload();
  await expect(page.getByRole("status")).toContainText("修订 3");
  await expect(name).toHaveValue("磁盘版本");
});

test("PCR design, balance, reload and read-only import preview", async ({ page }) => {
  await page.setViewportSize({ width: 760, height: 660 });
  await page.getByLabel("项目名称").fill("PCR 演示");
  await page.getByText("新建项目", { exact: true }).click();
  const panel = page.locator(".qpcr");
  await panel.getByText("qPCR 实验设计与排板").click();
  await expect(panel.getByText("1 块 PCR 板")).toBeVisible();
  await panel.getByLabel("PCR 板型").selectOption("96");
  await panel.getByLabel("每板内参范围").selectOption("local");
  await panel.getByLabel("每板每基因 NTC 孔数").fill("1");
  await panel.getByLabel("每样本模板库存").fill("1");
  await expect(panel.getByText("3 块 PCR 板")).toBeVisible();
  await expect(panel.getByText(/模板库存不足/)).toBeVisible();
  await panel.getByLabel("切换 PCR 板").selectOption("3");
  await expect(panel.locator(".ntc")).toHaveCount(3);
  await panel.locator(".ntc").first().click();
  await expect(panel.locator(".well-info")).toContainText("NTC");
  await panel.getByText("全部板模板余额", { exact: false }).click();
  await expect(panel.getByText("-15", { exact: true }).first()).toBeVisible();
  await panel.getByLabel("反应总体积").fill("8");
  await expect(panel.getByText(/水量不能为负/)).toBeVisible();
  await page.reload();
  await panel.getByText("qPCR 实验设计与排板").click();
  await expect(panel.getByLabel("反应总体积")).toHaveValue("8");
  await panel.getByText("CSV / XLSX 导入预览").click();
  const file = { name: "测量.csv", mimeType: "text/csv",
    buffer: Buffer.from("ID,Target,Well,Ct\nX,A,A01,21\nX,A,A1,Undetermined") };
  const input = panel.getByLabel("选择检测文件");
  await input.setInputFiles(file);
  await panel.getByLabel("样本列").selectOption("ID");
  await panel.getByRole("button", { name: "更新预览" }).click();
  await expect(panel.getByText(/重复孔，与第 2 行冲突/)).toBeVisible();
  await expect(panel.getByText("Undetermined")).toBeVisible();
  await input.setInputFiles(file);
  await expect(panel.getByText(/已预览过相同文件/)).toBeVisible();
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(760);
});

test("review before saving a traceable expression run and reopen statistics", async ({ page }, info) => {
  test.slow();
  await page.getByLabel("项目名称").fill("统计");
  await page.getByText("新建项目", { exact: true }).click();
  await page.getByText("qPCR 实验设计与排板").click();
  await page.getByText("CSV / XLSX 导入预览").click();
  const rows = ["sample,group,gene,ct1,ct2"];
  for (const [i, ct] of [24, 26, 23, 25].entries()) {
    const identity = "S" + i + "," + (i < 2 ? "V" : "L");
    rows.push(identity + ",36B4,15,15", identity + ",T," + ct + "," + ct);
  }
  await page.getByLabel("选择检测文件").setInputFiles({
    name: "test.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")),
  });
  await page.getByRole("button", { name: "运行质控" }).click();
  await expect(page.getByText("确认并保存分析")).toBeDisabled();
  await page.getByLabel("分析目标").fill("T");
  await page.getByLabel("对照组名").fill("V");
  await page.getByLabel("保留或排除理由").fill("核验通过");
  await page.getByLabel(/已复核全部/).check();
  await page.getByText("确认并保存分析").click();
  await expect(page.getByText(/已保存分析/)).toBeVisible();
  await page.reload();
  await page.getByText("qPCR 实验设计与排板").click();
  await page.getByText("分析历史与统计").click();
  await expect(page.getByText(/基准 ΔCt 10/)).toBeVisible();
  await page.getByText("运行统计").click();
  await expect(page.getByText(/95% CI/)).toBeVisible({ timeout: 15000 });
  await page.getByText("科研图与导出").click();
  await page.getByRole("button", { name: "生成预览" }).click();
  await page.getByLabel("定位样本 S0").click();
  await expect(page.getByText(/来源 2:ct1/)).toBeVisible();
  await page.getByText("保存图形版本", { exact: true }).click();
  await page.getByText("导出图形与源数据").click();
  await expect(page.getByText(/已导出至 exports/)).toBeVisible({ timeout: 15000 });
  const send = client(info.outputPath("library"));
  const id = JSON.parse(send('{"op":"list"}')).projects[0].id;
  const run_id = await page.getByLabel("分析版本", { exact: true }).inputValue();
  const version = page.getByLabel("图形版本");
  const title = page.getByLabel("图标题");
  const original = await version.inputValue();
  await title.fill("Local draft");
  await version.selectOption("");
  await expect(title).toHaveValue("T");
  await version.selectOption(original);
  await expect(title).toHaveValue("Local draft");
  const base = { id, revision: 1, run_id };
  const fig = JSON.parse(send(JSON.stringify({ ...base, op: "figure.list" }))).figures[0];
  const changed = JSON.parse(send(JSON.stringify({ ...base, op: "figure.update", ...fig,
    request_id: "external-edit", spec: { ...fig.spec, title: "External" } })));
  expect(changed.version).toBe(2);
  await expect(page.getByText("查看最新图形")).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("保存图形版本", { exact: true })).toBeDisabled();
  await page.getByText("查看最新图形").click();
  await expect(title).toHaveValue("External");
  await version.selectOption(original);
  await page.reload();
  await page.getByText("查看分析历史").click();
  await page.getByText("科研图与导出").click();
  await expect(title).toHaveValue("Local draft");
  await page.getByText("另存为独立图形").click();
  await expect(version).not.toHaveValue(original);
  await expect(page.getByText("已保存图形版本 1")).toBeVisible();
  await expect(title).toHaveValue("Local draft");
  await title.fill("Temporary");
  await page.getByText("放弃图形草稿", { exact: true }).click();
  await page.getByText("确认放弃图形草稿").click();
  await expect(title).toHaveValue("Local draft");
});

test("offline assistant approval, cancellation and shared workspace", async ({ page }) => {
  await page.getByLabel("项目名称").fill("助手演示");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  const sample = page.locator(".well-info code");
  const before = await sample.innerText();
  await page.getByText("Agent 模式").click();
  await page.getByLabel("工具", { exact: true }).selectOption("plate_move");
  await page.getByText("运行模拟").click();
  await page.getByText("取消操作").click();
  await expect(sample).toHaveText(before);
  await page.getByText("运行模拟").click();
  await page.getByText("批准此操作").click();
  await expect(page.getByRole("status")).toContainText("修订 2");
  await expect(sample).not.toHaveText(before);
  await page.getByText("在工作台打开").click();
  await page.getByText("撤销上次操作").click();
  await expect(sample).toHaveText(before);
  await page.getByText("Agent 模式").click();
  await expect(page.getByText(/有新版本/)).toBeVisible();
  await page.getByText("运行模拟").click();
  await expect(page.locator(".conversation")).toContainText(before);
});

test("switching providers invalidates disclosure consent", async ({ page }) => {
  await page.getByLabel("项目名称").fill("本地问题");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  await page.getByText("Agent 模式").click();
  await page.getByLabel("问题草稿").fill("显示样本总数");
  await expect(page.getByRole("status")).toContainText("修订 2");
  await page.getByLabel("提供方").selectOption("codex");
  const send = page.getByText("发送本次问题", { exact: true });
  await expect(send).toBeDisabled();
  await page.getByLabel("确认本次发送范围").check();
  await expect(send).toBeEnabled();
  await page.getByLabel("提供方").selectOption("deepseek");
  await expect(send).toBeDisabled();
  await page.getByLabel("确认本次发送范围").check();
  await page.getByLabel("允许发送的项目数据").selectOption("sample_list");
  await expect(send).toBeDisabled();
});

test("conversation consent is single-use and navigation waits for cancellation", async ({ page }) => {
  await page.getByLabel("项目名称").fill("会话切换");
  await page.getByText("新建项目", { exact: true }).click();
  await expect(page.getByRole("status")).toContainText("修订 1");
  await page.getByText("Agent 模式").click();
  await page.getByLabel("问题草稿").fill("示例");
  await expect(page.getByRole("status")).toContainText("修订 2");
  await page.getByText("运行模拟").click();
  await expect(page.locator(".conversation article")).toHaveCount(1);
  await page.getByLabel("提供方").selectOption("codex");
  const consent = page.getByLabel("确认本次发送范围");
  const send = page.getByText("发送本次问题", { exact: true });
  const history = page.getByLabel("会话历史");
  const first = await history.inputValue();
  await consent.check();
  await page.getByText("新会话", { exact: true }).click();
  await expect(send).toBeDisabled();
  await expect(page.locator(".conversation article")).toHaveCount(0);
  await history.selectOption(first);
  await expect(consent).not.toBeChecked();
  await page.evaluate(() => {
    const ipc = Reflect.get(window, "__TAURI_INTERNALS__");
    const original = ipc.invoke;
    let release: () => void;
    ipc.invoke = (cmd: string, args: { request: string }) => {
      const op = cmd === "project" && JSON.parse(args.request).op;
      if (op === "assistant.model") return new Promise<string>(resolve => {
        release = () => resolve(JSON.stringify({ reply: "cancelled reply", object: "none" }));
      });
      if (op === "assistant.cancel") {
        release();
        return JSON.stringify({ cancelled: true });
      }
      return original(cmd, args);
    };
  });
  await consent.check();
  await send.click();
  await expect(page.getByText("Codex · 请求进行中")).toBeVisible();
  await expect(page.getByText("普通模式")).toBeDisabled();
  await expect(page.getByText("在工作台打开")).toBeDisabled();
  await expect(page.getByLabel("打开项目")).toBeDisabled();
  await expect(page.getByLabel("问题草稿")).toBeDisabled();
  await page.getByText("停止请求").click();
  await expect(page.getByText("Codex · 当前无请求")).toBeVisible();
  await expect(page.getByText("普通模式")).toBeEnabled();
  await expect(send).toBeDisabled();
  await expect(page.locator(".conversation article")).toHaveCount(1);
  await page.reload();
  await page.getByText("Agent 模式").click();
  await expect(page.locator(".conversation article")).toHaveCount(1);
  await expect(page.locator(".conversation")).not.toContainText("cancelled reply");
});

test("recent projects and keyboard shortcuts preserve the shared workspace", async ({ page }) => {
  await page.setViewportSize({ width: 760, height: 768 });
  for (const title of ["Older", "Newer"]) {
    await page.getByLabel("项目名称").fill(title);
    await page.getByText("新建项目", { exact: true }).click();
    await expect(page.locator(".library strong")).toHaveText(title);
  }
  const recent = page.locator('optgroup[label="最近项目"] option');
  await expect(recent).toHaveText([/^Newer/, /^Older/]);
  await page.getByLabel("打开项目").selectOption({ index: 2 });
  await expect(page.locator(".library strong")).toHaveText("Older");
  await page.reload();
  await expect(recent).toHaveText([/^Older/, /^Newer/]);
  await page.getByText("快捷导入").press("Enter");
  await expect(page.getByText("CSV / XLSX 导入预览")).toBeFocused();
  await expect(page.getByLabel("选择检测文件")).toBeVisible();
  await page.getByText("Agent 模式").click();
  await page.getByLabel("问题草稿").fill("keep this draft");
  await expect(page.getByRole("status")).toContainText("修订 2");
  await page.getByText("收起工作区").click();
  await page.getByText("放大工作区").click();
  await expect(page.getByText("返回对话")).toBeFocused();
  await expect(page.getByLabel("选择检测文件")).toBeVisible();
  await page.getByText("返回对话").press("Enter");
  await expect(page.getByText("放大工作区")).toBeFocused();
  await expect(page.getByLabel("问题草稿")).toHaveValue("keep this draft");
  await page.getByText("查看分析历史").click();
  await expect(page.getByText("分析历史与统计", { exact: true })).toBeFocused();
  await page.getByText("继续实验").click();
  await expect(page.getByLabel("实验名称")).toBeFocused();
  for (const width of [760, 1366, 1920]) {
    await page.setViewportSize({ width, height: 768 });
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("omics templates, QC, plots and saved analysis across sessions", async ({ page }) => {
  test.slow();
  await page.setViewportSize({ width: 1080, height: 760 });
  await page.getByLabel("项目名称").fill("组学练习");
  await page.getByText("新建项目", { exact: true }).click();
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("组学分析").click();
  const file = page.getByLabel("选择组学文件");
  await file.setInputFiles("docs/user/examples/omics.csv");
  await button("预览组学矩阵").click();
  await expect(page.getByText("6 个特征 · 9 个样本")).toBeVisible();
  await page.getByLabel("模板名称").fill("双行表头");
  await button("保存导入模板").click();
  await expect(page.getByText(/模板已保存/)).toBeVisible();
  await page.reload();
  await button("组学分析").click();
  await file.setInputFiles("docs/user/examples/omics.csv");
  await page.getByLabel("复用导入模板").selectOption("双行表头");
  await expect(button("解除模板并重新映射")).toBeVisible();
  await button("预览组学矩阵").click();
  const panel = page.locator("#omics");
  for (const [name, value] of [["对照组", "Control"], ["实验组", "GroupB"], ["混合 QC 组", "QC"], ["空白组", "Blank"]]) {
    await panel.getByLabel(name, { exact: true }).selectOption(value);
  }
  await expect(button("运行并保存组学分析")).toBeDisabled();
  await panel.getByLabel(/已核对分组/).check();
  await button("运行并保存组学分析").click();
  const heading = page.getByText("3 个特征达到筛选标准");
  await expect(heading).toBeVisible({ timeout: 25000 });
  for (const name of ["PCA 得分图", "火山图", "热图"]) {
    await button(name).click();
    await expect(page.getByAltText(name)).toHaveJSProperty("complete", true);
  }
  await button("导出组学图表与脚本").click();
  await expect(page.getByText(/已导出至项目目录 exports/)).toBeVisible({ timeout: 25000 });
  await page.reload();
  await button("组学分析").click();
  await page.getByLabel("组学分析版本").selectOption({ index: 1 });
  await expect(heading).toBeVisible({ timeout: 25000 });
  await page.setViewportSize({ width: 760, height: 620 });
  await expect.poll(() => page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(760);
});

test("Agent creates a local manuscript, locks edits and exports an audited version", async ({page}) => {
  test.slow();
  await page.getByLabel("项目名称").fill("报告练习");
  await page.getByText("新建项目",{exact:true}).click();
  await page.getByText("Agent 模式").click();
  await page.getByLabel("问题草稿").fill("根据当前项目生成英文论文初稿");
  await page.getByText("根据问题准备报告或论文").click();
  const paper = page.locator("#papers");
  await expect(paper.getByLabel("文档类型")).toHaveValue("paper");
  await expect(paper.getByLabel("撰写语言")).toHaveValue("en");
  await paper.getByLabel(/实验设计 · r/).check();
  await paper.getByText("本地生成预览").click();
  await expect(paper.getByText("Methods",{exact:true})).toBeVisible();
  await paper.getByText("确认保存初稿").click();
  await expect(paper.getByText("已保存文档版本 v1")).toBeVisible();
  await paper.getByText("Introduction",{exact:true}).click();
  await paper.getByLabel("章节正文").fill("Planned n = [[1:samples]]. Check 200.");
  await paper.getByText("文献库与引文 · 0 条").click();
  await paper.getByText("联网检索与标识符核对").click();
  await paper.getByLabel("检索词").fill("demo");
  await paper.getByLabel("同意本次发送以上查询").check();
  await expect(paper.getByText("发送查询",{exact:true})).toBeEnabled();
  await paper.getByLabel("文献服务").selectOption("crossref");
  await expect(paper.getByLabel("检索词")).toHaveValue("");
  await paper.getByLabel("文献服务").selectOption("unpaywall");
  await paper.getByLabel("DOI 空格 联系邮箱").fill("10.1234/test person@example.invalid");
  await paper.getByLabel("同意本次发送以上查询").check();
  await paper.getByLabel("文献服务").selectOption("openalex");
  await expect(paper.getByLabel("检索词")).toHaveValue("");
  await expect(paper.getByLabel("同意本次发送以上查询")).not.toBeChecked();
  await expect(paper.getByText(/EndoResearch\/openalex/)).toBeVisible();
  await expect(paper.getByText("发送查询",{exact:true})).toBeDisabled();
  await paper.getByLabel(/本地导入题录/).setInputFiles("docs/user/examples/citations.json");
  await paper.getByText("加入文献库").click();
  await paper.getByText("插入引文到本节末尾").click();
  await expect(paper.getByLabel("章节正文")).toHaveValue(/\[\[ref:1\]\]/);
  await paper.getByText("投稿模板与格式检查").click();
  await paper.getByLabel("目标期刊").fill("Diabetes");
  await paper.getByLabel(/必需章节/).fill("Test declaration");
  await paper.getByText("Agent 辅助撰写当前章节").click();
  await expect(paper.getByText("请求章节建议")).toBeDisabled();
  await paper.getByLabel("同意发送以上写作材料").check();
  await expect(paper.getByText("请求章节建议")).toBeEnabled();
  await paper.getByLabel("写作要求").fill("润色并保留证据标记");
  await expect(paper.getByText("请求章节建议")).toBeDisabled();
  await paper.getByLabel(/锁定本节/).check();
  await paper.getByText("保存新版本",{exact:true}).click();
  await expect(paper.getByText("已保存文档版本 v2")).toBeVisible();
  await expect(paper.getByLabel("章节正文")).not.toBeEditable();
  await paper.getByText("核对证据",{exact:true}).click();
  await expect(paper.getByText(/Verify edited numbers.*200/)).toBeVisible();
  await expect(paper.getByText(/Full-text evidence/)).toBeVisible();
  await expect(paper.getByText(/Missing section .*Test declaration/)).toBeVisible();
  await paper.getByText("与上一版比较").click();
  await expect(paper.locator("pre").first()).toContainText("Check 200");
  await paper.getByText("导出 Word、PDF 与幻灯片").click();
  await expect(paper.getByText(/文档已导出至项目目录/)).toBeVisible({timeout:30000});
  await page.reload();
  await page.getByText("报告与论文",{exact:true}).click();
  await paper.getByLabel("打开文档版本").selectOption({index:1});
  await expect(paper.getByText("🔒 Introduction")).toBeVisible();
  await page.setViewportSize({width:760,height:650});
  await expect.poll(()=>page.evaluate(()=>document.body.scrollWidth)).toBeLessThanOrEqual(760);
});

test("Agent previews a factorial plan locally before applying and locking a batch", async ({page}) => {
  const button = (name:string) => page.getByRole("button",{name,exact:true});
  await page.getByLabel("项目名称").fill("Agent 预览");
  await button("新建项目").click();
  await expect(page.locator(".well")).toHaveCount(12);
  await button("Agent 模式").click();
  await button("浓度 × 时间").click();
  await button("生成排板预览").click();
  await expect(page.locator(".plan-review")).toContainText("6 组 · 18 个样本 · 36 孔 · 1 板");
  await expect(page.locator(".well")).toHaveCount(12);
  await button("确认应用排板").click();
  await expect(page.locator(".well.reserved")).toHaveCount(36);
  await button("批量选择").click();
  await button("板 1 选第 B 行").click();
  await button("批量锁定").click();
  await expect(page.locator(".culture")).toContainText("10 个锁孔");
  await button("撤销上次操作").click();
  await expect(page.locator(".culture")).toContainText("0 个锁孔");
  await button("普通模式").click();
  await page.getByText("本项目排板模板",{exact:true}).click();
  await page.getByLabel("排板方案名称").fill("剂量设计");
  await button("保存当前排板").click();
  await expect(page.getByText("已保存当前排板模板。")).toBeVisible();
  await page.getByLabel("排板需求").fill("母液库存0.01 μL");
  await button("生成排板预览").click();
  await expect(page.locator(".plan-review")).toContainText("库存不足");
  await expect(button("确认应用排板")).toBeDisabled();
});

test("plate model rewrites are single-use, scoped and never trigger a write", async ({page}) => {
  await page.getByLabel("项目名称").fill("授权改写");
  await page.getByText("新建项目",{exact:true}).click();
  await page.getByLabel("排板需求").fill("请用二十四孔板");
  await expect(page.getByRole("status")).toContainText("修订 2");
  await page.evaluate(() => {
    const ipc = Reflect.get(window, "__TAURI_INTERNALS__");
    const original = ipc.invoke;
    ipc.invoke = (cmd:string, args:{request:string}) => {
      const request = JSON.parse(args.request);
      if (request.op !== "assistant.model") return original(cmd,args);
      if (request.scope_model !== "none" || !request.consent || !request.prompt.endsWith("请用二十四孔板")) throw Error();
      return JSON.stringify({reply:"24孔板",object:"none"});
    };
  });
  await page.getByLabel("排板解析方式").selectOption("deepseek");
  const generate = page.getByText("生成排板预览");
  await expect(generate).toBeDisabled();
  await page.getByLabel(/允许本次向/).check();
  await generate.click();
  await expect(page.locator(".plan-review")).toContainText("24 孔板");
  await expect(generate).toBeDisabled();
  await expect(page.locator(".well")).toHaveCount(12);
});
