import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { SearchResult } from "../types";
import { LibraryTreePanel } from "./LibraryTreePanel";

const chapterHit: SearchResult = {
  kind: "chapter", resourceId: "c-1", title: "雨夜", volume: "卷一",
  snippet: "雨夜的正文开头压得很低。", score: 2.5, contentHash: "h1",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getBible: vi.fn().mockResolvedValue({
      entries: [
        { id: "s-1", type: "worldview", name: "雾都", aliases: [], fields: {}, refs: [], body: "终年多雾。" },
        { id: "s-2", type: "character", name: "沈砚", aliases: ["阿砚"], fields: {}, refs: [], body: "捕快。" },
        { id: "s-3", type: "rule", name: "三更不可出门", aliases: [], fields: {}, refs: [], body: "" },
      ],
      sourceHash: "bible",
    }),
    getOutline: vi.fn().mockResolvedValue({
      volumes: [{ title: "卷一 · 出鞘", summary: "少年下山。", chapters: [
        { title: "雨夜", summary: "正文开头的一场雨。" },
        { title: "弃徒", summary: "" },
      ] }],
    }),
    getMemos: vi.fn().mockResolvedValue({
      items: [{ id: "m1", title: "灵感", content: "正文开头再压一压节奏。", updatedAt: "" }],
      sourceHash: "memo",
    }),
    listMaterials: vi.fn().mockResolvedValue([
      { id: "mat-1", title: "雪夜行路参考", path: "04-资料/雪夜.md", tags: ["氛围"], contentHash: "h", updatedAt: "" },
    ]),
    listSummaries: vi.fn().mockResolvedValue([{ item: { id: "sum-1" }, stale: false, currentSourceHashes: {}, candidates: [] }]),
    listForeshadows: vi.fn().mockResolvedValue([{
      entry: { id: "f1", type: "物件", plantedChapterId: "c-1", plantedExcerpt: "玉佩发烫", entityRefs: [],
        expectedVolume: "卷二", expectedChapterStart: null, expectedChapterEnd: null, importance: "高",
        status: "未回收", resolvedChapterId: null, notes: "正文里要回收的身世线索" }, plantedParagraph: 2, due: true,
    }]),
    getMemory: vi.fn().mockResolvedValue({ pending: [{}], confirmed: [{}, {}] }),
    listBookAnalyses: vi.fn().mockResolvedValue([
      { id: "ba-1", title: "《雪中》拆书", filename: "雪中.txt", charCount: 100, chapterCount: 8,
        chapterTitles: [], excerpt: "开篇雪景", textHash: "t", report: null, model: "m", totalTokens: 0,
        estimatedCostCny: 0, createdAt: "", updatedAt: "" },
    ]),
    getStyleProfile: vi.fn().mockResolvedValue({
      document: { samples: { a: 1, b: 2 }, banned: { x: 1 }, imitations: { i: 1 }, targets: {}, updatedAt: "" },
      parameters: {}, readiness: {}, corpusWords: 0, corpusChapters: 0,
    }),
    listPrompts: vi.fn().mockResolvedValue([
      { id: "p1", title: "续写", category: "续写", content: "", updatedAt: "" },
    ]),
    listKnowledgeCards: vi.fn().mockResolvedValue([]),
    search: vi.fn().mockResolvedValue([chapterHit]),
    ...overrides,
  } as unknown as WorkbenchApi;
}

beforeEach(() => localStorage.clear());

function handlers() {
  return {
    onOpenBible: vi.fn(), onOpenOutline: vi.fn(), onOpenMemo: vi.fn(), onOpenTool: vi.fn(),
    onOpenRail: vi.fn(), onOpenSearchResult: vi.fn(), onOpenModule: vi.fn(), onClose: vi.fn(),
  };
}

it("test_资料树_八个分组带计数条目与快捷新建", async () => {
  const api = fakeApi();
  const h = handlers();
  render(<LibraryTreePanel projectId="p1" api={api} active {...h} />);
  expect(screen.getByRole("region", { name: "资料对象树" })).toBeInTheDocument();

  const settings = await screen.findByRole("region", { name: "设定" });
  expect(within(settings).getByText("2")).toBeInTheDocument();
  expect(within(settings).getByText("雾都")).toBeInTheDocument();
  expect(within(settings).getByText("世界观")).toBeInTheDocument();
  expect(within(settings).getByText("三更不可出门")).toBeInTheDocument();

  const records = screen.getByRole("region", { name: "记录" });
  expect(within(records).getByText("1 条")).toBeInTheDocument();
  expect(within(records).getByText("1 条 · 待回收 1")).toBeInTheDocument();
  expect(within(records).getByText("2 条 · 待确认 1")).toBeInTheDocument();

  const assets = screen.getByRole("region", { name: "资产" });
  expect(within(assets).getByText("样本 2 · 禁用词 1 · 仿写 1")).toBeInTheDocument();
  expect(within(assets).getByText("1 条")).toBeInTheDocument();
  expect(within(assets).getByText("0 条")).toBeInTheDocument();

  const materials = screen.getByRole("region", { name: "资料" });
  expect(within(materials).getByText("雪夜行路参考")).toBeInTheDocument();
  expect(within(materials).getByText("拆书 · 8 章")).toBeInTheDocument();

  // 条目跳转与快捷新建
  await userEvent.click(within(settings).getByRole("button", { name: /雾都/ }));
  expect(h.onOpenBible).toHaveBeenCalledWith("worldview");
  await userEvent.click(within(screen.getByRole("region", { name: "角色" })).getByRole("button", { name: /沈砚/ }));
  expect(h.onOpenBible).toHaveBeenCalledWith("characters");
  await userEvent.click(within(screen.getByRole("region", { name: "备忘录" })).getByRole("button", { name: "新建备忘录" }));
  expect(h.onOpenMemo).toHaveBeenCalledTimes(1);
  await userEvent.click(within(records).getByRole("button", { name: /伏笔/ }));
  expect(h.onOpenTool).toHaveBeenCalledWith("foreshadows");
  await userEvent.click(within(materials).getByRole("button", { name: /《雪中》拆书/ }));
  expect(h.onOpenModule).toHaveBeenCalledWith("analysis");
  await userEvent.click(within(screen.getByRole("region", { name: "资产" })).getByRole("button", { name: /风格档案/ }));
  expect(h.onOpenTool).toHaveBeenCalledWith("style");

  // 折叠/展开分组
  await userEvent.click(within(settings).getByRole("button", { name: "折叠设定" }));
  expect(within(settings).queryByText("雾都")).not.toBeInTheDocument();
  expect(within(settings).getByRole("button", { name: "展开设定" })).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(within(settings).getByRole("button", { name: "展开设定" }));
  expect(within(settings).getByText("雾都")).toBeInTheDocument();
});

it("test_资料树_未接入模块时拆书与提示词入口禁用", async () => {
  const api = fakeApi();
  const { onOpenModule: _drop, ...rest } = handlers();
  render(<LibraryTreePanel projectId="p1" api={api} active {...rest} />);
  const materials = await screen.findByRole("region", { name: "资料" });
  expect(within(materials).getByRole("button", { name: /《雪中》拆书/ })).toBeDisabled();
  expect(within(screen.getByRole("region", { name: "资产" })).getByRole("button", { name: /提示词模板/ })).toBeDisabled();
});

it("test_资料树_统一检索合并全文与本地并标明来源类型", async () => {
  const api = fakeApi();
  const h = handlers();
  render(<LibraryTreePanel projectId="p1" api={api} active {...h} />);
  await screen.findByRole("region", { name: "设定" });

  await userEvent.type(screen.getByLabelText("统一检索关键词"), "正文");
  await userEvent.click(screen.getByRole("button", { name: "检索" }));
  await waitFor(() => expect(api.search).toHaveBeenCalledWith("p1", "正文"));

  const results = await screen.findByRole("region", { name: "统一检索结果" });
  const summary = within(results).getByRole("status");
  await waitFor(() => expect(summary).toHaveTextContent(
    "共 4 条：全文检索 1 条（章节/素材/设定/摘要/记忆）· 本地对象 3 条（大纲/备忘录/伏笔/拆书等）。",
  ));
  // 服务端命中带来源徽标
  const chapterRow = within(results).getByRole("button", { name: /章节.*雨夜/ });
  expect(within(chapterRow).getByText("章节")).toBeInTheDocument();
  expect(within(chapterRow).getByText("卷一 · 雨夜的正文开头压得很低。")).toBeInTheDocument();
  // 本地命中覆盖大纲/备忘录/伏笔并各自标明类型
  expect(within(results).getByRole("button", { name: /备忘录.*灵感/ })).toBeInTheDocument();
  expect(within(results).getByRole("button", { name: /大纲.*卷一 · 出鞘 · 雨夜/ })).toBeInTheDocument();
  expect(within(results).getByRole("button", { name: /伏笔.*玉佩发烫/ })).toBeInTheDocument();
  // 检索状态下树暂时收起
  expect(screen.queryByRole("region", { name: "设定" })).not.toBeInTheDocument();

  await userEvent.click(chapterRow);
  expect(h.onOpenSearchResult).toHaveBeenCalledWith(chapterHit, "正文");
  await userEvent.click(within(results).getByRole("button", { name: /备忘录.*灵感/ }));
  expect(h.onOpenMemo).toHaveBeenCalledTimes(1);

  await userEvent.click(within(results).getByRole("button", { name: "清除检索，返回资料树" }));
  expect(screen.getByRole("region", { name: "设定" })).toBeInTheDocument();
  expect(screen.getByLabelText("统一检索关键词")).toHaveValue("");
});

it("test_资料树_全文检索不可用时保留本地匹配并说明", async () => {
  const base = fakeApi();
  const api = { ...base } as Record<string, unknown>;
  delete api.search;
  const h = handlers();
  render(<LibraryTreePanel projectId="p1" api={api as unknown as WorkbenchApi} active {...h} />);
  await screen.findByRole("region", { name: "设定" });
  await userEvent.type(screen.getByLabelText("统一检索关键词"), "玉佩");
  await userEvent.click(screen.getByRole("button", { name: "检索" }));
  const results = await screen.findByRole("region", { name: "统一检索结果" });
  expect(within(results).getByRole("status")).toHaveTextContent("全文检索不可用。 本地对象匹配 1 条。");
  expect(within(results).getByRole("button", { name: /伏笔.*玉佩发烫/ })).toBeInTheDocument();
});

it("test_资料树_部分接口失败仍显示其余对象_隐藏时不加载", async () => {
  const api = fakeApi({ getBible: vi.fn().mockRejectedValue(new Error("boom")) });
  const h = handlers();
  const view = render(<LibraryTreePanel projectId="p1" api={api} active={false} {...h} />);
  expect(api.getBible).not.toHaveBeenCalled();

  view.rerender(<LibraryTreePanel projectId="p1" api={api} active {...h} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("部分资料读取失败");
  expect(await screen.findByRole("region", { name: "备忘录" })).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "设定" })).getByText("暂无内容，点右上角「+」开始。")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "刷新资料树" }));
  await waitFor(() => expect(api.getBible).toHaveBeenCalledTimes(2));
});

it("test_资料树_拖拽与方向键固定分组顺序_重挂载后保留并可恢复默认", async () => {
  const api = fakeApi();
  const h = handlers();
  const view = render(<LibraryTreePanel projectId="p1" api={api} active {...h} />);
  await screen.findByRole("region", { name: "设定" });
  const order = () => Array.from(document.querySelectorAll(".library-group"))
    .map((el) => el.getAttribute("aria-label"));
  expect(order()).toEqual(["设定", "角色", "词条", "大纲", "备忘录", "记录", "资料", "资产"]);

  // 拖拽：把「资产」拖到「设定」上 → 排到最前
  const assets = screen.getByRole("region", { name: "资产" });
  const settings = screen.getByRole("region", { name: "设定" });
  const assetHandle = within(assets).getByRole("button", { name: /拖拽固定资产/ });
  expect(assetHandle).toHaveAttribute("draggable", "true");
  fireEvent.dragStart(assetHandle);
  fireEvent.dragOver(settings);
  fireEvent.drop(settings);
  expect(order()[0]).toBe("资产");
  expect(screen.getByRole("status")).toHaveTextContent("已固定分组顺序：「资产」移到「设定」的位置。");
  expect(JSON.parse(localStorage.getItem("shimo.library.groupOrder") ?? "[]")[0]).toBe("assets");

  // 键盘替代：聚焦「记录」手柄按 ↑ 上移一位（越过「备忘录」）
  const recordsHandle = within(screen.getByRole("region", { name: "记录" }))
    .getByRole("button", { name: /拖拽固定记录/ });
  fireEvent.keyDown(recordsHandle, { key: "ArrowUp" });
  expect(order()).toEqual(["资产", "设定", "角色", "词条", "大纲", "记录", "备忘录", "资料"]);
  expect(screen.getByRole("status")).toHaveTextContent("「记录」移到第 6 位");
  // 已在最前的分组继续按 ↑ 不变
  fireEvent.keyDown(assetHandle, { key: "ArrowUp" });
  expect(order()[0]).toBe("资产");

  // 重挂载后保留固定顺序
  view.unmount();
  render(<LibraryTreePanel projectId="p1" api={api} active {...h} />);
  await screen.findByRole("region", { name: "设定" });
  expect(order()).toEqual(["资产", "设定", "角色", "词条", "大纲", "记录", "备忘录", "资料"]);

  // 恢复默认顺序并清掉本地记录
  await userEvent.click(screen.getByRole("button", { name: "恢复默认顺序" }));
  expect(order()).toEqual(["设定", "角色", "词条", "大纲", "备忘录", "记录", "资料", "资产"]);
  expect(screen.getByRole("status")).toHaveTextContent("已恢复默认分组顺序。");
  expect(localStorage.getItem("shimo.library.groupOrder")).toBe("");
  expect(screen.queryByRole("button", { name: "恢复默认顺序" })).not.toBeInTheDocument();
});
