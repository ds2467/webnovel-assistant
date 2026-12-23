import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ModelMineView, UserModelChannelView } from "../types/aiService";

const STATUS_LABELS: Record<string, string> = {
  active: "已开通",
  pending: "待审批",
  rejected: "未通过",
  disabled: "已停用",
};

const PROVIDER_LABELS: Record<string, string> = {
  deepseek: "DeepSeek",
  compatible: "OpenAI 兼容",
};

interface AiServiceDialogProps {
  api: WorkbenchApi;
  onClose: () => void;
}

function formatMoney(value: number): string {
  return `¥${(value || 0).toFixed(4)}`;
}

function formatQuota(value: number | null): string {
  if (value === null || value === undefined) return "不限额（仍按实际计费）";
  return `¥${value.toFixed(2)}`;
}

function formatResetTime(value: string | null): string {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

function channelStatusText(channel: UserModelChannelView): string {
  if (!channel.channelActive) return "通道已停用";
  if (!channel.status) return "未开通";
  return STATUS_LABELS[channel.status] || channel.status;
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError || error instanceof Error) return error.message || fallback;
  return fallback;
}

/**
 * Local author-facing AI service panel (client mode): browse shared model
 * channels, submit an access request and review monthly quota/usage.
 */
export function AiServiceDialog({ api, onClose }: AiServiceDialogProps) {
  const [data, setData] = useState<ModelMineView | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState("");
  const [selectedChannelId, setSelectedChannelId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [mine, selection] = await Promise.all([
        api.getAiService(),
        api.getAiServiceChannel?.() ?? Promise.resolve({ channelId: "" }),
      ]);
      setData(mine);
      setSelectedChannelId(selection?.channelId || "");
      setError("");
    } catch (caught) {
      setError(messageOf(caught, "读取 AI 服务信息失败。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectChannel = async (channelId: string, name: string) => {
    setBusyId(channelId);
    setError("");
    setNotice("");
    try {
      const next = await api.setAiServiceChannel(channelId);
      setSelectedChannelId(next?.channelId || "");
      setNotice(
        channelId
          ? `已将「${name}」设为默认 AI 通道。`
          : "已恢复自动选择默认 AI 通道（最早开通的可用通道）。",
      );
    } catch (caught) {
      setError(messageOf(caught, "设置默认通道失败。"));
    } finally {
      setBusyId("");
    }
  };

  const requestChannel = async (channel: UserModelChannelView) => {
    setBusyId(channel.channelId);
    setError("");
    setNotice("");
    try {
      const next = await api.requestAiService(channel.channelId);
      setData(next);
      setNotice(`已提交「${channel.channelName}」的开通申请，等待管理员审批。`);
    } catch (caught) {
      setError(messageOf(caught, "提交申请失败。"));
    } finally {
      setBusyId("");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <div className="ai-service-dialog" role="dialog" aria-modal="true"
        aria-labelledby="ai-service-title">
        <div className="ai-service-head">
          <div>
            <h2 id="ai-service-title">AI 服务</h2>
            <p className="s1-hint">
              平台统一提供模型通道与接口，费用按实际调用量由管理员统计，月底线下结算。
              申请开通后由管理员审批并设置月额度。
            </p>
          </div>
          <div className="ai-service-head-actions">
            <button type="button" className="secondary-button" onClick={() => void load()} disabled={loading}>
              {loading ? "刷新中…" : "刷新"}
            </button>
            <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
          </div>
        </div>

        {error && <p className="form-error" role="alert">{error}</p>}
        {notice && <p className="s1-hint" role="status">{notice}</p>}

        {loading && !data && <p className="s1-hint">正在读取已开通模型与本月用量…</p>}

        {data && (
          <>
            <div className="ai-service-summary" aria-label="本月 AI 用量汇总">
              <div>
                <span className="ai-service-summary-label">已开通</span>
                <strong>{data.activeCount} 个模型</strong>
              </div>
              <div>
                <span className="ai-service-summary-label">待审批</span>
                <strong>{data.pendingCount} 个申请</strong>
              </div>
              <div>
                <span className="ai-service-summary-label">本月调用</span>
                <strong>{data.totalMonthCalls} 次</strong>
              </div>
              <div>
                <span className="ai-service-summary-label">本月 Token</span>
                <strong>{data.totalMonthTokens}</strong>
              </div>
              <div>
                <span className="ai-service-summary-label">本月预估费用</span>
                <strong>{formatMoney(data.totalMonthCost)}</strong>
              </div>
            </div>
            <p className="s1-hint" aria-label="额度周期说明">
              月额度按北京时间（{data.quotaTimezone || "Asia/Shanghai"}）每月 1 日 0 点重置
              {data.quotaResetAt ? `，下次重置：${formatResetTime(data.quotaResetAt)}` : ""}。
              费用为按通道单价计算的预估金额，以管理员月底结算为准。
            </p>

            {data.channels.length === 0 && (
              <p className="s1-hint">管理员尚未配置可用的 AI 模型通道。</p>
            )}

            <div className="ai-service-list">
              {data.channels.map((channel) => {
                const status = channel.status;
                const active = status === "active" && channel.channelActive;
                const pending = status === "pending";
                const canRequest = channel.channelActive && !active && !pending;
                return (
                  <div className={`ai-service-channel${active ? " is-active" : ""}`} key={channel.channelId}>
                    <div className="ai-service-channel-top">
                      <div>
                        <strong>{channel.channelName}</strong>
                        <div className="s1-hint">
                          {PROVIDER_LABELS[channel.provider] || channel.provider} · {channel.model}
                        </div>
                      </div>
                      <span className={`ai-service-badge is-${active ? "active" : status || "none"}`}>
                        {channelStatusText(channel)}
                      </span>
                    </div>

                    {active && (
                      <>
                        <div className="ai-service-metrics">
                          <span>月额度：{formatQuota(channel.monthlyQuota)}</span>
                          <span>剩余额度：{channel.monthlyQuota === null ? "不限额" : formatQuota(channel.remainingQuota)}</span>
                          <span>本月已用：{formatMoney(channel.monthCost)}</span>
                          <span>本月调用：{channel.monthCalls} 次 / {channel.monthTokens} token</span>
                        </div>
                        {channel.monthlyQuota !== null && channel.remainingQuota !== null
                          && channel.remainingQuota <= 0 && (
                          <p className="form-error" role="status">本月额度不足，请联系管理员调整额度。</p>
                        )}
                        <div className="s1-actions">
                          <button type="button"
                            className={selectedChannelId === channel.channelId
                              ? "primary-button" : "secondary-button"}
                            disabled={busyId === channel.channelId}
                            onClick={() => void selectChannel(
                              selectedChannelId === channel.channelId ? "" : channel.channelId,
                              channel.channelName,
                            )}>
                            {busyId === channel.channelId
                              ? "保存中…"
                              : selectedChannelId === channel.channelId
                                ? "当前默认 · 点击恢复自动"
                                : "设为默认通道"}
                          </button>
                        </div>
                      </>
                    )}

                    {pending && (
                      <p className="s1-hint">申请已提交，等待管理员审批并设置月额度。</p>
                    )}
                    {status === "rejected" && (
                      <p className="s1-hint">上次申请未通过，可以重新提交申请或联系管理员。</p>
                    )}
                    {status === "disabled" && (
                      <p className="s1-hint">模型授权已停用，请联系管理员。</p>
                    )}
                    {!channel.channelActive && (
                      <p className="s1-hint">该模型通道暂不可用。</p>
                    )}

                    {canRequest && (
                      <div className="s1-actions">
                        <button type="button" className="primary-button"
                          disabled={busyId === channel.channelId}
                          onClick={() => void requestChannel(channel)}>
                          {busyId === channel.channelId
                            ? "提交中…"
                            : status === "rejected" ? "重新申请开通" : "申请开通"}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            <p className="s1-hint">
              可指定默认通道；未指定时按最早开通的可用通道执行，管理员修改其他通道不会改变默认扣费通道。
              额度不足或未开通时，AI 生成会被拦截并提示联系管理员；已有授权在管理员停用通道或账号后立即失效。
            </p>
          </>
        )}
      </div>
    </div>
  );
}