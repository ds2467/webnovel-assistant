import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { KnowledgeCard, KnowledgeCardInput } from "../types";
import { KnowledgeModule } from "./KnowledgeModule";

function fakeApi(seed: KnowledgeCard[] = []) {
  let store = [...seed];
  let tick = 0;
  const stamp = () => `2026-12-18T10:00:${String(++tick).padStart(2, "0")}Z`;
  const mock = {
    listKnowledgeCards: vi.fn(async () => [...store]),
    createKnowledgeCard: vi.fn(async (payload: KnowledgeCardInput) => {
      const created: KnowledgeCard = { id: `card-new-${store.length + 1}`, ...payload, updatedAt: stamp() };
      store = [created, ...store];
      return created;
    }),
    updateKnowledgeCard: vi.fn(async (cardId: string, payload: KnowledgeCardInput) => {
      const updated: KnowledgeCard = { id: cardId, ...payload, updatedAt: stamp() };
      store = store.map((item) => (item.id === cardId ? updated : item));
      return updated;
    }),
    deleteKnowledgeCard: vi.fn(async (cardId: string) => {
      store = store.filter((item) => item.id !== cardId);
    }),
  };
  return { api: mock as unknown as WorkbenchApi, mock, stored: () => store };
}

it("test_知识卡_新建卡片并保存到本机", async () => {
  const { api, mock, stored } = fakeApi();
  render(<KnowledgeModule api={api} project={null} />);
  expect(await screen.findByRole("heading", { name: "还没有知识卡" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建知识卡/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "新建知识卡" });
  await userEvent.type(within(dialog).getByLabelText("标题"), "三幕式结构");
  await userEvent.type(within(dialog).getByLabelText("标签"), "结构");
  await userEvent.type(within(dialog).getByLabelText("内容"), "开端、对抗、结局，每一幕都要有转折。");
  await userEvent.click(within(dialog).getByRole("button", { name: "保存" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(await screen.findByRole("heading", { name: "三幕式结构" })).toBeInTheDocument();
  expect(screen.getByText("结构")).toBeInTheDocument();
  expect(mock.createKnowledgeCard).toHaveBeenCalledWith({ title: "三幕式结构", tag: "结构", content: "开端、对抗、结局，每一幕都要有转折。" });
  expect(stored()).toHaveLength(1);
  expect(stored()[0]).toMatchObject({ title: "三幕式结构", tag: "结构" });
});

it("test_知识卡_搜索编辑与删除", async () => {
  const items: KnowledgeCard[] = [
    { id: "card-1", title: "冰山理论", tag: "叙事", content: "只写八分之一。", updatedAt: "2026-12-16T10:00:00Z" },
    { id: "card-2", title: "对话节奏", tag: "对白", content: "对话要带潜台词。", updatedAt: "2026-12-17T10:00:00Z" },
  ];
  const { api, mock, stored } = fakeApi(items);
  render(<KnowledgeModule api={api} project={null} />);

  await screen.findByRole("heading", { name: "冰山理论" });
  await userEvent.type(screen.getByLabelText("搜索知识卡"), "对白");
  expect(screen.getByRole("heading", { name: "对话节奏" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "冰山理论" })).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText("搜索知识卡"));

  const card = screen.getByRole("heading", { name: "冰山理论" }).closest("article") as HTMLElement;
  await userEvent.click(within(card).getByRole("button", { name: /编辑/ }));
  const dialog = screen.getByRole("dialog", { name: "编辑知识卡" });
  expect(within(dialog).getByLabelText("标题")).toHaveValue("冰山理论");
  await userEvent.clear(within(dialog).getByLabelText("标题"));
  await userEvent.type(within(dialog).getByLabelText("标题"), "冰山理论（修订）");
  await userEvent.click(within(dialog).getByRole("button", { name: "保存" }));
  expect(await screen.findByRole("heading", { name: "冰山理论（修订）" })).toBeInTheDocument();
  expect(mock.updateKnowledgeCard).toHaveBeenCalledWith("card-1", { title: "冰山理论（修订）", tag: "叙事", content: "只写八分之一。" });

  const edited = screen.getByRole("heading", { name: "冰山理论（修订）" }).closest("article") as HTMLElement;
  await userEvent.click(within(edited).getByRole("button", { name: /删除/ }));
  await waitFor(() => expect(stored().map((item) => item.id)).toEqual(["card-2"]));
  expect(screen.queryByRole("heading", { name: "冰山理论（修订）" })).not.toBeInTheDocument();
});