import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  BibleDocumentResponse,
  DerivativeInfo,
  HealthReport,
  Project,
  SettingEntry,
} from "../types";
import { BiblePanel } from "./BiblePanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };

const entry: SettingEntry = {
  id: "s-abc123",
  type: "worldview",
  name: "雾都",
  aliases: ["雾港"],
  fields: {},
  refs: [],
  body: "浓雾笼罩的港口。",
};

const bible: BibleDocumentResponse = { entries: [entry], sourceHash: "hash-1" };
const freshDerivatives: DerivativeInfo[] = [
  { path: "01-设定/01-世界观.md", kind: "worldview", sourceHash: "hash-1", stale: false },
];
const staleDerivatives: DerivativeInfo[] = [
  { path: "01-设定/01-世界观.md", kind: "worldview", sourceHash: "old", stale: true },
];
const healthy: HealthReport = { issues: [] };

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getBible: vi.fn().mockResolvedValue(bible),
    getDerivatives: vi.fn().mockResolvedValue(freshDerivatives),
    getHealth: vi.fn().mockResolvedValue(healthy),
    createBibleEntry: vi.fn().mockResolvedValue(bible),
    deleteBibleEntry: vi.fn().mockResolvedValue({ entries: [], sourceHash: "hash-2" }),
    regenerateDerivatives: vi.fn().mockResolvedValue(freshDerivatives),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi) {
  render(<BiblePanel open project={project} api={api} onClose={() => {}} />);
}

it("test_打开设定面板_加载并展示条目", async () => {
  mount(fakeApi());
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  expect(screen.getByRole("heading", { name: "世界观" })).toBeInTheDocument();
  expect(screen.getByText("浓雾笼罩的港口。")).toBeInTheDocument();
});

it("test_新增条目_调用createBibleEntry并刷新", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());

  await userEvent.clear(screen.getByLabelText("条目名称"));
  await userEvent.type(screen.getByLabelText("条目名称"), "林岚");
  await userEvent.click(screen.getByRole("button", { name: "新增条目" }));

  await waitFor(() =>
    expect(api.createBibleEntry).toHaveBeenCalledWith("project-1", expect.objectContaining({ name: "林岚" })),
  );
});

it("test_派生物过期_显示重新生成按钮并调用重建", async () => {
  const api = fakeApi({ getDerivatives: vi.fn().mockResolvedValue(staleDerivatives) });
  mount(api);
  await waitFor(() => expect(screen.getByText("雾都")).toBeInTheDocument());
  const button = await screen.findByRole("button", { name: "重新生成派生物" });
  await userEvent.click(button);
  await waitFor(() => expect(api.regenerateDerivatives).toHaveBeenCalledWith("project-1"));
});
