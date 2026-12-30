import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { MarketplaceView, OnlineMarketplaceView, OnlinePackView } from "../types";
import { MarketDialog } from "./MarketDialog";

function onlinePack(overrides: Partial<OnlinePackView> = {}): OnlinePackView {
  return {
    id: "female-lead-romance", name: "女频感情线心法包", version: "1.0.0",
    author: "拾墨官方", ownerName: "拾墨官方", description: "女频感情线推进节点",
    kind: "pack", tags: ["女频", "感情线"],
    promptCount: 2, cardCount: 6,
    promptTitles: ["感情线推进节点模板", "克制心动描写模板"],
    cardTitles: ["感情线张力清单"],
    downloads: 12, ratingAverage: 4.5, ratingCount: 2, myRating: null,
    mine: false, official: true,
    publishedAt: "2026-12-20T00:00:00Z", updatedAt: "2026-12-20T00:00:00Z",
    ...overrides,
  };
}

function onlineView(overrides: Partial<OnlineMarketplaceView> = {}): OnlineMarketplaceView {
  return {
    packs: [onlinePack()], total: 1, query: "", tag: "", sort: "hot",
    available: true, note: "", ...overrides,
  };
}

function localView(): MarketplaceView {
  return {
    packs: [{
      id: "suspense-starter", name: "悬疑开篇模板包", version: "1.0.0",
      author: "拾墨官方", description: "悬疑开篇模板与线索检查卡", kind: "template",
      tags: ["悬疑"], promptCount: 2, cardCount: 2,
      promptTitles: ["悬疑黄金三章大纲"], cardTitles: ["悬念钩子清单"],
      builtin: true, installed: true, installedAt: "2026-12-22T00:00:00Z",
    }],
    installedCount: 1, promptCount: 2, cardCount: 2,
  };
}

describe("B4 online skill plaza", () => {
  it("browses, filters, rates and installs shared online packs", async () => {
    const mine = onlinePack({
      id: "author-pack-1", name: "作者上架包", author: "石三", ownerName: "石三",
      description: "短剧钩子模板", tags: ["女频", "短剧"],
      downloads: 3, ratingAverage: 4, ratingCount: 1, myRating: 4,
      official: false, mine: true,
    });
    let view = onlineView({ packs: [onlinePack(), mine], total: 2 });
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(localView()),
      getOnlineMarketplace: vi.fn().mockImplementation(async () => view),
      rateOnlinePack: vi.fn().mockImplementation(async (packId: string, stars: number) => {
        view = {
          ...view,
          packs: view.packs.map((pack) => pack.id === packId
            ? { ...pack, myRating: stars, ratingAverage: stars, ratingCount: 1 } : pack),
        };
        return { packId, ratingAverage: stars, ratingCount: 1, myRating: stars };
      }),
      installOnlinePack: vi.fn().mockImplementation(async (packId: string) => {
        view = {
          ...view,
          packs: view.packs.map((pack) => pack.id === packId
            ? { ...pack, downloads: pack.downloads + 1 } : pack),
        };
        return {
          packId, name: "女频感情线心法包", version: "1.0.0",
          promptsAdded: 2, cardsAdded: 6, installedAt: "2026-12-31T00:00:00Z",
          downloads: 13, ratingAverage: 4, ratingCount: 1, myRating: 4,
          note: "已下载并安装到本地",
        };
      }),
    } as unknown as WorkbenchApi;
    const onLibraryChanged = vi.fn();
    render(<MarketDialog open onClose={() => {}} api={api} onLibraryChanged={onLibraryChanged} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("tab", { name: "在线广场" }));
    await waitFor(() => expect(api.getOnlineMarketplace).toHaveBeenCalledWith("", "", "hot"));
    expect(await screen.findByText("女频感情线心法包")).toBeInTheDocument();
    expect(screen.getByText(/下载 12/)).toBeInTheDocument();
    expect(screen.getByText(/★ 4.5（2 人评分）/)).toBeInTheDocument();
    expect(screen.getByText("官方内置")).toBeInTheDocument();
    expect(screen.getByText("我的上架")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "女频" }));
    await waitFor(() => expect(api.getOnlineMarketplace).toHaveBeenLastCalledWith("", "女频", "hot"));
    await userEvent.selectOptions(screen.getByLabelText("在线排序"), "rating");
    await waitFor(() => expect(api.getOnlineMarketplace).toHaveBeenLastCalledWith("", "女频", "rating"));
    await userEvent.type(screen.getByLabelText("搜索在线技能"), "感情");
    await userEvent.click(screen.getByRole("button", { name: "搜索" }));
    await waitFor(() => expect(api.getOnlineMarketplace).toHaveBeenLastCalledWith("感情", "女频", "rating"));

    const card = screen.getByText("女频感情线心法包").closest("article")!;
    await userEvent.click(within(card).getByRole("button", { name: "评分 4 星" }));
    await waitFor(() => expect(api.rateOnlinePack).toHaveBeenCalledWith("female-lead-romance", 4));
    expect(await screen.findByText(/已为「女频感情线心法包」评分 4 星/)).toBeInTheDocument();
    const refreshed = screen.getByText("女频感情线心法包").closest("article")!;
    expect(within(refreshed).getByText(/我的评分 4 星/)).toBeInTheDocument();

    await userEvent.click(within(refreshed).getByRole("button", { name: "安装" }));
    await waitFor(() => expect(api.installOnlinePack).toHaveBeenCalledWith("female-lead-romance"));
    expect(await screen.findByText(/已安装「女频感情线心法包」v1.0.0：新增 2 条提示词、6 张知识卡/))
      .toBeInTheDocument();
    expect(onLibraryChanged).toHaveBeenCalledTimes(1);
    expect(api.getMarketplace).toHaveBeenCalledTimes(2);
  });

  it("unpublishes my own online pack after confirmation and publishes a local pack", async () => {
    let view = onlineView({
      packs: [onlinePack({
        id: "author-pack-1", name: "作者上架包", author: "石三", ownerName: "石三",
        description: "短剧钩子模板", tags: ["短剧"],
        downloads: 0, ratingAverage: 0, ratingCount: 0, myRating: null,
        official: false, mine: true,
      })],
    });
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(localView()),
      getOnlineMarketplace: vi.fn().mockImplementation(async () => view),
      unpublishOnlinePack: vi.fn().mockImplementation(async (packId: string) => {
        view = onlineView({ packs: [] });
        return { packId };
      }),
      publishOnlinePack: vi.fn().mockResolvedValue({
        pack: onlinePack({
          id: "suspense-starter", name: "悬疑开篇模板包", author: "石三", ownerName: "石三",
          official: false, mine: true,
        }),
      }),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("tab", { name: "在线广场" }));
    const card = (await screen.findByText("作者上架包")).closest("article")!;
    await userEvent.click(within(card).getByRole("button", { name: /下架/ }));
    expect(api.unpublishOnlinePack).not.toHaveBeenCalled();
    await userEvent.click(within(card).getByRole("button", { name: "确认下架" }));
    await waitFor(() => expect(api.unpublishOnlinePack).toHaveBeenCalledWith("author-pack-1"));
    expect(await screen.findByText(/已从在线广场下架「作者上架包」/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "本机市场" }));
    await userEvent.click(screen.getByRole("button", { name: /悬疑开篇模板包（点击展开详情）/ }));
    await userEvent.click(screen.getByRole("button", { name: /上架到广场/ }));
    await waitFor(() => expect(api.publishOnlinePack).toHaveBeenCalledWith("suspense-starter"));
    expect(await screen.findByText(/已将「悬疑开篇模板包」v1.0.0 上架到在线广场/)).toBeInTheDocument();
  });

  it("shows the unavailable note in personal single-machine mode", async () => {
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(localView()),
      getOnlineMarketplace: vi.fn().mockResolvedValue(onlineView({
        packs: [], total: 0, available: false,
        note: "当前为个人单机模式，未连接中央服务，无法访问在线技能广场。",
      })),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("tab", { name: "在线广场" }));
    expect(await screen.findByText(/当前为个人单机模式，未连接中央服务/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "安装" })).not.toBeInTheDocument();
  });

  it("explains when the client build does not support the online plaza", async () => {
    const api = {
      getMarketplace: vi.fn().mockResolvedValue(localView()),
    } as unknown as WorkbenchApi;
    render(<MarketDialog open onClose={() => {}} api={api} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("tab", { name: "在线广场" }));
    expect(screen.getByText(/当前客户端版本不支持在线技能广场/)).toBeInTheDocument();
  });
});
