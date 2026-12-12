import { expect, test } from "@playwright/test";
import { mkdtemp, readdir, readFile, rm } from "node:fs/promises";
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

test("导出 Markdown 在真实后端写入目标文件", async ({ page }) => {
  test.setTimeout(60_000);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const exportDir = await mkdtemp(join(tmpdir(), "writing-workbench-export-"));
  const startupToken = process.env.WORKBENCH_TEST_STARTUP_TOKEN!;
  const csrfToken = process.env.WORKBENCH_TEST_CSRF_TOKEN!;
  // Queue: 1) project root, 2) export dir; later calls reuse the last entry.
  const directoryQueue = [root, exportDir];
  try {
    await page.addInitScript(({ startupToken, csrfToken, directoryQueue }) => {
      let index = 0;
      Object.assign(window, { pywebview: { api: {
        get_bootstrap: async () => ({ startupToken, csrfToken }),
        select_directory: async () => directoryQueue[Math.min(index++, directoryQueue.length - 1)],
      } } });
    }, { startupToken, csrfToken, directoryQueue });
    await page.goto("/workbench.html");

    // Open a project and create/save one chapter.
    await page.getByLabel("作品名称").fill("闭环测试");
    await page.getByRole("button", { name: /选择本地文件夹/ }).click();
    const opening = page.waitForResponse((response) =>
      response.url().endsWith("/api/v1/projects") && response.request().method() === "POST");
    await page.getByRole("button", { name: /进入工作台/ }).click();
    await opening;
    await page.getByRole("button", { name: "新建章节" }).click();
    await page.getByLabel("章节标题").fill("首章");
    await page.getByRole("button", { name: "创建", exact: true }).click();
    await page.getByLabel("章节正文").fill("闭环正文");
    await page.getByRole("button", { name: /保存正文/ }).click();
    await expect(page.locator(".editor-footer")).toContainText("本章 4 字");

    // Export to a selected directory and verify the Markdown file is written.
    await page.getByRole("button", { name: /导出 Markdown/ }).click();
    await page.getByRole("button", { name: /点击选择导出目录/ }).click();
    await page.getByRole("button", { name: "导出", exact: true }).click();
    await expect(page.getByText(/已导出/)).toBeVisible();
    const exported = await readFile(join(exportDir, "闭环测试.md"), "utf-8");
    expect(exported).toContain("闭环正文");
    // Close via the action-bar button (the header X is outside the actionable viewport in CI).
    await page.getByRole("button", { name: "关闭" }).last().click();
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(exportDir, { recursive: true, force: true });
  }
});

// 1.0 freezes snapshot and backup entries; re-enable with EXTENDED_ENTRIES_ENABLED.
test.skip("快照创建与备份在真实后端形成闭环", async ({ page }) => {
  test.setTimeout(60_000);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const backupDir = await mkdtemp(join(tmpdir(), "writing-workbench-backup-"));
  const startupToken = process.env.WORKBENCH_TEST_STARTUP_TOKEN!;
  const csrfToken = process.env.WORKBENCH_TEST_CSRF_TOKEN!;
  // Queue: 1) project root, 2) backup dir; later calls reuse the last entry.
  const directoryQueue = [root, backupDir];
  try {
    await page.addInitScript(({ startupToken, csrfToken, directoryQueue }) => {
      let index = 0;
      Object.assign(window, { pywebview: { api: {
        get_bootstrap: async () => ({ startupToken, csrfToken }),
        select_directory: async () => directoryQueue[Math.min(index++, directoryQueue.length - 1)],
      } } });
    }, { startupToken, csrfToken, directoryQueue });
    await page.goto("/workbench.html");

    await page.getByLabel("作品名称").fill("快照备份测试");
    await page.getByRole("button", { name: /选择本地文件夹/ }).click();
    await page.getByRole("button", { name: /进入工作台/ }).click();
    await page.getByRole("button", { name: "新建章节" }).click();
    await page.getByLabel("章节标题").fill("首章");
    await page.getByRole("button", { name: "创建", exact: true }).click();
    await page.getByLabel("章节正文").fill("闭环正文");
    await page.getByRole("button", { name: /保存正文/ }).click();
    await expect(page.locator(".editor-footer")).toContainText("本章 4 字");

    // Create a snapshot and confirm it appears in the right-sidebar list.
    await page.getByRole("button", { name: /版本快照/ }).click();
    await page.getByPlaceholder(/快照说明/).fill("初稿节点");
    await page.getByRole("button", { name: "创建", exact: true }).click();
    await expect(page.getByText("初稿节点")).toBeVisible();

    // Create a full backup into a selected directory and verify the package exists.
    await page.getByRole("button", { name: /备份与恢复/ }).click();
    await page.getByRole("button", { name: /点击选择备份存放目录/ }).click();
    await page.getByRole("button", { name: "创建备份" }).last().click();
    await expect(page.getByText(/已创建备份/)).toBeVisible();
    const entries = await readdir(backupDir);
    expect(entries.some((entry) => entry.startsWith("backup-"))).toBe(true);
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(backupDir, { recursive: true, force: true });
  }
});
