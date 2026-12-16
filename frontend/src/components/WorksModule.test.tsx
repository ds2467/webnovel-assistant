import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { ShellBridge } from "../shell";
import type { ProjectSummary } from "../types";
import { WorksModule } from "./WorksModule";

const summaries: ProjectSummary[] = [
  { projectId: "p-1", name: "旧梦", root: "C:/Books/旧梦", platform: "无", schemaVersion: 1 },
  { projectId: "p-2", name: "长夜", root: "C:/Books/长夜", platform: "番茄", schemaVersion: 1 },
];

function setup(overrides: Record<string, unknown> = {}) {
  const shell = { selectDirectory: vi.fn().mockResolvedValue("C:/Books/新书") } as unknown as ShellBridge;
  const props = {
    shell, projects: summaries, project: null, busy: false,
    onOpenWork: vi.fn().mockResolvedValue({ ok: true }),
    onCreateWork: vi.fn().mockResolvedValue({ ok: true }),
    onImportTxt: vi.fn().mockResolvedValue({ ok: true }),
    onContinue: vi.fn(),
    ...overrides,
  };
  render(<WorksModule {...(props as Parameters<typeof WorksModule>[0])} />);
  return props;
}

it("test_作品库_空态提示并可新建作品进入写作台", async () => {
  const props = setup({ projects: [] });
  expect(screen.getByRole("heading", { name: "还没有作品" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建作品/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "新建作品" });
  expect(within(dialog).getByRole("button", { name: /进入工作台/ })).toBeDisabled();

  await userEvent.clear(within(dialog).getByLabelText("作品名称"));
  await userEvent.type(within(dialog).getByLabelText("作品名称"), "雪中行");
  await userEvent.click(within(dialog).getByRole("button", { name: /选择本地文件夹/ }));
  expect(props.shell.selectDirectory).toHaveBeenCalled();
  expect(within(dialog).getByText("C:/Books/新书")).toBeInTheDocument();

  await userEvent.click(within(dialog).getByRole("button", { name: /进入工作台/ }));
  await waitFor(() => expect(props.onCreateWork).toHaveBeenCalledWith("C:/Books/新书", "雪中行"));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("test_作品库_作品卡片可打开已有作品并标出当前作品", async () => {
  const props = setup({ project: { projectId: "p-1", name: "旧梦" } });
  const grid = document.querySelector(".works-grid") as HTMLElement;
  const oldCard = within(grid).getByText("旧梦").closest("article") as HTMLElement;
  expect(within(oldCard).getByText("当前作品")).toBeInTheDocument();
  expect(within(oldCard).getByRole("button", { name: "继续写作" })).toBeInTheDocument();

  const newCard = within(grid).getByText("长夜").closest("article") as HTMLElement;
  expect(within(newCard).getByText("番茄书库")).toBeInTheDocument();
  await userEvent.click(within(newCard).getByRole("button", { name: "打开" }));
  expect(props.onOpenWork).toHaveBeenLastCalledWith(summaries[1]);

  await userEvent.click(within(oldCard).getByRole("button", { name: "继续写作" }));
  expect(props.onOpenWork).toHaveBeenLastCalledWith(summaries[0]);
});

it("test_导入TXT_仅接受txt并传递文件名与正文", async () => {
  const user = userEvent.setup({ applyAccept: false });
  const props = setup({ projects: [] });
  await user.click(screen.getAllByRole("button", { name: /导入 TXT/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "导入书籍（TXT）" });
  expect(within(dialog).getByText(/仅支持 TXT 格式/)).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: "开始导入" })).toBeDisabled();

  const fileInput = within(dialog).getByLabelText("选择 TXT 文件");
  await user.upload(fileInput, new File(["正文"], "树状图.md", { type: "text/markdown" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("仅支持导入 TXT");

  const content = "第一章 初遇\n风雪夜里，他推开了客栈的门。\n";
  await user.upload(fileInput, new File([content], "雪中行.txt", { type: "text/plain" }));
  expect(await within(dialog).findByText(/雪中行\.txt/)).toBeInTheDocument();
  expect(within(dialog).getByLabelText("作品名称")).toHaveValue("雪中行");

  await user.click(within(dialog).getByRole("button", { name: /选择本地文件夹/ }));
  await user.click(within(dialog).getByRole("button", { name: "开始导入" }));
  await waitFor(() => expect(props.onImportTxt)
    .toHaveBeenCalledWith("C:/Books/新书", "雪中行", "雪中行.txt", content));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});
