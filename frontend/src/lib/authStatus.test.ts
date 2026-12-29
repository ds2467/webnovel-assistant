import { expect, it } from "vitest";
import { signedInStatus } from "./authStatus";
import type { CentralUserView, LocalAuthStatus } from "../types/auth";

const user: CentralUserView = {
  id: "u-1",
  username: "author",
  displayName: "石三",
  role: "user",
  status: "active",
  mustChangePassword: false,
  signupSource: "open",
  createdAt: "2026-12-24T00:00:00+00:00",
  lastLoginAt: null,
};

const baseStatus: LocalAuthStatus = {
  appMode: "client",
  authenticated: false,
  user: null,
  initialized: true,
  registrationMode: "invite",
  setupAllowed: false,
  centralUrl: "http://127.0.0.1:8000",
  centralAvailable: true,
  clientVersion: "2.0.0",
  minClientVersion: "2.0.0",
  clientSupported: true,
  upgradeMessage: "",
  autoLoginAvailable: false,
};

it("test_登录成功_同步登录态并恢复自动登录标记", () => {
  const next = signedInStatus(baseStatus, user);
  expect(next).toMatchObject({ authenticated: true, user, autoLoginAvailable: true });
  expect(next?.appMode).toBe("client");
});

it("test_登录态为空_保持为空", () => {
  expect(signedInStatus(null, user)).toBeNull();
});
