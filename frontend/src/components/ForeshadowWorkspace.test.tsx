import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ForeshadowView, Project } from "../types";
import { ForeshadowWorkspace } from "./ForeshadowWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const foreshadow: ForeshadowView = {
  entry: {
    id: "f-1", type: "物品", plantedChapterId: "c-1", plantedExcerpt: "玉佩发烫", entityRefs: [],
    expectedVolume: "卷一", expectedChapterStart: 7, expectedChapterEnd: 7, importance: "中",
    status: "未回收", resolvedChapterId: null, notes: "第三章再提",
  },
  plantedParagraph: 2,
  due: true,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listForeshadows: vi.fn().mockResolvedValue([foreshadow]),
    createForeshadow: vi.fn().mockResolvedValue(foreshadow),
    resolveForeshadow: vi.fn().mockResolvedValue({ ...foreshadow, entry: { ...foreshadow.entry, status: "已回收" } }),
    deleteForeshadow: vi.fn().mockResolvedValue([]),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, current: ChapterMetadata | null = chapter, readOnly = false) {
  render(<ForeshadowWorkspace project={project} api={api} chapter={current} readOnly={readOnly} />);
}

it("test_伏笔列表_展示埋点定位与待回收标记", async () => {
  const api = fakeApi();
  mount(api);

  await waitFor(() => expect(api.listForeshadows).toHaveBeenCalledWith("project-1", "c-1"));
  expect(screen.getByText("物品 · 玉佩发烫")).toBeInTheDocument();
  expect(screen.getByText(/未回收/)).toHaveTextContent("待回收");
  expect(screen.getByText(/埋点：c-1 \/ 段落 2/)).toBeInTheDocument();
  expect(screen.getByText("第三章再提")).toBeInTheDocument();
});

it("test_登记伏笔_调用创建接口并清空表单", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.listForeshadows).toHaveBeenCalledTimes(1));

  await userEvent.selectOptions(screen.getByLabelText("伏笔类型"), "人物");
  await userEvent.type(screen.getByLabelText("预计回收章"), "7");
  await userEvent.type(screen.getByLabelText("埋点摘录"), "玉佩发烫");
  await userEvent.type(screen.getByLabelText("伏笔备注"), "回收时再提");
  await userEvent.click(screen.getByRole("button", { name: "登记伏笔" }));

  await waitFor(() => expect(api.createForeshadow).toHaveBeenCalledWith("project-1", {
    type: "人物", plantedChapterId: "c-1", plantedExcerpt: "玉佩发烫",
    expectedVolume: "卷一", expectedChapterStart: 7, expectedChapterEnd: 7,
    importance: "中", notes: "回收时再提",
  }));
  await waitFor(() => expect(screen.getByLabelText("埋点摘录")).toHaveValue(""));
  expect(screen.getByLabelText("预计回收章")).toHaveValue(null);
  expect(screen.getByLabelText("伏笔备注")).toHaveValue("");
});

it("test_登记伏笔缺少摘录_提示错误且不调用接口", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.listForeshadows).toHaveBeenCalled());

  await userEvent.click(screen.getByRole("button", { name: "登记伏笔" }));

  expect(screen.getByRole("alert")).toHaveTextContent("请选择章节并填写原文埋点摘录。");
  expect(api.createForeshadow).not.toHaveBeenCalled();
});

it("test_回收伏笔_二次确认后以当前章回收", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "回收" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "回收" }));
  expect(api.resolveForeshadow).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "确认回收到本章" }));

  await waitFor(() => expect(api.resolveForeshadow).toHaveBeenCalledWith("project-1", "f-1", "c-1"));
  await waitFor(() => expect(api.listForeshadows).toHaveBeenCalledTimes(2));
});

it("test_伏笔时间线_按埋点章节排序展示预计回收与已回收状态", async () => {
  const chapter2: ChapterMetadata = { ...chapter, id: "c-2", title: "旧账", order: 2 };
  const chapter3: ChapterMetadata = { ...chapter, id: "c-3", title: "对质", order: 3 };
  const resolvedItem: ForeshadowView = {
    entry: {
      id: "f-2", type: "线索", plantedChapterId: "c-2", plantedExcerpt: "账本缺页", entityRefs: [],
      expectedVolume: "", expectedChapterStart: null, expectedChapterEnd: null, importance: "高",
      status: "已回收", resolvedChapterId: "c-3", notes: "",
    },
    plantedParagraph: 1,
    due: false,
  };
  const api = fakeApi({
    listChapters: vi.fn().mockResolvedValue([chapter, chapter2, chapter3]),
    listForeshadows: vi.fn().mockResolvedValue([resolvedItem, foreshadow]),
  });
  mount(api, chapter2);

  const timeline = await screen.findByRole("region", { name: "伏笔时间线" });
  await waitFor(() => expect(within(timeline).getAllByRole("listitem")).toHaveLength(2));
  await waitFor(() => {
    const items = within(timeline).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("埋点 · 第1章 雨夜");
  });
  const items = within(timeline).getAllByRole("listitem");
  expect(items[0]).toHaveTextContent("预计回收 · 第7章（卷一）");
  expect(items[0]).toHaveTextContent("待回收");
  expect(items[0]).toHaveTextContent("物品：玉佩发烫");
  expect(items[1]).toHaveTextContent("埋点 · 第2章 旧账");
  expect(items[1]).toHaveTextContent("回收 · 第3章 对质");
  expect(items[1]).toHaveTextContent("已回收");
  expect(items[1]).toHaveTextContent("线索：账本缺页");
});

it("test_删除伏笔_可取消且确认后才调用接口", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "删除" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "删除" }));
  await userEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(screen.queryByRole("button", { name: "确认删除" })).not.toBeInTheDocument();
  expect(api.deleteForeshadow).not.toHaveBeenCalled();

  await userEvent.click(screen.getByRole("button", { name: "删除" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(api.deleteForeshadow).toHaveBeenCalledWith("project-1", "f-1"));
});

it("test_删除伏笔_短时撤销按原字段重建台账行", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "删除" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "删除" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(api.deleteForeshadow).toHaveBeenCalledWith("project-1", "f-1"));

  const toast = await screen.findByRole("status");
  expect(toast).toHaveTextContent("已删除伏笔「玉佩发烫」");
  await userEvent.click(within(toast).getByRole("button", { name: "撤销" }));

  await waitFor(() => expect(api.createForeshadow).toHaveBeenCalledWith("project-1", {
    type: "物品", plantedChapterId: "c-1", plantedExcerpt: "玉佩发烫", entityRefs: [],
    expectedVolume: "卷一", expectedChapterStart: 7, expectedChapterEnd: 7,
    importance: "中", notes: "第三章再提",
  }));
});

it("test_只读项目_禁用登记回收与删除", async () => {
  mount(fakeApi(), chapter, true);
  await waitFor(() => expect(screen.getByRole("button", { name: "回收" })).toBeInTheDocument());

  expect(screen.getByRole("button", { name: "登记伏笔" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "回收" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "删除" })).toBeDisabled();
});

it("test_回收失败_展示接口错误信息", async () => {
  const api = fakeApi({
    resolveForeshadow: vi.fn().mockRejectedValue(new ApiError("摘录不在当前章", "FORESHADOW_NOT_FOUND", 409)),
  });
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "回收" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "回收" }));
  await userEvent.click(screen.getByRole("button", { name: "确认回收到本章" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("摘录不在当前章"));
});
