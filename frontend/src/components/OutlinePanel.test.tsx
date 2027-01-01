import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  ChapterCard,
  ChapterMetadata,
  OutlineDocument,
  Project,
} from "../types";
import { OutlinePanel, parseRefs } from "./OutlinePanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };

const outline: OutlineDocument = {
  volumes: [
    {
      title: "卷一 | 雾都初起",
      summary: "林岚来到雾都。",
      chapters: [{ title: "第01章 | 雾中来客", summary: "抵达雾都。" }],
    },
  ],
};

const chapters: ChapterMetadata[] = [
  {
    id: "c-1", title: "雾中来客", volume: "卷一", order: 1,
    wordCount: 0, status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
  },
];

const card: ChapterCard = {
  chapterId: "c-1", goal: "引出主线", pov: "林岚", characters: [], location: [],
  dateInStory: "", foreshadowIds: [], emotion: "", conflict: "", status: "规划中",
  updatedAt: null, summary: "",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getOutline: vi.fn().mockResolvedValue(outline),
    listCards: vi.fn().mockResolvedValue([]),
    updateOutline: vi.fn().mockResolvedValue(outline),
    upsertCard: vi.fn().mockResolvedValue(card),
    deleteCard: vi.fn().mockResolvedValue([]),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi) {
  render(<OutlinePanel open project={project} api={api} chapters={chapters} onClose={() => {}} />);
}

it("test_打开大纲面板_加载并展示卷与章节", async () => {
  mount(fakeApi());
  await waitFor(() => expect(screen.getByDisplayValue("卷一 | 雾都初起")).toBeInTheDocument());
  expect(screen.getByDisplayValue("第01章 | 雾中来客")).toBeInTheDocument();
});

it("test_保存大纲_调用updateOutline", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByDisplayValue("卷一 | 雾都初起")).toBeInTheDocument());
  await userEvent.click(screen.getByRole("button", { name: "保存大纲" }));
  await waitFor(() =>
    expect(api.updateOutline).toHaveBeenCalledWith("project-1", expect.objectContaining({ volumes: expect.any(Array) })),
  );
});

it("test_章卡tab_选择章节后编辑并保存", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByDisplayValue("卷一 | 雾都初起")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("tab", { name: "章卡" }));
  await userEvent.selectOptions(screen.getByLabelText("选择章节"), "c-1");
  await userEvent.type(screen.getByLabelText("本章目标"), "引出主线");
  await userEvent.click(screen.getByRole("button", { name: "保存章卡" }));

  await waitFor(() =>
    expect(api.upsertCard).toHaveBeenCalledWith("project-1", "c-1", expect.objectContaining({ goal: "引出主线" })),
  );
});

it("test_大纲与章卡_只保留已生成的大纲与章卡编辑", async () => {
  mount(fakeApi());
  await waitFor(() => expect(screen.getByDisplayValue("卷一 | 雾都初起")).toBeInTheDocument());
  expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["大纲", "章卡"]);
  expect(screen.queryByRole("tab", { name: "细纲" })).not.toBeInTheDocument();
  expect(screen.queryByRole("tab", { name: "AI 生成大纲" })).not.toBeInTheDocument();
  expect(screen.getByText(/展示已成稿的大纲与章卡/)).toBeInTheDocument();
});

it("test_parseRefs_解析逗号与空白分隔引用", () => {
  expect(parseRefs("s-001, s-002，s-003 s-004")).toEqual(["s-001", "s-002", "s-003", "s-004"]);
  expect(parseRefs("  ")).toEqual([]);
});
