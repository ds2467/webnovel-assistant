import { existsSync } from "node:fs";
import { cp, mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const LIBRARY = process.env.SHIMO_LIBRARY ?? "E:/网文创作";

/** Install the native shell contract, pointing the folder picker at the copy. */
async function installShell(page: Page, directory: string) {
  const startupToken = process.env.WORKBENCH_TEST_STARTUP_TOKEN!;
  const csrfToken = process.env.WORKBENCH_TEST_CSRF_TOKEN!;
  await page.addInitScript(({ startupToken, csrfToken, directory }) => {
    Object.assign(window, { pywebview: { api: {
      get_bootstrap: async () => ({ startupToken, csrfToken }),
      select_directory: async () => directory,
    } } });
  }, { startupToken, csrfToken, directory });
  await page.goto("/workbench.html");
}

test("test_真书库副本_章节编辑检索面板快照对比候选与收工", async ({ page }) => {
  test.skip(!existsSync(join(LIBRARY, "project.json")), `未找到真实书库：${LIBRARY}`);

  const workspace = await mkdtemp(join(tmpdir(), "shimo-accept-"));
  const copy = join(workspace, "书库副本");
  await cp(LIBRARY, copy, { recursive: true });

  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));

  await installShell(page, copy);

  // 新框架：启动落在「作品」库，左侧保留 作品 / 创意 / 拆书 / 提示词 / 知识卡 五个模块。
  const modules = page.getByRole("navigation", { name: "功能模块" });
  await expect(modules.getByRole("button", { name: /^(作品|创意|拆书|提示词|知识卡)$/ }))
    .toHaveText(["作品", "创意", "拆书", "提示词", "知识卡"]);
  await expect(modules.getByRole("button", { name: "作品" })).toHaveAttribute("aria-current", "page");

  // 侧边栏折叠：宽屏默认展开，可收起成图标窄条且不撑出横向滚动，再展开还原。
  const navWidth = () => modules.evaluate((el) => Math.round(el.getBoundingClientRect().width));
  const expandedWidth = await navWidth();
  await modules.getByRole("button", { name: "收起侧边栏" }).click();
  await expect(modules).toHaveClass(/is-collapsed/);
  await expect.poll(navWidth).toBeLessThan(expandedWidth);
  await expect(modules.getByRole("button", { name: "作品" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await modules.getByRole("button", { name: "展开侧边栏" }).click();
  await expect(modules).not.toHaveClass(/is-collapsed/);
  await expect.poll(navWidth).toBe(expandedWidth);
  await page.getByRole("button", { name: /新建作品/ }).first().click();
  const newWork = page.getByRole("dialog", { name: "新建作品" });
  await expect(newWork).toBeVisible();
  await newWork.getByLabel("作品名称").fill("真书库验收");
  await newWork.getByRole("button", { name: /选择本地文件夹/ }).click();
  const opening = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/projects") && response.request().method() === "POST");
  await newWork.getByRole("button", { name: /进入工作台/ }).click();
  expect([200, 201]).toContain((await opening).status());
  await expect(page.getByRole("button", { name: "新建章节" })).toBeVisible();

  const rows = page.locator(".chapter-item");
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(0).locator(".chapter-meta")).toHaveText("7");
  await expect(rows.nth(1).locator(".chapter-meta")).toHaveText("26");

  await rows.nth(0).click();
  const editor = page.getByLabel("章节正文");
  await expect(editor).toHaveValue(/今天从这里开始/);
  await expect(page.locator(".editor-heading .title-wordcount strong")).toHaveText("7");

  // 功能分层：切去创意 / 提示词 / 知识卡再回作品库，点「继续写作」回到正文且选章不丢。
  await modules.getByRole("button", { name: "创意" }).click();
  await expect(page.getByRole("heading", { name: "创意", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^大纲/ })).toBeEnabled();
  await expect(page.getByRole("button", { name: /^金手指/ })).toBeEnabled();
  await modules.getByRole("button", { name: "提示词" }).click();
  await expect(page.getByRole("heading", { name: "提示词", exact: true })).toBeVisible();
  await modules.getByRole("button", { name: "知识卡" }).click();
  await expect(page.getByRole("heading", { name: "知识卡", exact: true })).toBeVisible();
  await modules.getByRole("button", { name: "作品" }).click();
  await expect(page.getByRole("heading", { name: "作品", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /导入书籍/ }).first()).toBeVisible();
  // 书库副本自带 project.json，打开后沿用书库原名（未必等于此处填写的名称），故按按钮前缀定位。
  await page.getByRole("button", { name: /^继续写作 · / }).click();
  await expect(page.getByLabel("章节正文")).toHaveValue(/今天从这里开始/);

  await page.getByLabel("检索关键词").fill("老乡鸡");
  await page.getByLabel("检索关键词").press("Enter");
  await expect(page.locator(".rail-results li").first()).toContainText("第二");
  await expect(page.locator(".rail-results li").first()).toContainText("章节 · 卷一");

  // 入口不再挤在右栏：六枚动作药丸排在中间编辑区顶部；点击即在右栏展开对应工作面，不弹窗。
  const editorColumn = page.locator("main.editor-column");
  const assistants = editorColumn.getByRole("tablist", { name: "AI 动作" });
  await expect(assistants.getByRole("tab", { name: "查", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(assistants.getByRole("tab", { name: "AI 助手" })).toBeVisible();
  await expect(page.locator("#chapter-status").getByRole("tablist")).toHaveCount(0);
  await expect(page.getByRole("separator", { name: "拖拽调整助手栏宽度" })).toBeVisible();
  await assistants.getByRole("tab", { name: "AI 助手" }).click();
  await expect(page.getByRole("heading", { name: /候选草稿/ })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await assistants.getByRole("tab", { name: "查", exact: true }).click();
  await expect(page.getByLabel("检索关键词")).toHaveValue("老乡鸡");

  // 2.0 动作扩展：续写 / 审查 / 细纲 / 去味药丸同样在中间顶部，点击后在右栏展开并露出上下文预览。
  await expect(assistants.getByRole("tab", { name: "续写" })).toBeVisible();
  await expect(assistants.getByRole("tab", { name: "审查" })).toBeVisible();
  await expect(assistants.getByRole("tab", { name: "细纲" })).toBeVisible();
  await expect(assistants.getByRole("tab", { name: "去味" })).toBeVisible();
  await assistants.getByRole("tab", { name: "续写" }).click();
  await expect(page.getByRole("heading", { name: /续写候选/ })).toBeVisible();
  await expect(page.getByLabel("续写上下文预览")).toBeVisible();
  await expect(page.getByText("助手 · 续写")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await assistants.getByRole("tab", { name: "审查" }).click();
  await expect(page.getByRole("heading", { name: /AI 审查/ })).toBeVisible();
  await expect(page.getByLabel("审查上下文预览")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await assistants.getByRole("tab", { name: "细纲" }).click();
  const outlinePane = page.locator('section[aria-label="AI 细纲"]');
  await expect(outlinePane.getByRole("heading", { name: /细纲 · / })).toBeVisible();
  await expect(outlinePane.getByLabel("细纲上下文预览")).toBeVisible();
  await expect(outlinePane.getByText(/包含正文原稿：否/)).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await assistants.getByRole("tab", { name: "去味" }).click();
  const deflavorPane = page.locator('section[aria-label="AI 去味"]');
  await expect(deflavorPane.getByRole("heading", { name: /去味 · / })).toBeVisible();
  await expect(deflavorPane.getByLabel("去味上下文预览")).toBeVisible();
  await expect(deflavorPane.getByText(/包含本章正文：是/)).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await assistants.getByRole("tab", { name: "查", exact: true }).click();
  await expect(page.getByLabel("检索关键词")).toHaveValue("老乡鸡");

  await page.getByRole("button", { name: /作品设定/ }).click();
  const bible = page.getByRole("dialog", { name: "作品设定" });
  await expect(bible).toBeVisible();
  await bible.getByRole("button", { name: "从正文扫描设定（冷启动）" }).click();
  await bible.getByRole("button", { name: "扫描已保存章节" }).click();
  await expect(bible.getByRole("status")).toContainText(/扫描 4 章.*发现 \d+ 个候选/);
  await bible.getByRole("button", { name: "关闭" }).click();
  await expect(bible).toHaveCount(0);

  await page.getByRole("button", { name: /大纲与章卡/ }).click();
  const outline = page.getByRole("dialog", { name: "大纲与章卡" });
  await expect(outline).toBeVisible();
  await outline.getByRole("button", { name: "关闭" }).click();
  await expect(outline).toHaveCount(0);

  await page.getByRole("button", { name: /数据与回看/ }).click();
  const tools = page.getByRole("dialog", { name: "数据与回看" });
  await expect(tools.getByRole("tab", { name: "风格" })).toBeVisible();
  await expect(tools.getByText("依据不足，参数仅供参考", { exact: true })).toBeVisible();
  await tools.getByRole("tab", { name: "摘要" }).click();
  await expect(tools.getByText("尚无摘要，请先保存正文后生成本章摘要。")).toBeVisible();
  await tools.getByRole("tab", { name: "伏笔" }).click();
  await expect(tools.getByText("尚未登记伏笔。")).toBeVisible();
  await tools.getByRole("tab", { name: "检查" }).click();
  await tools.getByRole("button", { name: "检查全书" }).click();
  await expect(tools.getByText("依据不足，暂不出具检查报告")).toBeVisible();
  await expect(tools.getByText("缺少：设定圣经、章卡、伏笔、摘要。四类输入齐全后才会列出可疑点。")).toBeVisible();
  await tools.getByRole("tab", { name: "对比" }).click();
  await expect(tools.getByText("请先在右侧状态栏创建版本快照。")).toBeVisible();
  await tools.getByRole("button", { name: "关闭" }).click();
  await expect(tools).toHaveCount(0);

  await page.getByRole("button", { name: /版本快照/ }).click();
  await page.getByPlaceholder("快照说明（如：第三章定稿）").fill("真书库验收快照");
  await page.getByRole("button", { name: "创建", exact: true }).click();
  await expect(page.locator(".snapshot-item")).toHaveCount(1);
  await expect(page.locator(".snapshot-item").first()).toContainText("真书库验收快照");

  await page.getByRole("button", { name: /数据与回看/ }).click();
  const toolsAgain = page.getByRole("dialog", { name: "数据与回看" });
  await toolsAgain.getByRole("tab", { name: "对比" }).click();
  await toolsAgain.getByRole("button", { name: "开始对比" }).click();
  await expect(toolsAgain.getByText("新增 0 · 删除 0 · 修改 0 · 未变 1")).toBeVisible();
  await toolsAgain.getByRole("button", { name: "关闭" }).click();

  await page.getByRole("button", { name: /^候选/ }).click();
  const candidates = page.locator("section.candidate-panel");
  await expect(candidates.getByText("还没有候选。建议先存在这里，确认后再采纳。")).toBeVisible();
  await candidates.getByLabel("候选标题").fill("验收候选");
  await candidates.getByLabel("候选正文").fill("今天从这里开始，明天也继续。");
  await candidates.getByRole("button", { name: "存入候选" }).click();
  await expect(candidates.locator(".candidate-item")).toHaveCount(1);
  await expect(candidates.locator(".candidate-item").first()).toContainText("待定");
  await expect(editor).toHaveValue(/^今天从这里开始，$/);
  await candidates.getByRole("button", { name: "忽略" }).click();
  await expect(candidates.locator(".candidate-item").first()).toContainText("已忽略");
  await expect(editor).toHaveValue(/^今天从这里开始，$/);

  await page.getByRole("button", { name: /备份与恢复/ }).click();
  const backupDialog = page.getByRole("dialog", { name: "备份与恢复" });
  await expect(backupDialog.getByText("还没有成功备份记录。")).toBeVisible();
  await backupDialog.getByRole("button", { name: "关闭" }).click();
  await expect(backupDialog).toHaveCount(0);

  await page.getByRole("button", { name: "收工" }).click();
  const wrapUp = page.getByRole("dialog", { name: "今日收工" });
  await expect(wrapUp).toContainText("当前章");
  await expect(wrapUp).not.toContainText("这本书");
  await wrapUp.getByRole("button", { name: "关闭" }).click();

  expect(errors).toEqual([]);
});
