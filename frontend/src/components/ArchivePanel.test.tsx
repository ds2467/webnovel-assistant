import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ConflictCopy, Project, QuarantineItem } from "../types";
import { ArchivePanel } from "./ArchivePanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };

const copy: ConflictCopy = {
  name: "0123456789abcdef0123456789abcdef-disk.md", kind: "chapter",
  size: 2048, chapterId: "chapter-1", preview: "雨停之前，她把信折成了很小的一块。",
  modifiedAt: "2026-12-15T02:10:00Z",
};

const snapshot: ConflictCopy = {
  name: "0123456789abcdef0123456789abcdef-3.bin", kind: "journal",
  size: 512, chapterId: "chapter-1", preview: "", modifiedAt: "2026-12-15T02:11:00Z",
};

const quarantined: QuarantineItem = {
  folder: "20261215T021200Z-chapter-1", chapterId: "chapter-1",
  createdAt: "2026-12-15T02:12:00Z", files: ["chapter-1.log", "chapter-1.checkpoint.json"],
  size: 4096,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listConflictCopies: vi.fn().mockResolvedValue([copy, snapshot]),
    listQuarantine: vi.fn().mockResolvedValue([quarantined]),
    readConflictCopy: vi.fn().mockResolvedValue({
      name: copy.name, kind: "chapter", chapterId: "chapter-1",
      body: "雨停之前，她把信折成了很小的一块。", binary: false,
    }),
    disposeConflictCopies: vi.fn().mockResolvedValue({ disposed: [copy.name], failed: [] }),
    disposeQuarantine: vi.fn().mockResolvedValue({ disposed: [quarantined.folder], failed: [] }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, open = true) {
  render(<ArchivePanel open={open} onClose={() => {}} project={project} api={api}
    focusChapterId="chapter-1" />);
}

it("test_打开面板_列出两类留档并标记当前章节", async () => {
  const api = fakeApi();
  mount(api);

  await waitFor(() => expect(api.listConflictCopies).toHaveBeenCalledWith("project-1"));
  expect(api.listQuarantine).toHaveBeenCalledWith("project-1");
  // 两类写入口必须区分，否则作者无法判断哪一份是正文、哪一份是事务快照
  expect(await screen.findByText("正文副本")).toBeInTheDocument();
  expect(screen.getByText("事务快照")).toBeInTheDocument();
  expect(screen.getByText("chapter-1.log、chapter-1.checkpoint.json")).toBeInTheDocument();
  expect(screen.getByText("2 条")).toBeInTheDocument();
});

it("test_未打开面板_不发起任何读取", async () => {
  const api = fakeApi();
  mount(api, false);

  expect(api.listConflictCopies).not.toHaveBeenCalled();
  expect(api.listQuarantine).not.toHaveBeenCalled();
});

it("test_查看全文_渲染留档正文且事务快照不提供预览", async () => {
  const api = fakeApi();
  mount(api);

  await userEvent.click(await screen.findByRole("button", { name: "查看全文" }));

  await waitFor(() => expect(api.readConflictCopy)
    .toHaveBeenCalledWith("project-1", copy.name));
  const viewer = await screen.findByLabelText("留档全文");
  expect(viewer).toHaveTextContent("雨停之前，她把信折成了很小的一块。");
  // 二进制快照只能原样保留，不能伪造文本预览
  expect(screen.getAllByRole("button", { name: "查看全文" })).toHaveLength(1);
});

it("test_删除冲突副本_二次确认后才调用清理接口", async () => {
  const api = fakeApi();
  mount(api);

  const deleteButtons = await screen.findAllByRole("button", { name: "删除" });
  await userEvent.click(deleteButtons[0]);
  expect(api.disposeConflictCopies).not.toHaveBeenCalled();

  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));

  await waitFor(() => expect(api.disposeConflictCopies)
    .toHaveBeenCalledWith("project-1", "确认清理冲突副本", [copy.name]));
});

it("test_清理隔离区_传确认词与目录名", async () => {
  const api = fakeApi();
  mount(api);

  const buttons = await screen.findAllByRole("button", { name: "删除" });
  await userEvent.click(buttons[2]);
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));

  await waitFor(() => expect(api.disposeQuarantine)
    .toHaveBeenCalledWith("project-1", "确认清理隔离区", [quarantined.folder]));
});

it("test_清理被拒绝_展示服务端原因而不是静默失败", async () => {
  const api = fakeApi({
    disposeConflictCopies: vi.fn().mockRejectedValue(
      new ApiError("书库又变了，请重新加载后再试", "STALE_FILE", 409),
    ),
  });
  mount(api);

  const deleteButtons = await screen.findAllByRole("button", { name: "删除" });
  await userEvent.click(deleteButtons[0]);
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));

  expect(await screen.findByRole("alert"))
    .toHaveTextContent("书库又变了，请重新加载后再试");
});
