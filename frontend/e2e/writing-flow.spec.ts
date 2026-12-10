import { expect, test } from "@playwright/test";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("开书、建章、Unicode 编辑与保存形成真实闭环", async ({ page }) => {
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const startupToken = process.env.WORKBENCH_TEST_STARTUP_TOKEN!;
  const csrfToken = process.env.WORKBENCH_TEST_CSRF_TOKEN!;
  try {
    await page.addInitScript(({ startupToken, csrfToken, root }) => {
      Object.assign(window, { pywebview: { api: {
        get_bootstrap: async () => ({ startupToken, csrfToken }),
        select_directory: async () => root,
      } } });
    }, { startupToken, csrfToken, root });
    await page.goto("/workbench.html");

    await page.getByLabel("作品名称").fill("雨夜测试");
    await page.getByRole("button", { name: /选择本地文件夹/ }).click();
    const opening = page.waitForResponse((response) =>
      response.url().endsWith("/api/v1/projects") && response.request().method() === "POST");
    await page.getByRole("button", { name: /进入工作台/ }).click();
    const opened = await opening;
    expect(opened.status(), await opened.text()).toBe(201);
    await page.getByRole("button", { name: "新建章节" }).click();
    await page.getByLabel("章节标题").fill("雨夜来信");
    await page.getByRole("button", { name: "创建", exact: true }).click();

    const editor = page.getByLabel("章节正文");
    await expect(editor).toBeEditable();
    await editor.fill("雨夜😀来信");
    await page.getByRole("button", { name: /保存正文/ }).click();
    await expect(page.locator(".editor-footer")).toContainText("本章 4 字");
    await expect(page.getByText("正文已保存", { exact: true })).toBeVisible();
    const editorColumn = page.locator(".editor-column");
    const columnWidth = (await editorColumn.boundingBox())!.width;
    await page.getByRole("button", { name: "收起右侧状态栏" }).click();
    await expect.poll(async () => (await editorColumn.boundingBox())!.width).toBeGreaterThan(columnWidth);

    const markdown = await readFile(join(root, "05-正文", "卷一", "第01章.md"), "utf-8");
    expect(markdown).toContain("雨夜😀来信");
    expect(markdown).toContain("wordCount: 4");
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
