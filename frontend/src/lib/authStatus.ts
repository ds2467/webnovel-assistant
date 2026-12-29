import type { CentralUserView, LocalAuthStatus } from "../types/auth";

/**
 * 登录、自动登录或改密成功后同步登录态。
 * 后端在这些入口都会写入自动登录 cookie，因此同时恢复 autoLoginAvailable，
 * 避免此前自动登录失败或退出留下的内存标记让本会话再也无法自动恢复。
 */
export function signedInStatus(
  status: LocalAuthStatus | null,
  user: CentralUserView,
): LocalAuthStatus | null {
  return status
    ? { ...status, authenticated: true, user, autoLoginAvailable: true }
    : status;
}
