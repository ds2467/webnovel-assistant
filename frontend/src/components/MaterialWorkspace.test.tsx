import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { MaterialRecord, MaterialView, Project, SearchResult } from "../types";
import { MaterialWorkspace } from "./MaterialWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const hash = "a".repeat(64);
const material: MaterialView = {
  id: "m-abc123abc123", title: "城市资料", path: "08-素材/files/m-abc123abc123.md",
  tags: [], contentHash: hash, updatedAt: "2026-01-01T00:00:00Z", body: "雾都档案", fileHash: hash,
};
const record: MaterialRecord = {
  id: material.id, title: material.title, path: material.path,
  tags: [], contentHash: hash, updatedAt: material.updatedAt,
};
const hit: SearchResult = {
  kind: "chapter", resourceId: "c-1", title: "雨夜", volume: "卷一",
  snippet: "林岚在雾都的雨里等了三刻，城门的灯一盏一盏灭下去。", score: 1, contentHash: hash,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listMaterials: vi.fn().mockResolvedValue([record]),
    getMaterial: vi.fn().mockResolvedValue(material),
    createMaterial: vi.fn().mockResolvedValue({ material, indexUpdated: true }),
    updateMaterial: vi.fn().mockResolvedValue({ material, indexUpdated: true }),
    deleteMaterial: vi.fn().mockResolvedValue({ indexUpdated: true }),
    search: vi.fn().mockResolvedValue([hit]),
    rebuildSearchIndex: vi.fn().mockResolvedValue({ documentCount: 12 }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, readOnly = false, extra: Partial<React.ComponentProps<typeof MaterialWorkspace>> = {}) {
  render(<MaterialWorkspace project={project} api={api} readOnly={readOnly} {...extra} />);
}

it("test_素材区默认折叠_展开后才出现录入表单", async () => {
  mount(fakeApi());
  await waitFor(() => expect(screen.getByRole("button", { name: /素材.*1 条/ })).toBeInTheDocument());

  expect(screen.queryByLabelText("素材标题")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /素材.*1 条/ }));
  expect(screen.getByLabelText("素材标题")).toBeInTheDocument();
});

it("test_检索_回车返回命中并标注来源", async () => {
  const api = fakeApi();
  mount(api);
  await userEvent.type(screen.getByLabelText("检索关键词"), "雾都{Enter}");

  await waitFor(() => expect(api.search).toHaveBeenCalledWith("project-1", "雾都"));
  expect(screen.getByText("雨夜")).toBeInTheDocument();
  expect(screen.getByText("章节 · 卷一")).toBeInTheDocument();
  expect(screen.getByText("雨夜").closest("li")).toHaveTextContent("林岚在雾都的雨里");
});

it("test_检索空结果_提示换更短的词", async () => {
  mount(fakeApi({ search: vi.fn().mockResolvedValue([]) }));
  await userEvent.type(screen.getByLabelText("检索关键词"), "不存在{Enter}");
  await waitFor(() => expect(screen.getByText("没有命中，换个更短的词试试。")).toBeInTheDocument());
});

it("test_素材创建_保存权威内容并提示索引待重建", async () => {
  const api = fakeApi({ createMaterial: vi.fn().mockResolvedValue({ material, indexUpdated: false }) });
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: /素材.*1 条/ })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "＋ 新建" }));
  await userEvent.type(screen.getByLabelText("素材标题"), "城市资料");
  await userEvent.type(screen.getByLabelText("素材正文"), "雾都档案");
  await userEvent.click(screen.getByRole("button", { name: "创建素材" }));

  await waitFor(() => expect(api.createMaterial).toHaveBeenCalledWith("project-1", {
    title: "城市资料", body: "雾都档案", tags: [],
  }));
  expect(screen.getByRole("alert")).toHaveTextContent("素材已保存；检索缓存待重建");
});

it("test_只读项目_禁用录入与重建索引", async () => {
  mount(fakeApi(), true);
  await waitFor(() => expect(screen.getByRole("button", { name: /素材.*1 条/ })).toBeInTheDocument());

  expect(screen.getByRole("button", { name: "重建索引" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "＋ 新建" })).toBeDisabled();
});

it("test_检索增强_按类型分卷角色筛选_高亮摘要并点击定位", async () => {
  const api = fakeApi({
    getBible: vi.fn().mockResolvedValue({ entries: [
      { id: "ch-1", type: "character", name: "林岚", aliases: [], fields: {}, refs: [], body: "" },
      { id: "s-1", type: "world", name: "雾都", aliases: [], fields: {}, refs: [], body: "" },
    ] }),
  });
  const onLocate = vi.fn();
  mount(api, false, {
    volumes: [{ name: "卷一", order: 1, chapterCount: 1, wordCount: 10 }],
    onLocate,
  });
  await waitFor(() => expect(screen.getByLabelText("筛选角色")).toHaveTextContent("林岚"));
  await userEvent.type(screen.getByLabelText("检索关键词"), "雾都");
  await userEvent.selectOptions(screen.getByLabelText("检索类型"), "chapter");
  await userEvent.selectOptions(screen.getByLabelText("筛选分卷"), "卷一");
  await userEvent.selectOptions(screen.getByLabelText("筛选角色"), "林岚");
  await userEvent.click(screen.getByRole("button", { name: "检索" }));

  await waitFor(() => expect(api.search).toHaveBeenCalledWith(
    "project-1", "雾都 林岚", "chapter", "卷一",
  ));
  const mark = screen.getByText("雾都", { selector: "mark" });
  expect(mark).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /雨夜/ }));
  expect(onLocate).toHaveBeenCalledWith(hit, "雾都 林岚");
});

it("test_检索增强_仅选角色也可发起检索并传递undefined筛选", async () => {
  const api = fakeApi({
    getBible: vi.fn().mockResolvedValue({ entries: [
      { id: "ch-1", type: "character", name: "林岚", aliases: [], fields: {}, refs: [], body: "" },
    ] }),
  });
  mount(api);
  await waitFor(() => expect(screen.getByLabelText("筛选角色")).toHaveTextContent("林岚"));
  await userEvent.selectOptions(screen.getByLabelText("筛选角色"), "林岚");
  await userEvent.click(screen.getByRole("button", { name: "检索" }));
  await waitFor(() => expect(api.search).toHaveBeenCalledWith("project-1", "林岚"));
});
