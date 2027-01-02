import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { WorkbenchApi } from "../api/client";
import { messageOf } from "../lib/errors";
import type { ModelConfigView, Project } from "../types";
import type { UserModelChannelView } from "../types/aiService";
import { CostLedgerSummary } from "./CostLedgerSummary";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { ModuleHeader } from "./ModuleHeader";

interface ModelSettingsModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  readOnly?: boolean;
  onContinue?: () => void;
  accountMenu?: ReactNode;
}

const DEFAULT_PRICE_IN = 1;
const DEFAULT_PRICE_OUT = 2;

function formatPrice(value: number | null | undefined, fallback: number): string {
  const amount = typeof value === "number" && Number.isFinite(value) ? value : fallback;
  return amount.toFixed(2);
}

function providerLabel(provider: string): string {
  if (provider === "deepseek") return "DeepSeek";
  if (provider === "compatible") return "OpenAI 兼容";
  return provider;
}

function channelStatusLabel(channel: UserModelChannelView): string {
  if (!channel.channelActive) return "已停用";
  switch (channel.status) {
    case "active": return "已开通";
    case "pending": return "待审批";
    case "rejected": return "已拒绝";
    case "disabled": return "已停用";
    default: return "未开通";
  }
}

/** 中心模式：把所有模型的特点介绍与 token 单价摊开展示，方便对比选择。 */
function CentralModelCatalog({ config }: { config: ModelConfigView }) {
  const channels = config.central?.channels ?? [];
  return (
    <>
      <section className="model-pricing-note" aria-label="token 花费说明">
        <h2>token 花费怎么算</h2>
        <p>按实际使用 token 计费：输入（提示词、上下文与引用）和输出（模型生成内容）分开计价，单价单位为元 / 百万 token。</p>
        <p>单次费用 = 输入 token × 输入单价 ÷ 1,000,000 + 输出 token × 输出单价 ÷ 1,000,000；每次生成完成后，结果里会显示本次消耗的 token 与预估费用。</p>
      </section>

      <h2 className="model-section-title">全部模型</h2>
      {channels.length === 0 ? (
        <p className="s1-hint mt-2">暂未配置模型。</p>
      ) : (
        <div className="model-catalog">
          {channels.map((channel) => {
            const usable = channel.status === "active" && channel.channelActive;
            const isCurrent = usable && channel.channelId === config.activeProfileId;
            return (
              <article key={channel.channelId} className={`model-card ${isCurrent ? "is-current" : ""}`}
                aria-label={channel.channelName}>
                <header className="model-card-head">
                  <div>
                    <h3>{channel.channelName}</h3>
                    <p className="model-card-id">{providerLabel(channel.provider)} · {channel.model}</p>
                  </div>
                  <div className="model-card-badges">
                    {isCurrent && <span className="model-badge is-current">当前使用</span>}
                    <span className="model-badge">{channelStatusLabel(channel)}</span>
                  </div>
                </header>
                <p className="model-card-desc">{channel.description?.trim() || "暂无详细介绍。"}</p>
                <div className="model-card-pricing" aria-label="token 单价">
                  <div>
                    <span>输入</span>
                    <strong>¥{formatPrice(channel.priceIn, DEFAULT_PRICE_IN)}</strong>
                    <small>/ 百万 token</small>
                  </div>
                  <div>
                    <span>输出</span>
                    <strong>¥{formatPrice(channel.priceOut, DEFAULT_PRICE_OUT)}</strong>
                    <small>/ 百万 token</small>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}

/**
 * 左侧一级入口「模型设置」：
 * - 客户端模式下展示全部模型的详细介绍与 token 花费标准（写作台右侧下拉框负责快速切换）；
 * - 本机模式保留接口、密钥与配置档案管理。
 */
export function ModelSettingsModule({
  api, project, readOnly = false, onContinue, accountMenu,
}: ModelSettingsModuleProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setConfig(await api.getModelConfig());
    } catch (caught) {
      setError(messageOf(caught, "模型配置读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => { void reload(); }, [reload]);

  const isCentral = config?.provider === "central";

  return (
    <div className="module-page">
      <ModuleHeader title="模型设置" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">MODEL SETTINGS</p>
              <h1>模型设置</h1>
              <p>{isCentral
                ? "查看全部模型的详细介绍与 token 花费标准；写作台右侧 AI 功能顶部的下拉框可直接切换当前使用的模型。"
                : "配置本机模型的接口、密钥与默认模型。"}</p>
            </div>
          </div>
          {error && (
            <p role="alert" className="form-error mt-4">
              {error}
              <button type="button" className="secondary-button ml-2" onClick={() => void reload()}>重试</button>
            </p>
          )}
          {!error && loading && !config && <p className="s1-hint mt-4">正在读取模型配置…</p>}
          {config && isCentral && (
            <section className="s1-section model-settings-page" aria-label="模型设置">
              <CentralModelCatalog config={config} />
              <CostLedgerSummary projectId={project?.projectId} api={api} readOnly={readOnly} />
            </section>
          )}
          {config && !isCentral && (
            <section className="s1-section model-settings-page" aria-label="模型设置">
              <ModelSettingsPanel api={api} readOnly={readOnly} config={config}
                onConfigChange={setConfig} projectId={project?.projectId} />
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
