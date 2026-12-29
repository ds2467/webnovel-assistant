import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { AdminUsageReport, ModelChannelView } from "../types/admin";
import { AiAdminPanel } from "./AiAdminPanel";
import { getAdminUsage, listAdminModelGrants, listAdminModels } from "../api/centralAdmin";

vi.mock("../api/centralAdmin", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/centralAdmin")>();
  return {
    ...actual,
    listAdminModels: vi.fn(),
    listAdminModelGrants: vi.fn(),
    getAdminUsage: vi.fn(),
  };
});

const channel: ModelChannelView = {
  id: "mc-1",
  name: "Kimi K3 Flash",
  provider: "compatible",
  baseUrl: "https://ark.example.test/api/v3",
  model: "kimi-k3-2-flash-261221",
  keyConfigured: true,
  keyHint: "sk-****",
  active: true,
  priceIn: 1,
  priceOut: 2,
  disableThinking: true,
  description: "速度快、成本低，适合日常润色",
  updatedBy: "admin",
  updatedAt: "2026-12-30T00:00:00+00:00",
};

it("test_模型特点说明浮层_挂载到body且不使用原生title", async () => {
  vi.mocked(listAdminModels).mockResolvedValue([channel]);
  vi.mocked(listAdminModelGrants).mockResolvedValue([]);
  vi.mocked(getAdminUsage).mockResolvedValue(null as unknown as AdminUsageReport);
  const user = userEvent.setup();
  render(
    <AiAdminPanel
      csrf="csrf"
      busy={false}
      users={[]}
      runAction={async () => true}
      fail={() => {}}
    />,
  );

  const trigger = await screen.findByRole("button", { name: "查看「Kimi K3 Flash」的特点说明" });
  expect(trigger).not.toHaveAttribute("title");
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  await user.hover(trigger);
  const tooltip = await screen.findByRole("tooltip");
  expect(tooltip).toHaveTextContent(channel.description);
  expect(tooltip.parentElement).toBe(document.body);
  expect(tooltip).toHaveStyle({ position: "fixed" });
  expect(trigger).toHaveAttribute("aria-describedby", tooltip.id);
  await user.unhover(trigger);
  await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
});
