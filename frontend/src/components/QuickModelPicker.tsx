import { useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ModelConfigView } from "../types";

interface QuickModelPickerProps {
  api: WorkbenchApi;
  config: ModelConfigView | null;
  onChange: (next: ModelConfigView) => void;
  readOnly?: boolean;
}

/**
 * 右栏 AI 功能顶部的模型选择下拉框：只列当前可用的模型，选中即切换，
 * 不在旁边附带说明文字。客户端模式切换中心通道，本机模式切换配置档案。
 */
export function QuickModelPicker({ api, config, onChange, readOnly = false }: QuickModelPickerProps) {
  const [busy, setBusy] = useState(false);
  if (!config) return null;

  if (config.provider === "central") {
    const activeChannels = (config.central?.channels ?? [])
      .filter((item) => item.status === "active" && item.channelActive);
    if (activeChannels.length === 0) return null;
    const selectedId = activeChannels.find((item) => item.channelId === config.activeProfileId)?.channelId
      ?? activeChannels[0].channelId;

    const switchChannel = async (channelId: string) => {
      if (busy || readOnly || !channelId || channelId === selectedId) return;
      setBusy(true);
      try {
        const picked = activeChannels.find((item) => item.channelId === channelId);
        if (typeof api.setAiServiceChannel === "function") await api.setAiServiceChannel(channelId);
        let refreshed: ModelConfigView | null = null;
        if (typeof api.getModelConfig === "function") {
          try { refreshed = await api.getModelConfig(); } catch { refreshed = null; }
        }
        if (refreshed && refreshed.provider === "central") onChange(refreshed);
        else onChange({ ...config, activeProfileId: channelId, model: picked?.model || config.model });
      } catch {
        // 切换失败时保持原选择，不打断当前写作。
      } finally {
        setBusy(false);
      }
    };

    return (
      <select className="model-quick-select" aria-label="选择模型" value={selectedId}
        disabled={busy || readOnly} onChange={(event) => void switchChannel(event.target.value)}>
        {activeChannels.map((item) => (
          <option key={item.channelId} value={item.channelId}>{item.channelName}</option>
        ))}
      </select>
    );
  }

  const profiles = config.profiles ?? [];
  if (profiles.length === 0) return null;
  const selectedId = config.activeProfileId || profiles.find((item) => item.active)?.id || profiles[0].id;

  const switchProfile = async (profileId: string) => {
    if (busy || readOnly || !profileId || profileId === selectedId) return;
    setBusy(true);
    try {
      if (typeof api.activateModelProfile !== "function") return;
      const next = await api.activateModelProfile(profileId);
      onChange(next ?? { ...config, activeProfileId: profileId });
    } catch {
      // 切换失败时保持原选择。
    } finally {
      setBusy(false);
    }
  };

  return (
    <select className="model-quick-select" aria-label="选择模型" value={selectedId}
      disabled={busy || readOnly} onChange={(event) => void switchProfile(event.target.value)}>
      {profiles.map((item) => (
        <option key={item.id} value={item.id}>{item.name}</option>
      ))}
    </select>
  );
}
