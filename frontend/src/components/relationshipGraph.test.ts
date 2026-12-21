import { expect, it } from "vitest";
import type { SettingEntry } from "../types";
import { buildRelationshipGraph } from "./relationshipGraphModel";

function character(id: string, name: string, aliases: string[] = []): SettingEntry {
  return { id, type: "character", name, aliases, fields: {}, refs: [], body: `${name}的简介` };
}

function relationship(
  id: string, name: string, refs: string[] = [], fields: Record<string, string> = {}, body = "",
): SettingEntry {
  return { id, type: "relationship", name, aliases: [], fields, refs, body };
}

it("test_关系图谱_按refs与字段解析边并去重", () => {
  const entries = [
    character("c-1", "林朔", ["阿朔"]),
    character("c-2", "顾雪"),
    character("c-3", "沈墨"),
    relationship("r-1", "师徒", ["c-1", "c-2"], {}, "雪夜收徒"),
    relationship("r-2", "搭档", [], { source: "顾雪", target: "沈墨" }),
    relationship("r-3", "盟友", ["阿朔"], { 人物B: "沈墨" }),
  ];
  const graph = buildRelationshipGraph(entries);
  expect(graph.nodes.map((node) => node.name)).toEqual(["林朔", "顾雪", "沈墨"]);
  expect(graph.edges).toEqual([
    expect.objectContaining({ id: "r-1:c-1:c-2", source: "c-1", target: "c-2", label: "师徒" }),
    expect.objectContaining({ id: "r-2:c-2:c-3", source: "c-2", target: "c-3", label: "搭档" }),
    expect.objectContaining({ id: "r-3:c-1:c-3", source: "c-1", target: "c-3", label: "盟友" }),
  ]);
  expect(graph.unlinked).toEqual([]);
});

it("test_关系图谱_按正文姓名兜底匹配并保留无法解析的关系", () => {
  const entries = [
    character("c-1", "林朔"),
    character("c-2", "顾雪"),
    relationship("r-1", "争执", [], {}, "林朔在码头拦住了顾雪。"),
    relationship("r-2", "旧怨", [], {}, "只提到林朔一人。"),
  ];
  const graph = buildRelationshipGraph(entries);
  expect(graph.edges).toHaveLength(1);
  expect(graph.edges[0]).toMatchObject({ source: "c-1", target: "c-2", label: "争执" });
  expect(graph.unlinked).toEqual([
    { id: "r-2", name: "旧怨", description: "只提到林朔一人。" },
  ]);
});