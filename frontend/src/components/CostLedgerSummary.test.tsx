import { render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { CostLedgerView } from "../types";
import { CostLedgerSummary } from "./CostLedgerSummary";

const ledger: CostLedgerView = {
  totals: {
    calls: 3, failedCalls: 1, promptTokens: 240, completionTokens: 80, totalTokens: 320,
    estimatedCostCny: 0.0004, lastErrorCode: "E_LLM_AUTH",
    byOperation: {
      outline: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0002 },
      deflavor: { calls: 2, failedCalls: 1, totalTokens: 160, estimatedCostCny: 0.0002 },
    },
  },
  entries: [
    { entryId: "ce-aaaaaaaaaaaa", timestamp: "2026-12-17T02:00:00Z", operation: "deflavor",
      chapterId: "c-1", model: "deepseek-chat", ok: false, errorCode: "E_LLM_AUTH",
      promptTokens: 0, completionTokens: 0, totalTokens: 0, estimatedCostCny: 0,
      latencyMs: 300, usageReported: true, attempts: 1 },
    { entryId: "ce-bbbbbbbbbbbb", timestamp: "2026-12-17T01:55:00Z", operation: "outline",
      chapterId: "c-1", model: "deepseek-chat", ok: true, errorCode: "",
      promptTokens: 120, completionTokens: 40, totalTokens: 160, estimatedCostCny: 0.0002,
      latencyMs: 700, usageReported: true, attempts: 1 },
  ],
  droppedEntries: 0, maxEntries: 200, updatedAt: "2026-12-17T02:00:00Z",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getCostLedger: vi.fn().mockResolvedValue(ledger),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_成本台账_展示累计统计与按动作汇总及最近记录", async () => {
  const api = fakeApi();
  render(<CostLedgerSummary projectId="p1" api={api} refreshKey={0} />);
  expect(await screen.findByText(/本作品累计调用 3 次 · 失败 1 次 · 320 token/)).toBeInTheDocument();
  expect(screen.getByText(/约 ¥0.0004/)).toBeInTheDocument();
  expect(screen.getByText(/最近错误码 E_LLM_AUTH/)).toBeInTheDocument();
  const ops = screen.getByLabelText("按动作汇总");
  expect(ops).toHaveTextContent("细纲 1 次· 160 token");
  expect(ops).toHaveTextContent("去味 2 次（失败 1）· 160 token");
  const recent = screen.getByLabelText("最近调用记录");
  expect(recent.children).toHaveLength(2);
  expect(recent).toHaveTextContent("去味 · c-1失败 E_LLM_AUTH");
  expect(recent).toHaveTextContent("细纲 · c-1");
  expect(recent).toHaveTextContent("160 token · 约 ¥0.0002");
  expect(api.getCostLedger).toHaveBeenCalledWith("p1");
});

it("test_成本台账_刷新令牌变化时重新读取", async () => {
  const api = fakeApi();
  const { rerender } = render(<CostLedgerSummary projectId="p1" api={api} refreshKey={0} />);
  await screen.findByText(/本作品累计调用 3 次/);
  expect(api.getCostLedger).toHaveBeenCalledTimes(1);
  rerender(<CostLedgerSummary projectId="p1" api={api} refreshKey={1} />);
  await waitFor(() => expect(api.getCostLedger).toHaveBeenCalledTimes(2));
});

it("test_成本台账_空记录给出中性提示", async () => {
  const api = fakeApi({
    getCostLedger: vi.fn().mockResolvedValue({
      ...ledger,
      totals: { calls: 0, failedCalls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0,
        estimatedCostCny: 0, lastErrorCode: "", byOperation: {} },
      entries: [],
    }),
  });
  render(<CostLedgerSummary projectId="p1" api={api} refreshKey={0} />);
  expect(await screen.findByText(/尚无调用记录/)).toBeInTheDocument();
});

it("test_成本台账_读取失败展示错误提示", async () => {
  const api = fakeApi({
    getCostLedger: vi.fn().mockRejectedValue(new Error("成本台账读取失败。")),
  });
  render(<CostLedgerSummary projectId="p1" api={api} refreshKey={0} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("成本台账读取失败。");
});
