import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { StyleProfileView } from "../types";
import { StyleProfileWorkspace } from "./StyleProfileWorkspace";

const project = { projectId: "project-1", name: "雾都余烬" };
const hash = "a".repeat(64);
const emptyView: StyleProfileView = {
  document: {
    samples: {}, banned: {},
    targets: { avgSentenceChars: null, dialogueRatio: null },
    updatedAt: "2026-01-01T00:00:00Z",
  },
  parameters: {
    sampleCount: 0, totalSampleWords: 0, avgSentenceChars: 0, medianSentenceChars: 0,
    dialogueRatio: 0, avgParagraphChars: 0, exclamationPer1k: 0, ellipsisPer1k: 0,
    sourceHash: hash,
  },
  readiness: {
    level: "insufficient", ready: false, sampleCount: 0, corpusWords: 1200,
    minSamples: 10, minCorpusWords: 200000, missing: ["风格样本", "真实正文"],
    note: "依据不足，参数仅供参考，暂不建议据此生成草稿。",
  },
  corpusWords: 1200, corpusChapters: 2,
};
const withData: StyleProfileView = {
  ...emptyView,
  document: {
    ...emptyView.document,
    samples: {
      "st-000000000001": {
        sampleId: "st-000000000001", label: "雨夜对白", text: "「你走。」她没有回头。",
        sourceChapterId: "c-1", wordCount: 8, textHash: hash, createdAt: "2026-01-01T00:00:00Z",
      },
    },
    banned: {
      "bt-000000000001": {
        termId: "bt-000000000001", term: "突然", note: "偷懒", createdAt: "2026-01-01T00:00:00Z",
      },
    },
  },
  parameters: { ...emptyView.parameters, sampleCount: 1, totalSampleWords: 8, avgSentenceChars: 4 },
  readiness: { ...emptyView.readiness, sampleCount: 1, missing: ["风格样本", "真实正文"] },
};

function fakeApi(view: StyleProfileView = emptyView, overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getStyleProfile: vi.fn().mockResolvedValue(view),
    createStyleSample: vi.fn().mockResolvedValue(withData),
    deleteStyleSample: vi.fn().mockResolvedValue(emptyView),
    createBannedTerm: vi.fn().mockResolvedValue(withData),
    deleteBannedTerm: vi.fn().mockResolvedValue(emptyView),
    updateStyleTargets: vi.fn().mockResolvedValue(emptyView),
    filterStyleText: vi.fn().mockResolvedValue({
      textLength: 8, hitCount: 1,
      hits: [{ termId: "bt-000000000001", term: "突然", start: 0, end: 2, excerpt: "突然他站起" }],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, readOnly = false) {
  render(<StyleProfileWorkspace project={project} api={api} readOnly={readOnly} />);
}

it("test_依据不足_样本不足时显示中性提示且不误报就绪", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("依据不足，参数仅供参考")).toBeInTheDocument());
  expect(screen.getByText(/还需积累：风格样本、真实正文/)).toBeInTheDocument();
  expect(screen.queryByText("画像已就绪")).not.toBeInTheDocument();
});

it("test_新增样本_提交名称与正文且不落盘正文", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByLabelText("样本名称")).toBeInTheDocument());
  await userEvent.type(screen.getByLabelText("样本名称"), "雨夜对白");
  await userEvent.type(screen.getByLabelText("样本正文"), "「你走。」她没有回头。");
  await userEvent.click(screen.getByRole("button", { name: "加入样本" }));
  await waitFor(() => expect(api.createStyleSample).toHaveBeenCalledWith("project-1", {
    label: "雨夜对白", text: "「你走。」她没有回头。",
  }));
});

it("test_禁用词_先确认再删除", async () => {
  const api = fakeApi(withData);
  mount(api);
  await waitFor(() => expect(screen.getByText("突然")).toBeInTheDocument());
  // 禁用词面板在样本面板之前，第一个「删除」属于禁用词「突然」。
  await userEvent.click(screen.getAllByRole("button", { name: "删除" })[0]);
  expect(api.deleteBannedTerm).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(api.deleteBannedTerm).toHaveBeenCalledWith("project-1", "bt-000000000001"));
});

it("test_过滤预览_只读标出命中禁用词", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByLabelText("待过滤文本")).toBeInTheDocument());
  await userEvent.type(screen.getByLabelText("待过滤文本"), "突然下雨");
  await userEvent.click(screen.getByRole("button", { name: "开始过滤" }));
  await waitFor(() => expect(api.filterStyleText).toHaveBeenCalledWith("project-1", "突然下雨"));
  expect(screen.getByText(/命中 1 处/)).toBeInTheDocument();
  expect(screen.getByText(/检查，不改写、不落盘/)).toBeInTheDocument();
});

it("test_只读模式_写按钮全部禁用", async () => {
  const api = fakeApi(withData);
  mount(api, true);
  await waitFor(() => expect(screen.getByLabelText("禁用词")).toBeDisabled());
  expect(screen.getByRole("button", { name: "加入样本" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "保存目标" })).toBeDisabled();
});

it("test_参考文风_确认后提取草稿再保存并显示在列表", async () => {
  const draft = {
    label: "冷峻短句", summary: "短句克制", narrative: "第三人称", sentences: "短句为主",
    diction: "冷硬", dialogue: "少对白", atmosphere: "雨夜", techniques: ["留白"], avoid: ["煽情"],
    sourceHash: "b".repeat(64),
  };
  const saved: StyleProfileView = {
    ...emptyView,
    document: {
      ...emptyView.document,
      imitations: {
        "si-1": { ...draft, imitationId: "si-1", createdAt: "2026-12-19T00:00:00Z" },
      },
    },
  };
  const extractStyleImitation = vi.fn().mockResolvedValue({
    draft, latencyMs: 10, model: "deepseek-chat", totalTokens: 80, estimatedCostCny: 0.001, note: "",
  });
  const saveStyleImitation = vi.fn().mockResolvedValue(saved);
  const api = fakeApi(emptyView, { extractStyleImitation, saveStyleImitation });
  mount(api);
  await waitFor(() => expect(screen.getByLabelText("参考文风名称")).toBeInTheDocument());
  await userEvent.type(screen.getByLabelText("参考文风名称"), "冷峻短句");
  await userEvent.type(screen.getByLabelText("参考文本"), "雨下了一夜。他没有回头。");
  expect(screen.getByRole("button", { name: "提取文风" })).toBeDisabled();
  await userEvent.click(screen.getByLabelText("确认发送参考文本用于文风分析"));
  await userEvent.click(screen.getByRole("button", { name: "提取文风" }));
  expect(extractStyleImitation).toHaveBeenCalledWith("project-1", {
    label: "冷峻短句", text: "雨下了一夜。他没有回头。", consentSendContext: true,
  });
  await screen.findByLabelText("参考文风草稿");
  await userEvent.click(screen.getByRole("button", { name: "保存到风格档案" }));
  expect(saveStyleImitation).toHaveBeenCalledWith("project-1", draft);
  await waitFor(() => expect(screen.queryByLabelText("参考文风草稿")).not.toBeInTheDocument());
  expect(screen.getByText("冷峻短句")).toBeInTheDocument();
});
