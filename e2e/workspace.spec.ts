import { test, expect } from "@playwright/test";

for (const width of [760, 1366, 1920]) {
  test(`offline mode switching at ${width}px`, async ({ page, context }) => {
    await page.setViewportSize({ width, height: width === 1920 ? 1080 : 768 });
    await page.goto("/");
    const name = page.getByLabel("实验名称");
    await expect(name).toBeVisible();
    await context.setOffline(true);
    await name.fill("实验 A");
    await page.getByText("前往研究助手").click();
    await expect(page.getByText("当前实验 · 实验 A")).toBeVisible();
    await expect(page.getByText(/尚未连接模型/)).toBeVisible();
    await page.getByLabel("问题草稿").fill("研究问题");
    await page.getByText("普通模式").click();
    await expect(name).toHaveValue("实验 A");
    await expect(page.getByLabel("问题草稿")).toHaveCount(0);
    await page.getByText("Agent 模式").click();
    await expect(page.getByLabel("问题草稿")).toHaveValue("研究问题");
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(width);
    await context.setOffline(false);
    await page.reload();
    await expect(name).toHaveValue("");
  });
}
