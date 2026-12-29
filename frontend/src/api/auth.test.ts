import { describe, expect, it, vi } from "vitest";
import {
  autoLoginAccount,
  changeAccountPassword,
  getAuthStatus,
  loginAccount,
  logoutAccount,
  registerAccount,
  setupAdmin,
} from "./auth";

const bootstrap = { startupToken: "startup-secret", csrfToken: "csrf-secret" };
const envelope = (data: unknown, status = 200) => new Response(
  JSON.stringify({ code: status >= 400 ? "ERR" : 0, message: status >= 400 ? "失败" : "success", data }),
  { status, headers: { "Content-Type": "application/json" } },
);

describe("auth api", () => {
  it("test_认证请求_携带启动凭证与写请求CSRF", async () => {
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(envelope({ ok: true })));
    await getAuthStatus(bootstrap, fetcher as unknown as typeof fetch);
    await loginAccount(bootstrap, { username: "author", password: "pass-1234" }, fetcher as unknown as typeof fetch);
    await registerAccount(bootstrap, {
      username: "reader", displayName: "读者", password: "pass-1234", inviteCode: "ABC",
    }, fetcher as unknown as typeof fetch);
    await setupAdmin(bootstrap, {
      username: "author", displayName: "石三", password: "pass-1234",
    }, fetcher as unknown as typeof fetch);
    await logoutAccount(bootstrap, fetcher as unknown as typeof fetch);
    await changeAccountPassword(bootstrap, {
      oldPassword: "old-pass-1", newPassword: "new-pass-1",
    }, fetcher as unknown as typeof fetch);

    expect(fetcher.mock.calls.map(([url]) => String(url))).toEqual([
      "/api/auth/status",
      "/api/auth/login",
      "/api/auth/register",
      "/api/auth/setup",
      "/api/auth/logout",
      "/api/auth/password",
    ]);
    for (const [, init] of fetcher.mock.calls) {
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe("Bearer startup-secret");
    }
    expect(new Headers(fetcher.mock.calls[0][1].headers).get("X-CSRF-Token")).toBeNull();
    expect(new Headers(fetcher.mock.calls[1][1].headers).get("X-CSRF-Token")).toBe("csrf-secret");
    expect(new Headers(fetcher.mock.calls[4][1].headers).get("X-CSRF-Token")).toBe("csrf-secret");
    expect(new Headers(fetcher.mock.calls[0][1].headers).get("Content-Type")).toBeNull();
    expect(new Headers(fetcher.mock.calls[1][1].headers).get("Content-Type")).toBe("application/json");
  });

  it("test_自动登录_携带启动凭证并提交POST与CSRF", async () => {
    const fetcher = vi.fn().mockResolvedValue(envelope({ id: "u-1" }));
    await autoLoginAccount(bootstrap, fetcher as unknown as typeof fetch);
    expect(fetcher).toHaveBeenCalledTimes(1);
    const [url, init] = fetcher.mock.calls[0];
    expect(String(url)).toBe("/api/auth/auto-login");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("csrf-secret");
  });

  it("test_认证失败_抛出带服务端消息的错误", async () => {
    const fetcher = vi.fn().mockResolvedValue(envelope(null, 401));
    await expect(
      loginAccount(bootstrap, { username: "author", password: "wrong" }, fetcher as unknown as typeof fetch),
    ).rejects.toMatchObject({ message: "失败", code: "ERR", status: 401 });
  });
});