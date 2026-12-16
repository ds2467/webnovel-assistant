import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ConnectionCheckResult,
  ContextPreview,
  DraftGenerateResult,
  ModelConfigView,
} from "../types";

interface DraftWorkspaceProps {
  projectId: string;
  chapter: ChapterMetadata | null;
  api: WorkbenchApi;
  readOnly: boolean;
}

const READINESS_LABEL: Record<string, string> = {
  insufficient: "依据不足",
  provisional: "初步画像",
  ready: "样本充足",
};

/**
 * 2.0 A11 candidate-draft workspace. The author sees exactly what would be sent
 * (A14), opts in per generation, and the result becomes an AI candidate that
 * never touches the manuscript until the usual adoption step (A9).
 */
export function DraftWorkspace({ projectId, chapter, api, readOnly }: DraftWorkspaceProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [result, setResult] = useState<DraftGenerateResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<ConnectionCheckResult | null>(null);

  // Model settings (technical switch, no author-facing provider picker).
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [showConfig, setShowConfig] = useState(false);

  const [instruction, setInstruction] = useState("");
  const [maxChars, setMaxChars] = useState(1200);
  const [consent, setConsent] = useState(false);

  const reload = useCallback(async () => {
    try {
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        chapter ? api.getDraftContextPreview(projectId, chapter.id) : Promise.resolve(null),
      ]);
      setConfig(cfg);
      setBaseUrl(cfg.baseUrl);
      setModel(cfg.model);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取草稿配置失败。"));
    }
  }, [api, projectId, chapter]);

  useEffect(() => { void reload(); }, [reload]);

  const saveConfig = async () => {
    if (readOnly) return;
    setBusy(true); setError("");
    try {
      const next = await api.saveModelConfig({
        provider: config?.provider ?? "deepseek",
        baseUrl: baseUrl.trim(),
        model: model.trim(),
        ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
      });
      setConfig(next);
      setApiKey("");
      setShowConfig(false);
    } catch (err) {
      setError(messageOf(err, "模型配置保存失败。"));
    } finally {
      setBusy(false);
    }
  };

  const check = async () => {
    setChecking(true); setError(""); setCheckResult(null);
    try {
      setCheckResult(await api.checkModelConnection());
    } catch (err) {
      setError(messageOf(err, "连通性检查失败。"));
    } finally {
      setChecking(false);
    }
  };

  const generate = async () => {
    if (readOnly || !chapter) return;
    if (!consent) { setError("请确认发送本次上下文后再生成。"); return; }
    setBusy(true); setError(""); setResult(null);
    try {
      const next = await api.generateDraft(projectId, {
        chapterId: chapter.id,
        instruction: instruction.trim(),
        maxChars,
        consentSendContext: true,
      });
      setResult(next);
    } catch (err) {
      setError(messageOf(err, "草稿生成失败，请检查模型配置后重试。"));
    } finally {
      setBusy(false);
    }
  };

  if (!chapter) {
    return <section className="s1-section"><p className="s1-empty">请先打开一章正文，再生成候选草稿。</p></section>;
  }

  return (
    <section className="s1-section" aria-label="候选草稿">
      <div className="s1-section-heading">
        <h4>候选草稿 · {chapter.title}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>

      {showConfig && <div className="s1-config-box">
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
      </div>}

      <div>
        <p className="s1-hint">以下内容会发送给模型；正文原稿不会外发。你也可以在「风格」页签补充风格样本与禁用词。</p>
        <div className="s1-context-list" aria-label="上下文预览">
          {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
            <details key={block.key} className="s1-context-block">
              <summary>{block.label}（{block.chars} 字）</summary>
              <p>{block.text}</p>
            </details>
          )) : <p className="s1-hint">暂无可用上下文，请先补充本章大纲或设定。</p>}
        </div>
        {preview && <p className="s1-hint">合计约 {preview.totalChars} 字 / {preview.estimatedPromptTokens} token；包含正文原稿：{preview.containsManuscript ? "是" : "否"}。</p>}
      </div>

      <label>附加要求（可选）
        <input value={instruction} onChange={(e) => setInstruction(e.target.value)}
          placeholder="例如：冷静克制、对话多一点" aria-label="附加要求" maxLength={500} />
      </label>
      <label>篇幅上限（字）
        <input type="number" value={maxChars} onChange={(e) => setMaxChars(Number(e.target.value) || 1200)}
          min={200} max={4000} aria-label="篇幅上限" />
      </label>
      <label className="s1-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} aria-label="确认发送上下文" />
        我确认发送上述上下文用于生成本章草稿
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void generate()}
          disabled={busy || readOnly || !config?.keyConfigured || !consent}>
          {busy ? "生成中…" : "生成候选草稿"}
        </button>
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>

      {error && <p className="s1-error" role="alert">{error}</p>}

      {result && <div className="s1-result" aria-label="生成结果">
        <h4>生成结果（已存入候选，正文未改动）</h4>
        <p className="s1-hint">
          模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          {result.readinessLevel && ` · 风格依据：${READINESS_LABEL[result.readinessLevel] ?? result.readinessLevel}`}
        </p>
        <pre className="s1-draft-text">{result.text}</pre>
        {result.filteredHits.length > 0 && <p className="s1-warn" role="status">
          提交前过滤：发现 {result.filteredHits.length} 处禁用词（{result.filteredHits.map((h) => h.term).join("、")}）。采纳前请人工核对。
        </p>}
        {result.note && <p className="s1-hint">{result.note}</p>}
        <p className="s1-hint">草稿已存入「候选」面板，可查看差异、采纳或忽略；采纳前正文不会被修改。</p>
      </div>}
    </section>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}
