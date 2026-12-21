import type {
  CreativeStudioDocument,
  CreativeStudioDraft,
  CreativeStudioGenerateInput,
  CreativeStudioGenerateResult,
  ReferenceSelection,
  ContextPreview,
  CostBudgetInput,
  CostLedgerView,
} from "../types";
import type { ApiRuntime } from "./core";

export const creativeMethods = {
  // Standalone creative studio (app-level idea scratchpad; no project required).
  getCreativeStudio(this: ApiRuntime): Promise<CreativeStudioDocument> {
    return this.request("/api/v1/creative/studio");
  },

  saveCreativeStudio(this: ApiRuntime, draft: CreativeStudioDraft): Promise<CreativeStudioDocument> {
    return this.request("/api/v1/creative/studio", {
      method: "PUT", body: JSON.stringify(draft),
    }, true);
  },

  previewCreativeStudio(this: ApiRuntime,
    draft: CreativeStudioDraft,
    knowledgeCardIds: string[] = [],
    selection?: ReferenceSelection,
  ): Promise<ContextPreview> {
    const body: Record<string, unknown> = { draft, knowledgeCardIds };
    if (typeof selection?.includeMemo === "boolean") body.includeMemo = selection.includeMemo;
    if (selection?.referenceEntryIds !== undefined) {
      body.referenceEntryIds = selection.referenceEntryIds;
    }
    return this.request("/api/v1/creative/studio/context-preview", {
      method: "POST", body: JSON.stringify(body),
    });
  },

  generateCreativeStudio(this: ApiRuntime, payload: CreativeStudioGenerateInput): Promise<CreativeStudioGenerateResult> {
    return this.request("/api/v1/creative/studio/generate", {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(payload),
    }, true);
  },

  // App-level studio AI ledger & budget (stored under the studio app-data root).
  getCreativeStudioCostLedger(this: ApiRuntime): Promise<CostLedgerView> {
    return this.request("/api/v1/creative/studio/cost-ledger");
  },

  saveCreativeStudioBudget(this: ApiRuntime, payload: CostBudgetInput): Promise<CostLedgerView> {
    return this.request("/api/v1/creative/studio/cost-ledger/budget", {
      method: "PUT", body: JSON.stringify(payload),
    }, true);
  },
};
