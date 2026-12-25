import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

test("SQLite autosave, recovery, conflict and project switching", async ({ page }, info) => {
  const library = info.outputPath("library");
  const send = (request: string) => execFileSync("python", ["-m", "endo.cli", library], {
    cwd: resolve("python"), input: request, encoding: "utf8",
  });
  await page.exposeFunction("projectRequest", send);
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
