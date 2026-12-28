import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { PromptCard, PromptCardInput } from "../types";
import { PromptModule } from "./PromptModule";

function fakeApi(seed: PromptCard[] = []) {
  let store = [...seed];
  let tick = 0;
  const stamp = () => `2026-12-18T10:00:${String(++tick).padStart(2, "0")}Z`;
  const mock = {
    listPrompts: vi.fn(async () => [...store]),
    createPrompt: vi.fn(async (payload: PromptCardInput) => {
      const created: PromptCard = { id: `prompt-new-${store.length + 1}`, ...payload, updatedAt: stamp() };
      store = [created, ...store];
      return created;
    }),
    updatePrompt: vi.fn(async (promptId: string, payload: PromptCardInput) => {
      const updated: PromptCard = { id: promptId, ...payload, updatedAt: stamp() };
      store = store.map((item) => (item.id === promptId ? updated : item));
      return updated;
    }),
    deletePrompt: vi.fn(async (promptId: string) => {
      store = store.filter((item) => item.id !== promptId);
    }),
    restoreBuiltinPrompts: vi.fn(async () => {
      store = [{ id: "builtin-1", title: "三幕卷纲", category: "大纲", content: "……", updatedAt: stamp(), builtin: true }, ...store];
      return [...store];
    }),
  };
  return { api: mock as unknown as WorkbenchApi, mock, stored: () => store };
}

it("test_技能_新建并保存到本机", async () => {
  const { api, mock, stored } = fakeApi();
  render(<PromptModule api={api} project={null} />);
  expect(await screen.findByRole("heading", { name: "还没有技能" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建技能/ })[0]);
  await userEvent.click(screen.getByRole("button", { name: "保存" }));
  expect(screen.getByRole("alert")).toHaveTextContent("标题和内容不能为空");
  expect(mock.createPrompt).not.toHaveBeenCalled();

  await userEvent.type(screen.getByLabelText("标题"), "爆款大纲模板");
  await userEvent.type(screen.getByLabelText("分类"), "大纲");
  await userEvent.type(screen.getByLabelText("内容"), "先列三幕，再拆十章。");
  await userEvent.click(screen.getByRole("button", { name: "保存" }));

  expect(await screen.findByRole("status")).toHaveTextContent("已保存到本机");
  const list = screen.getByRole("complementary", { name: "技能列表" });
  expect(within(list).getByRole("button", { name: /爆款大纲模板/ })).toBeInTheDocument();
  expect(mock.createPrompt).toHaveBeenCalledWith({ title: "爆款大纲模板", category: "大纲", content: "先列三幕，再拆十章。" });
  expect(stored()).toHaveLength(1);
  expect(stored()[0]).toMatchObject({ title: "爆款大纲模板", category: "大纲", content: "先列三幕，再拆十章。" });
});

it("test_技能_读取已有数据可搜索筛选切换与删除", async () => {
  const items: PromptCard[] = [
    { id: "prompt-1", title: "开头钩子", category: "开头", content: "前三句抛出冲突。", updatedAt: "2026-12-16T10:00:00Z" },
    { id: "prompt-2", title: "润色去味", category: "润色", content: "删掉多余形容词。", updatedAt: "2026-12-17T10:00:00Z" },
  ];
  const { api, mock, stored } = fakeApi(items);
  render(<PromptModule api={api} project={{ projectId: "p-1", name: "雾都余烬" }} onContinue={() => {}} />);

  expect(await screen.findByRole("heading", { name: "润色去味" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("搜索技能"), "开头");
  let cardList = screen.getByRole("list", { name: "技能卡片" });
  expect(within(cardList).getAllByRole("button")).toHaveLength(1);
  await userEvent.click(within(cardList).getByRole("button", { name: /开头钩子/ }));
  expect(screen.getByRole("heading", { name: "开头钩子" })).toBeInTheDocument();
  const detail = screen.getByRole("region", { name: "技能编辑" });
  expect(within(detail).getByText("前三句抛出冲突。")).toBeInTheDocument();

  // 分类标签筛选与搜索叠加
  await userEvent.clear(screen.getByLabelText("搜索技能"));
  await userEvent.click(within(screen.getByLabelText("技能分类筛选")).getByRole("button", { name: /润色/ }));
  cardList = screen.getByRole("list", { name: "技能卡片" });
  expect(within(cardList).getAllByRole("button")).toHaveLength(1);
  await userEvent.click(within(cardList).getByRole("button", { name: /润色去味/ }));

  // 清掉筛选后回到「开头钩子」再删除，应自动切到下一条
  await userEvent.click(within(screen.getByLabelText("技能分类筛选")).getByRole("button", { name: /全部/ }));
  cardList = screen.getByRole("list", { name: "技能卡片" });
  await userEvent.click(within(cardList).getByRole("button", { name: /开头钩子/ }));

  await userEvent.click(screen.getByRole("button", { name: /删除技能/ }));
  await waitFor(() => expect(stored().map((item) => item.id)).toEqual(["prompt-2"]));
  expect(mock.deletePrompt).toHaveBeenCalledWith("prompt-1");
  expect(screen.getByRole("heading", { name: "润色去味" })).toBeInTheDocument();
});

it("test_技能_修改后保存且读取失败给出提示", async () => {
  const items: PromptCard[] = [
    { id: "prompt-1", title: "开头钩子", category: "开头", content: "前三句抛出冲突。", updatedAt: "2026-12-16T10:00:00Z" },
  ];
  const { api, mock, stored } = fakeApi(items);
  const view = render(<PromptModule api={api} project={null} />);

  expect(await screen.findByRole("heading", { name: "开头钩子" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /编辑/ }));
  const title = await screen.findByLabelText("标题");
  await userEvent.clear(title);
  await userEvent.type(title, "开头钩子（改）");
  await userEvent.click(screen.getByRole("button", { name: "保存" }));
  await screen.findByRole("status");
  expect(mock.updatePrompt).toHaveBeenCalledWith("prompt-1", { title: "开头钩子（改）", category: "开头", content: "前三句抛出冲突。" });
  expect(stored()[0].title).toBe("开头钩子（改）");
  expect(mock.createPrompt).not.toHaveBeenCalled();
  view.unmount();

  const broken = fakeApi();
  broken.mock.listPrompts.mockRejectedValueOnce(new Error("磁盘不可写"));
  render(<PromptModule api={broken.api} project={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("磁盘不可写");
});

it("test_技能_恢复内置模板并显示内置标记", async () => {
  const { api, mock } = fakeApi();
  render(<PromptModule api={api} project={null} />);
  await screen.findByRole("heading", { name: "还没有技能" });
  await userEvent.click(screen.getAllByRole("button", { name: /恢复内置模板/ })[0]);
  expect(await screen.findByRole("status")).toHaveTextContent("已补回 1 条内置模板");
  expect(mock.restoreBuiltinPrompts).toHaveBeenCalledTimes(1);
  expect(screen.getByText("内置")).toBeInTheDocument();
});