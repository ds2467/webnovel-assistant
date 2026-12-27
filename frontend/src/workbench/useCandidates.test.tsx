import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { CandidateView } from "../types";
import { useCandidates } from "./useCandidates";

describe("useCandidates", () => {
  it("test_切换章节_旧候选响应不覆盖新章节", async () => {
    const resolvers = new Map<string, (items: CandidateView[]) => void>();
    const api = {
      listCandidates: vi.fn((_projectId: string, chapterId: string) => (
        new Promise<CandidateView[]>((resolve) => resolvers.set(chapterId, resolve))
      )),
    } as unknown as WorkbenchApi;
    const first = { candidate: { candidateId: "candidate-1" } } as CandidateView;
    const second = { candidate: { candidateId: "candidate-2" } } as CandidateView;
    const editor = {
      readOnly: false, status: "saved", fileHash: "hash", body: "正文", save: vi.fn(),
    };
    const { result, rerender } = renderHook(
      ({ selectedId }) => useCandidates({
        api,
        projectId: "p-1",
        selectedId,
        selected: selectedId ? { id: selectedId } : null,
        editor,
        rollbackDisabled: false,
        setReloadNonce: vi.fn(),
        refreshSnapshots: vi.fn().mockResolvedValue(undefined),
      }),
      { initialProps: { selectedId: "chapter-1" as string | null } },
    );
    await waitFor(() => expect(api.listCandidates).toHaveBeenCalledWith("p-1", "chapter-1"));

    rerender({ selectedId: "chapter-2" });
    await waitFor(() => expect(api.listCandidates).toHaveBeenCalledWith("p-1", "chapter-2"));
    await act(async () => { resolvers.get("chapter-2")?.([second]); });
    await waitFor(() => expect(result.current.candidates).toEqual([second]));

    await act(async () => { resolvers.get("chapter-1")?.([first]); });
    expect(result.current.candidates).toEqual([second]);
    expect(result.current.candidateLoading).toBe(false);
    expect(result.current.candidateError).toBe("");
  });
});
