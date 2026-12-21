import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { ChapterMetadata, ChapterRecord, RecoveryCandidate } from "../types";
import { useChapterEditor, type EditorApi } from "./useChapterEditor";

const candidate: RecoveryCandidate = {
  chapterId: "c-1",
  body: "候选正文",
  lastAppliedSeq: 2,
  baseFileHash: "a".repeat(64),
};

const metadata: ChapterMetadata = {
  id: "c-1",
  title: "雨夜",
  volume: "卷一",
  order: 1,
  wordCount: 2,
  status: "草稿",
  lastAppliedSeq: 0,
  updatedAt: "2026-01-01T00:00:00Z",
};

const record: ChapterRecord = {
  id: "c-1",
  title: "雨夜",
  volume: "卷一",
  body: "正文",
  relativePath: "05-正文/卷一/雨夜.md",
  fileHash: "a".repeat(64),
  metadata,
};

function fakeApi(overrides: Partial<EditorApi> = {}): EditorApi {
  return {
    getChapter: vi.fn().mockResolvedValue(record),
    recoveryCandidates: vi.fn().mockResolvedValue([]),
    appendEdit: vi.fn().mockResolvedValue({
      seq: 1,
      requestHash: "request",
      resultSeq: 1,
      checksum: "checksum",
      editorRevision: 1,
    }),
    saveChapter: vi.fn().mockResolvedValue({
      fileHash: "b".repeat(64),
      contentHash: "c".repeat(64),
      lastAppliedSeq: 1,
    }),
    adoptRecovery: vi.fn().mockResolvedValue({
      fileHash: "a".repeat(64),
      contentHash: "d".repeat(64),
      lastAppliedSeq: 2,
    }),
    ...overrides,
  };
}

function renderEditor(api: EditorApi) {
  return renderHook(() => useChapterEditor({ api, projectId: "project-1", chapter: metadata }));
}

describe("useChapterEditor", () => {
  it("test_IME组词_结束之前不发送编辑", async () => {
    const api = fakeApi();
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));

    act(() => {
      result.current.startComposition();
      result.current.changeBody("正文拼");
      result.current.changeBody("正文拼音");
    });
    expect(api.appendEdit).not.toHaveBeenCalled();
    act(() => result.current.endComposition("正文拼音"));

    await waitFor(() => expect(api.appendEdit).toHaveBeenCalledTimes(1));
  });

  it("test_手动保存_先排空编辑再更新后端字数", async () => {
    const saved = { ...record, fileHash: "b".repeat(64), metadata: { ...metadata, wordCount: 4 } };
    const api = fakeApi({
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(saved),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("正文新增"));

    let savedSuccessfully = false;
    await act(async () => { savedSuccessfully = await result.current.save(); });

    expect(savedSuccessfully).toBe(true);
    const editOrder = vi.mocked(api.appendEdit).mock.invocationCallOrder[0];
    const saveOrder = vi.mocked(api.saveChapter).mock.invocationCallOrder[0];
    expect(editOrder).toBeLessThan(saveOrder);
    expect(result.current.wordCount).toBe(4);
  });

  it("test_选区替换_边界校验与强制保存", async () => {
    const api = fakeApi();
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("正文新增"));

    let accepted = false;
    act(() => { accepted = result.current.replaceRange(0, 2, "新"); });
    expect(accepted).toBe(true);
    await waitFor(() => expect(result.current.body).toBe("新新增"));
    expect(result.current.replaceRange(0, 99, "越界")).toBe(false);
    expect(result.current.replaceRange(-1, 1, "负数")).toBe(false);
    expect(result.current.replaceRange(1.5, 2, "小数")).toBe(false);
    expect(result.current.body).toBe("新新增");

    let saved = false;
    await act(async () => { saved = await result.current.save(true); });
    expect(saved).toBe(true);
    expect(api.saveChapter).toHaveBeenCalledTimes(1);
  });

  it("test_失焦与切换同时保存_共享同一次请求", async () => {
    const api = fakeApi({
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(record),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("正文新增"));

    await act(async () => {
      const first = result.current.save();
      const second = result.current.save();
      expect(second).toBe(first);
      expect(await first).toBe(true);
    });
    expect(api.saveChapter).toHaveBeenCalledTimes(1);
  });

  it("test_空闲三十秒_自动排空日志并保存", async () => {
    const api = fakeApi({
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(record),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    vi.useFakeTimers();
    try {
      act(() => result.current.changeBody("正文自动保存"));
      await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
      expect(api.saveChapter).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("test_磁盘冲突_保留草稿并停止写入", async () => {
    const api = fakeApi({
      appendEdit: vi.fn().mockRejectedValue(new ApiError("stale", "STALE_FILE", 409)),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("我的冲突草稿"));

    await waitFor(() => expect(result.current.status).toBe("conflict"));
    expect(result.current.body).toBe("我的冲突草稿");
    expect(result.current.readOnly).toBe(true);
    expect(api.saveChapter).not.toHaveBeenCalled();
  });

  it("test_恢复候选_锁定正文并展示候选内容", async () => {
    const api = fakeApi({ recoveryCandidates: vi.fn().mockResolvedValue([candidate]) });
    const { result } = renderEditor(api);

    await waitFor(() => expect(result.current.status).toBe("recovery"));
    expect(result.current.recoveryCount).toBe(1);
    expect(result.current.recoveryBody).toBe("候选正文");
    expect(result.current.body).toBe("候选正文");
    expect(result.current.wordCount).toBe(4);
    expect(result.current.readOnly).toBe(true);
  });

  it("test_恢复接管_写入书库并解除只读", async () => {
    const adopted = { ...record, body: "候选正文", metadata: { ...metadata, wordCount: 4, lastAppliedSeq: 2 } };
    const api = fakeApi({
      recoveryCandidates: vi.fn()
        .mockResolvedValueOnce([candidate])
        .mockResolvedValueOnce([]),
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(adopted),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.status).toBe("recovery"));

    let adoptedSuccessfully = false;
    await act(async () => { adoptedSuccessfully = await result.current.adoptRecovery(); });

    expect(adoptedSuccessfully).toBe(true);
    expect(api.adoptRecovery).toHaveBeenCalledWith("project-1", "c-1", "a".repeat(64));
    expect(result.current.body).toBe("候选正文");
    expect(result.current.recoveryCount).toBe(0);
    expect(result.current.readOnly).toBe(false);
    expect(result.current.wordCount).toBe(4);
  });

  it("test_恢复接管失败_保持只读并提示错误", async () => {
    const api = fakeApi({
      recoveryCandidates: vi.fn().mockResolvedValue([candidate]),
      adoptRecovery: vi.fn().mockRejectedValue(new ApiError("server", "INTERNAL", 500)),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.status).toBe("recovery"));

    await act(async () => { await result.current.adoptRecovery(); });

    expect(result.current.status).toBe("error");
    expect(result.current.readOnly).toBe(true);
  });

  it("test_项目只读门禁_禁止正文变更与写入", async () => {
    const api = fakeApi();
    const { result } = renderHook(() => useChapterEditor({
      api, projectId: "project-1", chapter: metadata, projectReadOnly: true,
    }));
    await waitFor(() => expect(result.current.status).toBe("clean"));

    act(() => result.current.changeBody("不应进入缓冲区"));
    await act(async () => { await result.current.save(); });

    expect(result.current.body).toBe("正文");
    expect(result.current.readOnly).toBe(true);
    expect(api.appendEdit).not.toHaveBeenCalled();
    expect(api.saveChapter).not.toHaveBeenCalled();
  });

  it("test_恢复数据损坏_保留磁盘正文并进入可处置状态", async () => {
    const api = fakeApi({
      recoveryCandidates: vi.fn().mockRejectedValue(
        new ApiError("base hash mismatch", "RECOVERY_BASE_HASH_MISMATCH", 409)
      ),
    });
    const { result } = renderEditor(api);

    await waitFor(() => expect(result.current.status).toBe("recovery-invalid"));
    // The authoritative disk body stays visible and diagnosable.
    expect(result.current.body).toBe("正文");
    expect(result.current.readOnly).toBe(true);
    expect(result.current.title).toBe("恢复数据需人工处置");
    expect(result.current.message).toContain("以磁盘版本为准");
  });

  it("test_只读错误码_不再误判为版本冲突", async () => {
    const api = fakeApi({
      appendEdit: vi.fn().mockRejectedValue(
        new ApiError("read only", "PROJECT_READ_ONLY", 409)
      ),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("草稿"));

    await waitFor(() => expect(result.current.status).toBe("readonly"));
    expect(result.current.body).toBe("草稿");
  });

  it("test_撤销重做_合并连续输入并支持替换后逐步回退", async () => {
    const api = fakeApi();
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    expect(result.current.canUndo).toBe(false);
    expect(result.current.canRedo).toBe(false);

    act(() => { result.current.changeBody("正文甲"); });
    act(() => { result.current.changeBody("正文甲乙"); });
    expect(result.current.canUndo).toBe(true);
    expect(result.current.canRedo).toBe(false);

    act(() => { expect(result.current.undo()).toBe(true); });
    expect(result.current.body).toBe("正文");
    expect(result.current.canUndo).toBe(false);
    expect(result.current.canRedo).toBe(true);

    act(() => { expect(result.current.redo()).toBe(true); });
    expect(result.current.body).toBe("正文甲乙");
    expect(result.current.canRedo).toBe(false);

    act(() => { expect(result.current.replaceRange(0, 2, "新章")).toBe(true); });
    expect(result.current.body).toBe("新章甲乙");
    act(() => { expect(result.current.undo()).toBe(true); });
    expect(result.current.body).toBe("正文甲乙");
  });

  it("test_只读项目禁止撤销重做", async () => {
    const api = fakeApi();
    const { result } = renderHook(() => useChapterEditor({
      api, projectId: "project-1", chapter: metadata, projectReadOnly: true,
    }));
    await waitFor(() => expect(result.current.status).toBe("clean"));
    act(() => { result.current.changeBody("不应进入缓冲区"); });
    expect(result.current.canUndo).toBe(false);
    expect(result.current.undo()).toBe(false);
    expect(result.current.redo()).toBe(false);
    expect(result.current.body).toBe("正文");
  });

  it("test_保存期间继续输入_不丢失且保存后重放", async () => {
    let resolveSave: ((value: typeof record) => void) | null = null;
    const saved = { ...record, fileHash: "b".repeat(64), metadata: { ...metadata, wordCount: 6 } };
    const api = fakeApi({
      getChapter: vi.fn()
        .mockResolvedValueOnce(record)
        .mockImplementationOnce(() => new Promise((resolve) => { resolveSave = resolve; }))
        .mockResolvedValue(saved),
    });
    const { result } = renderEditor(api);
    await waitFor(() => expect(result.current.body).toBe("正文"));
    act(() => result.current.changeBody("保存前"));

    let savePromise!: Promise<boolean>;
    await act(async () => { savePromise = result.current.save(); });
    // While the save is in flight, textarea stays editable and typing is accepted.
    expect(result.current.readOnly).toBe(false);
    act(() => result.current.changeBody("保存期间继续写"));

    await act(async () => {
      resolveSave?.(saved);
      await savePromise;
    });

    // The deferred text is replayed as a fresh edit after the new hash is known.
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalledTimes(2));
    const secondBatch = vi.mocked(api.appendEdit).mock.calls[1][2];
    expect(secondBatch.baseFileHash).toBe("b".repeat(64));
  });
});
