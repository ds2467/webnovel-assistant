import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { TextCandidate } from "../types";
import { CandidatePanel } from "./CandidatePanel";

const base: TextCandidate = {
  candidateId: `cand-${"1".repeat(32)}`, chapterId: "c-1", title: "候选开头", source: "manual",
  text: "候选正文", baseFileHash: "a".repeat(64), status: "pending",
  createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
  adoption: null, rolledBackAt: null,
};

function props(overrides: Record<string, unknown> = {}) {
  return {
    candidates: [], loading: false, busy: false, readOnly: false,
    adoptDisabled: false, rollbackDisabled: false, chapterBody: "正文",
    onCreate: vi.fn().mockResolvedValue(true),
    onAdopt: vi.fn(), onDismiss: vi.fn(), onRollback: vi.fn(),
    ...overrides,
  };
}

describe("CandidatePanel", () => {
  it("test_候选面板_存入候选只调用创建并清空输入", async () => {
    const onCreate = vi.fn().mockResolvedValue(true);
    render(<CandidatePanel {...props({ onCreate })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    await userEvent.type(screen.getByLabelText("候选标题"), "新开头");
    await userEvent.type(screen.getByLabelText("候选正文"), "候选正文");
    await userEvent.click(screen.getByRole("button", { name: "存入候选" }));

    expect(onCreate).toHaveBeenCalledWith("新开头", "候选正文");
    await waitFor(() => expect(screen.getByLabelText("候选正文")).toHaveValue(""));
    expect(screen.getByLabelText("候选标题")).toHaveValue("");
  });

  it("test_候选面板_待定候选可看差异并选择追加后确认采纳", async () => {
    const onAdopt = vi.fn();
    render(<CandidatePanel {...props({ candidates: [{ candidate: base, stale: false }], onAdopt })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    await userEvent.click(screen.getByRole("button", { name: "看差异" }));
    expect(screen.getByLabelText("候选差异")).toHaveTextContent("按「替换全文」写入后的差异");

    await userEvent.click(screen.getByRole("button", { name: "采纳" }));
    await userEvent.click(screen.getByLabelText("追加到末尾"));
    const diff = screen.getByLabelText("候选差异");
    expect(diff).toHaveTextContent("按「追加到末尾」写入后的差异");
    expect(diff).toHaveTextContent("新增 2 行，删除 0 行");

    await userEvent.click(screen.getByRole("button", { name: "确认采纳" }));
    expect(onAdopt).toHaveBeenCalledWith(base.candidateId, "append");
  });

  it("test_候选面板_已采纳候选展示落盘差异并可确认回滚", async () => {
    const adopted: TextCandidate = {
      ...base, status: "adopted",
      adoption: {
        mode: "replace", adoptedAt: "2026-01-01T00:05:00Z",
        snapshotId: `snapshot-${"3".repeat(32)}`,
        beforeFileHash: "a".repeat(64), afterFileHash: "b".repeat(64),
        beforeBodyHash: "c".repeat(64), afterBodyHash: "d".repeat(64),
      },
    };
    const onRollback = vi.fn();
    render(<CandidatePanel {...props({
      candidates: [{ candidate: adopted, stale: false }], chapterBody: "新正文",
      baselineFor: vi.fn().mockReturnValue("旧正文"), onRollback,
    })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    expect(screen.getByText("已采纳")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "看差异" }));
    const diff = screen.getByLabelText("候选差异");
    expect(diff).toHaveTextContent("采纳前 → 当前正文的差异");
    expect(diff).toHaveTextContent("新增 1 行，删除 1 行");

    await userEvent.click(screen.getByRole("button", { name: "回滚采纳" }));
    await userEvent.click(screen.getByRole("button", { name: "确认回滚" }));
    expect(onRollback).toHaveBeenCalledWith(adopted.candidateId);
  });

  it("test_候选面板_过期候选提示且不可采纳", async () => {
    render(<CandidatePanel {...props({ candidates: [{ candidate: base, stale: true }] })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    expect(screen.getByText("已过期")).toBeInTheDocument();
    expect(screen.getByText(/正文已变化，此候选基于旧版/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "采纳" })).toBeDisabled();
  });

  it("test_候选面板_忽略候选调用忽略回调", async () => {
    const onDismiss = vi.fn();
    render(<CandidatePanel {...props({ candidates: [{ candidate: base, stale: false }], onDismiss })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    await userEvent.click(screen.getByRole("button", { name: "忽略" }));
    expect(onDismiss).toHaveBeenCalledWith(base.candidateId);
  });

  it("test_候选面板_截断候选只能追加到末尾", async () => {
    const onAdopt = vi.fn();
    const truncated: TextCandidate = { ...base, truncated: true };
    render(<CandidatePanel {...props({ candidates: [{ candidate: truncated, stale: false }], onAdopt })} />);

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    expect(screen.getByText("AI 输出被截断")).toBeInTheDocument();
    expect(screen.getByText(/生成时达到模型输出上限/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "采纳" }));
    expect(screen.getByLabelText("替换全文")).toBeDisabled();
    expect(screen.getByLabelText("追加到末尾")).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "确认采纳" }));
    expect(onAdopt).toHaveBeenCalledWith(truncated.candidateId, "append");
  });
});
