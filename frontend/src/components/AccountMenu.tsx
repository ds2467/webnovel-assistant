import { useEffect, useRef, useState, type FormEvent } from "react";
import { changeAccountPassword, getAdminTicket } from "../api/auth";
import type { WorkbenchApi } from "../api/client";
import { ApiError } from "../api/core";
import type { ShellBootstrap } from "../types";
import type { CentralUserView } from "../types/auth";
import type { ShellBridge } from "../shell";
import { requestUpdateCheck } from "../lib/updateEvents";
import { AiServiceDialog } from "./AiServiceDialog";

interface ChangePasswordFormProps {
  bootstrap: ShellBootstrap;
  user: CentralUserView;
  forced?: boolean;
  onChanged: (user: CentralUserView) => void;
  onCancel?: () => void;
  onLogout?: () => void;
}

export function ChangePasswordForm({
  bootstrap,
  user,
  forced = false,
  onChanged,
  onCancel,
  onLogout,
}: ChangePasswordFormProps) {
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    if (!oldPassword) {
      setError("请输入当前密码");
      return;
    }
    if (newPassword.length < 8) {
      setError("新密码至少需要 8 位");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("两次输入的新密码不一致");
      return;
    }
    setBusy(true);
    try {
      const updated = await changeAccountPassword(bootstrap, {
        oldPassword,
        newPassword,
      });
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      onChanged(updated);
    } catch (caught) {
      setError(
        caught instanceof ApiError || caught instanceof Error
          ? caught.message || "修改密码失败"
          : "修改密码失败",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="auth-form" onSubmit={(event) => void submit(event)}>
      <p className="auth-hint">
        {forced ? `${user.displayName}，首次登录请先修改密码。` : `当前账号：${user.username}`}
      </p>
      <label className="field-label">
        当前密码
        <input
          className="auth-input"
          type="password"
          name="oldPassword"
          autoComplete="current-password"
          value={oldPassword}
          onChange={(event) => setOldPassword(event.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field-label">
        新密码
        <input
          className="auth-input"
          type="password"
          name="newPassword"
          autoComplete="new-password"
          value={newPassword}
          onChange={(event) => setNewPassword(event.target.value)}
          disabled={busy}
        />
      </label>
      <label className="field-label">
        确认新密码
        <input
          className="auth-input"
          type="password"
          name="confirmPassword"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(event) => setConfirmPassword(event.target.value)}
          disabled={busy}
        />
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="auth-actions">
        <button type="submit" className="primary-button auth-submit" disabled={busy}>
          {busy ? "保存中…" : "确认修改"}
        </button>
        {!forced && onCancel && (
          <button type="button" className="secondary-button" onClick={onCancel} disabled={busy}>
            取消
          </button>
        )}
      </div>
      {forced && onLogout && (
        <button type="button" className="auth-link" onClick={onLogout} disabled={busy}>
          退出登录
        </button>
      )}
    </form>
  );
}

interface ForcedPasswordScreenProps {
  bootstrap: ShellBootstrap;
  user: CentralUserView;
  onChanged: (user: CentralUserView) => void;
  onLogout: () => void;
}

export function ForcedPasswordScreen({
  bootstrap,
  user,
  onChanged,
  onLogout,
}: ForcedPasswordScreenProps) {
  return (
    <main className="auth-screen">
      <section className="auth-card" aria-labelledby="change-password-title">
        <p className="eyebrow">拾墨 · 创作工作台</p>
        <h1 id="change-password-title">首次登录请修改密码</h1>
        <ChangePasswordForm
          bootstrap={bootstrap}
          user={user}
          forced
          onChanged={onChanged}
          onLogout={onLogout}
        />
      </section>
    </main>
  );
}

interface AccountMenuProps {
  bootstrap: ShellBootstrap;
  user: CentralUserView;
  api?: WorkbenchApi;
  shell?: ShellBridge;
  centralUrl?: string;
  onUpdated: (user: CentralUserView) => void;
  onLogout: () => void;
}

export function AccountMenu({
  bootstrap, user, api, shell, centralUrl, onUpdated, onLogout,
}: AccountMenuProps) {
  const [open, setOpen] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [adminError, setAdminError] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const adminUrl = centralUrl ? `${centralUrl.replace(/\/+$/, "")}/admin` : "";

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const openAdminConsole = async () => {
    setOpen(false);
    setAdminError("");
    let target = adminUrl;
    let manualLogin = false;
    try {
      const { ticket } = await getAdminTicket(bootstrap);
      target = `${adminUrl}?ticket=${encodeURIComponent(ticket)}`;
    } catch {
      manualLogin = true;
    }
    // 桌面壳通过原生桥接交给系统浏览器打开 http 链接，避免 window.open("about:blank")
    // 在 Windows 上触发「需要使用新应用以打开此 about 链接」弹窗。
    try {
      const opened = shell ? await shell.openExternal(target) : false;
      if (!opened) window.open(target, "_blank", "noopener,noreferrer");
    } catch {
      manualLogin = true;
      window.open(adminUrl, "_blank", "noopener,noreferrer");
    }
    if (manualLogin) setAdminError("未能获取后台快捷票据，请在后台页面手动登录。");
  };

  return (
    <div className="account-menu" ref={rootRef}>
      <button
        type="button"
        className="account-chip"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="account-avatar">{user.displayName.slice(0, 1)}</span>
        <span className="account-name">{user.displayName}</span>
        {user.role === "admin" && <span className="account-role">管理员</span>}
      </button>
      {open && (
        <div className="account-popover" role="menu">
          <div className="account-meta">{user.username}</div>
          {api && (
            <button
              type="button"
              role="menuitem"
              className="account-action"
              onClick={() => {
                setOpen(false);
                setAiOpen(true);
              }}
            >
              AI 服务
            </button>
          )}
          <button
            type="button"
            role="menuitem"
            className="account-action"
            onClick={() => {
              setOpen(false);
              requestUpdateCheck();
            }}
          >
            检查更新
          </button>
          {user.role === "admin" && adminUrl && (
            <button
              type="button"
              role="menuitem"
              className="account-action"
              onClick={() => void openAdminConsole()}
            >
              管理后台
            </button>
          )}
          <button
            type="button"
            role="menuitem"
            className="account-action"
            onClick={() => {
              setOpen(false);
              setDialogOpen(true);
            }}
          >
            修改密码
          </button>
          <button
            type="button"
            role="menuitem"
            className="account-action"
            onClick={() => {
              setOpen(false);
              onLogout();
            }}
          >
            退出登录
          </button>
        </div>
      )}
      {adminError && <span className="form-error" role="status">{adminError}</span>}
      {aiOpen && api && (
        <AiServiceDialog api={api} onClose={() => setAiOpen(false)} />
      )}
      {dialogOpen && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setDialogOpen(false);
        }}>
          <div className="auth-card account-dialog" role="dialog" aria-modal="true"
            aria-labelledby="account-password-title">
            <h2 id="account-password-title">修改密码</h2>
            <ChangePasswordForm
              bootstrap={bootstrap}
              user={user}
              onChanged={(updated) => {
                setDialogOpen(false);
                onUpdated(updated);
              }}
              onCancel={() => setDialogOpen(false)}
            />
          </div>
        </div>
      )}
    </div>
  );
}