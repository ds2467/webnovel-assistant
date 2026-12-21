import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, EmergenceAdoptionRecord, EmergencePreview, EmergenceView, Project,
} from "../types";
import { EmergencePanel } from "./EmergencePanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapters: ChapterMetadata[] = [
  { id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z" },
];

const baseView: EmergenceView = {
  revision: 3,
  characters: [{
    entryId: "char-1", name: "黄金陆沉", role: "主角",
    want: "拿回船", plan: "夜探码头", secret: "他欠了孙老头一条命",
  }],
  ledger: [{
    entryId: "led-1", subject: "孙老头", counterparty: "黄金陆沉", kind: "favor",
    description: "旧日救命之恩", amount: "", chapter: 1, status: "已记",
  }],
  pendingPreview: null,
  adoptions: [],
  libraryCharacters: [
    { entryId: "char-1", name: "黄金陆沉", role: "主角", aliases: [], imported: true },
    { entryId: "char-2", name: "青皮头", role: "配角", aliases: [], imported: false },
  ],
  updatedAt: "2026-12-18T00:00:00Z",
};

function previewView(base: EmergenceView, preview: EmergencePreview): EmergenceView {
  return { ...base, pendingPreview: preview };
}

const preview: EmergencePreview = {
  previewId: "preview-1",
  baseRevision: 4,
  chapterId: "c-1",
  chapterNumber: 1,
  chapterTitle: "雨夜",
  hint: "",
  actions: [{ characterId: "char-1", characterName: "黄金陆沉", action: "夜探码头", hiddenMotive: "想抢先找到账本" }],
  collision: {
    events: ["青皮头在码头放风", "黄金陆沉被迫躲进货舱"],
    winners: ["青皮头"], losers: ["黄金陆沉"], ledgerDelta: [],
  },
  ledgerDelta: [{
    op: "add", entryId: "", subject: "青皮头", counterparty: "黄金陆沉", kind: "debt",
    description: "欠一条烟钱", amount: "三块", chapter: 1, keyword: "",
  }],
  ledgerAfter: [{
    entryId: "led-1", subject: "孙老头", counterparty: "黄金陆沉", kind: "favor",
    description: "旧日救命之恩", amount: "", chapter: 1, status: "已记",
  }, {
    entryId: "led-2", subject: "青皮头", counterparty: "黄金陆沉", kind: "debt",
    description: "欠一条烟钱", amount: "三块", chapter: 1, status: "已记",
  }],
  title: "码头夜探",
  prose: "夜色压着码头，黄金陆沉把帽檐压得更低。",
  totalTokens: 1200, estimatedCostCny: 0.012, model: "deepseek-chat", truncated: false,
  createdAt: "2026-12-18T00:00:00Z",
};

const adoption: EmergenceAdoptionRecord = {
  adoptionId: "adopt-1",
  candidateId: "cand-1",
  chapterId: "c-1",
  chapterNumber: 1,
  title: "码头夜探",
  appliedDeltas: preview.ledgerDelta,
  beforeLedger: baseView.ledger,
  afterLedger: preview.ledgerAfter,
  adoptedAt: "2026-12-18T00:00:00Z",
  rolledBackAt: null,
  rollbackReason: "",
};

function fakeApi(overrides: Record<string, unknown> = {}) {
  const state: { view: EmergenceView } = { view: baseView };
  const api = {
    getEmergence: vi.fn().mockImplementation(() => Promise.resolve(state.view)),
    updateEmergenceState: vi.fn().mockImplementation((_pid: string, payload: { characters: unknown[]; ledger: unknown[]; expectedRevision: number }) => {
      state.view = {
        ...state.view, revision: payload.expectedRevision + 1,
        characters: payload.characters as EmergenceView["characters"],
        ledger: payload.ledger as EmergenceView["ledger"],
      };
      return Promise.resolve(state.view);
    }),
    syncEmergenceCharacters: vi.fn().mockImplementation(() => Promise.resolve({ ...state.view, revision: state.view.revision + 1 })),
    generateEmergencePreview: vi.fn().mockImplementation(() => {
      state.view = previewView({ ...state.view, revision: 4 }, preview);
      return Promise.resolve(state.view);
    }),
    discardEmergencePreview: vi.fn().mockImplementation(() => {
      state.view = { ...state.view, pendingPreview: null };
      return Promise.resolve(state.view);
    }),
    adoptEmergencePreview: vi.fn().mockImplementation(() => {
      const adoptedCandidate = { candidateId: "cand-1", chapterId: "c-1", title: "码头夜探" };
      state.view = {
        ...state.view, revision: 5, pendingPreview: null, ledger: preview.ledgerAfter,
        adoptions: [adoption],
      };
      return Promise.resolve({
        candidate: adoptedCandidate, adoption, ledger: preview.ledgerAfter, revision: 5,
      });
    }),
    ...overrides,
  };
  return api as WorkbenchApi & typeof api;
}

describe("EmergencePanel", () => {
  it("加载后编辑角色状态需显式保存，再确认发送上下文才可生成预览", async () => {
    const api = fakeApi();
    render(<EmergencePanel open onClose={vi.fn()} project={project} api={api} chapters={chapters}
      initialChapterId="c-1" />);
    const dialog = await screen.findByRole("dialog", { name: "世界涌现" });
    expect(await within(dialog).findByDisplayValue("夜探码头")).toBeInTheDocument();

    const want = within(dialog).getByDisplayValue("拿回船");
    await userEvent.clear(want);
    await userEvent.type(want, "拿回船和账本");
    expect(within(dialog).getByRole("button", { name: "保存状态" })).toBeEnabled();
    await userEvent.click(within(dialog).getByRole("button", { name: "保存状态" }));
    await waitFor(() => expect(api.updateEmergenceState).toHaveBeenCalledTimes(1));
    const saved = api.updateEmergenceState.mock.calls[0][1];
    expect(saved.expectedRevision).toBe(3);
    expect(saved.characters[0].want).toBe("拿回船和账本");

    const generateButton = within(dialog).getByRole("button", { name: "生成一章预览" });
    expect(generateButton).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("checkbox"));
    expect(generateButton).toBeEnabled();
    await userEvent.click(generateButton);

    await waitFor(() => expect(api.generateEmergencePreview).toHaveBeenCalledWith("project-1", {
      chapterId: "c-1", hint: "", consentSendContext: true, expectedRevision: 4,
    }));
    expect(await within(dialog).findByText(/预览：第 1 章/)).toBeInTheDocument();
    expect(within(dialog).getByText("码头夜探", { exact: false })).toBeInTheDocument();
    expect(within(dialog).getByText(/夜色压着码头/)).toBeInTheDocument();
    expect(within(dialog).getByText(/青皮头在码头放风/)).toBeInTheDocument();
    expect(within(dialog).getAllByText(/欠一条烟钱/).length).toBeGreaterThan(0);
  });

  it("采纳本章会发送确认语、回写候选并刷新状态", async () => {
    const onCandidateCreated = vi.fn();
    const api = fakeApi();
    const seeded = previewView({ ...baseView, revision: 4 }, preview);
    api.getEmergence = vi.fn()
      .mockResolvedValueOnce(seeded)
      .mockResolvedValueOnce({ ...seeded, revision: 5, pendingPreview: null,
        ledger: preview.ledgerAfter, adoptions: [adoption] });
    render(<EmergencePanel open onClose={vi.fn()} project={project} api={api} chapters={chapters}
      initialChapterId="c-1" onCandidateCreated={onCandidateCreated} />);
    const dialog = await screen.findByRole("dialog", { name: "世界涌现" });
    await within(dialog).findByText(/预览：第 1 章/);

    await userEvent.click(within(dialog).getByRole("button", { name: /采纳本章/ }));
    await waitFor(() => expect(api.adoptEmergencePreview).toHaveBeenCalledWith("project-1", {
      previewId: "preview-1", expectedRevision: 4, confirmation: "采纳本章",
    }));
    expect(onCandidateCreated).toHaveBeenCalledWith("c-1", "cand-1");
    await waitFor(() => expect(api.getEmergence).toHaveBeenCalledTimes(2));
    expect(await within(dialog).findByText(/已随候选回滚|已记入账本/)).toBeInTheDocument();
  });

  it("放弃预览保持账本不变，只清理待采纳预览", async () => {
    const api = fakeApi();
    const seeded = previewView({ ...baseView, revision: 4 }, preview);
    api.getEmergence = vi.fn().mockResolvedValue(seeded);
    render(<EmergencePanel open onClose={vi.fn()} project={project} api={api} chapters={chapters} />);
    const dialog = await screen.findByRole("dialog", { name: "世界涌现" });
    await within(dialog).findByText(/预览：第 1 章/);
    await userEvent.click(within(dialog).getByRole("button", { name: "放弃预览" }));
    await waitFor(() => expect(api.discardEmergencePreview).toHaveBeenCalledWith("project-1", "preview-1"));
    expect(api.adoptEmergencePreview).not.toHaveBeenCalled();
    expect(await within(dialog).findByText(/账本没有变化/)).toBeInTheDocument();
  });

  it("打开期间章节列表刷新不会重置未保存的角色与账本编辑", async () => {
    const api = fakeApi();
    const { rerender } = render(<EmergencePanel open onClose={vi.fn()} project={project}
      api={api} chapters={chapters} initialChapterId="c-1" />);
    const dialog = await screen.findByRole("dialog", { name: "世界涌现" });
    const want = await within(dialog).findByDisplayValue("拿回船");
    await userEvent.clear(want);
    await userEvent.type(want, "拿回船和账本");
    expect(api.getEmergence).toHaveBeenCalledTimes(1);

    rerender(<EmergencePanel open onClose={vi.fn()} project={project} api={api}
      chapters={chapters.map((chapter) => ({ ...chapter, wordCount: chapter.wordCount + 10 }))}
      initialChapterId="c-1" />);
    expect(within(dialog).getByDisplayValue("拿回船和账本")).toBeInTheDocument();
    expect(api.getEmergence).toHaveBeenCalledTimes(1);
  });

  it("有未保存修改时禁用同步，只读项目禁用全部写操作", async () => {
    const api = fakeApi();
    const { rerender } = render(<EmergencePanel open onClose={vi.fn()} project={project}
      api={api} chapters={chapters} />);
    const dialog = await screen.findByRole("dialog", { name: "世界涌现" });
    const syncButton = within(dialog).getByRole("button", { name: "同步角色库" });
    expect(syncButton).toBeEnabled();
    await userEvent.click(within(dialog).getByRole("button", { name: "移除涌现角色 黄金陆沉" }));
    expect(syncButton).toBeDisabled();

    rerender(<EmergencePanel open readOnly onClose={vi.fn()} project={project}
      api={api} chapters={chapters} />);
    expect(within(dialog).getByText(/只读保护状态/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "保存状态" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "同步角色库" })).toBeDisabled();
  });
});