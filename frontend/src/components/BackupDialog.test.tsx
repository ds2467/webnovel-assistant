import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { BackupResult, Project } from "../types";
import { BackupDialog } from "./BackupDialog";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const backup: BackupResult = {
  backupId: "backup-0123456789abcdef0123456789abcdef",
  baseBackupId: null, projectId: "project-1", kind: "full",
  timestamp: "2026-01-01T00:00:00Z", target: "/bk",
  manifestPath: "/bk/backup-x/backup-manifest.json", fileCount: 3,
  faultDomain: "same-volume", independentFaultDomain: false, rpoVerified: false,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    issueGrant: vi.fn().mockResolvedValue({ token: "grant-token" }),
    getBackupStatus: vi.fn().mockResolvedValue({
      lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null,
      targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
    }),
    createBackup: vi.fn().mockResolvedValue(backup),
    listBackups: vi.fn().mockResolvedValue([backup]),
    restoreBackup: vi.fn().mockResolvedValue({
      projectId: "project-1", backupId: backup.backupId, destination: "/out/恢复的书库",
      fileCount: 3, totalBytes: 100, verified: true,
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(
  api: WorkbenchApi,
  selectDirectory: () => Promise<string | null>,
  prepareBackup: () => Promise<boolean> = vi.fn().mockResolvedValue(true),
  onOpenRestored?: (destination: string) => Promise<boolean>,
) {
  render(<BackupDialog open project={project} api={api} selectDirectory={selectDirectory}
    prepareBackup={prepareBackup} onOpenRestored={onOpenRestored} onClose={() => {}} />);
}

/** Click the primary submit button sharing a label with a tab button. */
async function clickPrimaryButton(name: string) {
  const button = screen.getAllByRole("button", { name })
    .find((element) => element.className.includes("primary-button"));
  if (!button) throw new Error(`primary button "${name}" not found`);
  await userEvent.click(button);
}

it("test_创建备份_保存后签发授权并成功写入目标目录", async () => {
  const api = fakeApi();
  const prepareBackup = vi.fn().mockResolvedValue(true);
  mount(api, vi.fn().mockResolvedValue("/bk"), prepareBackup);

  await userEvent.click(screen.getByText("点击选择备份存放目录…"));
  await waitFor(() => expect(screen.getByText("/bk")).toBeInTheDocument());
  await clickPrimaryButton("创建备份");

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledWith("project-1", "backup", "/bk"));
  await waitFor(() => expect(api.createBackup).toHaveBeenCalledWith("project-1", "/bk", "grant-token"));
  expect(prepareBackup).toHaveBeenCalledTimes(1);
  expect(prepareBackup.mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(api.issueGrant).mock.invocationCallOrder[0]);
  expect(screen.getByText(/已创建备份/)).toBeInTheDocument();
  expect(screen.getByText(backup.backupId)).toBeInTheDocument();
  expect(screen.getByText(/仅同盘快照，不能抵御整盘故障/)).toBeInTheDocument();
  expect(screen.getByText(/磁盘故障 RPO 未达标/)).toBeInTheDocument();
});

it("test_创建备份_显示上次成功时间并验证独立故障域", async () => {
  const previous = {
    lastSuccessAt: "2025-12-31T08:00:00Z", lastBackupId: backup.backupId, lastKind: "full",
    lastTarget: "/old-bk", targets: ["/old-bk"], faultDomain: "same-disk",
    independentFaultDomain: false, rpoVerified: false,
  };
  const independent: BackupResult = {
    ...backup, backupId: `backup-${"2".repeat(32)}`, target: "/bk2",
    timestamp: "2026-01-02T00:00:00Z", faultDomain: "independent-disk",
    independentFaultDomain: true, rpoVerified: true,
  };
  const onBackupCreated = vi.fn();
  const api = fakeApi({
    getBackupStatus: vi.fn().mockResolvedValue(previous),
    createBackup: vi.fn().mockResolvedValue(independent),
  });
  render(<BackupDialog open project={project} api={api}
    selectDirectory={vi.fn().mockResolvedValue("/bk2")}
    prepareBackup={vi.fn().mockResolvedValue(true)}
    onBackupCreated={onBackupCreated} onClose={() => {}} />);

  expect(await screen.findByText(/上次成功备份：/)).toHaveTextContent("/old-bk");
  expect(screen.getByText(/同一物理磁盘的不同分区/)).toBeInTheDocument();

  await userEvent.click(screen.getByText("点击选择备份存放目录…"));
  await clickPrimaryButton("创建备份");

  await waitFor(() => expect(api.createBackup).toHaveBeenCalledWith("project-1", "/bk2", "grant-token"));
  expect(screen.getByText(/独立故障域已验证（不同物理磁盘）/)).toBeInTheDocument();
  expect(screen.getByText(/磁盘故障 RPO 已验证/)).toBeInTheDocument();
  expect(onBackupCreated).toHaveBeenCalledTimes(1);
});

it("test_保存自动备份设置_签发目录授权并提交设置", async () => {
  const onBackupCreated = vi.fn();
  const updateBackupSettings = vi.fn().mockResolvedValue({
    lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null,
    targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
    autoEnabled: true, autoDir: "/auto", autoKeep: 3, lastAutoDate: null, lastAutoError: "",
  });
  const api = fakeApi({ updateBackupSettings });
  render(<BackupDialog open project={project} api={api}
    selectDirectory={vi.fn().mockResolvedValue("/auto")}
    prepareBackup={vi.fn().mockResolvedValue(true)}
    onBackupCreated={onBackupCreated} onClose={() => {}} />);

  const toggle = await screen.findByLabelText("每日首次打开自动备份");
  expect(toggle).not.toBeChecked();
  await userEvent.click(toggle);
  await userEvent.click(screen.getByText("点击选择自动备份存放目录…"));
  await waitFor(() => expect(screen.getByText("/auto")).toBeInTheDocument());
  expect(screen.getByText(/实际保存位置/)).toHaveTextContent("/auto/拾墨自动备份");
  await userEvent.clear(screen.getByLabelText("自动备份保留份数"));
  await userEvent.type(screen.getByLabelText("自动备份保留份数"), "3");
  await userEvent.click(screen.getByRole("button", { name: "保存自动备份设置" }));

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledWith("project-1", "backup", "/auto"));
  await waitFor(() => expect(updateBackupSettings).toHaveBeenCalledWith("project-1", {
    autoEnabled: true, autoDir: "/auto", autoKeep: 3, oneTimeGrant: "grant-token",
  }));
  expect(screen.getByText(/已开启：每天首次打开时自动备份/)).toBeInTheDocument();
  expect(onBackupCreated).toHaveBeenCalled();
});

it("test_自动备份设置保存中_禁止切换开关", async () => {
  let resolveSave!: (value: Awaited<ReturnType<WorkbenchApi["updateBackupSettings"]>>) => void;
  const pending = new Promise<Awaited<ReturnType<WorkbenchApi["updateBackupSettings"]>>>(
    (resolve) => { resolveSave = resolve; },
  );
  const api = fakeApi({ updateBackupSettings: vi.fn().mockReturnValue(pending) });
  render(<BackupDialog open project={project} api={api}
    selectDirectory={vi.fn().mockResolvedValue("/auto")}
    prepareBackup={vi.fn().mockResolvedValue(true)} onClose={() => {}} />);
  const toggle = await screen.findByLabelText("每日首次打开自动备份");
  await userEvent.click(toggle);
  await userEvent.click(screen.getByText("点击选择自动备份存放目录…"));
  await userEvent.click(screen.getByRole("button", { name: "保存自动备份设置" }));

  expect(toggle).toBeDisabled();
  expect(screen.getByRole("button", { name: "保存中…" })).toBeDisabled();
  resolveSave({
    lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null,
    targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
    autoEnabled: true, autoDir: "/auto", autoKeep: 5, lastAutoDate: null, lastAutoError: "",
  });
  expect(await screen.findByText(/已开启：每天首次打开时自动备份/)).toBeInTheDocument();
  expect(toggle).toBeEnabled();
});

it("test_创建备份_保存失败时阻断授权与写入", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue("/bk"), vi.fn().mockResolvedValue(false));

  await userEvent.click(screen.getByText("点击选择备份存放目录…"));
  await clickPrimaryButton("创建备份");

  expect(await screen.findByText("当前章节尚未安全保存，未创建备份。")).toBeInTheDocument();
  expect(api.issueGrant).not.toHaveBeenCalled();
  expect(api.createBackup).not.toHaveBeenCalled();
});

it("test_恢复备份_恢复到新目录后可打开独立副本", async () => {
  const api = fakeApi();
  const prepareBackup = vi.fn().mockResolvedValue(true);
  const onOpenRestored = vi.fn().mockResolvedValue(true);
  const selectDirectory = vi.fn()
    .mockResolvedValueOnce("/bk")
    .mockResolvedValueOnce("/restore-parent");
  mount(api, selectDirectory, prepareBackup, onOpenRestored);

  await userEvent.click(screen.getByRole("button", { name: "恢复备份" }));
  await userEvent.click(screen.getByText("点击选择备份所在目录…"));
  await userEvent.click(screen.getByRole("button", { name: "读取备份列表" }));

  await waitFor(() => expect(api.listBackups).toHaveBeenCalledWith("project-1", "/bk", "grant-token"));
  await waitFor(() => expect(screen.getByText(backup.backupId)).toBeInTheDocument());

  await userEvent.click(screen.getByText(backup.backupId));
  await userEvent.click(screen.getByText("点击选择恢复位置的父目录…"));
  await clickPrimaryButton("恢复备份");

  const destination = "/restore-parent/恢复的书库";
  await waitFor(() => expect(api.issueGrant).toHaveBeenLastCalledWith("project-1", "restore", destination));
  await waitFor(() => expect(api.restoreBackup).toHaveBeenCalledWith(
    "project-1", "/bk", backup.backupId, destination, "grant-token",
  ));
  expect(screen.getByText(/已恢复 3 个文件/)).toBeInTheDocument();
  expect(prepareBackup).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "打开恢复副本" }));
  expect(onOpenRestored).toHaveBeenCalledWith("/out/恢复的书库");
});

it("test_恢复遇目录冲突_提示更换目录且不写入", async () => {
  const restoreBackup = vi.fn().mockRejectedValue(new ApiError("conflict", "conflict", 409));
  const api = fakeApi({ restoreBackup });
  const selectDirectory = vi.fn()
    .mockResolvedValueOnce("/bk")
    .mockResolvedValueOnce("/restore-parent");
  mount(api, selectDirectory);

  await userEvent.click(screen.getByRole("button", { name: "恢复备份" }));
  await userEvent.click(screen.getByText("点击选择备份所在目录…"));
  await userEvent.click(screen.getByRole("button", { name: "读取备份列表" }));
  await waitFor(() => expect(screen.getByText(backup.backupId)).toBeInTheDocument());
  await userEvent.click(screen.getByText(backup.backupId));
  await userEvent.click(screen.getByText("点击选择恢复位置的父目录…"));
  await clickPrimaryButton("恢复备份");

  await waitFor(() => expect(restoreBackup).toHaveBeenCalled());
  expect(screen.getByText(/恢复目录已存在或备份无效/)).toBeInTheDocument();
});
