import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { CostLedgerOperation, CostLedgerView } from "../types";

interface CostLedgerSummaryProps {
  projectId?: string;
  /** Standalone creative studio ledger (app-level, not attached to a project). */
  studio?: boolean;
  api: WorkbenchApi;
  /** Change this token after a generation so the ledger summary refetches. */
  refreshKey?: unknown;
  /** Read-only projects may view the budget but not change its caps. */
  readOnly?: boolean;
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
 * The same document stores the optional daily/monthly AI budget caps: reaching
 * 80% warns, reaching 100% blocks further paid generations until raised.
 */
export function CostLedgerSummary({
  projectId, studio = false, api, refreshKey, readOnly = false,
}: CostLedgerSummaryProps) {
  const [ledger, setLedger] = useState<CostLedgerView | null>(null);
  const [error, setError] = useState("");
  const [dailyInput, setDailyInput] = useState("");
  const [monthlyInput, setMonthlyInput] = useState("");
  const [savingBudget, setSavingBudget] = useState(false);
  const [budgetError, setBudgetError] = useState("");
  const [budgetNotice, setBudgetNotice] = useState("");

  const enabled = studio || Boolean(projectId);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    setError("");
    const request = studio
      ? (typeof api.getCreativeStudioCostLedger === "function"
        ? api.getCreativeStudioCostLedger() : null)
      : api.getCostLedger(projectId!);
    if (!request) return;
    request
      .then((next) => {
        if (!alive) return;
        setLedger(next);
        setDailyInput(toInput(next.budget?.dailyLimitCny));
        setMonthlyInput(toInput(next.budget?.monthlyLimitCny));
      })
      .catch((err) => { if (alive) setError(messageOf(err, "成本台账读取失败。")); });
    return () => { alive = false; };
  }, [api, projectId, studio, enabled, refreshKey]);

  const saveBudget = async () => {
    if (readOnly || !enabled) return;
    setBudgetError("");
    setBudgetNotice("");
    const daily = parseLimit(dailyInput);
    const monthly = parseLimit(monthlyInput);
    if (daily === undefined || monthly === undefined) {
      setBudgetError("预算上限需为大于 0 的数字，留空表示不限制。");
      return;
    }
    setSavingBudget(true);
    try {
      const next = studio
        ? await api.saveCreativeStudioBudget({ dailyLimitCny: daily, monthlyLimitCny: monthly })
        : await api.saveCostBudget(projectId!, { dailyLimitCny: daily, monthlyLimitCny: monthly });
      setLedger(next);
      setDailyInput(toInput(next.budget?.dailyLimitCny));
      setMonthlyInput(toInput(next.budget?.monthlyLimitCny));
      setBudgetNotice("预算已保存。");
    } catch (err) {
      setBudgetError(messageOf(err, "预算保存失败。"));
    } finally {
      setSavingBudget(false);
    }
  };

  if (!enabled) return null;

  const scopeLabel = studio ? "独立灵感" : "本作品";
  const totals = ledger?.totals;
  const recent = ledger ? ledger.entries.slice(0, 5) : [];
  const budget = ledger?.budget;

  return (
    <div className="cost-ledger" aria-label="成本台账">
      <h5>成本台账（已持久化）</h5>
      {error && <p className="s1-error" role="alert">{error}</p>}
      {!ledger && !error && <p className="s1-hint">正在读取成本台账…</p>}
      {ledger && totals && (
        <>
          <p className="s1-hint">
            {scopeLabel}累计调用 {totals.calls} 次 · 失败 {totals.failedCalls} 次 · {totals.totalTokens} token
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
          {budget && (
            <div className="cost-budget" aria-label="AI 预算">
              <h6>AI 预算上限（{scopeLabel}）</h6>
              <p className="s1-hint">
                今日已用 ¥{budget.todayCostCny.toFixed(4)}（上限 {limitText(budget.dailyLimitCny)}）
                · 本月已用 ¥{budget.monthCostCny.toFixed(4)}（上限 {limitText(budget.monthlyLimitCny)}）
              </p>
              {budget.message && (
                <p
                  className={budget.level === "exceeded" ? "s1-error" : "cost-budget-warn"}
                  role={budget.level === "exceeded" ? "alert" : "status"}
                >
                  {budget.message}
                </p>
              )}
              <div className="cost-budget-fields">
                <label>日预算（元）
                  <input
                    value={dailyInput}
                    onChange={(e) => setDailyInput(e.target.value)}
                    placeholder="不限制"
                    inputMode="decimal"
                    aria-label="日预算（元）"
                    disabled={readOnly}
                  />
                </label>
                <label>月预算（元）
                  <input
                    value={monthlyInput}
                    onChange={(e) => setMonthlyInput(e.target.value)}
                    placeholder="不限制"
                    inputMode="decimal"
                    aria-label="月预算（元）"
                    disabled={readOnly}
                  />
                </label>
              </div>
              <div className="s1-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void saveBudget()}
                  disabled={savingBudget || readOnly}
                >
                  {savingBudget ? "保存中…" : "保存预算"}
                </button>
                {budgetNotice && <span className="s1-hint">{budgetNotice}</span>}
              </div>
              {budgetError && <p className="s1-error" role="alert">{budgetError}</p>}
            </div>
          )}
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

function limitText(value: number | null | undefined): string {
  return value == null ? "不限制" : `¥${value}`;
}

function toInput(value: number | null | undefined): string {
  return value == null ? "" : String(value);
}

/** "" -> null (no cap); positive finite number -> value; anything else invalid. */
function parseLimit(raw: string): number | null | undefined {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed <= 0) return undefined;
  return parsed;
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}