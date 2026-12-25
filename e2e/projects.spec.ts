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
  expect(JSON.parse(send(JSON.stringify(external))).revision).toBe(5);
  await name.fill("保留此修改");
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
  await page.locator("summary").click();
  const first = await page.locator("code").first().innerText();
  await page.getByLabel("每组独立样本数 n").fill("7");
  await page.getByLabel("第 1 组名称").fill("更名");
  await expect(page.getByText("3 块培养板")).toBeVisible();
  await expect(page.locator("code")).toHaveCount(28);
  await expect(page.locator("code").first()).toHaveText(first);
  await page.getByText("添加组").click();
  await expect(page.getByRole("alert")).toContainText("第 5 组");
  await expect(page.locator("code")).toHaveCount(0);
  await page.getByLabel("删除第 5 组").click();
  await page.getByLabel("每个样本技术重复数").fill("2");
  await page.getByText("Agent 模式").click();
  await page.reload();
  await expect(page.getByText("28 个独立样本")).toBeVisible();
  await expect(page.getByText("5 块培养板")).toBeVisible();
  await expect(page.getByLabel("第 1 组名称")).toHaveValue("更名");
  await expect(page.locator("code").first()).toHaveText(first);
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(760);
});
