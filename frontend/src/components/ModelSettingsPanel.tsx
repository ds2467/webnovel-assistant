import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ConnectionCheckResult, ModelConfigView } from "../types";
import { CostLedgerSummary } from "./CostLedgerSummary";

interface ModelSettingsPanelProps {
  api: WorkbenchApi;
  readOnly: boolean;
  config: ModelConfigView | null;
  onConfigChange: (config: ModelConfigView) => void;
  /** Project for the persistent A15 cost ledger summary. */
  projectId?: string;
  /** Bump to refetch the ledger after a generation call. */
  ledgerRefresh?: unknown;
}

/**
 * Shared model-settings form used by the right-rail assistant tabs (draft,
 * continuation, review). It is a technical switch, not a model marketplace:
 * one OpenAI-compatible endpoint + masked key label; the key is write-only.
 */
export function ModelSettingsPanel({
  api, readOnly, config, onConfigChange, projectId, ledgerRefresh,
}: ModelSettingsPanelProps) {
  const [baseUrl, setBaseUrl] = useState(config?.baseUrl ?? "");
  const [model, setModel] = useState(config?.model ?? "");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<ConnectionCheckResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (config) {
      setBaseUrl(config.baseUrl);
      setModel(config.model);
    }
  }, [config]);

  const saveConfig = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      const next = await api.saveModelConfig({
        provider: config?.provider ?? "deepseek",
        baseUrl: baseUrl.trim(),
        model: model.trim(),
        ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
      });
      onConfigChange(next);
      setApiKey("");
    } catch (err) {
      setError(messageOf(err, "模型配置保存失败。"));
    } finally {
      setBusy(false);
    }
  };

  const check = async () => {
    setChecking(true);
    setError("");
    setCheckResult(null);
    try {
      setCheckResult(await api.checkModelConnection());
    } catch (err) {
      setError(messageOf(err, "连通性检查失败。"));
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="s1-config-box">
      <p className="s1-hint">密钥只保存在本机应用数据目录，不进书库、不进备份、不进日志。接口地址与模型名可按需要调整。</p>
      <label>接口地址
        <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} aria-label="接口地址" />
      </label>
      <label>模型名
        <input value={model} onChange={(e) => setModel(e.target.value)} aria-label="模型名" />
      </label>
      <label>API Key {config?.keyConfigured ? `（已配置 ${config.keyLabel}）` : ""}
        <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
          placeholder={config?.keyConfigured ? "留空则保留原密钥" : "sk-..."} aria-label="API Key" />
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void saveConfig()} disabled={busy || readOnly}>保存配置</button>
        <button type="button" className="secondary-button" onClick={() => void check()} disabled={checking}>{checking ? "检查中…" : "连通性检查"}</button>
      </div>
      {checkResult && <p className="s1-hint">{checkResult.ok ? `连接正常（${checkResult.latencyMs}ms）` : `${checkResult.message}`}</p>}
      {error && <p className="s1-error" role="alert">{error}</p>}
      <CostLedgerSummary projectId={projectId} api={api} refreshKey={ledgerRefresh} readOnly={readOnly} />
    </div>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}
