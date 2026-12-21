import type { SettingEntry } from "../types";

export interface RelationshipNode {
  id: string;
  name: string;
  aliases: string[];
  description: string;
}

export interface RelationshipEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  description: string;
}

export interface RelationshipUnlinked {
  id: string;
  name: string;
  description: string;
}

export interface RelationshipGraphData {
  nodes: RelationshipNode[];
  edges: RelationshipEdge[];
  unlinked: RelationshipUnlinked[];
}

const LINK_FIELDS = ["source", "target", "from", "to", "a", "b", "人物A", "人物B", "甲", "乙"];

/**
 * Derive a character relationship graph from the bible entries.
 *
 * Characters are nodes. Relationship entries become edges when they can be
 * resolved to two characters — first by explicit `refs` / source-target fields,
 * then by matching character names or aliases in the relation text. Anything
 * still unresolved is returned in `unlinked` instead of being silently dropped.
 */
export function buildRelationshipGraph(entries: SettingEntry[]): RelationshipGraphData {
  const characters = entries.filter((entry) => entry.type === "character");
  const byId = new Map(characters.map((entry) => [entry.id, entry]));
  const byName = new Map<string, SettingEntry>();
  for (const character of characters) {
    byName.set(character.name.trim(), character);
    for (const alias of character.aliases) {
      const clean = alias.trim();
      if (clean) byName.set(clean, character);
    }
  }
  const nodes: RelationshipNode[] = characters.map((entry) => ({
    id: entry.id,
    name: entry.name,
    aliases: [...entry.aliases],
    description: entry.body,
  }));

  const edges: RelationshipEdge[] = [];
  const unlinked: RelationshipUnlinked[] = [];
  const seenEdgeKeys = new Set<string>();

  for (const relation of entries.filter((entry) => entry.type === "relationship")) {
    const resolved: SettingEntry[] = [];
    const push = (entry?: SettingEntry) => {
      if (entry && !resolved.includes(entry)) resolved.push(entry);
    };
    for (const ref of relation.refs) {
      const clean = ref.trim();
      push(byId.get(clean) ?? byName.get(clean));
    }
    for (const key of LINK_FIELDS) {
      const value = relation.fields?.[key]?.trim();
      if (value) push(byName.get(value));
    }
    const text = [
      relation.name,
      relation.body,
      ...Object.values(relation.fields ?? {}),
    ].join("\n");
    if (resolved.length < 2) {
      for (const character of characters) {
        const names = [character.name, ...character.aliases]
          .map((name) => name.trim())
          .filter(Boolean);
        if (names.some((name) => text.includes(name))) push(character);
      }
    }
    if (resolved.length >= 2) {
      const [source, ...targets] = resolved;
      for (const target of targets) {
        const key = `${relation.id}:${source.id}:${target.id}`;
        if (seenEdgeKeys.has(key)) continue;
        seenEdgeKeys.add(key);
        edges.push({
          id: key,
          source: source.id,
          target: target.id,
          label: relation.name,
          description: relation.body,
        });
      }
    } else {
      unlinked.push({
        id: relation.id,
        name: relation.name,
        description: relation.body,
      });
    }
  }
  return { nodes, edges, unlinked };
}