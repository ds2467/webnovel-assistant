import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { ShellBridge } from "../shell";
import type { UpdateStatus } from "../types/update";

vi.mock("../api/update", () => ({
  checkForUpdate: vi.fn(),
  downloadUpdate: vi.fn(),
  applyUpdate: vi.fn(),
}));

import { applyUpdate, checkForUpdate, downloadUpdate } from "../api/update";
import { requestUpdateCheck } from "../lib/updateEvents";
import { UpdateGate } from "./UpdateGate";

const bootstrap = { startupToken: "startup", csrfToken: "csrf" };

function makeStatus(patch: Partial<UpdateStatus> = {}): UpdateStatus {
  return {
    currentVersion: "2.0.0",
    currentBuild: 0,
    versionLabel: "2.0.0",
    canInstall: true,
    status: "up_to_date",
    available: false,
    latestTag: null,
    latestVersion: null,
    latestBuild: null,
    notes: "",
    publishedAt: null,
    assetSize: 0,
    releaseUrl: "",
    message: "当前已是最新版本。",
    ...patch,
  };
}

const availableStatus = makeStatus({
  status: "update_available",
  available: true,
  latestTag: "v2.0.0-build.8",
  latestVersion: "拾墨 v2.0.0-build.8",
  latestBuild: 8,
  notes: "新增自动更新功能",
  assetSize: 20 * 1024 * 1024,
  releaseUrl: "https://github.com/ds2467/webnovel-assistant/releases/tag/v2.0.0-build.8",
  message: "发现新版本 v2.0.0-build.8。",
});

beforeEach(() => {
  vi.clearAllMocks();
});

it("test_自动检查_发现新版本弹窗_点击立即更新后下载应用并关闭窗口重启", async () => {
  vi.mocked(checkForUpdate).mockResolvedValue(availableStatus);
  vi.mocked(downloadUpdate).mockResolvedValue({
    ready: true, fileName: "ShiMo-v2.0.0-build.8.exe", size: 123, versionLabel: "v2.0.0-build.8", message: "ok",
  });
  vi.mocked(applyUpdate).mockResolvedValue({
    started: true, versionLabel: "v2.0.0-build.8", logPath: "update.log", message: "ok",
  });
  const shell = { quitForUpdate: vi.fn().mockResolvedValue(true) } as unknown as ShellBridge;

  render(<UpdateGate bootstrap={bootstrap} shell={shell} />);

  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(screen.getByText("发现新版本：v2.0.0-build.8")).toBeInTheDocument();
  expect(screen.getByText("当前版本：2.0.0")).toBeInTheDocument();
  expect(screen.getByText("新增自动更新功能")).toBeInTheDocument();
  expect(checkForUpdate).toHaveBeenCalledWith(bootstrap, false);

  await userEvent.click(screen.getByRole("button", { name: "立即更新" }));

  expect(await screen.findByText(/程序即将自动关闭并重启/)).toBeInTheDocument();
  expect(downloadUpdate).toHaveBeenCalledWith(bootstrap);
  expect(applyUpdate).toHaveBeenCalledWith(bootstrap);
  await waitFor(() => expect(shell.quitForUpdate).toHaveBeenCalledTimes(1), { timeout: 3000 });
});

it("test_启动时已是最新版本不打扰_手动检查才弹窗显示最新", async () => {
  vi.mocked(checkForUpdate).mockResolvedValue(makeStatus());

  render(<UpdateGate bootstrap={bootstrap} />);

  await waitFor(() => expect(checkForUpdate).toHaveBeenCalledWith(bootstrap, false));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  act(() => requestUpdateCheck());

  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(await screen.findByText("当前已是最新版本。")).toBeInTheDocument();
  expect(checkForUpdate).toHaveBeenLastCalledWith(bootstrap, true);
});

it("test_自动检查失败保持静默_手动检查失败显示错误并可重试", async () => {
  vi.mocked(checkForUpdate).mockRejectedValue(new Error("检查更新失败：网络不可用"));

  render(<UpdateGate bootstrap={bootstrap} />);
  await waitFor(() => expect(checkForUpdate).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  act(() => requestUpdateCheck());
  expect(await screen.findByRole("alert")).toHaveTextContent("检查更新失败：网络不可用");
  expect(screen.getByRole("button", { name: "重试" })).toBeInTheDocument();
});

it("test_源码模式_不自动弹窗_手动检查后可打开发布页", async () => {
  vi.mocked(checkForUpdate).mockResolvedValue(makeStatus({
    ...availableStatus,
    canInstall: false,
  }));

  render(<UpdateGate bootstrap={bootstrap} />);

  await waitFor(() => expect(checkForUpdate).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  act(() => requestUpdateCheck());
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "立即更新" })).not.toBeInTheDocument();
  expect(screen.getByText(/源码开发模式/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "打开下载页" })).toBeInTheDocument();
});