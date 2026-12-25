import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { Project } from "../types";
import { MemoPanel } from "./MemoPanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };

function fakeApi() {
  const api = {
    getMemos: vi.fn().mockResolvedValue({
      items: [
        { id: "m1", title: "伏笔提醒", content: "玉佩有缺口", updatedAt: "" },
        { id: "m2", title: "人物禁忌", content: "女二不能提前暴露", updatedAt: "" },
      ],
      sourceHash: "hash-1",
    }),
    createMemo: vi.fn().mockResolvedValue({
      items: [
        { id: "m1", title: "伏笔提醒", content: "玉佩有缺口", updatedAt: "" },
        { id: "m2", title: "人物禁忌", content: "女二不能提前暴露", updatedAt: "" },
        { id: "m3", title: "备忘录 3", content: "", updatedAt: "" },
      ],
      sourceHash: "hash-2",
    }),
    updateMemoItem: vi.fn().mockResolvedValue({
      items: [
        { id: "m1", title: "伏笔提醒", content: "玉佩有缺口", updatedAt: "" },
        { id: "m2", title: "人物禁忌", content: "女二不能提前暴露", updatedAt: "" },
        { id: "m3", title: "备忘录 3", content: "新内容", updatedAt: "" },
      ],
      sourceHash: "hash-3",
    }),
    deleteMemo: vi.fn().mockResolvedValue({
      items: [{ id: "m1", title: "伏笔提醒", content: "玉佩有缺口", updatedAt: "" }],
      sourceHash: "hash-4",
    }),
  };
  return api as unknown as WorkbenchApi & {
    getMemos: ReturnType<typeof vi.fn>;
    createMemo: ReturnType<typeof vi.fn>;
    updateMemoItem: ReturnType<typeof vi.fn>;
    deleteMemo: ReturnType<typeof vi.fn>;
  };
}

it("test_备忘录_下拉框切换多份并可新建保存删除", async () => {
  const api = fakeApi();
  const onSaved = vi.fn();
  render(<MemoPanel open project={project} api={api} onClose={() => {}} onSaved={onSaved} />);

  const select = await screen.findByLabelText("选择备忘录") as HTMLSelectElement;
  await waitFor(() => expect(screen.getByLabelText("备忘录内容")).toHaveValue("玉佩有缺口"));
  expect(select.value).toBe("m1");
  expect(screen.getAllByRole("option").map((option) => option.textContent))
    .toEqual(["伏笔提醒", "人物禁忌"]);

  await userEvent.selectOptions(select, "m2");
  expect(screen.getByLabelText("备忘录标题")).toHaveValue("人物禁忌");
  expect(screen.getByLabelText("备忘录内容")).toHaveValue("女二不能提前暴露");

  await userEvent.click(screen.getByRole("button", { name: "新建备忘录" }));
  await waitFor(() => expect(api.createMemo).toHaveBeenCalledWith(
    "project-1", { title: "备忘录 3", content: "", sourceHash: "hash-1" },
  ));
  await waitFor(() => expect(screen.getByLabelText("备忘录标题")).toHaveValue("备忘录 3"));

  await userEvent.type(screen.getByLabelText("备忘录内容"), "新内容");
  await userEvent.click(screen.getByRole("button", { name: "保存备忘录" }));
  await waitFor(() => expect(api.updateMemoItem).toHaveBeenCalledWith(
    "project-1", "m3", { title: "备忘录 3", content: "新内容", sourceHash: "hash-2" },
  ));
  expect(onSaved).toHaveBeenCalledWith("新内容");

  await userEvent.click(screen.getByRole("button", { name: "删除备忘录" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(api.deleteMemo).toHaveBeenCalledWith("project-1", "m3", "hash-3"));
  expect(await screen.findByRole("status")).toHaveTextContent("已删除");
});

it("test_备忘录_切换前有未保存修改时先提示保存", async () => {
  const api = fakeApi();
  const onSaved = vi.fn();
  render(<MemoPanel open project={project} api={api} onClose={() => {}} onSaved={onSaved} />);
  await waitFor(() => expect(screen.getByLabelText("备忘录内容")).toHaveValue("玉佩有缺口"));

  await userEvent.type(screen.getByLabelText("备忘录内容"), "补充");
  await userEvent.selectOptions(screen.getByLabelText("选择备忘录"), "m2");
  expect(await screen.findByRole("alert")).toHaveTextContent("请先保存后再切换");
  expect((screen.getByLabelText("选择备忘录") as HTMLSelectElement).value).toBe("m1");
  expect(within(screen.getByRole("dialog")).getByLabelText("备忘录内容")).toHaveValue("玉佩有缺口补充");
});