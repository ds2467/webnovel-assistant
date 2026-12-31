import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ShellBridge } from "../shell";
import type { DocumentImportInput, DocumentImportPreview, ProjectSummary, SeriesSharedEntryType, SeriesView } from "../types";
import { WorksModule } from "./WorksModule";

const summaries: ProjectSummary[] = [
  { projectId: "p-1", name: "旧梦", root: "C:/Books/旧梦", platform: "无", schemaVersion: 2 },
  { projectId: "p-2", name: "长夜", root: "C:/Books/长夜", platform: "番茄", schemaVersion: 2 },
];

function setup(overrides: Record<string, unknown> = {}) {
  const shell = { selectDirectory: vi.fn().mockResolvedValue("C:/Books/新书") } as unknown as ShellBridge;
  const previewImport = vi.fn().mockImplementation(async (payload: DocumentImportInput) => ({
    filename: payload.filename,
    format: payload.filename.toLowerCase().endsWith(".md") ? "markdown" : "txt",
    chapterCount: 1,
    totalChars: 24,
    chapters: [{ title: "第一章 初遇", charCount: 24, preview: "风雪夜里，他推开了客栈的门。" }],
    note: "",
  }));
  const api = { previewImport };
  const props = {
    shell, api, projects: summaries, project: null, busy: false,
    onOpenWork: vi.fn().mockResolvedValue({ ok: true }),
    onCreateWork: vi.fn().mockResolvedValue({ ok: true }),
    onImportTxt: vi.fn().mockResolvedValue({ ok: true }),
    onRenameWork: vi.fn().mockResolvedValue({ ok: true }),
    onUpdateMeta: vi.fn().mockResolvedValue({ ok: true }),
    onUpdateShelf: vi.fn().mockResolvedValue({ ok: true }),
    onDeleteWork: vi.fn().mockResolvedValue({ ok: true }),
    onFetchOverview: vi.fn().mockImplementation(async (item: ProjectSummary) => ({
      ok: true,
      overview: {
        projectId: item.projectId, name: item.name, root: item.root, platform: item.platform,
        schemaVersion: 2, createdAt: item.projectId === "p-1" ? "2026-12-01T08:00:00+08:00" : "2026-12-20T08:00:00+08:00",
        chapterCount: item.projectId === "p-1" ? 3 : 12,
        totalWords: item.projectId === "p-1" ? 12345 : 45600,
        description: item.projectId === "p-1" ? "雾都雨夜里的故事。" : "长夜难明。",
        tags: ["系统流", "悬疑"], targetWords: 800000,
      },
    })),
    onContinue: vi.fn(),
    ...overrides,
  };
  render(<WorksModule {...(props as unknown as Parameters<typeof WorksModule>[0])} />);
  return props;
}

function cardOf(name: string): HTMLElement {
  const grid = document.querySelector(".works-grid") as HTMLElement;
  return within(grid).getByText(name).closest("article") as HTMLElement;
}

async function openWorkMenu(user: ReturnType<typeof userEvent.setup>, name: string): Promise<HTMLElement> {
  await user.click(within(cardOf(name)).getByRole("button", { name: /作品管理/ }));
  return screen.getByRole("menu", { name: `${name} 作品管理` });
}

it("test_作品库_账号菜单显示在顶栏作品标题右侧", () => {
  setup({ accountMenu: <button type="button">账号入口</button> });

  const header = document.querySelector(".app-header") as HTMLElement;
  const account = within(header).getByRole("button", { name: "账号入口" });
  expect(account.closest(".header-account")).not.toBeNull();
  expect(header).toHaveTextContent("作品");
});

it("test_作品库_空态提示并可新建作品进入写作台", async () => {
  const props = setup({ projects: [] });
  expect(screen.getByRole("heading", { name: "还没有作品" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建作品/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "新建作品" });
  expect(within(dialog).getByRole("button", { name: /进入工作台/ })).toBeDisabled();

  await userEvent.clear(within(dialog).getByLabelText("作品名称"));
  await userEvent.type(within(dialog).getByLabelText("作品名称"), "雪中行");
  await userEvent.click(within(dialog).getByRole("button", { name: /选择本地文件夹/ }));
  expect(props.shell.selectDirectory).toHaveBeenCalled();
  expect(within(dialog).getByText("C:/Books/新书")).toBeInTheDocument();

  await userEvent.click(within(dialog).getByRole("button", { name: /进入工作台/ }));
  await waitFor(() => expect(props.onCreateWork).toHaveBeenCalledWith("C:/Books/新书", "雪中行"));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("test_作品库_作品卡片可打开已有作品并标出当前作品", async () => {
  const props = setup({ project: { projectId: "p-1", name: "旧梦" } });
  const oldCard = cardOf("旧梦");
  expect(within(oldCard).getByText("当前作品")).toBeInTheDocument();
  expect(within(oldCard).getByRole("button", { name: "继续写作" })).toBeInTheDocument();

  const newCard = cardOf("长夜");
  expect(within(newCard).getByText("番茄书库")).toBeInTheDocument();
  await userEvent.click(within(newCard).getByRole("button", { name: "打开" }));
  expect(props.onOpenWork).toHaveBeenLastCalledWith(summaries[1]);

  await userEvent.click(within(oldCard).getByRole("button", { name: "继续写作" }));
  expect(props.onOpenWork).toHaveBeenLastCalledWith(summaries[0]);
});

it("test_导入书籍_支持TXT分章预览并传递文件名与正文", async () => {
  const user = userEvent.setup({ applyAccept: false });
  const props = setup({ projects: [] });
  await user.click(screen.getAllByRole("button", { name: /导入书籍/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "导入书籍" });
  expect(within(dialog).getByText(/支持 TXT \/ Markdown/)).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "开始导入" })).toBeDisabled();

  const fileInput = within(dialog).getByLabelText("选择导入文件");
  await user.upload(fileInput, new File(["PDF"], "参考.pdf", { type: "application/pdf" }));
  expect(await within(dialog).findByRole("alert"))
    .toHaveTextContent("仅支持导入 TXT / Markdown / DOCX");

  const content = "第一章 初遇\n风雪夜里，他推开了客栈的门。\n";
  await user.upload(fileInput, new File([content], "雪中行.txt", { type: "text/plain" }));
  expect(await within(dialog).findByText(/雪中行\.txt/)).toBeInTheDocument();
  expect(await within(dialog).findByText(/TXT 文本 · 1 章 · 24 字/)).toBeInTheDocument();
  const preview = within(dialog).getByRole("region", { name: "分章预览" });
  expect(within(preview).getByText("第一章 初遇")).toBeInTheDocument();
  expect(props.api.previewImport).toHaveBeenCalledWith({ filename: "雪中行.txt", content });
  expect(within(dialog).getByLabelText("作品名称")).toHaveValue("雪中行");

  await user.click(within(dialog).getByRole("button", { name: /选择本地文件夹/ }));
  await user.click(within(dialog).getByRole("button", { name: "开始导入" }));
  await waitFor(() => expect(props.onImportTxt)
    .toHaveBeenCalledWith("C:/Books/新书", "雪中行", { filename: "雪中行.txt", content }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("test_导入书籍_连续选择文件时旧预览不覆盖新文件", async () => {
  const user = userEvent.setup({ applyAccept: false });
  const props = setup({ projects: [] });
  const resolvers = new Map<string, (value: DocumentImportPreview) => void>();
  props.api.previewImport.mockImplementation((payload: DocumentImportInput) => (
    new Promise<DocumentImportPreview>((resolve) => resolvers.set(payload.filename, resolve))
  ));
  const previewFor = (filename: string): DocumentImportPreview => ({
    filename, format: "txt", chapterCount: 1, totalChars: 4,
    chapters: [{ title: `${filename}章节`, charCount: 4, preview: "正文" }], note: "",
  });
  await user.click(screen.getAllByRole("button", { name: /导入书籍/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "导入书籍" });
  const input = within(dialog).getByLabelText("选择导入文件");

  await user.upload(input, new File(["第一章\n旧"], "旧书.txt", { type: "text/plain" }));
  await waitFor(() => expect(resolvers.has("旧书.txt")).toBe(true));
  await user.upload(input, new File(["第一章\n新"], "新书.txt", { type: "text/plain" }));
  await waitFor(() => expect(resolvers.has("新书.txt")).toBe(true));
  await act(async () => { resolvers.get("新书.txt")?.(previewFor("新书.txt")); });
  expect(await within(dialog).findByText("新书.txt")).toBeInTheDocument();
  expect(within(dialog).getByText("新书.txt章节")).toBeInTheDocument();

  await act(async () => { resolvers.get("旧书.txt")?.(previewFor("旧书.txt")); });
  expect(within(dialog).getByText("新书.txt")).toBeInTheDocument();
  expect(within(dialog).queryByText("旧书.txt")).not.toBeInTheDocument();
  expect(within(dialog).getByLabelText("作品名称")).toHaveValue("新书");
});

it("test_导入书籍_Markdown预览取作品名与DOCX以base64提交", async () => {
  const user = userEvent.setup({ applyAccept: false });
  const props = setup({ projects: [] });
  await user.click(screen.getAllByRole("button", { name: /导入书籍/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "导入书籍" });
  const fileInput = within(dialog).getByLabelText("选择导入文件");

  await user.upload(fileInput, new File(["# 雪中行\n## 第一章 初遇\n正文"], "雪中行.md", { type: "text/markdown" }));
  expect(await within(dialog).findByText(/Markdown · 1 章/)).toBeInTheDocument();
  expect(within(dialog).getByLabelText("作品名称")).toHaveValue("雪中行");
  expect(props.api.previewImport).toHaveBeenLastCalledWith({
    filename: "雪中行.md", content: "# 雪中行\n## 第一章 初遇\n正文",
  });

  props.api.previewImport.mockImplementationOnce(async (payload: DocumentImportInput) => ({
    filename: payload.filename, format: "docx", chapterCount: 2, totalChars: 320,
    chapters: [
      { title: "第一章", charCount: 160, preview: "开篇" },
      { title: "第二章", charCount: 160, preview: "转折" },
    ],
    note: "已读取正文段落。",
  }));
  await user.upload(fileInput, new File([new Uint8Array([80, 75, 3, 4])], "长夜.docx",
    { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" }));
  expect(await within(dialog).findByText(/DOCX · 2 章 · 320 字/)).toBeInTheDocument();
  expect(within(dialog).getByText("已读取正文段落。")).toBeInTheDocument();
  const docxCall = props.api.previewImport.mock.calls.at(-1)?.[0] as DocumentImportInput;
  expect(docxCall.filename).toBe("长夜.docx");
  expect(docxCall.contentBase64?.length).toBeGreaterThan(0);
  expect(docxCall.content).toBeUndefined();

  await user.click(within(dialog).getByRole("button", { name: /选择本地文件夹/ }));
  await user.click(within(dialog).getByRole("button", { name: "开始导入" }));
  await waitFor(() => expect(props.onImportTxt).toHaveBeenCalledWith(
    "C:/Books/新书", "长夜", expect.objectContaining({ filename: "长夜.docx" }),
  ));
});

it("test_作品管理菜单_列出全部管理项并支持外部点击与Esc收起", async () => {
  const user = userEvent.setup();
  setup();
  const menu = await openWorkMenu(user, "旧梦");
  const items = within(menu).getAllByRole("menuitem").map((item) => item.textContent);
  expect(items).toEqual(["作品信息", "编辑作品信息", "重命名", "置顶", "归档", "复制书库路径", "删除作品"]);

  await user.click(screen.getByRole("heading", { name: "作品", level: 1 }));
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();

  await openWorkMenu(user, "长夜");
  expect(screen.getByRole("menu", { name: "长夜 作品管理" })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});

it("test_置顶归档_菜单调用书架状态更新并展示结果与失败提示", async () => {
  const user = userEvent.setup();
  const props = setup();
  let menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "置顶" }));
  expect(props.onUpdateShelf).toHaveBeenLastCalledWith(summaries[0], { pinned: true });
  expect(screen.getByRole("status")).toHaveTextContent("已将「旧梦」置顶");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();

  menu = await openWorkMenu(user, "长夜");
  await user.click(within(menu).getByRole("menuitem", { name: "归档" }));
  expect(props.onUpdateShelf).toHaveBeenLastCalledWith(summaries[1], { archived: true });
  expect(screen.getByRole("status")).toHaveTextContent("已归档「长夜」");

  props.onUpdateShelf.mockResolvedValueOnce({ ok: false, message: "书架数据文件写入失败" });
  menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "置顶" }));
  await waitFor(() =>
    expect(screen.getByRole("alert")).toHaveTextContent("书架数据文件写入失败"));
});

it("test_置顶归档视图_已归档作品默认隐藏且可切换查看并取消归档", async () => {
  const user = userEvent.setup();
  const props = setup({
    projects: [{ ...summaries[0], pinned: true }, { ...summaries[1], archived: true }],
  });
  expect(within(cardOf("旧梦")).getByText("置顶")).toBeInTheDocument();
  expect(screen.queryByText("长夜")).not.toBeInTheDocument();

  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((tab) => tab.textContent)).toEqual(["书架 1", "已归档 1"]);
  await user.click(screen.getByRole("tab", { name: "已归档 1" }));

  const archivedCard = cardOf("长夜");
  expect(within(archivedCard).getByText("已归档")).toBeInTheDocument();
  expect(document.querySelector(".work-card-new")).toBeNull();

  const menu = await openWorkMenu(user, "长夜");
  expect(within(menu).getAllByRole("menuitem").map((item) => item.textContent))
    .toContain("取消归档");
  await user.click(within(menu).getByRole("menuitem", { name: "取消归档" }));
  expect(props.onUpdateShelf).toHaveBeenLastCalledWith({ ...summaries[1], archived: true }, { archived: false });
  expect(screen.getByRole("status")).toHaveTextContent("已取消「长夜」归档");
});

it("test_删除作品_默认只移出书架且直接确认", async () => {
  const user = userEvent.setup();
  const props = setup();
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "删除作品" }));

  const dialog = screen.getByRole("dialog", { name: "删除作品" });
  expect(within(dialog).getByText(/只从书架移除登记/)).toBeInTheDocument();
  expect(within(dialog).queryByLabelText(/输入作品名称/)).not.toBeInTheDocument();
  const submit = within(dialog).getByRole("button", { name: "移出书架" });
  expect(submit).toBeEnabled();

  await user.click(submit);
  expect(props.onDeleteWork).toHaveBeenCalledWith(summaries[0], { deleteFiles: false, confirmName: "" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("status")).toHaveTextContent("已将「旧梦」移出书架，本地文件保留");
});

it("test_删除作品_删除本地目录需输入完整作品名称", async () => {
  const user = userEvent.setup();
  const props = setup({ project: { projectId: "p-1", name: "旧梦" } });
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "删除作品" }));

  const dialog = screen.getByRole("dialog", { name: "删除作品" });
  expect(within(dialog).getByText(/当前打开的作品/)).toBeInTheDocument();
  await user.click(within(dialog).getByRole("radio", { name: /删除本地书库目录并移入回收站/ }));

  const permanent = within(dialog).getByRole("button", { name: "移入回收站" });
  expect(permanent).toBeDisabled();
  const confirmInput = within(dialog).getByLabelText(/输入作品名称/);
  await user.type(confirmInput, "旧");
  expect(permanent).toBeDisabled();
  await user.type(confirmInput, "梦");
  expect(permanent).toBeEnabled();

  props.onDeleteWork.mockResolvedValueOnce({ ok: false, message: "确认名称与作品名称不一致" });
  await user.click(permanent);
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("确认名称与作品名称不一致");
  expect(screen.getByRole("dialog", { name: "删除作品" })).toBeInTheDocument();

  props.onDeleteWork.mockResolvedValueOnce({ ok: true });
  await user.click(permanent);
  expect(props.onDeleteWork).toHaveBeenLastCalledWith(summaries[0], { deleteFiles: true, confirmName: "旧梦" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("status")).toHaveTextContent("已删除「旧梦」的本地书库目录并移出书架");
});

it("test_重命名_提交新名称并在失败时保留对话框提示", async () => {
  const user = userEvent.setup();
  const props = setup();
  let menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "重命名" }));

  let dialog = screen.getByRole("dialog", { name: "重命名作品" });
  const input = within(dialog).getByLabelText("作品名称");
  expect(input).toHaveValue("旧梦");
  await user.clear(input);
  await user.type(input, " 雾都余烬 ");
  props.onRenameWork.mockResolvedValueOnce({ ok: false, message: "书库目录不可写" });
  await user.click(within(dialog).getByRole("button", { name: "保存名称" }));
  expect(props.onRenameWork).toHaveBeenLastCalledWith(summaries[0], "雾都余烬");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("书库目录不可写");

  props.onRenameWork.mockResolvedValueOnce({ ok: true });
  await user.click(within(dialog).getByRole("button", { name: "保存名称" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("status")).toHaveTextContent("已重命名为「雾都余烬」");

  menu = await openWorkMenu(user, "长夜");
  await user.click(within(menu).getByRole("menuitem", { name: "重命名" }));
  dialog = screen.getByRole("dialog", { name: "重命名作品" });
  await user.clear(within(dialog).getByLabelText("作品名称"));
  expect(within(dialog).getByRole("button", { name: "保存名称" })).toBeDisabled();
});

it("test_作品信息_读取概览并展示章节字数与书库路径", async () => {
  const user = userEvent.setup();
  const props = setup();
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "作品信息" }));

  expect(props.onFetchOverview).toHaveBeenCalledWith(summaries[0]);
  const dialog = screen.getByRole("dialog", { name: "作品信息" });
  expect(await within(dialog).findByText("3 章 · 12,345 字")).toBeInTheDocument();
  expect(within(dialog).getByText("本地书库")).toBeInTheDocument();
  expect(within(dialog).getAllByText("C:/Books/旧梦").length).toBeGreaterThan(0);
  expect(within(dialog).getByText(/2026/)).toBeInTheDocument();
  expect(await within(dialog).findByText("雾都雨夜里的故事。")).toBeInTheDocument();
  expect(within(dialog).getByText("系统流、悬疑")).toBeInTheDocument();
  expect(within(dialog).getByText("800,000 字")).toBeInTheDocument();
});

it("test_编辑作品信息_回填概览并提交名称简介标签与目标字数", async () => {
  const user = userEvent.setup();
  const props = setup();
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "编辑作品信息" }));

  const dialog = screen.getByRole("dialog", { name: "编辑作品信息" });
  const nameInput = await within(dialog).findByLabelText("作品名称");
  expect(nameInput).toHaveValue("旧梦");
  expect(within(dialog).getByLabelText("简介")).toHaveValue("雾都雨夜里的故事。");
  expect(within(dialog).getByLabelText(/标签/)).toHaveValue("系统流、悬疑");
  expect(within(dialog).getByLabelText(/目标字数/)).toHaveValue("800000");

  await user.clear(within(dialog).getByLabelText(/标签/));
  await user.type(within(dialog).getByLabelText(/标签/), "系统流，重生、系统流");
  await user.clear(within(dialog).getByLabelText(/目标字数/));
  await user.type(within(dialog).getByLabelText(/目标字数/), "1200000");
  await user.clear(within(dialog).getByLabelText("简介"));
  await user.type(within(dialog).getByLabelText("简介"), "新简介");

  props.onUpdateMeta.mockResolvedValueOnce({ ok: false, message: "作品名称不能为空" });
  await user.click(within(dialog).getByRole("button", { name: "保存作品信息" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("作品名称不能为空");
  expect(props.onUpdateMeta).toHaveBeenLastCalledWith(summaries[0], {
    name: "旧梦", description: "新简介", tags: ["系统流", "重生"], targetWords: 1200000,
  });

  props.onUpdateMeta.mockResolvedValueOnce({ ok: true });
  await user.click(within(dialog).getByRole("button", { name: "保存作品信息" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("status")).toHaveTextContent("已保存「旧梦」的作品信息");
});

it("test_编辑作品信息_非法目标字数与空标签字数提示", async () => {
  const user = userEvent.setup();
  const props = setup();
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "编辑作品信息" }));
  const dialog = screen.getByRole("dialog", { name: "编辑作品信息" });
  const target = await within(dialog).findByLabelText(/目标字数/);
  await user.clear(target);
  await user.type(target, "abc");
  await user.click(within(dialog).getByRole("button", { name: "保存作品信息" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("目标字数请填写正整数");
  expect(props.onUpdateMeta).not.toHaveBeenCalled();
});

it("test_复制书库路径_写入剪贴板并提示", async () => {
  const user = userEvent.setup();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  setup();
  const menu = await openWorkMenu(user, "旧梦");
  await user.click(within(menu).getByRole("menuitem", { name: "复制书库路径" }));
  expect(writeText).toHaveBeenCalledWith("C:/Books/旧梦");
  expect(await screen.findByRole("status")).toHaveTextContent("已复制书库路径");
});

it("test_系列与共享世界观_可创建系列、加入作品、维护共享设定并同步到当前作品", async () => {
  const user = userEvent.setup();
  const baseSeries: SeriesView = {
    id: "series-1234567890ab", name: "雾港三部曲", description: "共享旧城设定",
    members: [], sharedEntries: [], createdAt: "2026-12-19T08:00:00Z",
    updatedAt: "2026-12-19T08:00:00Z",
  };
  let currentSeries = baseSeries;
  const api = {
    previewImport: vi.fn(),
    listSeries: vi.fn().mockImplementation(async () => [currentSeries]),
    createSeries: vi.fn().mockImplementation(async (payload: { name: string; description?: string }) => {
      currentSeries = { ...currentSeries, name: payload.name, description: payload.description ?? "" };
      return currentSeries;
    }),
    updateProjectMetadata: vi.fn().mockImplementation(async (projectId: string, payload: { seriesId?: string | null }) => {
      if (payload.seriesId) {
        currentSeries = { ...currentSeries, members: [{ projectId: "p-1", name: "旧梦" }] };
      } else {
        currentSeries = { ...currentSeries, members: [] };
      }
      return {
        ...summaries.find((item) => item.projectId === projectId)!,
        seriesId: payload.seriesId ?? null,
      };
    }),
    addSeriesSharedEntry: vi.fn().mockImplementation(async (_id: string, payload: { type: SeriesSharedEntryType; name: string; body?: string }) => {
      currentSeries = {
        ...currentSeries,
        sharedEntries: [{
          id: "ss-1234567890ab", type: payload.type, name: payload.name,
          aliases: [], fields: {}, body: payload.body ?? "",
        }],
      };
      return { ...currentSeries, members: [{ projectId: "p-1", name: "旧梦" }] };
    }),
    deleteSeriesSharedEntry: vi.fn().mockImplementation(async () => {
      currentSeries = { ...currentSeries, sharedEntries: [] };
      return { ...currentSeries, members: [{ projectId: "p-1", name: "旧梦" }] };
    }),
    syncSeriesToProject: vi.fn().mockResolvedValue({
      seriesId: baseSeries.id, seriesName: "雾港三部曲", projectId: "p-1",
      entriesCreated: ["系列设定·雾港潮汐历"], skipped: [], note: "已同步。",
    }),
  };
  const onProjectUpdated = vi.fn();
  const props = setup({
    api, project: { projectId: "p-1", name: "旧梦" }, onProjectUpdated,
  });
  await user.click(screen.getByRole("button", { name: /系列与共享世界观/ }));
  const dialog = await screen.findByRole("dialog", { name: "系列与共享世界观" });
  await within(dialog).findByRole("button", { name: /雾港三部曲/ });

  await user.selectOptions(within(dialog).getByLabelText("选择要加入系列的作品"), "p-1");
  await user.click(within(dialog).getByRole("button", { name: "加入系列" }));
  await waitFor(() => expect(api.updateProjectMetadata).toHaveBeenCalledWith(
    "p-1", { seriesId: baseSeries.id },
  ));
  expect(onProjectUpdated).toHaveBeenCalledWith(expect.objectContaining({ projectId: "p-1", seriesId: baseSeries.id }));

  await user.type(within(dialog).getByLabelText("共享设定名称"), "雾港潮汐历");
  await user.type(within(dialog).getByLabelText("共享设定内容"), "潮汐决定城门开合。");
  await user.click(within(dialog).getByRole("button", { name: "添加共享设定" }));
  await waitFor(() => expect(api.addSeriesSharedEntry).toHaveBeenCalledWith(baseSeries.id, {
    type: "worldview", name: "雾港潮汐历", body: "潮汐决定城门开合。",
  }));
  expect(await within(dialog).findByText("雾港潮汐历")).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "同步共享设定到当前作品" }));
  await waitFor(() => expect(api.syncSeriesToProject).toHaveBeenCalledWith("p-1"));
  expect(await within(dialog).findByText(/已同步 1 条共享设定到当前作品/)).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "移除" }));
  await waitFor(() => expect(api.deleteSeriesSharedEntry).toHaveBeenCalledWith(baseSeries.id, "ss-1234567890ab"));
  expect(await within(dialog).findByText("还没有共享设定。")).toBeInTheDocument();
  expect(props.onUpdateMeta).not.toHaveBeenCalled();
});

it("test_项目中心_卡片显示字数章节数进度且支持搜索排序与视图切换", async () => {
    setup();
    const card = cardOf("旧梦");
    // P1-5：卡片从作品概览取数——字数、章节数、目标进度条；路径收进悬浮说明。
    expect(await within(card).findByText("12,345")).toBeInTheDocument();
    expect(within(card).getByText("3 章")).toBeInTheDocument();
    expect(within(card).getByText("进度 2%")).toBeInTheDocument();
    expect(card.querySelector(".work-card-progress")).not.toBeNull();
    expect(card.querySelector(".work-card-path")).toBeNull();
    expect(card.querySelector(".work-card-cover")?.textContent).toBe("旧");

    // 搜索：按书名过滤。
    await userEvent.type(screen.getByRole("searchbox", { name: "搜索作品" }), "旧梦");
    expect(cardOf("旧梦")).toBeInTheDocument();
    expect(screen.queryByText("长夜")).not.toBeInTheDocument();
    await userEvent.clear(screen.getByRole("searchbox", { name: "搜索作品" }));

    // 排序与视图切换。
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "作品排序" }), "words");
    await userEvent.click(screen.getByRole("button", { name: "列表视图" }));
    expect(screen.getByRole("button", { name: "列表视图" })).toHaveAttribute("aria-pressed", "true");
    expect(document.querySelector(".works-grid")).toHaveClass("is-list");
    await userEvent.click(screen.getByRole("button", { name: "网格视图" }));
    expect(screen.getByRole("button", { name: "网格视图" })).toHaveAttribute("aria-pressed", "true");
    expect(document.querySelector(".works-grid")).not.toHaveClass("is-list");
  });

  it("test_新建作品_选择导入已有书稿切换到导入流程", async () => {
    setup();
    await userEvent.click(screen.getAllByRole("button", { name: /新建作品/ })[0]);
    const dialog = screen.getByRole("dialog", { name: "新建作品" });
    expect(within(dialog).getByRole("radio", { name: /空白作品/ })).toHaveAttribute("aria-checked", "true");

    await userEvent.click(within(dialog).getByRole("radio", { name: /导入已有书稿/ }));
    expect(screen.queryByRole("dialog", { name: "新建作品" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "导入书籍" })).toBeInTheDocument();
});
