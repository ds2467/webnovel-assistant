import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { BookAnalysisRecord, BookAnalysisReport } from "../types";
import { AnalysisModule } from "./AnalysisModule";

const report: BookAnalysisReport = {
  summary: "码头悬疑开局，冲突集中。",
  structure: "三章递进：遇险—试探—旧账。",
  pacing: "前快后稳，第二章略拖。",
  characters: [{ name: "黄金陆沉", role: "主角", arc: "从躲避到主动查账" }],
  hooks: ["雨夜遇险", "旧账反转"],
  style: "短句、冷色、画面感强。",
  techniques: ["开场即冲突", "用物件埋钩子"],
  advice: ["第一章压缩环境描写", "第三章提前亮出账本秘密"],
};

function record(overrides: Partial<BookAnalysisRecord> = {}): BookAnalysisRecord {
  return {
    id: "ba-1234567890ab",
    title: "雾都参考",
    filename: "雾都.txt",
    charCount: 1200,
    chapterCount: 3,
    chapterTitles: ["第一章 雨夜", "第二章 码头", "第三章 旧账"],
    excerpt: "第一章 雨夜 雨落在码头上。",
    textHash: "a".repeat(64),
    report: null,
    model: "",
    totalTokens: 0,
    estimatedCostCny: 0,
    createdAt: "2026-12-19T08:00:00Z",
    updatedAt: "2026-12-19T08:00:00Z",
    ...overrides,
  };
}

function preview() {
  return {
    blocks: [
      { key: "task", label: "分析任务", text: "参考标题：雾都参考", chars: 10 },
      { key: "opening", label: "开篇节选", text: "第一章 雨夜 雨落在码头上。", chars: 14 },
    ],
    totalChars: 24,
    estimatedPromptTokens: 20,
    containsManuscript: true,
    styleSourceHash: "",
  };
}

function fakeApi(overrides: Record<string, unknown> = {}) {
  const api = {
    listBookAnalyses: vi.fn().mockResolvedValue([]),
    getModelConfig: vi.fn().mockResolvedValue({
      provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: true, keyLabel: "sk-t****",
      stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
    }),
    importBookAnalysis: vi.fn().mockResolvedValue(record()),
    getBookAnalysisContextPreview: vi.fn().mockResolvedValue(preview()),
    generateBookAnalysis: vi.fn().mockResolvedValue({
      analysis: record({ report, model: "deepseek-chat", totalTokens: 580, estimatedCostCny: 0.012 }),
      latencyMs: 30, model: "deepseek-chat", totalTokens: 580, estimatedCostCny: 0.012,
      contextPreview: preview(), note: "拆书报告只保存在本机拆书区，不会写入任何作品或书架。",
    }),
    deleteBookAnalysis: vi.fn().mockResolvedValue(undefined),
    createKnowledgeCard: vi.fn().mockResolvedValue({ id: "k-1", title: "拆书·雾都参考", tag: "拆书", content: "", updatedAt: "" }),
    createPrompt: vi.fn().mockResolvedValue({ id: "pr-1", title: "拆书·雾都参考", category: "拆书", content: "", updatedAt: "" }),
    createMaterial: vi.fn().mockResolvedValue({ material: {}, indexUpdated: true }),
    createStyleSample: vi.fn().mockResolvedValue({}),
    convertBookAnalysis: vi.fn().mockResolvedValue({
      settingsCreated: ["拆书设定·雾都参考"],
      charactersCreated: ["黄金陆沉"],
      outlineCreated: true,
      outlineVolumeTitle: "拆书参考·雾都参考",
      outlineChaptersCreated: 3,
      skipped: [],
      note: "拆书结果已写入当前作品。",
    }),
    listBookTemplates: vi.fn().mockResolvedValue([]),
    createBookTemplate: vi.fn().mockResolvedValue({
      id: "bt-1234567890ab", name: "雾都模板", sourceAnalysisId: "ba-1234567890ab",
      sourceTitle: "雾都参考", summary: report.summary, structure: report.structure,
      pacing: report.pacing, characters: report.characters, hooks: report.hooks,
      style: report.style, techniques: report.techniques, advice: report.advice,
      createdAt: "2026-12-19T08:00:00Z", updatedAt: "2026-12-19T08:00:00Z",
    }),
    applyBookTemplate: vi.fn().mockResolvedValue({
      templateId: "bt-1234567890ab", templateName: "雾都模板",
      settingsCreated: ["拆书模板·雾都模板"],
      charactersCreated: ["模板角色·黄金陆沉"],
      outlineCreated: true, outlineVolumeTitle: "模板参考·雾都模板",
      outlineChaptersCreated: 4, skipped: [], note: "已套用。",
    }),
    deleteBookTemplate: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  return api as WorkbenchApi & typeof api;
}

describe("AnalysisModule", () => {
  it("导入参考 TXT、预览节选、生成报告并沉淀为知识卡/提示词/素材/风格参考", async () => {
    const api = fakeApi();
    render(<AnalysisModule api={api} project={{ projectId: "p-1", name: "雾都余烬" }} />);
    expect(await screen.findByText("还没有拆书参考")).toBeInTheDocument();
    expect(api.listBookAnalyses).toHaveBeenCalledTimes(1);

    const input = screen.getByLabelText("选择参考 TXT 文件");
    await userEvent.upload(input, new File(["第一章 雨夜\n雨落在码头上。"], "雾都.txt", { type: "text/plain" }));
    await waitFor(() => expect(api.importBookAnalysis).toHaveBeenCalledTimes(1));
    expect(api.importBookAnalysis.mock.calls[0][0].filename).toBe("雾都.txt");
    expect(api.importBookAnalysis.mock.calls[0][0].content).toContain("第一章 雨夜");

    await waitFor(() => expect(screen.getByRole("heading", { name: "雾都参考" })).toBeInTheDocument());
    expect(screen.getByText(/不会出现在作品书架中/)).toBeInTheDocument();
    const detail = screen.getByRole("article", { name: "拆书详情" });
    expect(within(detail).getByRole("heading", { name: "雾都参考" })).toBeInTheDocument();
    expect(await within(detail).findByText("开篇节选（14 字）")).toBeInTheDocument();

    const generateButton = within(detail).getByRole("button", { name: "生成拆书报告" });
    expect(generateButton).toBeDisabled();
    await userEvent.type(within(detail).getByLabelText("拆书要求"), "重点看钩子");
    await userEvent.click(within(detail).getByLabelText("确认发送参考文本节选"));
    await userEvent.click(generateButton);
    await waitFor(() => expect(api.generateBookAnalysis).toHaveBeenCalledWith("ba-1234567890ab", {
      consentSendContext: true, instruction: "重点看钩子",
    }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));

    const reportRegion = await screen.findByRole("region", { name: "拆书报告" });
    expect(within(reportRegion).getByText(report.summary)).toBeInTheDocument();
    expect(within(reportRegion).getByText("黄金陆沉")).toBeInTheDocument();
    expect(within(reportRegion).getByText("开场即冲突")).toBeInTheDocument();

    await userEvent.click(within(reportRegion).getByRole("button", { name: "存为知识卡" }));
    await waitFor(() => expect(api.createKnowledgeCard).toHaveBeenCalledTimes(1));
    expect(api.createKnowledgeCard.mock.calls[0][0].content).toContain("总评：码头悬疑开局");

    await userEvent.click(within(reportRegion).getByRole("button", { name: "存为提示词草稿" }));
    await waitFor(() => expect(api.createPrompt).toHaveBeenCalledTimes(1));
    expect(api.createPrompt.mock.calls[0][0]).toMatchObject({ title: "拆书·雾都参考", category: "拆书" });

    await userEvent.click(within(reportRegion).getByRole("button", { name: "存为当前作品素材" }));
    await waitFor(() => expect(api.createMaterial).toHaveBeenCalledTimes(1));
    expect(api.createMaterial.mock.calls[0][0]).toBe("p-1");
    expect(api.createMaterial.mock.calls[0][1]).toMatchObject({ title: "拆书·雾都参考", tags: ["拆书"] });

    await userEvent.click(within(reportRegion).getByRole("button", { name: "存入风格参考" }));
    await waitFor(() => expect(api.createStyleSample).toHaveBeenCalledTimes(1));
    expect(api.createStyleSample.mock.calls[0][1].label).toBe("拆书参考：雾都参考");
    expect(api.createStyleSample.mock.calls[0][1].text).toContain("雨落在码头上");

    await userEvent.click(within(reportRegion).getByRole("button", { name: "转为角色" }));
    await waitFor(() => expect(api.convertBookAnalysis).toHaveBeenLastCalledWith(
      "p-1", "ba-1234567890ab", { targets: ["characters"] },
    ));
    expect(await screen.findByText(/新建 1 条设定/)).toBeInTheDocument();

    await userEvent.click(within(reportRegion).getByRole("button", { name: "一键转为设定/角色/大纲" }));
    await waitFor(() => expect(api.convertBookAnalysis).toHaveBeenLastCalledWith(
      "p-1", "ba-1234567890ab", { targets: ["settings", "characters", "outline"] },
    ));
    expect(await screen.findByText(/追加大纲卷「拆书参考·雾都参考」（3 章）/)).toBeInTheDocument();
  });

  it("未打开作品时可存为知识卡和提示词，但作品沉淀按钮禁用", async () => {
    const api = fakeApi({
      listBookAnalyses: vi.fn().mockResolvedValue([record({ report })]),
    });
    render(<AnalysisModule api={api} project={null} />);
    const reportRegion = await screen.findByRole("region", { name: "拆书报告" });
    expect(within(reportRegion).getByRole("button", { name: "存为知识卡" })).toBeEnabled();
    expect(within(reportRegion).getByRole("button", { name: "存为提示词草稿" })).toBeEnabled();
    expect(within(reportRegion).getByRole("button", { name: "存为当前作品素材" })).toBeDisabled();
    expect(within(reportRegion).getByRole("button", { name: "存入风格参考" })).toBeDisabled();
    for (const name of ["转为设定", "转为角色", "转为大纲", "一键转为设定/角色/大纲"]) {
      expect(within(reportRegion).getByRole("button", { name })).toBeDisabled();
    }
  });

  it("拆书转换在当前作品只读时禁用并保留说明", async () => {
    const api = fakeApi({
      listBookAnalyses: vi.fn().mockResolvedValue([record({ report })]),
    });
    render(<AnalysisModule api={api} project={{ projectId: "p-1", name: "雾都余烬" }} projectReadOnly />);
    const reportRegion = await screen.findByRole("region", { name: "拆书报告" });
    expect(within(reportRegion).getByRole("button", { name: "转为设定" })).toBeDisabled();
    expect(within(reportRegion).getByRole("button", { name: "一键转为设定/角色/大纲" })).toBeDisabled();
    expect(within(reportRegion).getByText(/当前作品只读/)).toBeInTheDocument();
    expect(api.convertBookAnalysis).not.toHaveBeenCalled();
  });

  it("可从拆书报告保存结构化模板并套用/删除模板", async () => {
    const api = fakeApi({
      listBookAnalyses: vi.fn().mockResolvedValue([record({ report })]),
    });
    render(<AnalysisModule api={api} project={{ projectId: "p-1", name: "雾都余烬" }} />);
    const reportRegion = await screen.findByRole("region", { name: "拆书报告" });
    const templateBox = within(reportRegion).getByLabelText("保存为拆书模板");
    await userEvent.type(within(templateBox).getByLabelText("拆书模板名称"), "雾都模板");
    await userEvent.click(within(templateBox).getByRole("button", { name: "存为拆书模板" }));
    await waitFor(() => expect(api.createBookTemplate).toHaveBeenCalledWith(
      "ba-1234567890ab", { name: "雾都模板" },
    ));
    expect(await screen.findByText(/存为模板「雾都模板」/)).toBeInTheDocument();

    const library = screen.getByRole("region", { name: "拆书模板库" });
    expect(within(library).getByText("雾都模板")).toBeInTheDocument();
    expect(within(library).getByText(/1 人物 · 2 技巧/)).toBeInTheDocument();
    await userEvent.click(within(library).getByRole("button", { name: "套用到当前作品" }));
    await waitFor(() => expect(api.applyBookTemplate).toHaveBeenCalledWith("p-1", "bt-1234567890ab"));
    expect(await screen.findByText(/新建 1 条设定、新建 1 个角色/)).toBeInTheDocument();

    await userEvent.click(within(library).getByRole("button", { name: "删除模板" }));
    await userEvent.click(within(library).getByRole("button", { name: "确认删除模板" }));
    await waitFor(() => expect(api.deleteBookTemplate).toHaveBeenCalledWith("bt-1234567890ab"));
    expect(await within(library).findByText(/还没有拆书模板/)).toBeInTheDocument();
  });

  it("拆书模板列表展示已有模板并在未打开作品时禁用套用", async () => {
    const api = fakeApi({
      listBookTemplates: vi.fn().mockResolvedValue([{
        id: "bt-1234567890ab", name: "雾都三幕模板", sourceTitle: "雾都参考",
        summary: report.summary, structure: report.structure, pacing: report.pacing,
        characters: report.characters, hooks: report.hooks, style: report.style,
        techniques: report.techniques, advice: report.advice,
        createdAt: "2026-12-19T08:00:00Z", updatedAt: "2026-12-19T08:00:00Z",
      }]),
    });
    render(<AnalysisModule api={api} project={null} />);
    const library = await screen.findByRole("region", { name: "拆书模板库" });
    expect(within(library).getByText("雾都三幕模板")).toBeInTheDocument();
    expect(within(library).getByRole("button", { name: "套用到当前作品" })).toBeDisabled();
    expect(within(library).getByText(/打开一部作品后，可把模板套用/)).toBeInTheDocument();
  });

  it("拒绝非 TXT 文件，删除参考需两步确认", async () => {
    const api = fakeApi({
      listBookAnalyses: vi.fn().mockResolvedValue([record({ report })]),
    });
    render(<AnalysisModule api={api} project={null} />);
    await screen.findByRole("region", { name: "拆书报告" });

    const input = screen.getByLabelText("选择参考 TXT 文件");
    await userEvent.upload(input, new File(["PDF"], "参考.pdf", { type: "application/pdf" }), { applyAccept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("仅支持导入 TXT");
    expect(api.importBookAnalysis).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "删除参考" }));
    await userEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(api.deleteBookAnalysis).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "删除参考" }));
    await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(api.deleteBookAnalysis).toHaveBeenCalledWith("ba-1234567890ab"));
    expect(await screen.findByText("还没有拆书参考")).toBeInTheDocument();
  });

  it("P2-2 拆书报告拆离：回推只读报告快照，弹窗被拦截时如实提示", async () => {
    const opened = { closed: false, focus: vi.fn(), postMessage: vi.fn() };
    const openSpy = vi.spyOn(window, "open").mockReturnValue(opened as unknown as Window);
    const api = fakeApi({
      listBookAnalyses: vi.fn().mockResolvedValue([
        record({ report, model: "deepseek-chat", totalTokens: 580, estimatedCostCny: 0.012 }),
      ]),
    });
    render(<AnalysisModule api={api} project={{ projectId: "p-1", name: "雾都余烬" }} />);
    await userEvent.click(await screen.findByRole("button", { name: /雾都参考/ }));
    const reportRegion = await screen.findByRole("region", { name: "拆书报告" });
    await userEvent.click(within(reportRegion).getByRole("button", { name: "在新窗口打开拆书报告" }));

    expect(openSpy).toHaveBeenCalledTimes(1);
    const [url, name, features] = openSpy.mock.calls[0];
    const parsed = new URL(String(url));
    expect(parsed.searchParams.get("detached")).toBe("analysis");
    expect(parsed.searchParams.get("analysisId")).toBe("ba-1234567890ab");
    expect(parsed.searchParams.get("projectName")).toBe("雾都余烬");
    expect(name).toBe("shimo-detached-analysis");
    expect(String(features)).toContain("popup=yes");

    act(() => {
      window.dispatchEvent(new MessageEvent("message", {
        origin: window.location.origin, source: opened as unknown as Window,
        data: { channel: "shimo-detached", from: "view", type: "hello", kind: "analysis" },
      }));
    });
    await waitFor(() => expect(opened.postMessage).toHaveBeenCalled());
    const message = opened.postMessage.mock.calls.at(-1)?.[0] as {
      kind: string; snapshot: { title: string; sections: Array<{ id: string; items: Array<{ title: string }> }> };
    };
    expect(message.kind).toBe("analysis");
    expect(message.snapshot.title).toBe("拆书报告 · 雾都参考");
    expect(JSON.stringify(message.snapshot.sections)).toContain("码头悬疑开局");
    expect(message.snapshot.sections.map((section) => section.id)).toContain("characters");
    expect(opened.postMessage.mock.calls[0][1]).toBe(window.location.origin);

    // 子窗口关闭后再次拆离，弹窗被拦截：如实提示，不假装已打开
    opened.closed = true;
    openSpy.mockReturnValueOnce(null);
    await userEvent.click(within(reportRegion).getByRole("button", { name: "在新窗口打开拆书报告" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("新窗口被浏览器拦截");
    await userEvent.click(screen.getByRole("button", { name: "关闭窗口提示" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    vi.restoreAllMocks();
  });

});