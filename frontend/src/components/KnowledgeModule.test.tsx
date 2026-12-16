import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import { loadKnowledgeCards, saveKnowledgeCards, type KnowledgeCard } from "../lib/localLibrary";
import { KnowledgeModule } from "./KnowledgeModule";

beforeEach(() => window.localStorage.clear());

it("test_知识卡_新建卡片并保存到本机", async () => {
  render(<KnowledgeModule project={null} />);
  expect(screen.getByRole("heading", { name: "还没有知识卡" })).toBeInTheDocument();

  await userEvent.click(screen.getAllByRole("button", { name: /新建知识卡/ })[0]);
  const dialog = screen.getByRole("dialog", { name: "新建知识卡" });
  await userEvent.type(within(dialog).getByLabelText("标题"), "三幕式结构");
  await userEvent.type(within(dialog).getByLabelText("标签"), "结构");
  await userEvent.type(within(dialog).getByLabelText("内容"), "开端、对抗、结局，每一幕都要有转折。");
  await userEvent.click(within(dialog).getByRole("button", { name: "保存" }));

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "三幕式结构" })).toBeInTheDocument();
  expect(screen.getByText("结构")).toBeInTheDocument();
  const stored = loadKnowledgeCards();
  expect(stored).toHaveLength(1);
  expect(stored[0]).toMatchObject({ title: "三幕式结构", tag: "结构" });
});

it("test_知识卡_搜索编辑与删除", async () => {
  const items: KnowledgeCard[] = [
    { id: "card-1", title: "冰山理论", tag: "叙事", content: "只写八分之一。", updatedAt: "2026-12-16T10:00:00Z" },
    { id: "card-2", title: "对话节奏", tag: "对白", content: "对话要带潜台词。", updatedAt: "2026-12-17T10:00:00Z" },
  ];
  saveKnowledgeCards(items);
  render(<KnowledgeModule project={null} />);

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
  expect(screen.getByRole("heading", { name: "冰山理论（修订）" })).toBeInTheDocument();

  const edited = screen.getByRole("heading", { name: "冰山理论（修订）" }).closest("article") as HTMLElement;
  await userEvent.click(within(edited).getByRole("button", { name: /删除/ }));
  expect(screen.queryByRole("heading", { name: "冰山理论（修订）" })).not.toBeInTheDocument();
  expect(loadKnowledgeCards().map((item) => item.id)).toEqual(["card-2"]);
});
