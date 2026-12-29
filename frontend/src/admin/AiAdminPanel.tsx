import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import {
  approveAdminModelGrant,
  createAdminModel,
  disableAdminModel,
  exportAdminUsage,
  getAdminUsage,
  listAdminModelGrants,
  listAdminModels,
  rejectAdminModelGrant,
  testAdminModel,
  updateAdminModel,
  updateAdminModelGrant,
  type AdminUsageQuery,
} from "../api/centralAdmin";
import type {
  AdminModelGrantView,
  AdminUsageReport,
  AdminUserView,
  ModelChannelTestResult,
  ModelChannelView,
  ModelProvider,
} from "../types/admin";
import type { ModelGrantStatus } from "../types/aiService";
import { AnchoredTip, useAnchoredTip } from "../components/AnchoredTip";
import { formatNumber, formatTime } from "./format";

const PROVIDER_OPTIONS: Array<{ value: ModelProvider; label: string }> = [
  { value: "deepseek", label: "DeepSeek" },
  { value: "compatible", label: "OpenAI 兼容" },
];

function ChannelDescriptionTip({ name, description }: { name: string; description: string }) {
  const tip = useAnchoredTip();
  const tipId = useId();
  return (
    <span
      className="admin-model-tip"
      ref={tip.anchorRef}
      onMouseEnter={tip.show}
      onMouseLeave={tip.hide}
      onFocus={tip.show}
      onBlur={tip.hide}
    >
      <button
        type="button"
        className="admin-model-tip-btn"
        aria-label={`查看「${name}」的特点说明`}
        aria-describedby={tip.open ? tipId : undefined}
      >
        ?
      </button>
      <AnchoredTip
        id={tipId}
        open={tip.open}
        anchorRef={tip.anchorRef}
        className="admin-model-tip-pop"
      >
        {description}
      </AnchoredTip>
    </span>
  );
}

function formatCost(value: number): string {
  return `¥${Number(value || 0).toFixed(4)}`;
}

function formatQuota(value: number | null): string {
  if (value === null || value === undefined) return "不限额";
  return `¥${value.toFixed(2)}`;
}


function grantKey(userId: string, channelId: string): string {
  return `${userId}:${channelId}`;
}

interface AiAdminPanelProps {
  csrf: string;
  busy: boolean;
  users: AdminUserView[];
  initialUserId?: string;
  runAction: (action: () => Promise<unknown>, successText?: string) => Promise<boolean>;
  fail: (error: unknown) => void;
}

export function AiAdminPanel({
  csrf, busy, users, initialUserId = "", runAction, fail,
}: AiAdminPanelProps) {
  const [channels, setChannels] = useState<ModelChannelView[]>([]);
  const [grants, setGrants] = useState<AdminModelGrantView[]>([]);
  const [usage, setUsage] = useState<AdminUsageReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [localError, setLocalError] = useState("");
  const [notice, setNotice] = useState("");

  // channel form
  const [formOpen, setFormOpen] = useState(false);
  const [editId, setEditId] = useState("");
  const [name, setName] = useState("");
  const [provider, setProvider] = useState<ModelProvider>("deepseek");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [priceIn, setPriceIn] = useState("");
  const [priceOut, setPriceOut] = useState("");
  const [active, setActive] = useState(true);
  const [disableThinking, setDisableThinking] = useState(false);
  const [description, setDescription] = useState("");
  const [testingId, setTestingId] = useState("");
  const [testResults, setTestResults] = useState<Record<string, ModelChannelTestResult>>({});

  // grants
  const [grantStatus, setGrantStatus] = useState("");
  const [grantUserId, setGrantUserId] = useState(initialUserId);
  const [grantDrafts, setGrantDrafts] = useState<Record<string, string>>({});
  const [grantStatusDrafts, setGrantStatusDrafts] = useState<Record<string, ModelGrantStatus>>({});
  const [rejectReasons, setRejectReasons] = useState<Record<string, string>>({});

  // usage filters
  const [usageUserId, setUsageUserId] = useState(initialUserId);
  const [usageChannelId, setUsageChannelId] = useState("");
  const [usageStart, setUsageStart] = useState("");
  const [usageEnd, setUsageEnd] = useState("");
  const [appliedQuery, setAppliedQuery] = useState<AdminUsageQuery>({
    userId: initialUserId || undefined,
  });
  const [exporting, setExporting] = useState(false);

  const loadChannels = useCallback(async () => {
    try {
      setChannels(await listAdminModels());
    } catch (e) {
      fail(e);
    }
  }, [fail]);

  const loadGrants = useCallback(async () => {
    try {
      const list = await listAdminModelGrants({
        status: grantStatus || undefined,
        userId: grantUserId || undefined,
      });
      setGrants(list);
      const drafts: Record<string, string> = {};
      const statusDrafts: Record<string, ModelGrantStatus> = {};
      for (const item of list) {
        const key = grantKey(item.userId, item.channelId);
        drafts[key] = item.monthlyQuota === null ? "" : String(item.monthlyQuota);
        statusDrafts[key] = item.status;
      }
      setGrantDrafts(drafts);
      setGrantStatusDrafts(statusDrafts);
    } catch (e) {
      fail(e);
    }
  }, [fail, grantStatus, grantUserId]);

  const loadUsage = useCallback(async () => {
    try {
      setUsage(await getAdminUsage(appliedQuery));
    } catch (e) {
      fail(e);
    }
  }, [fail, appliedQuery]);

  useEffect(() => {
    let activeFlag = true;
    void (async () => {
      setLoading(true);
      if (!activeFlag) return;
      await Promise.all([loadChannels(), loadGrants(), loadUsage()]);
      if (activeFlag) setLoading(false);
    })();
    return () => { activeFlag = false; };
  }, [loadChannels, loadGrants, loadUsage]);

  useEffect(() => {
    setGrantUserId(initialUserId);
    setUsageUserId(initialUserId);
    setAppliedQuery({ userId: initialUserId || undefined });
  }, [initialUserId]);

  function openCreate() {
    setEditId("");
    setName("");
    setProvider("deepseek");
    setBaseUrl("https://api.deepseek.com/v1");
    setModel("deepseek-chat");
    setApiKey("");
    setPriceIn("");
    setPriceOut("");
    setActive(true);
    setDisableThinking(false);
    setDescription("");
    setLocalError("");
    setFormOpen(true);
  }

  function openEdit(channel: ModelChannelView) {
    setEditId(channel.id);
    setName(channel.name);
    setProvider(channel.provider);
    setBaseUrl(channel.baseUrl);
    setModel(channel.model);
    setApiKey("");
    setPriceIn(channel.priceIn === null ? "" : String(channel.priceIn));
    setPriceOut(channel.priceOut === null ? "" : String(channel.priceOut));
    setActive(channel.active);
    setDisableThinking(Boolean(channel.disableThinking));
    setDescription(channel.description || "");
    setLocalError("");
    setFormOpen(true);
  }

  function parsePrice(raw: string): number | null | "invalid" {
    const text = raw.trim();
    if (!text) return null;
    const value = Number(text);
    if (!Number.isFinite(value) || value < 0) return "invalid";
    return value;
  }

  async function handleChannelSubmit(event: FormEvent) {
    event.preventDefault();
    setLocalError("");
    setNotice("");
    const priceInValue = parsePrice(priceIn);
    const priceOutValue = parsePrice(priceOut);
    if (priceInValue === "invalid" || priceOutValue === "invalid") {
      setLocalError("单价必须为非负数，留空则使用默认估算单价。");
      return;
    }
    if (!editId && !apiKey.trim()) {
      setLocalError("新建通道需要填写 API Key。");
      return;
    }
    const common = {
      name: name.trim(),
      provider,
      baseUrl: baseUrl.trim(),
      model: model.trim(),
      active,
      priceIn: priceInValue,
      priceOut: priceOutValue,
      disableThinking,
      description: description.trim(),
    };
    const ok = await runAction(
      () => (editId
        ? updateAdminModel(csrf, editId, {
          ...common,
          ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
        })
        : createAdminModel(csrf, { ...common, apiKey: apiKey.trim() })),
      editId ? "模型通道已更新" : "模型通道已创建",
    );
    if (ok) {
      setFormOpen(false);
      setApiKey("");
      await loadChannels();
    }
  }

  async function handleTest(channel: ModelChannelView) {
    setTestingId(channel.id);
    setLocalError("");
    try {
      const result = await testAdminModel(csrf, channel.id);
      setTestResults((current) => ({ ...current, [channel.id]: result }));
    } catch (e) {
      fail(e);
    } finally {
      setTestingId("");
    }
  }

  async function handleDisable(channel: ModelChannelView) {
    if (!window.confirm(`确认停用模型通道「${channel.name}」？停用后所有用户将无法调用该通道。`)) {
      return;
    }
    const ok = await runAction(
      () => disableAdminModel(csrf, channel.id),
      `模型通道「${channel.name}」已停用`,
    );
    if (ok) await loadChannels();
  }

  async function handleApprove(item: AdminModelGrantView) {
    setLocalError("");
    const key = grantKey(item.userId, item.channelId);
    const raw = (grantDrafts[key] ?? "").trim();
    const quota = raw === "" ? null : Number(raw);
    if (quota !== null && (!Number.isFinite(quota) || quota < 0)) {
      setLocalError("月额度必须为非负数；留空表示不限额。");
      return;
    }
    const ok = await runAction(
      () => approveAdminModelGrant(csrf, item.userId, item.channelId, { monthlyQuota: quota }),
      `已通过 ${item.displayName} 对「${item.channelName}」的申请`,
    );
    if (ok) {
      await Promise.all([loadGrants(), loadUsage()]);
    }
  }

  async function handleReject(item: AdminModelGrantView) {
    setLocalError("");
    const key = grantKey(item.userId, item.channelId);
    const reason = (rejectReasons[key] ?? "").trim();
    const ok = await runAction(
      () => rejectAdminModelGrant(csrf, item.userId, item.channelId, reason),
      `已拒绝 ${item.displayName} 对「${item.channelName}」的申请`,
    );
    if (ok) {
      setRejectReasons((current) => ({ ...current, [key]: "" }));
      await loadGrants();
    }
  }

  async function handleUpdateGrant(item: AdminModelGrantView) {
    setLocalError("");
    const key = grantKey(item.userId, item.channelId);
    const raw = (grantDrafts[key] ?? "").trim();
    const quota = raw === "" ? null : Number(raw);
    if (quota !== null && (!Number.isFinite(quota) || quota < 0)) {
      setLocalError("月额度必须为非负数；留空表示不限额。");
      return;
    }
    const nextStatus = grantStatusDrafts[key] ?? item.status;
    const nextQuotaText = raw === "" ? "不限额" : `¥${quota?.toFixed(2)}`;
    if (nextStatus !== item.status) {
      const actionLabel = nextStatus === "disabled" ? "停用授权" : nextStatus === "active" ? "启用授权" : `把授权改为「${nextStatus}」`;
      if (!window.confirm(`确认对 ${item.displayName} 的「${item.channelName}」${actionLabel}？月额度：${nextQuotaText}。`)) {
        return;
      }
    } else if (item.monthlyQuota !== quota) {
      if (!window.confirm(`确认把 ${item.displayName} 的「${item.channelName}」月额度从 ${formatQuota(item.monthlyQuota)} 调整为 ${nextQuotaText}？`)) {
        return;
      }
    }
    const ok = await runAction(
      () => updateAdminModelGrant(csrf, item.userId, item.channelId, {
        status: nextStatus,
        monthlyQuota: quota,
      }),
      `已更新 ${item.displayName} 的模型授权`,
    );
    if (ok) {
      await Promise.all([loadGrants(), loadUsage()]);
    }
  }

  function applyUsageQuery() {
    const next: AdminUsageQuery = {
      userId: usageUserId || undefined,
      channelId: usageChannelId || undefined,
      start: usageStart || undefined,
      end: usageEnd || undefined,
      limit: 200,
    };
    setAppliedQuery(next);
  }

  async function handleExport() {
    setExporting(true);
    setLocalError("");
    try {
      const blob = await exportAdminUsage(appliedQuery);
      if (typeof URL.createObjectURL === "function") {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "ai-usage.csv";
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        URL.revokeObjectURL(url);
      }
      setNotice("用量明细 CSV 已导出（仅含计量与费用，不含提示词与正文）。");
    } catch (e) {
      fail(e);
    } finally {
      setExporting(false);
    }
  }

  const pendingGrants = grants.filter((item) => item.status === "pending");
  const otherGrants = grants.filter((item) => item.status !== "pending");

  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>AI 模型与用量</h2>
          <p className="admin-muted">
            模型 Key 全站共享一套、只保存在中心服务且只写不显示；费用按实际 token 与渠道单价逐次计量，不含提示词与正文。
          </p>
        </div>
        <div className="admin-actions-row">
          <button type="button" className="admin-btn" disabled={loading} onClick={() => {
            void loadChannels();
            void loadGrants();
            void loadUsage();
          }}>
            {loading ? "刷新中…" : "刷新"}
          </button>
          <button type="button" className="admin-btn admin-btn-primary" onClick={openCreate}>
            新建模型通道
          </button>
        </div>
      </div>

      {localError && <div className="admin-alert admin-alert-error" role="alert">{localError}</div>}
      {notice && <div className="admin-alert admin-alert-info" role="status">{notice}</div>}

      {/* --- model channels --- */}
      <div className="admin-card">
        <div className="admin-section-head">
          <div>
            <h3>模型通道</h3>
            <p className="admin-muted">API Key 仅新建或更换时填写，保存后只显示掩码；接口永不回显明文。</p>
          </div>
        </div>

        {formOpen && (
          <form className="admin-form-grid" onSubmit={handleChannelSubmit}>
            <div>
              <label htmlFor="channel-name">通道名称</label>
              <input id="channel-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} />
            </div>
            <div>
              <label htmlFor="channel-provider">Provider</label>
              <select id="channel-provider" value={provider}
                onChange={(e) => setProvider(e.target.value as ModelProvider)}>
                {PROVIDER_OPTIONS.map((item) => (
                  <option key={item.value} value={item.value}>{item.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="channel-model">模型名</label>
              <input id="channel-model" value={model} onChange={(e) => setModel(e.target.value)} required maxLength={120} />
            </div>
            <div className="admin-form-span">
              <label htmlFor="channel-description">特点说明（悬停或点击模型旁问号时显示）</label>
              <input id="channel-description" value={description} onChange={(e) => setDescription(e.target.value)}
                maxLength={240} placeholder="例如：速度快、成本低，适合日常润色和短篇草稿" />
            </div>
            <div>
              <label htmlFor="channel-base-url">接口地址</label>
              <input id="channel-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} required
                placeholder="https://api.deepseek.com/v1" />
            </div>
            <div>
              <label htmlFor="channel-api-key">
                API Key {editId ? `（当前 ${channels.find((item) => item.id === editId)?.keyHint || "已配置"}，留空保留）` : ""}
              </label>
              <input id="channel-api-key" type="password" value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                required={!editId}
                autoComplete="new-password"
                placeholder={editId ? "留空则保留原密钥" : "sk-..."} />
            </div>
            <div>
              <label htmlFor="channel-price-in">输入单价（元/百万 token，留空默认 1）</label>
              <input id="channel-price-in" type="number" min={0} step="0.01" value={priceIn}
                onChange={(e) => setPriceIn(e.target.value)} />
            </div>
            <div>
              <label htmlFor="channel-price-out">输出单价（元/百万 token，留空默认 2）</label>
              <input id="channel-price-out" type="number" min={0} step="0.01" value={priceOut}
                onChange={(e) => setPriceOut(e.target.value)} />
            </div>
            <label className="admin-check">
              <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
              启用通道
            </label>
            <label className="admin-check">
              <input type="checkbox" checked={disableThinking}
                onChange={(e) => setDisableThinking(e.target.checked)} />
              关闭深度思考（仅支持 thinking 开关的模型，如方舟 DeepSeek / GLM / 豆包 Seed；Kimi K3 默认带思考，建议勾选，避免思考 token 占满输出预算）
            </label>
            <div className="admin-form-span admin-actions-row">
              <button type="submit" className="admin-btn admin-btn-primary" disabled={busy}>
                {editId ? "保存通道" : "创建通道"}
              </button>
              <button type="button" className="admin-btn" onClick={() => setFormOpen(false)}>取消</button>
            </div>
          </form>
        )}

        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>通道</th>
                <th>Provider / 模型</th>
                <th>接口地址</th>
                <th>Key</th>
                <th>单价（输入 / 输出）</th>
                <th>状态</th>
                <th>更新时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {channels.length === 0 && (
                <tr><td colSpan={8} className="admin-empty">还没有模型通道，请先新建</td></tr>
              )}
              {channels.map((channel) => {
                const tested = testResults[channel.id];
                return (
                  <tr key={channel.id}>
                    <td className="admin-cell-strong">
                      <div className="admin-model-name-row">
                        <span>{channel.name}</span>
                        {channel.description && (
                          <ChannelDescriptionTip name={channel.name} description={channel.description} />
                        )}
                      </div>
                    </td>
                    <td>
                      <div>{channel.provider}</div>
                      <div className="admin-muted">{channel.model}</div>
                      {channel.disableThinking && (
                        <div className="admin-muted admin-small">已关闭深度思考</div>
                      )}
                    </td>
                    <td className="admin-small">{channel.baseUrl}</td>
                    <td>{channel.keyConfigured ? channel.keyHint : "未配置"}</td>
                    <td className="admin-small">
                      {channel.priceIn ?? 1} / {channel.priceOut ?? 2} 元
                    </td>
                    <td>
                      <span className={`admin-badge ${channel.active ? "is-ok" : "is-danger"}`}>
                        {channel.active ? "启用" : "已停用"}
                      </span>
                      {tested && (
                        <div className={`admin-small ${tested.ok ? "admin-ok-text" : "admin-danger-text"}`}>
                          {tested.ok ? `连接正常 ${tested.latencyMs}ms` : `失败：${tested.message || tested.code}`}
                        </div>
                      )}
                    </td>
                    <td className="admin-small">{formatTime(channel.updatedAt)}</td>
                    <td>
                      <div className="admin-row-actions">
                        <button type="button" className="admin-btn admin-btn-sm" onClick={() => openEdit(channel)}>
                          编辑
                        </button>
                        <button type="button" className="admin-btn admin-btn-sm" disabled={testingId === channel.id}
                          onClick={() => void handleTest(channel)}>
                          {testingId === channel.id ? "测试中…" : "测试连接"}
                        </button>
                        {channel.active && (
                          <button type="button" className="admin-btn admin-btn-sm admin-btn-danger" disabled={busy}
                            onClick={() => void handleDisable(channel)}>
                            停用
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* --- grants & requests --- */}
      <div className="admin-card">
        <div className="admin-section-head">
          <div>
            <h3>开通申请与授权</h3>
            <p className="admin-muted">审批用户申请并设置月额度；留空月额度表示不限额但仍逐次计费。</p>
          </div>
          <div className="admin-actions-row">
            <select aria-label="授权状态筛选" value={grantStatus}
              onChange={(e) => setGrantStatus(e.target.value)}>
              <option value="">全部状态</option>
              <option value="pending">待审批</option>
              <option value="active">已开通</option>
              <option value="rejected">已拒绝</option>
              <option value="disabled">已停用</option>
            </select>
            <select aria-label="授权用户筛选" value={grantUserId}
              onChange={(e) => setGrantUserId(e.target.value)}>
              <option value="">全部用户</option>
              {users.map((item) => (
                <option key={item.user.id} value={item.user.id}>
                  {item.user.displayName}（{item.user.username}）
                </option>
              ))}
            </select>
          </div>
        </div>

        {pendingGrants.length > 0 && (
          <div className="admin-subsection">
            <h4>待审批申请（{pendingGrants.length}）</h4>
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>用户</th>
                    <th>申请通道</th>
                    <th>申请时间</th>
                    <th>月额度（元，留空不限额）</th>
                    <th>拒绝原因（可选）</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingGrants.map((item) => {
                    const key = grantKey(item.userId, item.channelId);
                    return (
                      <tr key={key}>
                        <td>
                          <div className="admin-cell-strong">{item.displayName}</div>
                          <div className="admin-muted">@{item.username}</div>
                        </td>
                        <td>
                          <div>{item.channelName}</div>
                          <div className="admin-muted admin-small">{item.channelModel}</div>
                        </td>
                        <td className="admin-small">{formatTime(item.updatedAt)}</td>
                        <td>
                          <input aria-label={`月额度-${item.username}-${item.channelName}`}
                            type="number" min={0} step="0.01"
                            value={grantDrafts[key] ?? ""}
                            placeholder="留空=不限额"
                            onChange={(e) => setGrantDrafts((current) => ({ ...current, [key]: e.target.value }))} />
                        </td>
                        <td>
                          <input aria-label={`拒绝原因-${item.username}-${item.channelName}`}
                            value={rejectReasons[key] ?? ""}
                            maxLength={200}
                            placeholder="例如：暂不开放"
                            onChange={(e) => setRejectReasons((current) => ({ ...current, [key]: e.target.value }))} />
                        </td>
                        <td>
                          <div className="admin-row-actions">
                            <button type="button" className="admin-btn admin-btn-primary admin-btn-sm" disabled={busy}
                              onClick={() => void handleApprove(item)}>
                              通过
                            </button>
                            <button type="button" className="admin-btn admin-btn-danger admin-btn-sm" disabled={busy}
                              onClick={() => void handleReject(item)}>
                              拒绝
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <div className="admin-subsection">
          <h4>全部授权</h4>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>用户</th>
                  <th>通道 / 模型</th>
                  <th>状态</th>
                  <th>月额度（元）</th>
                  <th>本月调用 / Token</th>
                  <th>本月费用</th>
                  <th>备注 / 审批人</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {otherGrants.length === 0 && (
                  <tr><td colSpan={8} className="admin-empty">暂无授权记录</td></tr>
                )}
                {otherGrants.map((item) => {
                  const key = grantKey(item.userId, item.channelId);
                  return (
                    <tr key={key}>
                      <td>
                        <div className="admin-cell-strong">{item.displayName}</div>
                        <div className="admin-muted">@{item.username}</div>
                      </td>
                      <td>
                        <div>{item.channelName}</div>
                        <div className="admin-muted admin-small">{item.channelModel}</div>
                      </td>
                      <td>
                        <select aria-label={`授权状态-${item.username}-${item.channelName}`}
                          value={grantStatusDrafts[key] ?? item.status}
                          onChange={(e) => setGrantStatusDrafts((current) => ({
                            ...current, [key]: e.target.value as ModelGrantStatus,
                          }))}>
                          <option value="active">已开通</option>
                          <option value="disabled">已停用</option>
                          <option value="rejected">已拒绝</option>
                          <option value="pending">待审批</option>
                        </select>
                      </td>
                      <td>
                        <input aria-label={`授权月额度-${item.username}-${item.channelName}`}
                          type="number" min={0} step="0.01"
                          value={grantDrafts[key] ?? ""}
                          placeholder="不限额"
                          onChange={(e) => setGrantDrafts((current) => ({ ...current, [key]: e.target.value }))} />
                        <div className="admin-muted admin-small">当前：{formatQuota(item.monthlyQuota)}</div>
                      </td>
                      <td>{formatNumber(item.monthCalls)} 次 / {formatNumber(item.monthTokens)}</td>
                      <td>{formatCost(item.monthCost)}</td>
                      <td className="admin-small">
                        {item.note || "—"}
                        <div className="admin-muted">{item.approvedByUsername || "—"}</div>
                      </td>
                      <td>
                        <button type="button" className="admin-btn admin-btn-sm" disabled={busy}
                          onClick={() => void handleUpdateGrant(item)}>
                          保存
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* --- usage & cost report --- */}
      <div className="admin-card">
        <div className="admin-section-head">
          <div>
            <h3>AI 用量与费用</h3>
            <p className="admin-muted">逐次计量记录，不含提示词与正文；费用按渠道单价计算，月底线下结算。</p>
          </div>
        </div>

        <div className="admin-actions-row admin-filter-row">
          <select aria-label="用量用户筛选" value={usageUserId}
            onChange={(e) => setUsageUserId(e.target.value)}>
            <option value="">全部用户</option>
            {users.map((item) => (
              <option key={item.user.id} value={item.user.id}>
                {item.user.displayName}（{item.user.username}）
              </option>
            ))}
          </select>
          <select aria-label="用量通道筛选" value={usageChannelId}
            onChange={(e) => setUsageChannelId(e.target.value)}>
            <option value="">全部通道</option>
            {channels.map((channel) => (
              <option key={channel.id} value={channel.id}>{channel.name}</option>
            ))}
          </select>
          <label className="admin-inline-label">
            开始日期
            <input type="date" value={usageStart} onChange={(e) => setUsageStart(e.target.value)} />
          </label>
          <label className="admin-inline-label">
            结束日期
            <input type="date" value={usageEnd} onChange={(e) => setUsageEnd(e.target.value)} />
          </label>
          <button type="button" className="admin-btn admin-btn-primary" onClick={applyUsageQuery}>
            查询
          </button>
          <button type="button" className="admin-btn" disabled={exporting} onClick={() => void handleExport()}>
            {exporting ? "导出中…" : "导出 CSV"}
          </button>
        </div>

        {usage && (
          <>
            <div className="admin-stat-grid">
              <div className="admin-stat-card">
                <div className="admin-stat-label">调用次数</div>
                <div className="admin-stat-value">{formatNumber(usage.summary.calls)}</div>
              </div>
              <div className="admin-stat-card">
                <div className="admin-stat-label">失败次数 / 成功率</div>
                <div className="admin-stat-value">{formatNumber(usage.summary.failedCalls)}</div>
                <div className="admin-stat-hint">
                  成功率 {(usage.summary.successRate * 100).toFixed(1)}%
                </div>
              </div>
              <div className="admin-stat-card">
                <div className="admin-stat-label">Token（输入+输出）</div>
                <div className="admin-stat-value">{formatNumber(usage.summary.totalTokens)}</div>
                <div className="admin-stat-hint">
                  {formatNumber(usage.summary.promptTokens)} + {formatNumber(usage.summary.completionTokens)}
                </div>
              </div>
              <div className="admin-stat-card">
                <div className="admin-stat-label">预估费用</div>
                <div className="admin-stat-value">{formatCost(usage.summary.cost)}</div>
              </div>
            </div>

            <div className="admin-usage-columns">
              <div>
                <h4>按用户汇总</h4>
                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr>
                        <th>用户</th>
                        <th>调用</th>
                        <th>失败</th>
                        <th>Token</th>
                        <th>预估费用</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usage.byUser.length === 0 && (
                        <tr><td colSpan={5} className="admin-empty">暂无用量</td></tr>
                      )}
                      {usage.byUser.map((bucket) => (
                        <tr key={bucket.key}>
                          <td>{bucket.label}</td>
                          <td>{formatNumber(bucket.calls)}</td>
                          <td>{formatNumber(bucket.failedCalls)}</td>
                          <td>{formatNumber(bucket.totalTokens)}</td>
                          <td>{formatCost(bucket.cost)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <div>
                <h4>按通道汇总</h4>
                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr>
                        <th>通道</th>
                        <th>调用</th>
                        <th>失败</th>
                        <th>Token</th>
                        <th>预估费用</th>
                      </tr>
                    </thead>
                    <tbody>
                      {usage.byChannel.length === 0 && (
                        <tr><td colSpan={5} className="admin-empty">暂无用量</td></tr>
                      )}
                      {usage.byChannel.map((bucket) => (
                        <tr key={bucket.key}>
                          <td>{bucket.label}</td>
                          <td>{formatNumber(bucket.calls)}</td>
                          <td>{formatNumber(bucket.failedCalls)}</td>
                          <td>{formatNumber(bucket.totalTokens)}</td>
                          <td>{formatCost(bucket.cost)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <h4>调用明细（最近 {usage.records.length} 条）</h4>
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>用户</th>
                    <th>通道 / 模型</th>
                    <th>操作</th>
                    <th>Token（输入 / 输出）</th>
                    <th>费用</th>
                    <th>结果</th>
                    <th>耗时</th>
                  </tr>
                </thead>
                <tbody>
                  {usage.records.length === 0 && (
                    <tr><td colSpan={8} className="admin-empty">暂无调用记录</td></tr>
                  )}
                  {usage.records.map((record) => (
                    <tr key={record.id}>
                      <td className="admin-small">{formatTime(record.createdAt)}</td>
                      <td>
                        <div>{record.displayName || record.username || record.userId}</div>
                        <div className="admin-muted admin-small">@{record.username || record.userId}</div>
                      </td>
                      <td>
                        <div>{record.channelName || record.channelId}</div>
                        <div className="admin-muted admin-small">{record.model}</div>
                      </td>
                      <td>{record.operation || "—"}</td>
                      <td>{formatNumber(record.promptTokens)} / {formatNumber(record.completionTokens)}</td>
                      <td>{formatCost(record.cost)}</td>
                      <td>
                        <span className={`admin-badge ${record.ok ? "is-ok" : "is-danger"}`}>
                          {record.ok ? "成功" : (record.errorCode || "失败")}
                        </span>
                      </td>
                      <td>{record.latencyMs}ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </section>
  );
}