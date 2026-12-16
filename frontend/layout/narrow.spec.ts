import { expect, test } from "@playwright/test";

/** Measure one chapter row: title truncation, sidebar width and page overflow. */
async function measureChapterRow(page: import("@playwright/test").Page, title: string) {
  const row = page.locator(".chapter-item", { hasText: title });
  await expect(row).toBeVisible();
  return row.evaluate((item) => {
    const titleNode = item.querySelector("span.truncate") as HTMLElement;
    const sidebar = document.querySelector(".chapter-sidebar") as HTMLElement;
    return {
      titleClient: titleNode.clientWidth,
      titleScroll: titleNode.scrollWidth,
      sidebarWidth: Math.round(sidebar.getBoundingClientRect().width),
      docScroll: document.documentElement.scrollWidth,
      inner: window.innerWidth,
    };
  });
}

test("test_1024窄屏_六字标题与字数及待恢复徽标完整显示", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/preview.html");

  const metrics = await measureChapterRow(page, "玉佩里的温度");
  expect(metrics.sidebarWidth).toBe(226);
  expect(metrics.titleScroll).toBeLessThanOrEqual(metrics.titleClient);
  // 标题可用宽度至少 90px：容纳 7 个 13px 汉字，防止间距/徽标再次把标题挤断
  expect(metrics.titleClient).toBeGreaterThanOrEqual(90);
  expect(metrics.docScroll).toBe(metrics.inner);
  expect(errors).toEqual([]);
});

test("test_960最小宽度_左栏标题仍完整显示且无横向溢出", async ({ page }) => {
  await page.setViewportSize({ width: 960, height: 720 });
  await page.goto("/preview.html");

  const metrics = await measureChapterRow(page, "玉佩里的温度");
  expect(metrics.titleScroll).toBeLessThanOrEqual(metrics.titleClient);
  expect(metrics.docScroll).toBe(metrics.inner);
});

test("test_1440宽屏_左栏保持原宽度且标题不截断", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/preview.html");

  const metrics = await measureChapterRow(page, "玉佩里的温度");
  expect(metrics.sidebarWidth).toBe(258);
  expect(metrics.titleScroll).toBeLessThanOrEqual(metrics.titleClient);
  expect(metrics.docScroll).toBe(metrics.inner);
});

test("test_960最小宽度_动作药丸留在编辑区顶栏内且不撑出横向滚动", async ({ page }) => {
  await page.setViewportSize({ width: 960, height: 720 });
  await page.goto("/preview.html");

  const bar = page.locator(".editor-actionbar");
  await expect(bar).toBeVisible();
  await expect(bar.getByRole("tablist", { name: "AI 动作" })).toBeVisible();
  const info = await bar.evaluate((el) => {
    const main = document.querySelector("main.editor-column") as HTMLElement;
    const heading = document.querySelector(".editor-heading") as HTMLElement;
    return {
      insideMain: main.contains(el),
      aboveHeading: el.getBoundingClientRect().bottom <= heading.getBoundingClientRect().top + 1,
      scrollable: el.scrollWidth <= el.clientWidth || getComputedStyle(el).overflowX === "auto",
      tabCount: el.querySelectorAll('[role="tab"]').length,
      docScroll: document.documentElement.scrollWidth,
      inner: window.innerWidth,
    };
  });
  expect(info.insideMain).toBe(true);
  expect(info.aboveHeading).toBe(true);
  expect(info.scrollable).toBe(true);
  expect(info.tabCount).toBe(6);
  expect(info.docScroll).toBe(info.inner);
});
