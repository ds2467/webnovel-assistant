import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { Snapshot } from "../types";
import { SnapshotPanel } from "./SnapshotPanel";

const hash = "a".repeat(64);
const first: Snapshot = {
  snapshotId: "s-1", chapterId: "c-1", reason: "初稿", timestamp: "2026-01-01T00:00:00Z",
  wordCount: 2, spanCount: 1, contentHash: "x", fileHash: hash, snapshotFile: "s-1.json",
};
const second: Snapshot = {
  ...first, snapshotId: "s-2", reason: "manual", name: "定稿版",
  timestamp: "2026-01-02T00:00:00Z",
};

function mount(overrides: Partial<React.ComponentProps<typeof SnapshotPanel>> = {}) {
  const props = {
    snapshots: [first, second], loading: false, rollbackDisabled: false, readOnly: false,
    open: true, onOpenChange: vi.fn(), onCreate: vi.fn(), onRollback: vi.fn(),
    onRename: vi.fn(), onCompare: vi.fn(), ...overrides,
  };
  render(<SnapshotPanel {...props} />);
  return props;
}

it("test_快照命名_显示自定义名称并提交新名称", async () => {
  const props = mount();
  expect(screen.getByText("初稿")).toBeInTheDocument();
  expect(screen.getByText("定稿版")).toBeInTheDocument();

  const row = screen.getByText("初稿").closest("li")!;
  await userEvent.click(within(row).getByRole("button", { name: "命名" }));
  const input = within(row).getByLabelText("快照名称");
  expect(input).toHaveValue("初稿");
  await userEvent.clear(input);
  await userEvent.type(input, "  卷一初稿  ");
  await userEvent.click(within(row).getByRole("button", { name: "保存名称" }));

  expect(props.onRename).toHaveBeenCalledWith("s-1", "卷一初稿");
  expect(within(row).queryByLabelText("快照名称")).not.toBeInTheDocument();
});

it("test_快照命名_取消不发请求_只读时禁用", async () => {
  const props = mount();
  const row = screen.getByText("初稿").closest("li")!;
  await userEvent.click(within(row).getByRole("button", { name: "命名" }));
  await userEvent.type(within(row).getByLabelText("快照名称"), "改");
  await userEvent.click(within(row).getByRole("button", { name: "取消" }));
  expect(props.onRename).not.toHaveBeenCalled();

  const readonlyProps = mount({ readOnly: true });
  const readonlyRow = screen.getAllByText("初稿").at(-1)!.closest("li")!;
  expect(within(readonlyRow).getByRole("button", { name: "命名" })).toBeDisabled();
  expect(readonlyProps.onCompare).not.toHaveBeenCalled();
});

it("test_快照面板_一键对比当前", async () => {
  const props = mount();
  const row = screen.getByText("定稿版").closest("li")!;
  await userEvent.click(within(row).getByRole("button", { name: "对比当前" }));
  expect(props.onCompare).toHaveBeenCalledWith("s-2");
});