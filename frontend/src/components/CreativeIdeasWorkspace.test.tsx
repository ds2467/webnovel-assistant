import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import { CreativeIdeasWorkspace } from "./CreativeIdeasWorkspace";

function preview() {
  return {
    blocks: [
      { key: "task", label: "作品现状", text: "现书名：雾都余烬", chars: 8 },
      { key: "outline", label: "大纲", text: "卷：卷一 · 第1章：雨夜", chars: 13 },
    ],
    totalChars: 21, estimatedPromptTokens: 17, containsManuscript: false, styleSourceHash: "",
  };
}

function config() {
  return {
    provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
    keyConfigured: true, keyLabel: "sk-t****",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
  };
}

function fakeApi(overrides: Record<string, unknown> = {}) {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(config()),
    getCreativeContextPreview: vi.fn().mockResolvedValue(preview()),
    generateCreative: vi.fn().mockResolvedValue({
      kind: "names",
      items: [
        { text: "陆沉舟", note: "沉稳，适合男主" },
        { text: "苏晚照", note: "清冷，适合女主" },
      ],
      latencyMs: 40, model: "deepseek-chat", totalTokens: 300, estimatedCostCny: 0.004,
      contextPreview: preview(), note: "名字：可对单个名字查重。",
    }),
    matchNames: vi.fn().mockResolvedValue([]),
    createBibleEntry: vi.fn().mockResolvedValue({ entries: [], sourceHash: "h" }),
    createMaterial: vi.fn().mockResolvedValue({ material: {}, indexUpdated: true }),
    createPrompt: vi.fn().mockResolvedValue({ id: "pr-1", title: "x", category: "创意", content: "x", updatedAt: "" }),
    ...overrides,
  };
  return api as WorkbenchApi & typeof api;
}

describe("CreativeIdeasWorkspace", () => {
  it("名字生成器：需确认上下文，支持查重并写入角色库/词条库、存为素材或提示词", async () => {
    const api = fakeApi();
    render(<CreativeIdeasWorkspace api={api} projectId="p-1" kind="names" readOnly={false} />);
    expect(await screen.findByRole("heading", { name: "名字" })).toBeInTheDocument();
    expect(await screen.findByText("现书名：雾都余烬")).toBeInTheDocument();
    expect(screen.getByText(/不包含任何章节正文/)).toBeInTheDocument();

    const input = screen.getByLabelText("名字要求");
    await userEvent.type(input, "古风，男主和女主");
    const generate = screen.getByRole("button", { name: "生成名字候选" });
    expect(generate).toBeDisabled();
    await userEvent.click(screen.getByLabelText("确认发送作品设定与大纲用于名字"));
    expect(generate).toBeEnabled();
    await userEvent.click(generate);

    await waitFor(() => expect(api.generateCreative).toHaveBeenCalledWith("p-1", {
      kind: "names", instruction: "古风，男主和女主", consentSendContext: true,
    }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
    expect(await screen.findByText("陆沉舟")).toBeInTheDocument();
    expect(screen.getByText("苏晚照")).toBeInTheDocument();

    const first = screen.getByText("陆沉舟").closest("li")!;
    await userEvent.click(within(first).getByRole("button", { name: "查重" }));
    await waitFor(() => expect(api.matchNames).toHaveBeenCalledWith("p-1", "陆沉舟"));
    expect(await within(first).findByText("查重结果：未与现有设定重名。")).toBeInTheDocument();

    await userEvent.click(within(first).getByRole("button", { name: "写入角色库" }));
    await waitFor(() => expect(api.createBibleEntry).toHaveBeenCalledWith("p-1", expect.objectContaining({
      type: "character", name: "陆沉舟",
    })));
    expect(await within(first).findByText("已写入角色库。")).toBeInTheDocument();

    await userEvent.click(within(first).getByRole("button", { name: "写入词条库" }));
    await waitFor(() => expect(api.createBibleEntry).toHaveBeenLastCalledWith("p-1", expect.objectContaining({
      type: "worldview", name: "陆沉舟",
    })));

    await userEvent.click(within(first).getByRole("button", { name: "存为素材" }));
    await waitFor(() => expect(api.createMaterial).toHaveBeenCalledWith("p-1", expect.objectContaining({
      title: "名字·陆沉舟", tags: ["创意", "名字"],
    })));
    await userEvent.click(within(first).getByRole("button", { name: "存为提示词" }));
    await waitFor(() => expect(api.createPrompt).toHaveBeenCalledWith(expect.objectContaining({
      title: "起名提示·陆沉舟", category: "创意",
    })));
  });

  it("查重命中时显示重名设定", async () => {
    const api = fakeApi({
      matchNames: vi.fn().mockResolvedValue([{
        settingId: "s-1", entryType: "character", name: "陆沉舟", matchedTerms: ["陆沉舟"], count: 2,
      }]),
    });
    render(<CreativeIdeasWorkspace api={api} projectId="p-1" kind="names" readOnly={false} />);
    await screen.findByText("现书名：雾都余烬");
    await userEvent.click(screen.getByLabelText("确认发送作品设定与大纲用于名字"));
    await userEvent.click(screen.getByRole("button", { name: "生成名字候选" }));
    const first = (await screen.findByText("陆沉舟")).closest("li")!;
    await userEvent.click(within(first).getByRole("button", { name: "查重" }));
    expect(await within(first).findByText(/重名 —— 陆沉舟/)).toBeInTheDocument();
  });

  it("黄金开篇：显示开篇候选且只读时禁用生成与写入", async () => {
    const api = fakeApi({
      generateCreative: vi.fn().mockResolvedValue({
        kind: "opening",
        items: [{ text: "雨砸在码头铁皮上，他怀中怀表突然停了。", note: "危机开局" }],
        latencyMs: 25, model: "deepseek-chat", totalTokens: 500, estimatedCostCny: 0.006,
        contextPreview: preview(), note: "开篇候选只作参考。",
      }),
    });
    const { rerender } = render(<CreativeIdeasWorkspace api={api} projectId="p-1" kind="opening" readOnly={false} />);
    expect(await screen.findByRole("heading", { name: "黄金开篇" })).toBeInTheDocument();
    await screen.findByText("现书名：雾都余烬");
    await userEvent.click(screen.getByLabelText("确认发送作品设定与大纲用于黄金开篇"));
    await userEvent.click(screen.getByRole("button", { name: "生成开篇候选" }));
    await waitFor(() => expect(api.generateCreative).toHaveBeenCalledWith("p-1", {
      kind: "opening", instruction: "", consentSendContext: true,
    }, expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
    expect(await screen.findByText("雨砸在码头铁皮上，他怀中怀表突然停了。")).toBeInTheDocument();

    const first = screen.getByText("雨砸在码头铁皮上，他怀中怀表突然停了。").closest("li")!;
    expect(within(first).getByRole("button", { name: "存为素材" })).toBeEnabled();
    rerender(<CreativeIdeasWorkspace api={api} projectId="p-1" kind="opening" readOnly />);
    expect(within(first).getByRole("button", { name: "存为素材" })).toBeDisabled();
  });
});