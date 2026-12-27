import { useCallback, useEffect, useRef, useState } from "react";
import { applyUpdate, checkForUpdate, downloadUpdate } from "../api/update";
import { messageOf } from "../lib/errors";
import { OPEN_UPDATE_EVENT } from "../lib/updateEvents";
import type { ShellBridge } from "../shell";
import type { ShellBootstrap } from "../types";
import type { UpdateStatus } from "../types/update";

type UpdatePhase = "idle" | "checking" | "downloading" | "applying" | "restarting";

interface UpdateGateProps {
  bootstrap: ShellBootstrap;
  shell?: ShellBridge;
}

function formatSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  return `${(bytes / 1048576).toFixed(1)} MB`;
}

/**
 * Mounted once at app root: silently checks for a new build after startup,
 * opens the update dialog when one is available, and also answers the manual
 * "检查更新" entry in the account menu / login screen.
 */
export function UpdateGate({ bootstrap, shell }: UpdateGateProps) {
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState<UpdatePhase>("idle");
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [error, setError] = useState("");
  const restartTimer = useRef<number | null>(null);

  const runCheck = useCallback(
    async (manual: boolean) => {
      setOpen(true);
      setPhase("checking");
      setError("");
      try {
        const result = await checkForUpdate(bootstrap, manual);
        setStatus(result);
        setPhase("idle");
      } catch (caught) {
        setPhase("idle");
        setError(messageOf(caught, "检查更新失败，请稍后重试。"));
      }
    },
    [bootstrap],
  );

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const result = await checkForUpdate(bootstrap, false);
        if (!active) return;
        setStatus(result);
        if (result.available && result.canInstall) setOpen(true);
      } catch {
        // 自动检查失败时保持静默，不打断启动或登录。
      }
    })();
    const onOpen = () => {
      if (active) void runCheck(true);
    };
    window.addEventListener(OPEN_UPDATE_EVENT, onOpen);
    return () => {
      active = false;
      window.removeEventListener(OPEN_UPDATE_EVENT, onOpen);
      if (restartTimer.current !== null) window.clearTimeout(restartTimer.current);
    };
  }, [bootstrap, runCheck]);

  const busy = phase === "downloading" || phase === "applying" || phase === "restarting";
  const close = () => {
    if (!busy) setOpen(false);
  };

  const startInstall = async () => {
    if (busy) return;
    setError("");
    setPhase("downloading");
    try {
      await downloadUpdate(bootstrap);
      setPhase("applying");
      await applyUpdate(bootstrap);
      setPhase("restarting");
      restartTimer.current = window.setTimeout(() => {
        if (shell?.quitForUpdate) {
          void shell.quitForUpdate().catch(() => undefined);
        } else {
          window.close();
        }
      }, 1200);
    } catch (caught) {
      setPhase("idle");
      setError(messageOf(caught, "更新失败，请稍后重试。"));
    }
  };

  const openReleasePage = async () => {
    const url = status?.releaseUrl;
    if (!url) return;
    try {
      const opened = shell ? await shell.openExternal(url) : false;
      if (!opened) window.open(url, "_blank", "noopener,noreferrer");
    } catch {
      setError("无法打开下载页，请手动访问 GitHub Releases。");
    }
  };

  if (!open) return null;

  const sizeText = formatSize(status?.assetSize ?? 0);
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div
        className="auth-card account-dialog update-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="update-dialog-title"
      >
        <h2 id="update-dialog-title">软件更新</h2>
        {phase === "checking" && (
          <p className="auth-hint" role="status">正在检查更新…</p>
        )}
        {phase === "downloading" && (
          <p className="auth-hint" role="status">
            正在下载更新包{sizeText ? `（约 ${sizeText}）` : ""}…请勿关闭窗口。
          </p>
        )}
        {phase === "applying" && (
          <p className="auth-hint" role="status">下载完成，正在准备更新…</p>
        )}
        {phase === "restarting" && (
          <p className="auth-hint" role="status">
            更新准备就绪，程序即将自动关闭并重启到新版本…
          </p>
        )}
        {phase === "idle" && status && (
          <>
            <p className="auth-hint">当前版本：{status.versionLabel}</p>
            {status.available ? (
              <>
                <p className="update-available">发现新版本：{status.latestTag}</p>
                {sizeText && <p className="auth-hint">安装包大小：{sizeText}</p>}
                {status.notes.trim() && (
                  <div className="update-notes">{status.notes.trim()}</div>
                )}
                {!status.canInstall && (
                  <p className="auth-hint">
                    当前为源码开发模式，不支持自动替换程序，请到发布页手动下载新版。
                  </p>
                )}
              </>
            ) : (
              <p className="auth-hint">{status.message || "当前已是最新版本。"}</p>
            )}
          </>
        )}
        {phase === "idle" && !status && !error && (
          <p className="auth-hint">暂无更新信息。</p>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="update-actions">
          {phase === "idle" && (
            <>
              {!status?.available && (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void runCheck(true)}
                >
                  {error ? "重试" : "重新检查"}
                </button>
              )}
              {status?.available && !status.canInstall && status.releaseUrl && (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void openReleasePage()}
                >
                  打开下载页
                </button>
              )}
              <button type="button" className="secondary-button" onClick={close}>
                关闭
              </button>
              {status?.available && status.canInstall && (
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => void startInstall()}
                >
                  立即更新
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}