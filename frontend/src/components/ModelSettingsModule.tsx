import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { WorkbenchApi } from "../api/client";
import { messageOf } from "../lib/errors";
import type { ModelConfigView, Project } from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { ModuleHeader } from "./ModuleHeader";

interface ModelSettingsModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  readOnly?: boolean;
  onContinue?: () => void;
  accountMenu?: ReactNode;
}

/**
 * 左侧一级入口「模型设置」：把原先藏在写作台右侧助手栏各工作面里的模型设置
 * 集中到全局页面，写作与创作工具共用同一份模型通道 / 接口配置。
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

  return (
    <div className="module-page">
      <ModuleHeader title="模型设置" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">MODEL SETTINGS</p>
              <h1>模型设置</h1>
              <p>选择写作台与各创作工具使用的模型。客户端模式下模型由中心统一托管，这里只切换已开通的模型通道；本机模式可配置接口与密钥。</p>
            </div>
          </div>
          {error && (
            <p role="alert" className="form-error mt-4">
              {error}
              <button type="button" className="secondary-button ml-2" onClick={() => void reload()}>重试</button>
            </p>
          )}
          {!error && loading && !config && <p className="s1-hint mt-4">正在读取模型配置…</p>}
          {config && (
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
