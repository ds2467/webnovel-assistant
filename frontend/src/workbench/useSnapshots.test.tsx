import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { Snapshot } from "../types";
import { useSnapshots } from "./useSnapshots";

describe("useSnapshots", () => {
  it("test_切换章节_旧快照响应不覆盖新章节", async () => {
    const resolvers = new Map<string, (items: Snapshot[]) => void>();
    const api = {
      listSnapshots: vi.fn((_projectId: string, chapterId: string) => (
        new Promise<Snapshot[]>((resolve) => resolvers.set(chapterId, resolve))
      )),
    } as unknown as WorkbenchApi;
    const first = { snapshotId: "snapshot-1" } as Snapshot;
    const second = { snapshotId: "snapshot-2" } as Snapshot;
    const editor = {
      readOnly: false, status: "saved", fileHash: "hash", body: "正文", save: vi.fn(),
    };
    const { result, rerender } = renderHook(
      ({ selectedId }) => useSnapshots({
        api,
        projectId: "p-1",
        selectedId,
        selected: selectedId ? { id: selectedId } : null,
        editor,
        rollbackDisabled: false,
        navigationBusy: false,
        setNavigationBusy: vi.fn(),
        setReloadNonce: vi.fn(),
        onCompareSnapshot: vi.fn(),
      }),
      { initialProps: { selectedId: "chapter-1" as string | null } },
    );
    await waitFor(() => expect(api.listSnapshots).toHaveBeenCalledWith("p-1", "chapter-1"));

    rerender({ selectedId: "chapter-2" });
    await waitFor(() => expect(api.listSnapshots).toHaveBeenCalledWith("p-1", "chapter-2"));
    await act(async () => { resolvers.get("chapter-2")?.([second]); });
    await waitFor(() => expect(result.current.snapshots).toEqual([second]));

    await act(async () => { resolvers.get("chapter-1")?.([first]); });
    expect(result.current.snapshots).toEqual([second]);
    expect(result.current.snapshotLoading).toBe(false);
    expect(result.current.snapshotError).toBe("");
  });
});
