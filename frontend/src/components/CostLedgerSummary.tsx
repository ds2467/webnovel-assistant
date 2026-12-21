import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { CostLedgerOperation, CostLedgerView } from "../types";

interface CostLedgerSummaryProps {
  projectId?: string;
  api: WorkbenchApi;
  /** Change this token after a generation so the ledger summary refetches. */
  refreshKey?: unknown;
}

const OP_LABEL: Record<CostLedgerOperation, string> = {
  draft: "草稿",
  continue: "续写",
  review: "审查",
  outline: "细纲",
  deflavor: "去味",
  rewrite: "选区改写",
  book_meta: "书名/简介",
  emergence: "世界涌现",
  creative: "创意工具箱",
  book_analysis: "拆书",
};

const OP_ORDER: CostLedgerOperation[] = [
  "draft", "continue", "review", "outline", "deflavor", "rewrite", "book_meta", "emergence",
  "creative", "book_analysis",
];

/**
 * 2.0 A15 persistent cost ledger summary shown inside the shared model settings
 * panel. Totals come from the journaled 12-索引/成本台账.json document, so they
 * survive restarts; entries carry metadata only (no prompt, prose, or key).
 */
export function CostLedgerSummary({ projectId, api, refreshKey }: CostLedgerSummaryProps) {
  const [ledger, setLedger] = useState<CostLedgerView | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!projectId) return;
    let alive = true;
    setError("");
    api.getCostLedger(projectId)
      .then((next) => { if (alive) setLedger(next); })
      .catch((err) => { if (alive) setError(messageOf(err, "成本台账读取失败。")); });
    return () => { alive = false; };
  }, [api, projectId, refreshKey]);

  if (!projectId) return null;

  const totals = ledger?.totals;
  const recent = ledger ? ledger.entries.slice(0, 5) : [];

  return (
    <div className="cost-ledger" aria-label="成本台账">
      <h5>成本台账（已持久化）</h5>
      {error && <p className="s1-error" role="alert">{error}</p>}
      {!ledger && !error && <p className="s1-hint">正在读取成本台账…</p>}
      {ledger && totals && (
        <>
          <p className="s1-hint">
            本作品累计调用 {totals.calls} 次 · 失败 {totals.failedCalls} 次 · {totals.totalTokens} token
            · 约 ¥{totals.estimatedCostCny.toFixed(4)}
            {totals.lastErrorCode && ` · 最近错误码 ${totals.lastErrorCode}`}
          </p>
          <div className="cost-ledger-ops" aria-label="按动作汇总">
            {OP_ORDER.filter((op) => totals.byOperation[op]).map((op) => {
              const item = totals.byOperation[op];
              return (
                <span key={op} className="cost-op">
                  {OP_LABEL[op]} {item.calls} 次{item.failedCalls > 0 ? `（失败 ${item.failedCalls}）` : ""}
                  · {item.totalTokens} token
                </span>
              );
            })}
          </div>
          {recent.length === 0
            ? <p className="s1-hint">尚无调用记录；生成一次后这里会记下模型、token 与估算成本。</p>
            : <ul className="cost-ledger-list" aria-label="最近调用记录">
              {recent.map((entry) => (
                <li key={entry.entryId}>
                  <span>{OP_LABEL[entry.operation] ?? entry.operation}{entry.chapterId ? ` · ${entry.chapterId}` : ""}</span>
                  <span>{entry.ok
                    ? `${entry.totalTokens} token · 约 ¥${entry.estimatedCostCny.toFixed(4)}`
                    : `失败 ${entry.errorCode}`}</span>
                </li>
              ))}
              {ledger.droppedEntries > 0 && (
                <li><span>仅保留最近 {ledger.maxEntries} 条</span><span>累计统计不受影响</span></li>
              )}
            </ul>}
        </>
      )}
    </div>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}
