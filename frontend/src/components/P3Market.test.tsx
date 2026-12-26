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
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    expect(screen.getByText("悬疑开篇模板包")).toBeInTheDocument();
    expect(screen.getByText(/已安装 1 个包/)).toBeInTheDocument();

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
    await userEvent.click(within(customCard).getByRole("button", { name: "移除插件包" }));
    await userEvent.click(within(customCard).getByRole("button", { name: "确认移除" }));
    await waitFor(() => expect(api.deleteMarketplacePlugin).toHaveBeenCalledWith("my-pack"));
  });

  it("opens the market from the prompt module", async () => {
    const api = {
      listPrompts: vi.fn().mockResolvedValue([]),
      getMarketplace: vi.fn().mockResolvedValue(marketView()),
    } as unknown as WorkbenchApi;
    render(<PromptModule api={api} project={null} />);
    await waitFor(() => expect(api.listPrompts).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: "模板与插件市场" }));
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    expect(screen.getByRole("dialog", { name: "模板与插件市场" })).toBeInTheDocument();
  });
});