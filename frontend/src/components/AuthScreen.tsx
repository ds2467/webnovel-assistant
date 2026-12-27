import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/core";
import {
  loginAccount,
  registerAccount,
  setupAdmin,
} from "../api/auth";
import type { ShellBootstrap } from "../types";
import type { CentralUserView, LocalAuthStatus } from "../types/auth";
import { requestUpdateCheck } from "../lib/updateEvents";

interface AuthScreenProps {
  bootstrap: ShellBootstrap;
  status: LocalAuthStatus;
  onAuthenticated: (user: CentralUserView) => void;
  onRetryStatus: () => void;
}

type AuthMode = "login" | "register" | "setup";

const INPUT_CLASS = "auth-input";
const PRIMARY_CLASS = "primary-button auth-submit";

function initialMode(status: LocalAuthStatus): AuthMode {
  if (!status.initialized) {
    if (status.setupAllowed === true) return "setup";
    return status.registrationMode === "closed" ? "login" : "register";
  }
  return "login";
}

export function AuthScreen({
  bootstrap,
  status,
  onAuthenticated,
  onRetryStatus,
}: AuthScreenProps) {
  const [mode, setMode] = useState<AuthMode>(() => initialMode(status));
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // 中心服务从不可用恢复或初始化状态变化时，自动切到正确表单。
  useEffect(() => {
    if (!status.centralAvailable) return;
    setMode((current) => {
      // 管理员初始化只在中心服务明确允许时展示；独立版不提供管理员注册。
      if (!status.initialized && status.setupAllowed === true) return "setup";
      if (current === "setup" && status.setupAllowed !== true) {
        return status.registrationMode === "closed" ? "login" : "register";
      }
      if (status.initialized && current === "setup") return "login";
      if (current === "register" && status.registrationMode === "closed") return "login";
      return current;
    });
  }, [status.centralAvailable, status.initialized, status.registrationMode, status.setupAllowed]);

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setPassword("");
    setConfirmPassword("");
    setError("");
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    if (!username.trim()) {
      setError("请输入用户名");
      return;
    }
    if (mode !== "login" && !displayName.trim()) {
      setError("请输入显示名");
      return;
    }
    if (password.length < 8 && mode !== "login") {
      setError("密码至少需要 8 位");
      return;
    }
    if (mode !== "login" && password !== confirmPassword) {
      setError("两次输入的密码不一致");
      return;
    }
    if (mode === "register" && status.registrationMode === "invite" && !inviteCode.trim()) {
      setError("请输入邀请码");
      return;
    }
    setBusy(true);
    try {
      let user: CentralUserView;
      if (mode === "setup") {
        user = await setupAdmin(bootstrap, {
          username: username.trim(),
          displayName: displayName.trim(),
          password,
        });
      } else if (mode === "register") {
        user = await registerAccount(bootstrap, {
          username: username.trim(),
          displayName: displayName.trim(),
          password,
          ...(status.registrationMode === "invite"
            ? { inviteCode: inviteCode.trim() }
            : {}),
        });
      } else {
        user = await loginAccount(bootstrap, {
          username: username.trim(),
          password,
        });
      }
      onAuthenticated(user);
    } catch (caught) {
      setError(
        caught instanceof ApiError || caught instanceof Error
          ? caught.message || "操作失败，请稍后重试"
          : "操作失败，请稍后重试",
      );
    } finally {
      setBusy(false);
    }
  };

  if (status.clientSupported === false) {
    return (
      <main className="auth-screen">
        <section className="auth-card" aria-labelledby="auth-title">
          <p className="eyebrow">拾墨 · 创作工作台</p>
          <h1 id="auth-title">客户端版本过低</h1>
          <p className="auth-hint" role="alert">
            {status.upgradeMessage ||
              `当前客户端版本 ${status.clientVersion || "未知"} 过低，中心服务要求至少 ${status.minClientVersion}，请升级客户端后再登录。`}
          </p>
          <p className="auth-hint">你的书稿仍保存在本机，升级客户端不会删除本地作品。</p>
          <button type="button" className={PRIMARY_CLASS} onClick={onRetryStatus}>
            已升级，重新检测
          </button>
          <div className="auth-switch">
            <button type="button" className="auth-link" onClick={() => requestUpdateCheck()}>
              检查更新
            </button>
          </div>
        </section>
      </main>
    );
  }

  if (!status.centralAvailable) {
    return (
      <main className="auth-screen">
        <section className="auth-card" aria-labelledby="auth-title">
          <p className="eyebrow">拾墨 · 创作工作台</p>
          <h1 id="auth-title">无法连接中心服务</h1>
          <p className="auth-hint">
            当前无法访问账号服务{status.centralUrl ? `（${status.centralUrl}）` : ""}，
            请检查网络或联系管理员确认服务地址。
          </p>
          <button type="button" className={PRIMARY_CLASS} onClick={onRetryStatus}>
            重新连接
          </button>
          <div className="auth-switch">
            <button type="button" className="auth-link" onClick={() => requestUpdateCheck()}>
              检查更新
            </button>
          </div>
        </section>
      </main>
    );
  }

  const title = mode === "setup"
    ? "创建初始管理员"
    : mode === "register"
      ? "注册账号"
      : "登录拾墨";
  const hint = mode === "setup"
    ? "首次使用请沿用原单机作者身份创建管理员账号，本机已有作品将自动归属。"
    : mode === "register"
      ? status.registrationMode === "invite"
        ? "请输入管理员提供的邀请码完成注册。"
        : "填写账号信息即可注册使用。"
      : "使用账号登录后，书稿与个人数据仍保存在本机。";

  return (
    <main className="auth-screen">
      <section className="auth-card" aria-labelledby="auth-title">
        <p className="eyebrow">拾墨 · 创作工作台</p>
        <h1 id="auth-title">{title}</h1>
        <p className="auth-hint">{hint}</p>
        <form className="auth-form" onSubmit={(event) => void submit(event)}>
          {mode === "register" && status.registrationMode === "invite" && (
            <label className="field-label">
              邀请码
              <input
                className={INPUT_CLASS}
                name="inviteCode"
                autoComplete="off"
                value={inviteCode}
                onChange={(event) => setInviteCode(event.target.value)}
                disabled={busy}
              />
            </label>
          )}
          <label className="field-label">
            用户名
            <input
              className={INPUT_CLASS}
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={busy}
            />
          </label>
          {mode !== "login" && (
            <label className="field-label">
              显示名
              <input
                className={INPUT_CLASS}
                name="displayName"
                autoComplete="nickname"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                disabled={busy}
              />
            </label>
          )}
          <label className="field-label">
            密码
            <input
              className={INPUT_CLASS}
              type="password"
              name="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={busy}
            />
          </label>
          {mode !== "login" && (
            <label className="field-label">
              确认密码
              <input
                className={INPUT_CLASS}
                type="password"
                name="confirmPassword"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                disabled={busy}
              />
            </label>
          )}
          {error && <p className="form-error" role="alert">{error}</p>}
          <button type="submit" className={PRIMARY_CLASS} disabled={busy}>
            {busy
              ? "请稍候…"
              : mode === "setup"
                ? "创建管理员并进入"
                : mode === "register"
                  ? "注册并登录"
                  : "登录"}
          </button>
        </form>

        {mode === "login" && status.registrationMode !== "closed" && (
          <div className="auth-switch">
            <span>还没有账号？</span>
            <button type="button" className="auth-link" onClick={() => switchMode("register")}>
              {status.registrationMode === "invite" ? "使用邀请码注册" : "注册账号"}
            </button>
          </div>
        )}
        {mode === "register" && (
          <div className="auth-switch">
            <span>已有账号？</span>
            <button type="button" className="auth-link" onClick={() => switchMode("login")}>
              返回登录
            </button>
          </div>
        )}
        {mode === "login" && status.registrationMode === "closed" && (
          <p className="auth-footnote">账号由管理员开通，如需使用请联系管理员。</p>
        )}
        {mode === "setup" && (
          <p className="auth-footnote">创建完成后请妥善保管管理员密码。</p>
        )}
        <div className="auth-switch">
          <button type="button" className="auth-link" onClick={() => requestUpdateCheck()}>
            检查更新
          </button>
        </div>
      </section>
    </main>
  );
}