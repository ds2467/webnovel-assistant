import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  MarketplaceView, Project, SubmissionDocument, SubmissionRecord,
} from "../types";
import { MarketDialog } from "./MarketDialog";
import { PromptModule } from "./PromptModule";
import { SubmissionDialog } from "./SubmissionDialog";
import { WorkbenchMoreMenu } from "./WorkbenchMoreMenu";

const project: Project = { projectId: "p-1", name: "雾都余烬" };
const record: SubmissionRecord = {
  id: "sub-123456abcdef", platform: "番茄小说", channel: "作者后台", target: "编辑青禾",
  status: "submitted", submittedAt: "2026-12-20T00:00:00Z", responseAt: null,
  wordCount: 52000, materials: ["前三章", "大纲"], notes: "等待初审",
  createdAt: "2026-12-20T00:00:00Z", updatedAt: "2026-12-20T00:00:00Z",
};

function doc(items: SubmissionRecord[]): SubmissionDocument {
  return { schemaVersion: 1, items, updatedAt: "2026-12-20T00:00:00Z" };
}

function marketView(overrides: Partial<MarketplaceView> = {}): MarketplaceView {
  return {
    packs: [
      {
        id: "suspense-starter", name: "悬疑开篇模板包", version: "1.0.0",
        author: "拾墨官方", description: "悬疑开篇模板与线索检查卡", kind: "template",
        tags: ["悬疑", "开篇"], promptCount: 2, cardCount: 2,
        promptTitles: ["悬疑黄金三章大纲", "雨夜开场氛围描写"],
        cardTitles: ["悬念钩子清单", "线索公平性检查"],
        builtin: true, installed: false, installedAt: null,
      },
    ],
    installedCount: 0, promptCount: 0, cardCount: 0,
    ...overrides,
  };
}

describe("P3-27 submission dialog", () => {
  it("creates, edits, filters and deletes a submission record", async () => {
    const api = {
      listSubmissions: vi.fn().mockResolvedValue(doc([])),
      createSubmission: vi.fn().mockResolvedValue(doc([record])),
      updateSubmission: vi.fn().mockResolvedValue(doc([{
        ...record, status: "reviewing", updatedAt: "2026-12-22T00:00:00Z",
      }])),
      deleteSubmission: vi.fn().mockResolvedValue(doc([])),
    } as unknown as WorkbenchApi;
    render(<SubmissionDialog open onClose={() => {}} project={project} api={api} />);
    await waitFor(() => expect(api.listSubmissions).toHaveBeenCalledWith("p-1"));
    expect(screen.getByText(/还没有投稿记录/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("投稿平台"), "番茄小说");
    await userEvent.type(screen.getByLabelText("投稿渠道"), "作者后台");
    await userEvent.type(screen.getByLabelText("对接编辑"), "编辑青禾");
    await userEvent.selectOptions(screen.getByLabelText("投稿状态"), "submitted");
    fireEvent.change(screen.getByLabelText("投稿日期"), { target: { value: "2026-12-20" } });
    await userEvent.type(screen.getByLabelText("字数"), "52000");
    await userEvent.type(screen.getByLabelText("投稿材料"), "前三章、大纲");
    await userEvent.type(screen.getByLabelText("备注"), "等待初审");
    await userEvent.click(screen.getByRole("button", { name: /添加投稿/ }));

    await waitFor(() => expect(api.createSubmission).toHaveBeenCalledWith("p-1", {
      platform: "番茄小说", channel: "作者后台", target: "编辑青禾",
      status: "submitted", submittedAt: "2026-12-20T00:00:00Z", responseAt: null,
      wordCount: 52000, materials: ["前三章", "大纲"], notes: "等待初审",
    }));
    expect(screen.getByText("番茄小说")).toBeInTheDocument();
    const firstCard = screen.getByText("番茄小说").closest("article")!;
    expect(within(firstCard).getByText("已投稿")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "编辑" }));
    expect(screen.getByLabelText("投稿平台")).toHaveValue("番茄小说");
    await userEvent.selectOptions(screen.getByLabelText("投稿状态"), "reviewing");
    await userEvent.click(screen.getByRole("button", { name: /保存修改/ }));
    await waitFor(() => expect(api.updateSubmission).toHaveBeenCalledWith(
      "p-1", record.id, expect.objectContaining({ status: "reviewing", platform: "番茄小说" }),
    ));
    expect(screen.getByText(/审稿中 1/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /审稿中 1/ }));
    const filteredCard = screen.getByText("番茄小说").closest("article")!;
    expect(within(filteredCard).getByText("审稿中")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "删除" }));
    await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(api.deleteSubmission).toHaveBeenCalledWith("p-1", record.id));
    expect(screen.getByText(/还没有投稿记录/)).toBeInTheDocument();
  });

  it("shows submission entry in the workbench more menu", async () => {
    const onOpenSubmissions = vi.fn();
    render(<WorkbenchMoreMenu
      status="saved" recoveryCount={0} recoveryChapters={0} recoveryBody=""
      onAdoptRecovery={() => {}} snapshots={[]} snapshotLoading={false}
      rollbackDisabled={false} onCreateSnapshot={() => {}} onRollbackSnapshot={() => {}}
      chapterId="c-1" chapterBody="正文" candidates={[]} candidateLoading={false}
      candidateBusy={false} candidateAdoptDisabled={false}
      onCreateCandidate={async () => true} onAdoptCandidate={() => {}}
      onDismissCandidate={() => {}} onRollbackCandidate={() => {}}
      onOpenTools={() => {}} onOpenArchive={() => {}} onOpenExport={() => {}}
      onOpenSubmissions={onOpenSubmissions} />);
    await userEvent.click(screen.getByRole("button", { name: "更多功能" }));
    await userEvent.click(screen.getByText("投稿管理"));
    expect(onOpenSubmissions).toHaveBeenCalled();
  });
});

describe("P3-28 template and plugin market", () => {
  it("installs, uninstalls and imports a declarative plugin package", async () => {
    let view = marketView();
    const installedPack = { ...view.packs[0], installed: true, installedAt: "2026-12-22T00:00:00Z" };
    const api = {
      getMarketplace: vi.fn().mockImplementation(async () => view),
      installMarketplacePack: vi.fn().mockImplementation(async () => {
        view = marketView({
          packs: [installedPack], installedCount: 1, promptCount: 2, cardCount: 2,
        });
        return { packId: "suspense-starter", promptsAdded: 2, cardsAdded: 2, installedAt: "2026-12-22T00:00:00Z" };
      }),
      uninstallMarketplacePack: vi.fn().mockImplementation(async () => {
        view = marketView();
        return { packId: "suspense-starter", promptsRemoved: 2, cardsRemoved: 2 };
      }),
      importMarketplacePlugin: vi.fn().mockImplementation(async () => {
        view = marketView({
          packs: [
            ...marketView().packs,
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
        view = marketView();
        return view;
      }),
    } as unknown as WorkbenchApi;
    const onLibraryChanged = vi.fn();
    render(<MarketDialog open onClose={() => {}} api={api} onLibraryChanged={onLibraryChanged} />);
    await waitFor(() => expect(api.getMarketplace).toHaveBeenCalled());
    expect(screen.getByText("悬疑开篇模板包")).toBeInTheDocument();

    await userEvent.click(within(screen.getByRole("article")).getByRole("button", { name: "安装" }));
    await waitFor(() => expect(api.installMarketplacePack).toHaveBeenCalledWith("suspense-starter"));
    expect(screen.getByText(/已安装「悬疑开篇模板包」/)).toBeInTheDocument();
    expect(onLibraryChanged).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: /卸载/ }));
    await userEvent.click(screen.getByRole("button", { name: "确认卸载" }));
    await waitFor(() => expect(api.uninstallMarketplacePack).toHaveBeenCalledWith("suspense-starter"));
    expect(screen.getByText(/已卸载「悬疑开篇模板包」/)).toBeInTheDocument();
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
    const customCard = screen.getByText("本地测试包").closest("article")!;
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