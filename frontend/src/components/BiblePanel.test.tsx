import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  BibleDocumentResponse,
  ColdStartScanResult,
  DerivativeInfo,
  HealthReport,
  Project,
  SettingEntry,
} from "../types";
import { BiblePanel } from "./BiblePanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };

const entry: SettingEntry = {
  id: "s-abc123",
  type: "worldview",
  name: "雾都",
  aliases: ["雾港"],
  fields: {},
  refs: [],
  body: "浓雾笼罩的港口。",
};

const bible: BibleDocumentResponse = { entries: [entry], sourceHash: "hash-1" };
const freshDerivatives: DerivativeInfo[] = [
  { path: "01-设定/01-世界观.md", kind: "worldview", sourceHash: "hash-1", stale: false },
];
const staleDerivatives: DerivativeInfo[] = [
  { path: "01-设定/01-世界观.md", kind: "worldview", sourceHash: "old", stale: true },
];
const healthy: HealthReport = { issues: [] };

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getBible: vi.fn().mockResolvedValue(bible),
    getDerivatives: vi.fn().mockResolvedValue(freshDerivatives),
    getHealth: vi.fn().mockResolvedValue(healthy),
    createBibleEntry: vi.fn().mockResolvedValue(bible),
    updateBibleEntry: vi.fn().mockResolvedValue(bible),
    deleteBibleEntry: vi.fn().mockResolvedValue({ entries: [], sourceHash: "hash-2" }),
    regenerateDerivatives: vi.fn().mockResolvedValue(freshDerivatives),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi) {
  render(<BiblePanel open project={project} api={api} onClose={() => {}} />);
}

it("test_打开设定面板_加载并展示条目", async () => {
  mount(fakeApi());
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  expect(screen.getByRole("heading", { name: "世界观" })).toBeInTheDocument();
  expect(screen.getByText("浓雾笼罩的港口。")).toBeInTheDocument();
});

it("test_新增条目_调用createBibleEntry并刷新", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());

  await userEvent.clear(screen.getByLabelText("条目名称"));
  await userEvent.type(screen.getByLabelText("条目名称"), "林岚");
  await userEvent.click(screen.getByRole("button", { name: "新增条目" }));

  await waitFor(() =>
    expect(api.createBibleEntry).toHaveBeenCalledWith("project-1", expect.objectContaining({ name: "林岚" })),
  );
});

it("test_编辑设定_保存后可撤销回修改前内容", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "编辑" }));
  const nameInput = screen.getByLabelText("编辑条目名称");
  await userEvent.clear(nameInput);
  await userEvent.type(nameInput, "雾都新城");
  const aliasesInput = screen.getByLabelText("编辑条目别名");
  await userEvent.clear(aliasesInput);
  await userEvent.type(aliasesInput, "雾港、旧港");
  const bodyInput = screen.getByLabelText("编辑条目描述");
  await userEvent.clear(bodyInput);
  await userEvent.type(bodyInput, "港口扩建。");
  await userEvent.click(screen.getByRole("button", { name: "保存修改" }));

  await waitFor(() => expect(api.updateBibleEntry).toHaveBeenCalledWith("project-1", "s-abc123", {
    type: "worldview", name: "雾都新城", aliases: ["雾港", "旧港"], body: "港口扩建。",
  }));
  const toast = await screen.findByRole("status");
  expect(toast).toHaveTextContent("已修改设定「雾都新城」");
  await userEvent.click(within(toast).getByRole("button", { name: "撤销" }));

  await waitFor(() => expect(api.updateBibleEntry).toHaveBeenLastCalledWith("project-1", "s-abc123", {
    type: "worldview", name: "雾都", aliases: ["雾港"], fields: {}, refs: [], body: "浓雾笼罩的港口。",
  }));
});

it("test_删除设定_短时撤销会用原字段重建条目", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "删除" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(api.deleteBibleEntry).toHaveBeenCalledWith("project-1", "s-abc123", "确认删除"));

  const toast = await screen.findByRole("status");
  expect(toast).toHaveTextContent("已删除设定「雾都」");
  await userEvent.click(within(toast).getByRole("button", { name: "撤销" }));
  await waitFor(() => expect(api.createBibleEntry).toHaveBeenCalledWith("project-1", {
    type: "worldview", name: "雾都", aliases: ["雾港"], fields: {}, refs: [], body: "浓雾笼罩的港口。",
  }));
});

it("test_派生物过期_显示重新生成按钮并调用重建", async () => {
  const api = fakeApi({ getDerivatives: vi.fn().mockResolvedValue(staleDerivatives) });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  const button = await screen.findByRole("button", { name: "重新生成派生物" });
  await userEvent.click(button);
  await waitFor(() => expect(api.regenerateDerivatives).toHaveBeenCalledWith("project-1"));
});

it("test_体检发现章节路径不一致_提供修复入口并刷新", async () => {
  const healthWithPath: HealthReport = {
    issues: [{
      severity: "warning",
      code: "CHAPTER_PATH_MISMATCH",
      message: "章节《雾都》的文件位置与分卷/序号不一致，可运行路径修复。",
      entryId: "c-1",
    }],
  };
  const getHealth = vi.fn()
    .mockResolvedValueOnce(healthWithPath)
    .mockResolvedValueOnce(healthy);
  const repairChapterPaths = vi.fn().mockResolvedValue({ repaired: 1, chapterIds: ["c-1"] });
  const api = fakeApi({ getHealth, repairChapterPaths });
  mount(api);
  await waitFor(() => expect(screen.getByText(/文件位置与分卷\/序号不一致/)).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "修复章节路径" }));
  await waitFor(() => expect(repairChapterPaths).toHaveBeenCalledWith("project-1"));
  expect(await screen.findByText("已修复 1 个章节路径。")).toBeInTheDocument();
  await waitFor(() => expect(getHealth).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("button", { name: "修复章节路径" })).not.toBeInTheDocument();
});

const graphBible: BibleDocumentResponse = {
  sourceHash: "hash-graph",
  entries: [
    {
      id: "ch-1", type: "character", name: "林朔", aliases: ["阿朔"], fields: {}, refs: [], body: "剑客",
    },
    {
      id: "ch-2", type: "character", name: "顾雪", aliases: [], fields: {}, refs: [], body: "药师",
    },
    {
      id: "rel-1", type: "relationship", name: "师徒", aliases: [], fields: {},
      refs: ["ch-1", "ch-2"], body: "雪夜收徒",
    },
    {
      id: "rel-2", type: "relationship", name: "旧怨", aliases: [], fields: {},
      refs: [], body: "与无名氏结仇",
    },
  ],
};

it("test_人物关系图谱_解析关系边并快速添加关系", async () => {
  const api = fakeApi({ getBible: vi.fn().mockResolvedValue(graphBible) });
  mount(api);
  await userEvent.click(await screen.findByRole("tab", { name: "关系图谱" }));
  const graph = await screen.findByRole("region", { name: "人物关系图谱" });
  expect(within(graph).getByText("林朔 — 师徒 → 顾雪")).toBeInTheDocument();
  expect(within(graph).getByText(/与无名氏结仇/)).toBeInTheDocument();
  expect(within(graph).getByText("2 位人物 · 1 条关系")).toBeInTheDocument();

  const source = within(graph).getByLabelText("关系人物 A");
  const target = within(graph).getByLabelText("关系人物 B");
  await userEvent.selectOptions(source, "ch-1");
  await userEvent.selectOptions(target, "ch-1");
  await userEvent.type(within(graph).getByLabelText("关系名称"), "盟友");
  await userEvent.click(within(graph).getByRole("button", { name: "添加关系" }));
  expect(within(graph).getByRole("alert")).toHaveTextContent("关系需要连接两位不同的人物。");
  expect(api.createBibleEntry).not.toHaveBeenCalled();

  await userEvent.selectOptions(target, "ch-2");
  await userEvent.type(within(graph).getByLabelText("关系说明"), "并肩作战");
  await userEvent.click(within(graph).getByRole("button", { name: "添加关系" }));
  await waitFor(() => expect(api.createBibleEntry).toHaveBeenCalledWith("project-1", {
    type: "relationship", name: "盟友", body: "并肩作战", refs: ["ch-1", "ch-2"],
  }));
});

const mixedBible: BibleDocumentResponse = {
  sourceHash: "hash-mixed",
  entries: [
    entry,
    {
      id: "ch-1", type: "character", name: "林澈", aliases: ["阿澈"],
      fields: { 角色: "主角", 状态: "活跃" },
      refs: [],
      body: "### 核心\n\n| 项 | 内容 |\n|---|---|\n| 定位 | 落难少主 |\n\n- 记仇，**嘴硬心软**\n- 随身携带断剑\n\n#### 成长线\n\n从落难少主到一方枭雄，前期隐忍、中期反扑、后期立规矩。\n\n- 不信任任何人，只信证据\n- 对旧部极为护短\n\n> 待补：中后期成长弧线",
    },
  ],
};

it("test_分类标签_可按类型切换并查看全部", async () => {
  const api = fakeApi({ getBible: vi.fn().mockResolvedValue(mixedBible) });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  const tabs = screen.getByRole("tablist", { name: "设定分类" });

  await userEvent.click(within(tabs).getByRole("tab", { name: /人物/ }));
  expect(screen.queryByText("雾都")).not.toBeInTheDocument();
  expect(screen.getByText("林澈")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "人物（角色库）" })).toBeInTheDocument();

  await userEvent.click(within(tabs).getByRole("tab", { name: /全部/ }));
  expect(screen.getByText("雾都")).toBeInTheDocument();
  expect(screen.getByText("林澈")).toBeInTheDocument();
});

it("test_搜索设定_按名称别名和设定内容过滤", async () => {
  const api = fakeApi({ getBible: vi.fn().mockResolvedValue(mixedBible) });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  const search = screen.getByLabelText("搜索设定");

  await userEvent.type(search, "断剑");
  expect(screen.getByText("林澈")).toBeInTheDocument();
  expect(screen.queryByText("雾都")).not.toBeInTheDocument();
  expect(screen.getByText(/找到 1 条匹配设定/)).toBeInTheDocument();

  await userEvent.clear(search);
  await userEvent.type(search, "阿澈");
  expect(screen.getByText("林澈")).toBeInTheDocument();
  expect(screen.queryByText("雾都")).not.toBeInTheDocument();

  await userEvent.clear(search);
  await userEvent.type(search, "不存在的关键词");
  expect(screen.getByText(/没有找到匹配/)).toBeInTheDocument();
});

it("test_长设定条目_字段结构化展示且正文折叠可展开", async () => {
  const api = fakeApi({ getBible: vi.fn().mockResolvedValue(mixedBible) });
  mount(api);
  await waitFor(() => expect(screen.getByText("林澈")).toBeInTheDocument());

  // 结构化的字段以键值形式展示。
  expect(screen.getByText("角色")).toBeInTheDocument();
  expect(screen.getByText("主角")).toBeInTheDocument();
  expect(screen.getByText("活跃")).toBeInTheDocument();

  // 长正文默认折叠为摘要，不把原始 markdown 直接堆在卡片里。
  expect(screen.queryByText("记仇，嘴硬心软")).not.toBeInTheDocument();
  const card = screen.getByText("林澈").closest("li") as HTMLElement;
  const expand = within(card).getByRole("button", { name: "展开全文" });
  await userEvent.click(expand);
  expect(screen.getByText("核心")).toBeInTheDocument();
  expect(screen.getByText("定位")).toBeInTheDocument();
  expect(screen.getByText("记仇，嘴硬心软")).toBeInTheDocument();
  expect(screen.getByText("待补：中后期成长弧线")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "收起" })).toBeInTheDocument();
});

it("test_人物较多时关系图谱改用网格排布避免节点重叠", async () => {
  const manyCharacters: BibleDocumentResponse = {
    sourceHash: "hash-many",
    entries: Array.from({ length: 12 }, (_, index) => ({
      id: `ch-${index}`, type: "character" as const, name: `角色${index}`,
      aliases: [], fields: {}, refs: [], body: "",
    })),
  };
  const api = fakeApi({ getBible: vi.fn().mockResolvedValue(manyCharacters) });
  mount(api);
  await userEvent.click(await screen.findByRole("tab", { name: "关系图谱" }));
  const svg = await screen.findByRole("img", { name: "人物关系图" });
  const [, , width, height] = (svg.getAttribute("viewBox") ?? "0 0 0 0").split(" ").map(Number);
  expect(width).toBeGreaterThan(360);
  expect(height).toBeGreaterThanOrEqual(228);
  expect(screen.getByRole("button", { name: "人物节点 角色11" })).toBeInTheDocument();
});

const scanResult: ColdStartScanResult = {
  candidates: [
    { key: "n-1", name: "林澈", category: "character", type: "character", count: 6, samples: ["林澈走出青云宗"] },
    { key: "n-2", name: "青云宗", category: "faction", type: "worldview", count: 2, samples: ["走出青云宗"] },
  ],
  chaptersScanned: 3,
  wordsScanned: 1200,
  ignoredCount: 1,
};

it("test_冷启动_扫描展示候选并可选择采纳", async () => {
  const api = fakeApi({
    scanColdStart: vi.fn().mockResolvedValue(scanResult),
    applyColdStart: vi.fn().mockResolvedValue({
      bible, adopted: ["林澈", "青云宗"], ignored: [], skipped: [],
    }),
  });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "从正文扫描设定（冷启动）" }));
  await userEvent.click(screen.getByRole("button", { name: "扫描已保存章节" }));

  await waitFor(() => expect(screen.getByText("林澈")).toBeInTheDocument());
  expect(screen.getByText(/扫描 3 章/)).toBeInTheDocument();
  expect(screen.getByText("人名")).toBeInTheDocument();
  expect(screen.getByText("势力")).toBeInTheDocument();

  // Default: all candidates selected; unselect one then adopt the rest.
  await userEvent.click(screen.getByLabelText("选择候选 青云宗"));
  await userEvent.click(screen.getByRole("button", { name: /采纳勾选/ }));
  await waitFor(() => expect(api.applyColdStart).toHaveBeenCalledWith(
    "project-1",
    expect.objectContaining({ adopt: [expect.objectContaining({ name: "林澈" })] }),
  ));
});

it("test_冷启动_忽略候选走ignore分支", async () => {
  const api = fakeApi({
    scanColdStart: vi.fn().mockResolvedValue(scanResult),
    applyColdStart: vi.fn().mockResolvedValue({
      bible, adopted: [], ignored: ["林澈", "青云宗"], skipped: [],
    }),
  });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  await userEvent.click(screen.getByRole("button", { name: "从正文扫描设定（冷启动）" }));
  await userEvent.click(screen.getByRole("button", { name: "扫描已保存章节" }));
  await waitFor(() => expect(screen.getByText("林澈")).toBeInTheDocument());
  await userEvent.click(screen.getByRole("button", { name: /忽略勾选/ }));
  await waitFor(() => expect(api.applyColdStart).toHaveBeenCalledWith(
    "project-1", { adopt: [], ignore: ["林澈", "青云宗"] },
  ));
});
