import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import { loadPrompts, savePrompts, type PromptCard } from "../lib/localLibrary";
import { PromptModule } from "./PromptModule";

beforeEach(() => window.localStorage.clear());

it("test_提示词_新建并保存到本机", async () => {
  render(<PromptModule project={null} />);
  expect(screen.getByRole("heading", { name: "还没有提示词" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建提示词/ })[0]);
  await userEvent.click(screen.getByRole("button", { name: "保存" }));
  expect(screen.getByRole("alert")).toHaveTextContent("标题和内容不能为空");

  await userEvent.type(screen.getByLabelText("标题"), "爆款大纲模板");
  await userEvent.type(screen.getByLabelText("分类"), "大纲");
  await userEvent.type(screen.getByLabelText("内容"), "先列三幕，再拆十章。");
  await userEvent.click(screen.getByRole("button", { name: "保存" }));

  expect(screen.getByRole("status")).toHaveTextContent("已保存到本机");
  const list = screen.getByRole("complementary", { name: "提示词列表" });
  expect(within(list).getByRole("button", { name: /爆款大纲模板/ })).toBeInTheDocument();
  const stored = loadPrompts();
  expect(stored).toHaveLength(1);
  expect(stored[0]).toMatchObject({ title: "爆款大纲模板", category: "大纲", content: "先列三幕，再拆十章。" });
});

it("test_提示词_读取已有数据可搜索切换与删除", async () => {
  const items: PromptCard[] = [
    { id: "prompt-1", title: "开头钩子", category: "开头", content: "前三句抛出冲突。", updatedAt: "2026-12-16T10:00:00Z" },
    { id: "prompt-2", title: "润色去味", category: "润色", content: "删掉多余形容词。", updatedAt: "2026-12-17T10:00:00Z" },
  ];
  savePrompts(items);
  render(<PromptModule project={{ projectId: "p-1", name: "雾都余烬" }} onContinue={() => {}} />);

  expect(screen.getByLabelText("标题")).toHaveValue("润色去味");
  const list = screen.getByRole("complementary", { name: "提示词列表" });
  await userEvent.type(screen.getByLabelText("搜索提示词"), "开头");
  expect(within(list).getAllByRole("button")).toHaveLength(1);
  await userEvent.click(within(list).getByRole("button", { name: /开头钩子/ }));
  expect(screen.getByLabelText("内容")).toHaveValue("前三句抛出冲突。");

  await userEvent.clear(screen.getByLabelText("搜索提示词"));
  await userEvent.click(screen.getByRole("button", { name: /删除提示词/ }));
  expect(loadPrompts().map((item) => item.id)).toEqual(["prompt-2"]);
  expect(screen.getByLabelText("标题")).toHaveValue("润色去味");
});
