import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { MarketplaceView } from "../types";
import { MarketDialog } from "./MarketDialog";
import { PromptModule } from "./PromptModule";

function marketView(overrides: Partial<MarketplaceView> = {}): MarketplaceView {
  return {
    packs: [
      {
        id: "suspense-starter", name: "悬疑开篇模板包", version: "1.0.0",
        author: "拾墨官方", description: "悬疑开篇模板与线索检查卡", kind: "template",
        tags: ["悬疑", "开篇"], promptCount: 2, cardCount: 2,
        promptTitles: ["悬疑黄金三章大纲", "雨夜开场氛围描写"],
        cardTitles: ["悬念钩子清单", "线索公平性检查"],
        builtin: true, installed: true, installedAt: "2026-12-22T00:00:00Z",
      },
    ],
    installedCount: 1, promptCount: 2, cardCount: 2,
    ...overrides,
  };
}

describe("P3-28 template and plugin market", () => {
  it("uninstalls a builtin pack, reinstalls it, and imports/removes a declarative plugin package", async () => {
    let view = marketView();
    const uninstalledPack = { ...view.packs[0], installed: false, installedAt: null };
    const api = {
      getMarketplace: vi.fn().mockImplementation(async () => view),
      installMarketplacePack: vi.fn().mockImplementation(async () => {
        view = marketView();
        return { packId: "suspense-starter", promptsAdded: 2, cardsAdded: 2, installedAt: "2026-12-22T00:00:00Z" };
      }),
      uninstallMarketplacePack: vi.fn().mockImplementation(async () => {
        view = marketView({ packs: [uninstalledPack], installedCount: 0, promptCount: 0, cardCount: 0 });
        return { packId: "suspense-starter", promptsRemoved: 2, cardsRemoved: 2 };
      }),
      importMarketplacePlugin: vi.fn().mockImplementation(async () => {
        view = marketView({
          packs: [
            uninstalledPack,
            {
              id: "my-pack", name: "本地测试包", version: "1.2.0", author: "石三",
              description: "本地模板", kind: "pack", tags: ["本地"],
              promptCount: 1, cardCount: 1, promptTitles: ["自定义模板"],
              cardTitles: ["自定义知识卡"], builtin: false, installed: false, installedAt: null,
            },
          ],
        });
        return view;
      }),
      deleteMarketplacePlugin: vi.fn().mockImplementation(async () => {
        view = marketView({ packs: [uninstalledPack], installedCount: 0, promptCount: 0, cardCount: 0 });
        return view;
      }),
    } as unknown as WorkbenchApi;
    const onLibraryChanged = vi.fn();
    render(<MarketDialog open onClose={() => {}} api={api} onLibraryChanged={onLibraryChanged} />);
    expect(await screen.findByText("悬疑开篇模板包")).toBeInTheDocument();
    expect(api.getMarketplace).toHaveBeenCalled();
    expect(screen.getByText(/已安装 1 个包/)).toBeInTheDocument();
    expect(screen.getByText("悬疑开篇模板与线索检查卡")).toBeInTheDocument();
    expect(screen.queryByText("悬疑黄金三章大纲")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /卸载/ })).not.toBeInTheDocument();

    // 点击图片封面后才展开详细介绍与操作区
    const coverButton = screen.getByRole("button", { name: /悬疑开篇模板包（点击展开详情）/ });
    expect(coverButton).toHaveAttribute("aria-expanded", "false");
    expect(coverButton).not.toHaveAttribute("aria-controls");
    // 正文区域不再整体可点击：点/拖选文字不会误触折叠，展开只由图片卡和明确按钮触发
    await userEvent.click(screen.getByText("悬疑开篇模板与线索检查卡"));
    expect(coverButton).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(coverButton);
    const expandedCover = screen.getByRole("button", { name: /悬疑开篇模板包（点击收起详情）/ });
    expect(expandedCover).toHaveAttribute("aria-expanded", "true");
    expect(expandedCover).toHaveAttribute("aria-controls", "market-pack-details-suspense-starter");
    expect(document.getElementById("market-pack-details-suspense-starter")).not.toBeNull();
    expect(screen.getByText("悬疑黄金三章大纲")).toBeInTheDocument();
    expect(screen.getByText("悬念钩子清单")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /卸载/ }));
    await userEvent.click(screen.getByRole("button", { name: "确认卸载" }));
    await waitFor(() => expect(api.uninstallMarketplacePack).toHaveBeenCalledWith("suspense-starter"));
    expect(screen.getByText(/已卸载「悬疑开篇模板包」/)).toBeInTheDocument();
    expect(onLibraryChanged).toHaveBeenCalledTimes(1);

    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "安装" }));
    await waitFor(() => expect(api.installMarketplacePack).toHaveBeenCalledWith("suspense-starter"));
    expect(screen.getByText(/已安装「悬疑开篇模板包」/)).toBeInTheDocument();
    expect(onLibraryChanged).toHaveBeenCalledTimes(2);

    const packageText = JSON.stringify({
      id: "my-pack", name: "本地测试包", version: "1.2.0", kind: "pack",
      prompts: [{ title: "自定义模板", content: "提示词正文" }],
      knowledge_cards: [{ title: "自定义知识卡", content: "知识卡正文" }],
    });
    const file = new File([packageText], "my-pack.json", { type: "application/json" });
    if (typeof file.text !== "function") {
      Object.defineProperty(file, "text", { value: async () => packageText });
    }
    fireEvent.change(screen.getByLabelText("导入插件包文件"), { target: { files: [file] } });
    await waitFor(() => expect(api.importMarketplacePlugin).toHaveBeenCalledWith(expect.objectContaining({
      id: "my-pack", knowledgeCards: [{ title: "自定义知识卡", content: "知识卡正文" }],
    })));
    // 导入成功后当前视图里可能仍是旧快照，再读一次市场后出现新包
    view = {
      packs: [
        { ...uninstalledPack, installed: true },
        {
          id: "my-pack", name: "本地测试包", version: "1.2.0", author: "石三",
          description: "本地模板", kind: "pack", tags: ["本地"],
          promptCount: 1, cardCount: 1, promptTitles: ["自定义模板"],
          cardTitles: ["自定义知识卡"], builtin: false, installed: false, installedAt: null,
        },
      ],
      installedCount: 1, promptCount: 2, cardCount: 2,
    };
    const customCard = (await screen.findByText("本地测试包")).closest("article")!;
    expect(within(customCard).queryByRole("button", { name: "移除插件包" })).not.toBeInTheDocument();
    await userEvent.click(within(customCard).getByRole("button", { name: /本地测试包（点击展开详情）/ }));
    await userEvent.click(within(customCard).getByRole("button", { name: "移除插件包" }));
    await userEvent.click(within(customCard).getByRole("button", { name: "确认移除" }));
    await waitFor(() => expect(api.deleteMarketplacePlugin).toHaveBeenCalledWith("my-pack"));
  });

  it("opens the template and plugin plaza from the skill module", async () => {
    const api = {
      listPrompts: vi.fn().mockResolvedValue([]),
      getMarketplace: vi.fn().mockResolvedValue(marketView()),
    } as unknown as WorkbenchApi;
    render(<PromptModule api={api} project={null} />);
    await waitFor(() => expect(api.listPrompts).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("tab", { name: "广场" }));
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    expect(screen.getByRole("region", { name: "模板与插件" })).toBeInTheDocument();
    expect(screen.getByLabelText("批量导入插件包文件")).toBeInTheDocument();
  });

  it("batch imports multiple plugin packages and reports partial failures", async () => {
    let view = marketView();
    const api = {
      getMarketplace: vi.fn().mockImplementation(async () => view),
      importMarketplacePlugin: vi.fn().mockImplementation(async (payload: { id: string; name: string }) => {
        const pack = {
          id: payload.id, name: payload.name, version: "1.0.0", author: "石三",
          description: "本地模板", kind: "pack" as const, tags: ["本地"],
          promptCount: 1, cardCount: 0, promptTitles: ["自定义模板"],
          cardTitles: [] as string[], builtin: false, installed: false, installedAt: null,
        };
        view = { ...view, packs: [...view.packs, pack] };
        return view;
      }),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());

    const makeFile = (text: string, name: string) => {
      const file = new File([text], name, { type: "application/json" });
      if (typeof file.text !== "function") {
        Object.defineProperty(file, "text", { value: async () => text });
      }
      return file;
    };
    const packA = JSON.stringify({
      id: "pack-a", name: "批量包甲", kind: "pack",
      prompts: [{ title: "模板甲", content: "正文甲" }],
    });
    const packB = JSON.stringify({
      id: "pack-b", name: "批量包乙", kind: "pack",
      prompts: [{ title: "模板乙", content: "正文乙" }],
      knowledge_cards: [{ title: "知识卡乙", content: "知识卡正文" }],
    });
    const bad = "{ not json";
    fireEvent.change(screen.getByLabelText("批量导入插件包文件"), {
      target: { files: [makeFile(packA, "pack-a.json"), makeFile(packB, "pack-b.json"), makeFile(bad, "bad.json")] },
    });

    await waitFor(() => expect(api.importMarketplacePlugin).toHaveBeenCalledTimes(2));
    expect(api.importMarketplacePlugin).toHaveBeenNthCalledWith(1, expect.objectContaining({
      id: "pack-a", name: "批量包甲", prompts: [{ title: "模板甲", content: "正文甲" }], knowledgeCards: [],
    }));
    expect(api.importMarketplacePlugin).toHaveBeenNthCalledWith(2, expect.objectContaining({
      id: "pack-b", name: "批量包乙",
      knowledgeCards: [{ title: "知识卡乙", content: "知识卡正文" }],
    }));
    expect(await screen.findByText(/已批量导入 2 个插件包/)).toHaveTextContent("批量包甲、批量包乙");
    expect(screen.getByRole("alert")).toHaveTextContent("1 个文件导入失败");
    expect(screen.getByRole("alert")).toHaveTextContent("bad.json");
  });

  it("exports a pack as a shareable JSON file", async () => {
    const createObjectURL = vi.fn(() => "blob:shimo-pack");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectURL, configurable: true });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(marketView()),
      exportMarketplacePack: vi.fn().mockResolvedValue({
        schemaVersion: 1, id: "suspense-starter", name: "悬疑开篇模板包", version: "1.0.0",
        kind: "template", tags: ["悬疑"],
        prompts: [{ title: "悬疑黄金三章大纲", content: "提示词正文" }],
        knowledgeCards: [{ title: "悬念钩子清单", content: "知识卡正文" }],
      }),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    await userEvent.click(await screen.findByRole("button", { name: /悬疑开篇模板包（点击展开详情）/ }));
    await userEvent.click(screen.getByRole("button", { name: "导出 JSON" }));
    await waitFor(() => expect(api.exportMarketplacePack).toHaveBeenCalledWith("suspense-starter"));
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/已导出「悬疑开篇模板包」/)).toBeInTheDocument();
    clickSpy.mockRestore();
  });

  it("collapses long descriptions into short cards and toggles details on click", async () => {
    const longDescription = "这是一段很长的技能介绍，用来验证常规展示只保留简短摘要，不会把所有说明性文字全部铺在卡片上，只有点击图片卡之后才会展开看到完整说明。";
    const view = marketView({
      packs: [{
        ...marketView().packs[0],
        description: longDescription,
      }],
    });
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(view),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    const card = await screen.findByRole("article");
    expect(within(card).getByText(/这是一段很长的技能介绍/)).toBeInTheDocument();
    expect(within(card).queryByText(longDescription)).not.toBeInTheDocument();
    expect(within(card).queryByText("包含内容")).not.toBeInTheDocument();

    await userEvent.click(within(card).getByRole("button", { name: /点击展开详情）/ }));
    expect(within(card).getByText(longDescription)).toBeInTheDocument();
    expect(within(card).getByText("包含内容")).toBeInTheDocument();
    expect(within(card).getByText("悬疑黄金三章大纲")).toBeInTheDocument();

    await userEvent.click(within(card).getByRole("button", { name: /点击收起详情）/ }));
    expect(within(card).queryByText(longDescription)).not.toBeInTheDocument();
    expect(within(card).queryByText("包含内容")).not.toBeInTheDocument();
  });

  it("generates a skill pack preview, keeps author edits and saves it to the library", async () => {
    let view = marketView();
    const generated = {
      package: {
        schemaVersion: 1, id: "skill-abc12345", name: "黄金三章钩子设计", version: "1.0.0", author: "",
        description: "让前三章每章结尾都留住读者", kind: "pack", tags: ["开篇", "钩子"],
        prompts: [{ title: "三章钩子模板", category: "大纲", content: "提示词正文" }],
        knowledgeCards: [{ title: "钩子检查清单", tag: "钩子", content: "知识卡正文" }],
      },
      model: "deepseek-chat", latencyMs: 900, totalTokens: 520, estimatedCostCny: 0.01,
      note: "这是预览，还没有保存。",
    };
    const api = {
      getMarketplace: vi.fn().mockImplementation(async () => view),
      generateSkillPack: vi.fn().mockResolvedValue(generated),
      importMarketplacePlugin: vi.fn().mockResolvedValue(view),
      installMarketplacePack: vi.fn().mockImplementation(async () => {
        view = marketView();
        return { packId: "skill-abc12345", promptsAdded: 1, cardsAdded: 1, installedAt: "2026-12-27T00:00:00Z" };
      }),
    } as unknown as WorkbenchApi;
    const onLibraryChanged = vi.fn();
    render(<MarketDialog open onClose={() => {}} api={api} onLibraryChanged={onLibraryChanged} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("button", { name: "AI 生成技能包" }));
    await userEvent.type(screen.getByLabelText("技能需求描述"), "开篇钩子设计");
    await userEvent.click(screen.getByRole("button", { name: "生成技能包" }));
    await waitFor(() => expect(api.generateSkillPack).toHaveBeenCalledWith(
      { idea: "开篇钩子设计" },
      expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() }),
    ));
    expect(await screen.findByLabelText("技能名")).toHaveValue("黄金三章钩子设计");
    expect(screen.getByText("这是预览，还没有保存。")).toBeInTheDocument();

    // 作者在预览里改名、删掉知识卡，再保存
    await userEvent.clear(screen.getByLabelText("技能名"));
    await userEvent.type(screen.getByLabelText("技能名"), "我的钩子技能");
    await userEvent.click(screen.getByRole("button", { name: "删除知识卡" }));
    await userEvent.click(screen.getByRole("button", { name: "保存并安装" }));

    await waitFor(() => expect(api.importMarketplacePlugin).toHaveBeenCalledWith(expect.objectContaining({
      id: "skill-abc12345",
      name: "我的钩子技能",
      description: "让前三章每章结尾都留住读者",
      tags: ["开篇", "钩子"],
      prompts: [{ title: "三章钩子模板", category: "大纲", content: "提示词正文" }],
      knowledgeCards: [],
    })));
    await waitFor(() => expect(api.installMarketplacePack).toHaveBeenCalledWith("skill-abc12345"));
    expect(onLibraryChanged).toHaveBeenCalled();
    expect(screen.getByText(/已保存并安装「我的钩子技能」/)).toBeInTheDocument();
  });
});