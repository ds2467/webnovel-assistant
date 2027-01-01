import { expect, test, type Page } from "@playwright/test";
import { mkdir, mkdtemp, readdir, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const E2E_TIMEOUT_MS = 60_000;
const BACKUP_TIMEOUT_MS = 90_000;

/** Install the native shell contract with deterministic directory choices. */
async function installShell(page: Page, directoryQueue: string[]) {
  const startupToken = process.env.WORKBENCH_TEST_STARTUP_TOKEN!;
  const csrfToken = process.env.WORKBENCH_TEST_CSRF_TOKEN!;
  await page.addInitScript(({ startupToken, csrfToken, directoryQueue }) => {
    let index = 0;
    Object.assign(window, { pywebview: { api: {
      get_bootstrap: async () => ({ startupToken, csrfToken }),
      select_directory: async () => directoryQueue[Math.min(index++, directoryQueue.length - 1)],
    } } });
  }, { startupToken, csrfToken, directoryQueue });
  await page.goto("/workbench.html");
}

/** Open a new project through the works library dialog and the real APIs. */
async function openProject(page: Page, name: string) {
  await page.getByRole("button", { name: /新建作品/ }).first().click();
  const dialog = page.getByRole("dialog", { name: "新建作品" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("作品名称").fill(name);
  await dialog.getByRole("button", { name: /选择本地文件夹/ }).click();
  const opening = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/projects") && response.request().method() === "POST");
  await dialog.getByRole("button", { name: /进入工作台/ }).click();
  const opened = await opening;
  expect(opened.status(), await opened.text()).toBe(201);
  await expect(page.getByRole("button", { name: "新建章节", exact: true })).toBeVisible();
  return (await opened.json()).data;
}

/** Open the editor-top "项目" menu that hosts the low-frequency actions. */
async function openProjectMenu(page: Page) {
  await page.getByRole("button", { name: "项目", exact: true }).click();
  return page.getByRole("region", { name: "项目菜单" });
}

/** Trigger one entry of the project menu (导出作品 / 备份与恢复 / 冲突与留档…). */
async function openMoreAction(page: Page, name: string) {
  const menu = await openProjectMenu(page);
  await menu.getByRole("button", { name: new RegExp(name) }).click();
}

/** Open the 版本快照 tab inside the same project menu. */
async function openSnapshotTab(page: Page) {
  const menu = await openProjectMenu(page);
  const tab = menu.getByRole("tab", { name: "版本快照" });
  if (await tab.count() === 0) {
    // The sub-view is collapsed by default; expanding it reveals the tabs.
    await menu.getByRole("button", { name: /候选与快照/ }).click();
  }
  await tab.click();
}

/** Save the current editor value through the real edit queue and save API. */
async function saveEditor(page: Page, body: string) {
  const editor = page.getByLabel("章节正文");
  await expect(editor).toBeEditable();
  await editor.fill(body);
  await page.getByRole("button", { name: /保存正文/ }).click();
  await expect(
    page.getByLabel("正文保存状态").getByText("正文已落盘", { exact: true }),
  ).toBeVisible();
}

/** Create the first chapter and save its initial body. */
async function createChapter(page: Page, title: string, body: string) {
  await page.getByRole("button", { name: "新建章节", exact: true }).click();
  await page.getByLabel("章节标题").fill(title);
  await page.getByRole("button", { name: "创建", exact: true }).click();
  await saveEditor(page, body);
}

/** Create a full backup and return its server-issued identity. */
async function createFullBackup(page: Page) {
  await openMoreAction(page, "备份与恢复");
  await page.getByRole("button", { name: /点击选择备份存放目录/ }).click();
  const creating = page.waitForResponse((response) =>
    response.url().endsWith("/backups") && response.request().method() === "POST");
  await page.getByRole("button", { name: "创建备份", exact: true }).last().click();
  const created = await creating;
  expect(created.status(), await created.text()).toBe(201);
  await expect(page.getByText(/已创建备份/)).toBeVisible();
  return (await created.json()).data;
}

/** Select the latest backup and a parent for the default restore folder. */
async function prepareRestore(page: Page) {
  const dialog = page.getByRole("dialog", { name: "备份与恢复" });
  await dialog.getByRole("button", { name: "恢复备份", exact: true }).click();
  await page.getByRole("button", { name: /点击选择备份所在目录/ }).click();
  await expect(page.getByRole("button", { name: "读取备份列表" })).toBeVisible();
  await page.getByRole("button", { name: "读取备份列表" }).click();
  await expect(page.locator("label.chapter-pick")).toHaveCount(1);
  await page.locator("label.chapter-pick").first().click();
  await page.getByRole("button", { name: /点击选择恢复位置的父目录/ }).click();
}

/** Submit the prepared restore and capture its real HTTP result. */
async function submitRestore(page: Page) {
  const restoring = page.waitForResponse((response) =>
    response.url().endsWith("/backup-restores") && response.request().method() === "POST");
  await page.getByRole("button", { name: "恢复备份", exact: true }).last().click();
  return restoring;
}

function chapterMarkdownPath(root: string) {
  return join(root, "05-正文", "卷一", "第01章.md");
}

async function cleanup(...roots: string[]) {
  // Windows can briefly keep a just-closed chapter file locked; retry the
  // recursive removal a few times instead of failing the whole test in teardown.
  for (let attempt = 0; attempt < 5; attempt += 1) {
    try {
      await Promise.all(roots.map((root) => rm(root, { recursive: true, force: true })));
      return;
    } catch (error) {
      const retryable = error instanceof Error
        && /EBUSY|ENOTEMPTY|EPERM|EEXIST/i.test(error.message);
      if (!retryable || attempt === 4) throw error;
      await new Promise((resolve) => setTimeout(resolve, 200 * (attempt + 1)));
    }
  }
}

test("开书、建章、Unicode 编辑与保存形成真实闭环", async ({ page }) => {
  test.setTimeout(E2E_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  try {
    await installShell(page, [root]);
    await openProject(page, "雨夜测试");
    await createChapter(page, "雨夜来信", "雨夜😀来信");
    await expect(page.locator(".title-wordcount")).toContainText("4");
    const editorColumn = page.locator(".editor-column");
    const columnWidth = (await editorColumn.boundingBox())!.width;
    await page.getByRole("button", { name: "收起右侧状态栏" }).click();
    await expect.poll(async () => (await editorColumn.boundingBox())!.width).toBeGreaterThan(columnWidth);

    const markdown = await readFile(chapterMarkdownPath(root), "utf-8");
    expect(markdown).toContain("雨夜😀来信");
    expect(markdown).toContain("wordCount: 4");
  } finally {
    await cleanup(root);
  }
});

test("导出整书 TXT 与 Markdown 在真实后端写入目标文件", async ({ page }) => {
  test.setTimeout(E2E_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const exportDir = await mkdtemp(join(tmpdir(), "writing-workbench-export-"));
  try {
    await installShell(page, [root, exportDir]);
    await openProject(page, "闭环测试");
    await createChapter(page, "首章", "闭环正文");
    await expect(page.locator(".title-wordcount")).toContainText("4");

    await openMoreAction(page, "导出作品");
    const dialog = page.getByRole("dialog", { name: "导出作品" });
    await dialog.getByRole("button", { name: /点击选择导出目录/ }).click();
    await dialog.getByRole("button", { name: "导出", exact: true }).click();
    await expect(page.getByText(/已导出到/)).toBeVisible();
    const exportedTxt = await readFile(join(exportDir, "闭环测试.txt"), "utf-8");
    expect(exportedTxt).toContain("《闭环测试》");
    expect(exportedTxt).toContain("目录");
    expect(exportedTxt).toContain("第1章 首章");
    expect(exportedTxt).toContain("闭环正文");

    await dialog.getByRole("radio", { name: "Markdown" }).check();
    await dialog.getByRole("button", { name: "导出", exact: true }).click();
    await expect(page.getByText(/已导出到 .*闭环测试\.md/)).toBeVisible();
    const exportedMd = await readFile(join(exportDir, "闭环测试.md"), "utf-8");
    expect(exportedMd).toContain("闭环正文");
    await page.getByRole("button", { name: "关闭" }).last().click();
  } finally {
    await cleanup(root, exportDir);
  }
});

test("快照创建、修改保存与回滚恢复已保存正文", async ({ page }) => {
  test.setTimeout(E2E_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  try {
    await installShell(page, [root]);
    await openProject(page, "快照回滚测试");
    await createChapter(page, "首章", "第一版");

    await openSnapshotTab(page);
    await page.getByPlaceholder(/快照说明/).fill("初稿节点");
    await page.getByRole("button", { name: "创建", exact: true }).click();
    await expect(page.getByText("初稿节点")).toBeVisible();
    await saveEditor(page, "第二版");
    await expect(page.getByLabel("章节正文")).toHaveValue("第二版");

    await openSnapshotTab(page);
    await page.getByRole("button", { name: "回滚", exact: true }).click();
    const rollingBack = page.waitForResponse((response) =>
      response.url().endsWith("/snapshot-rollbacks") && response.request().method() === "POST");
    await page.getByRole("button", { name: "确认回滚" }).click();
    const rolledBack = await rollingBack;
    expect(rolledBack.status(), await rolledBack.text()).toBe(200);
    await expect(page.getByLabel("章节正文")).toHaveValue("第一版");
    expect(await readFile(chapterMarkdownPath(root), "utf-8")).toContain("第一版");
    expect(await readFile(chapterMarkdownPath(root), "utf-8")).not.toContain("第二版");
  } finally {
    await cleanup(root);
  }
});

test("快照创建前保存失败时保留草稿并禁用创建", async ({ page }) => {
  test.setTimeout(E2E_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const snapshotRequests: string[] = [];
  try {
    await installShell(page, [root]);
    await openProject(page, "快照失败测试");
    await createChapter(page, "首章", "原始正文");
    await page.route("**/api/v1/projects/*/chapters/*/saves", async (route) => {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ code: "STALE_FILE", message: "模拟保存冲突", data: null }),
      });
    });
    page.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/snapshots")) {
        snapshotRequests.push(request.url());
      }
    });
    await page.getByLabel("章节正文").fill("未保存草稿");
    await openSnapshotTab(page);
    await page.getByPlaceholder(/快照说明/).fill("不应创建");

    await expect(page.getByText("检测到其他版本修改了正文", { exact: false }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "创建", exact: true })).toBeDisabled();
    await expect(page.getByLabel("章节正文")).toHaveValue("未保存草稿");
    expect(snapshotRequests).toHaveLength(0);
    const markdown = await readFile(chapterMarkdownPath(root), "utf-8");
    expect(markdown).toContain("原始正文");
    expect(markdown).not.toContain("未保存草稿");
  } finally {
    await cleanup(root);
  }
});

test("全量备份恢复到新目录并打开独立副本", async ({ page }) => {
  test.setTimeout(BACKUP_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const backupDir = await mkdtemp(join(tmpdir(), "writing-workbench-backup-"));
  const restoreParent = await mkdtemp(join(tmpdir(), "writing-workbench-restore-"));
  const restoredRoot = join(restoreParent, "恢复的书库");
  try {
    await installShell(page, [root, backupDir, backupDir, restoreParent]);
    const sourceProject = await openProject(page, "备份恢复测试");
    await createChapter(page, "首章", "恢复正文😀");
    const sourceMarkdown = await readFile(chapterMarkdownPath(root), "utf-8");
    const backup = await createFullBackup(page);
    expect(await readdir(backupDir)).toContain(backup.backupId);

    await prepareRestore(page);
    const restored = await submitRestore(page);
    expect(restored.status(), await restored.text()).toBe(201);
    await expect(page.getByText(/已恢复 .*校验通过/)).toBeVisible();
    const restoredConfig = JSON.parse(await readFile(join(restoredRoot, "project.json"), "utf-8"));
    expect(restoredConfig.projectId).not.toBe(sourceProject.projectId);
    expect(await readFile(chapterMarkdownPath(restoredRoot), "utf-8")).toContain("恢复正文😀");
    expect(await readFile(chapterMarkdownPath(root), "utf-8")).toBe(sourceMarkdown);

    const opening = page.waitForResponse((response) =>
      response.url().endsWith("/api/v1/projects") && response.request().method() === "POST");
    await page.getByRole("button", { name: "打开恢复副本" }).click();
    const opened = await opening;
    expect(opened.status(), await opened.text()).toBe(201);
    expect((await opened.json()).data.projectId).toBe(restoredConfig.projectId);
    await expect(page.getByLabel("章节正文")).toHaveValue("恢复正文😀");
    expect(JSON.parse(await readFile(join(root, "project.json"), "utf-8")).projectId).toBe(sourceProject.projectId);
  } finally {
    await cleanup(root, backupDir, restoreParent);
  }
});

test("恢复目录已存在时返回冲突且不改写源书库", async ({ page }) => {
  test.setTimeout(BACKUP_TIMEOUT_MS);
  const root = await mkdtemp(join(tmpdir(), "writing-workbench-e2e-"));
  const backupDir = await mkdtemp(join(tmpdir(), "writing-workbench-backup-"));
  const restoreParent = await mkdtemp(join(tmpdir(), "writing-workbench-restore-"));
  const existingDestination = join(restoreParent, "恢复的书库");
  await mkdir(existingDestination);
  try {
    await installShell(page, [root, backupDir, backupDir, restoreParent]);
    await openProject(page, "恢复冲突测试");
    await createChapter(page, "首章", "源书库正文");
    const sourceMarkdown = await readFile(chapterMarkdownPath(root), "utf-8");
    await createFullBackup(page);
    await prepareRestore(page);
    const restored = await submitRestore(page);

    expect(restored.status(), await restored.text()).toBe(409);
    await expect(page.getByText(/恢复目录已存在或备份无效/)).toBeVisible();
    await expect(page.getByRole("button", { name: "打开恢复副本" })).toHaveCount(0);
    expect(await readdir(existingDestination)).toHaveLength(0);
    expect(await readFile(chapterMarkdownPath(root), "utf-8")).toBe(sourceMarkdown);
  } finally {
    await cleanup(root, backupDir, restoreParent);
  }
});
