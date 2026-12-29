import { useEffect, useId, useState } from "react";
import { useRef } from "react";
import { type WorkbenchApi } from "../api/client";
import type { ConnectionCheckResult, ModelConfigView } from "../types";
import { AnchoredTip, useAnchoredTip } from "./AnchoredTip";
import { CostLedgerSummary } from "./CostLedgerSummary";
import { HintTip } from "./HintTip";
import { messageOf } from "../lib/errors";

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

const PRESETS: readonly {
  key: string; label: string; provider: string; baseUrl: string; model: string;
}[] = [
  { key: "deepseek", label: "DeepSeek", provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  { key: "openai", label: "OpenAI 兼容", provider: "compatible", baseUrl: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  { key: "ollama", label: "本机 Ollama", provider: "compatible", baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b" },
];

function CurrentModelTip({ name, description }: { name: string; description?: string }) {
  const tipId = useId();
  const tip = useAnchoredTip();
  return (
    <span
      className="model-current-tip"
      ref={tip.anchorRef}
      tabIndex={description ? 0 : undefined}
      aria-label={description ? `${name}：${description}` : undefined}
      aria-describedby={description && tip.open ? tipId : undefined}
      onMouseEnter={description ? tip.show : undefined}
      onMouseLeave={description ? tip.hide : undefined}
      onFocus={description ? tip.show : undefined}
      onBlur={description ? tip.hide : undefined}
    >
      <span className="model-current-name">{name}</span>
      {description && (
        <>
          <span className="model-current-mark" aria-hidden="true">?</span>
          <AnchoredTip
            id={tipId}
            open={tip.open}
            anchorRef={tip.anchorRef}
            className="model-current-bubble"
          >
            {description}
          </AnchoredTip>
        </>
      )}
    </span>
  );
}

/**
 * Shared model-settings form used by the right-rail assistant tabs (draft,
 * continuation, review). Supports multiple locally stored profiles (DeepSeek,
 * OpenAI-compatible endpoints and local Ollama); keys are write-only and never
 * leave the local app-data credential file.
 */
export function ModelSettingsPanel({
  api, readOnly, config, onConfigChange, projectId, ledgerRefresh,
}: ModelSettingsPanelProps) {
  const profiles = config?.profiles ?? [];
  const initialId = config?.activeProfileId || profiles[0]?.id || "default";
  const [editingId, setEditingId] = useState(initialId);
  const [profileName, setProfileName] = useState(
    profiles.find((item) => item.id === initialId)?.name ?? "默认配置",
  );
  const [baseUrl, setBaseUrl] = useState(config?.baseUrl ?? "");
  const [model, setModel] = useState(config?.model ?? "");
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkResult, setCheckResult] = useState<ConnectionCheckResult | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const previousConfig = useRef<ModelConfigView | null>(null);

  useEffect(() => {
    const shouldHydrate = previousConfig.current === null;
    previousConfig.current = config;
    if (!config) return;
    const known = config.profiles ?? [];
    const current = known.find((item) => item.id === editingId);
    if (current && shouldHydrate) {
      setProfileName(current.name);
      setBaseUrl(current.baseUrl);
      setModel(current.model);
    } else if (!current) {
      const active = known.find((item) => item.id === (config.activeProfileId || "default")) ?? known[0];
      if (active) {
        setEditingId(active.id);
        setProfileName(active.name);
        setBaseUrl(active.baseUrl);
        setModel(active.model);
      } else {
        setBaseUrl(config.baseUrl);
        setModel(config.model);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config]);

  const pickProfile = (profileId: string) => {
    const found = profiles.find((item) => item.id === profileId);
    setEditingId(profileId);
    setNotice("");
    setError("");
    setApiKey("");
    if (found) {
      setProfileName(found.name);
      setBaseUrl(found.baseUrl);
      setModel(found.model);
    }
  };

  const startNewProfile = (presetKey = "deepseek") => {
    const preset = PRESETS.find((item) => item.key === presetKey) ?? PRESETS[0];
    const id = `profile-${Date.now().toString(36)}`;
    setEditingId(id);
    setProfileName(preset.label);
    setBaseUrl(preset.baseUrl);
    setModel(preset.model);
    setApiKey(preset.key === "ollama" ? "ollama" : "");
    setNotice("");
    setError("");
  };

  const applyPreset = (presetKey: string) => {
    const preset = PRESETS.find((item) => item.key === presetKey);
    if (!preset) return;
    setBaseUrl(preset.baseUrl);
    setModel(preset.model);
    if (preset.key === "ollama" && !apiKey) setApiKey("ollama");
  };

  const saveConfig = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const name = profileName.trim() || "默认配置";
      const normalizedUrl = baseUrl.trim();
      const payload = {
        provider: normalizedUrl.toLowerCase().includes("deepseek")
          ? "deepseek" : "compatible",
        baseUrl: normalizedUrl,
        model: model.trim(),
        ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
      };
      const next = typeof api.saveModelProfile === "function"
        ? await api.saveModelProfile(editingId, { ...payload, name })
        : await api.saveModelConfig(payload);
      onConfigChange(next);
      setApiKey("");
      setNotice("模型配置已保存。");
    } catch (err) {
      setError(messageOf(err, "模型配置保存失败。"));
    } finally {
      setBusy(false);
    }
  };

  const activateProfile = async (profileId: string) => {
    if (readOnly || typeof api.activateModelProfile !== "function") return;
    setBusy(true); setError(""); setNotice("");
    try {
      const next = await api.activateModelProfile(profileId);
      onConfigChange(next);
      pickProfile(profileId);
      setNotice("已切换当前使用的模型配置。");
    } catch (err) {
      setError(messageOf(err, "切换模型配置失败。"));
    } finally {
      setBusy(false);
    }
  };

  const deleteProfile = async (profileId: string) => {
    if (readOnly || typeof api.deleteModelProfile !== "function") return;
    setBusy(true); setError(""); setNotice("");
    try {
      const next = await api.deleteModelProfile(profileId);
      onConfigChange(next);
      const fallback = next.activeProfileId
        || next.profiles?.find((item) => item.id !== profileId)?.id
        || "default";
      pickProfile(fallback);
      setNotice("模型配置已删除。");
    } catch (err) {
      setError(messageOf(err, "删除模型配置失败。"));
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

  const switchCentralChannel = async (channelId: string) => {
    if (readOnly || busy || !channelId || typeof api.setAiServiceChannel !== "function") return;
    const picked = (config?.central?.channels ?? []).find((item) => item.channelId === channelId);
    setBusy(true);
    setError("");
    try {
      const next = await api.setAiServiceChannel(channelId);
      const chosen = next?.channelId || channelId;
      let refreshed: ModelConfigView | null = null;
      if (typeof api.getModelConfig === "function") {
        try {
          refreshed = await api.getModelConfig();
        } catch {
          refreshed = null;
        }
      }
      if (refreshed && refreshed.provider === "central") {
        onConfigChange(refreshed);
      } else if (config) {
        onConfigChange({
          ...config,
          model: picked?.model || config.model,
          activeProfileId: chosen,
        });
      }
    } catch (err) {
      setError(messageOf(err, "切换模型失败。"));
    } finally {
      setBusy(false);
    }
  };

  // 去掉模型名称中括号内的说明，只保留简短展示名。
  const shortModelName = (name: string) => name.replace(/[（(][^（）()]*[）)]/g, "").trim() || name;

  // 客户端模式：模型与密钥由中心统一托管，本地只保留下拉框用于切换已开通的模型。
  if (config?.provider === "central") {
    const activeChannels = (config.central?.channels ?? [])
      .filter((item) => item.status === "active" && item.channelActive);
    const selectedChannel = activeChannels.find((item) => item.channelId === config.activeProfileId)
      ?? activeChannels[0];
    const selectedChannelId = selectedChannel?.channelId ?? "";
    return (
      <div className="s1-config-box">
        {activeChannels.length > 0 ? (
          <select
            className="model-channel-select"
            aria-label="模型通道"
            value={selectedChannelId}
            disabled={busy || readOnly}
            onChange={(event) => void switchCentralChannel(event.target.value)}
          >
            {activeChannels.map((item) => (
              <option key={item.channelId} value={item.channelId}>
                {shortModelName(item.channelName)}
              </option>
            ))}
          </select>
        ) : (
          <p className="s1-hint">暂未开通模型</p>
        )}
        {selectedChannel && (
          <div className="model-current-row">
            <span className="model-current-label">当前模型</span>
            <CurrentModelTip
              name={shortModelName(selectedChannel.channelName)}
              description={selectedChannel.description}
            />
          </div>
        )}
        {error && <p className="s1-error" role="alert">{error}</p>}
        <CostLedgerSummary projectId={projectId} api={api} refreshKey={ledgerRefresh} readOnly={readOnly} />
      </div>
    );
  }

  const editingProfile = profiles.find((item) => item.id === editingId);
  const isActive = editingProfile?.active ?? editingId === (config?.activeProfileId ?? "default");
  const showsKeyConfigured = editingProfile ? editingProfile.keyConfigured : config?.keyConfigured;
  const keyLabel = editingProfile ? editingProfile.keyLabel : config?.keyLabel;

  return (
    <div className="s1-config-box">
      <p className="s1-hint"><HintTip>密钥只保存在本机应用数据目录，不进书库、不进备份、不进日志。支持保存多套配置并随时切换，本机模型可选择 Ollama 预设。</HintTip></p>
      <label>配置档案
        <select aria-label="配置档案" value={editingId}
          onChange={(event) => pickProfile(event.target.value)}>
          {!profiles.some((item) => item.id === editingId) && (
            <option value={editingId}>{profileName || "新配置"}</option>
          )}
          {profiles.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}{item.active ? "（当前）" : ""}
            </option>
          ))}
        </select>
      </label>
      <div className="s1-actions">
        <button type="button" className="secondary-button" onClick={() => startNewProfile("deepseek")} disabled={busy || readOnly}>新建配置</button>
        {!isActive && editingProfile && (
          <button type="button" className="secondary-button" onClick={() => void activateProfile(editingId)} disabled={busy || readOnly}>设为当前</button>
        )}
        {!isActive && editingProfile && editingId !== "default" && (
          <button type="button" className="secondary-button" onClick={() => void deleteProfile(editingId)} disabled={busy || readOnly}>删除配置</button>
        )}
      </div>
      <label>配置名称
        <input value={profileName} onChange={(e) => setProfileName(e.target.value)} aria-label="配置名称" />
      </label>
      <div className="s1-actions" aria-label="模型预设">
        {PRESETS.map((preset) => (
          <button key={preset.key} type="button" className="secondary-button"
            disabled={readOnly || busy} onClick={() => applyPreset(preset.key)}>
            {preset.label}
          </button>
        ))}
      </div>
      <label>接口地址
        <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} aria-label="接口地址" />
      </label>
      <label>模型名
        <input value={model} onChange={(e) => setModel(e.target.value)} aria-label="模型名" />
      </label>
      <label>API Key {showsKeyConfigured ? `（已配置 ${keyLabel}）` : ""}
        <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
          placeholder={showsKeyConfigured ? "留空则保留原密钥" : "sk-...（本机 Ollama 填 ollama）"} aria-label="API Key" />
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void saveConfig()} disabled={busy || readOnly}>保存配置</button>
        <button type="button" className="secondary-button" onClick={() => void check()} disabled={checking}>{checking ? "检查中…" : "连通性检查"}</button>
      </div>
      {notice && <p className="s1-hint" role="status">{notice}</p>}
      {checkResult && <p className="s1-hint">{checkResult.ok ? `连接正常（${checkResult.latencyMs}ms）` : `${checkResult.message}`}</p>}
      {error && <p className="s1-error" role="alert">{error}</p>}
      <CostLedgerSummary projectId={projectId} api={api} refreshKey={ledgerRefresh} readOnly={readOnly} />
    </div>
  );
}
