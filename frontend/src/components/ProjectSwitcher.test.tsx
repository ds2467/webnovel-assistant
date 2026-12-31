import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { Project, ProjectSummary } from "../types";
import { ProjectSwitcher } from "./ProjectSwitcher";

const project: Project = { projectId: "p-1", name: "雾都余烬" };
const summaries: ProjectSummary[] = [
  { projectId: "p-1", name: "雾都余烬", root: "E:/lib/a", platform: "无", schemaVersion: 1 },
  { projectId: "p-2", name: "旧梦", root: "E:/lib/b", platform: "无", schemaVersion: 1 },
  { projectId: "p-3", name: "长夜", root: "E:/lib/c", platform: "无", schemaVersion: 1 },
  { projectId: "p-4", name: "归途", root: "E:/lib/d", platform: "无", schemaVersion: 1 },
  { projectId: "p-5", name: "潮声", root: "E:/lib/e", platform: "无", schemaVersion: 1 },
  { projectId: "p-6", name: "更早的作品", root: "E:/lib/f", platform: "无", schemaVersion: 1 },
];

it("test_项目切换器_触发器显示当前作品名并带菜单展开状态", async () => {
  render(<ProjectSwitcher project={project} projects={summaries} />);
  const trigger = screen.getByRole("button", { name: "切换作品：雾都余烬" });
  expect(trigger).toHaveAttribute("aria-haspopup", "menu");
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("menu", { name: "项目切换" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("menu", { name: "项目切换" })).not.toBeInTheDocument();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
});

it("test_项目切换器_最近作品最多五个且当前项带当前标记", async () => {
  render(<ProjectSwitcher project={project} projects={summaries} onSwitchProject={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  const menu = screen.getByRole("menu", { name: "项目切换" });
  const items = within(menu).getAllByRole("menuitem").filter((item) => item.hasAttribute("aria-current"));
  expect(items.map((item) => item.getAttribute("aria-current"))).toEqual(["true"]);
  expect(within(menu).getByRole("menuitem", { name: /雾都余烬/ })).toHaveTextContent("当前");
  // 书架 6 部作品只展示前 5 个最近作品。
  expect(within(menu).getByRole("menuitem", { name: /潮声/ })).toBeInTheDocument();
  expect(within(menu).queryByRole("menuitem", { name: /更早的作品/ })).not.toBeInTheDocument();
});

it("test_项目切换器_点击其他作品请求切换且当前作品不重复打开", async () => {
  const onSwitch = vi.fn().mockResolvedValue({ ok: true });
  render(<ProjectSwitcher project={project} projects={summaries} onSwitchProject={onSwitch} />);
  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  const menu = screen.getByRole("menu", { name: "项目切换" });

  await userEvent.click(within(menu).getByRole("menuitem", { name: /雾都余烬/ }));
  expect(onSwitch).not.toHaveBeenCalled();
  expect(screen.queryByRole("menu", { name: "项目切换" })).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "旧梦" }));
  expect(onSwitch).toHaveBeenCalledWith("p-2");
  expect(screen.queryByRole("menu", { name: "项目切换" })).not.toBeInTheDocument();
});

it("test_项目切换器_切换失败时保留菜单并提示原因", async () => {
  const onSwitch = vi.fn().mockResolvedValue({ ok: false, message: "当前章节尚未安全保存" });
  render(<ProjectSwitcher project={project} projects={summaries} onSwitchProject={onSwitch} />);
  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "长夜" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("当前章节尚未安全保存");
  expect(screen.getByRole("menu", { name: "项目切换" })).toBeInTheDocument();
});

it("test_项目切换器_打开其他作品与返回作品库", async () => {
  const onOpenOther = vi.fn();
  const onExitLibrary = vi.fn();
  render(<ProjectSwitcher project={project} projects={summaries}
    onOpenOther={onOpenOther} onExitLibrary={onExitLibrary} />);
  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  await userEvent.click(screen.getByRole("menuitem", { name: /打开其他作品/ }));
  expect(onOpenOther).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("menu", { name: "项目切换" })).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  await userEvent.click(screen.getByRole("menuitem", { name: /返回作品库/ }));
  expect(onExitLibrary).toHaveBeenCalledTimes(1);
});

it("test_项目切换器_重命名只改显示名并在失败时提示", async () => {
  const onRename = vi.fn().mockResolvedValueOnce({ ok: false, message: "重命名失败，请稍后重试。" })
    .mockResolvedValueOnce({ ok: true });
  render(<ProjectSwitcher project={project} projects={summaries} onRenameProject={onRename} />);
  await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
  await userEvent.click(screen.getByRole("menuitem", { name: /重命名此作品/ }));

  const input = screen.getByLabelText("作品名称") as HTMLInputElement;
  expect(input).toHaveValue("雾都余烬");
  expect(screen.getByText("只改显示名，本地目录不变。")).toBeInTheDocument();
  await userEvent.clear(input);
  await userEvent.type(input, "雾都余烬·修订");
  await userEvent.click(screen.getByRole("button", { name: "保存名称" }));
  expect(onRename).toHaveBeenLastCalledWith("雾都余烬·修订");
  expect(await screen.findByRole("alert")).toHaveTextContent("重命名失败");

  // 空名不可提交；取消回到菜单列表。
  await userEvent.clear(input);
  expect(screen.getByRole("button", { name: "保存名称" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(screen.getByRole("menuitem", { name: /重命名此作品/ })).toBeInTheDocument();
});
