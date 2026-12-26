import { useMemo, useState, type FormEvent } from "react";
import type { SettingEntry } from "../types";
import { buildRelationshipGraph } from "./relationshipGraphModel";

export interface RelationshipDraft {
  name: string;
  body: string;
  refs: string[];
}

interface RelationshipGraphProps {
  entries: SettingEntry[];
  readOnly: boolean;
  busy: boolean;
  onCreateRelation: (draft: RelationshipDraft) => Promise<boolean>;
}

const WIDTH = 360;
const HEIGHT = 250;
const CX = WIDTH / 2;
const CY = HEIGHT / 2;

function clip(text: string, limit: number): string {
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

/** P1-8: interactive SVG graph for characters and relationship entries. */
export function RelationshipGraph({
  entries, readOnly, busy, onCreateRelation,
}: RelationshipGraphProps) {
  const graph = useMemo(() => buildRelationshipGraph(entries), [entries]);
  const [selectedId, setSelectedId] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [formError, setFormError] = useState("");

  const layout = useMemo(() => {
    const nodes = graph.nodes;
    const count = nodes.length;
    const map = new Map<string, { x: number; y: number }>();
    // 人物较多时挤在 360×250 圆环里会严重重叠，改用按行列排布的网格图谱。
    if (count > 8) {
      const cols = Math.ceil(Math.sqrt(count * 1.6));
      const rows = Math.ceil(count / cols);
      const cell = 76;
      const width = cols * cell;
      const height = rows * cell;
      nodes.forEach((node, index) => {
        const col = index % cols;
        const row = Math.floor(index / cols);
        const itemsInRow = row === rows - 1 ? count - row * cols : cols;
        const offset = row === rows - 1 ? ((cols - itemsInRow) * cell) / 2 : 0;
        map.set(node.id, { x: offset + col * cell + cell / 2, y: row * cell + cell / 2 });
      });
      return { positions: map, width, height, dense: true };
    }
    const radius = count <= 1 ? 0 : Math.min(98, 44 + count * 7);
    nodes.forEach((node, index) => {
      if (count === 1) {
        map.set(node.id, { x: CX, y: CY });
        return;
      }
      const angle = -Math.PI / 2 + (index * 2 * Math.PI) / count;
      map.set(node.id, {
        x: CX + Math.cos(angle) * radius,
        y: CY + Math.sin(angle) * radius,
      });
    });
    return { positions: map, width: WIDTH, height: HEIGHT, dense: false };
  }, [graph.nodes]);
  const positions = layout.positions;

  const nodeNames = useMemo(
    () => new Map(graph.nodes.map((node) => [node.id, node.name])),
    [graph.nodes],
  );
  const relatedEdges = selectedId
    ? graph.edges.filter((edge) => edge.source === selectedId || edge.target === selectedId)
    : [];

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFormError("");
    if (!sourceId || !targetId) { setFormError("请选择两位人物。"); return; }
    if (sourceId === targetId) { setFormError("关系需要连接两位不同的人物。"); return; }
    if (!label.trim()) { setFormError("请填写关系名称，例如「师徒」。"); return; }
    const created = await onCreateRelation({
      name: label.trim(),
      body: note.trim(),
      refs: [sourceId, targetId],
    });
    if (created) {
      setLabel("");
      setNote("");
    }
  };

  return (
    <section className="relationship-graph" aria-label="人物关系图谱">
      <div className="relationship-graph-head">
        <h4>人物关系图谱</h4>
        <span className="s1-hint">
          {graph.nodes.length} 位人物 · {graph.edges.length} 条关系
        </span>
      </div>

      {graph.nodes.length === 0 ? (
        <p className="s1-hint">还没有人物条目。先在角色库新增两位以上角色，再登记「关系」类设定即可生成图谱。</p>
      ) : (
        <>
          <svg className="relationship-graph-svg" viewBox={`0 0 ${layout.width} ${layout.height}`}
            style={layout.dense ? { height: "auto", maxHeight: "65vh" } : undefined}
            role="img" aria-label="人物关系图">
            {graph.edges.map((edge) => {
              const from = positions.get(edge.source);
              const to = positions.get(edge.target);
              if (!from || !to) return null;
              const active = !selectedId || edge.source === selectedId || edge.target === selectedId;
              return (
                <g key={edge.id} className={active ? "graph-edge is-active" : "graph-edge"}>
                  <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} />
                  <text x={(from.x + to.x) / 2} y={(from.y + to.y) / 2 - 4} textAnchor="middle">
                    {clip(edge.label, 8)}
                  </text>
                </g>
              );
            })}
            {graph.nodes.map((node) => {
              const position = positions.get(node.id);
              if (!position) return null;
              const active = !selectedId || selectedId === node.id
                || relatedEdges.some((edge) => edge.source === node.id || edge.target === node.id);
              return (
                <g key={node.id}
                  className={`graph-node ${selectedId === node.id ? "is-selected" : ""} ${active ? "" : "is-dim"}`}
                  onClick={() => setSelectedId((current) => current === node.id ? "" : node.id)}
                  role="button" tabIndex={0} aria-label={`人物节点 ${node.name}`}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      setSelectedId((current) => current === node.id ? "" : node.id);
                    }
                  }}>
                  <title>{node.name}{node.description ? `：${node.description}` : ""}</title>
                  <circle cx={position.x} cy={position.y} r={20} />
                  <text x={position.x} y={position.y + 4} textAnchor="middle">
                    {clip(node.name, 5)}
                  </text>
                </g>
              );
            })}
          </svg>

          {selectedId && (
            <div className="relationship-graph-detail">
              <strong>
                {nodeNames.get(selectedId)}
                <button type="button" className="link-button"
                  onClick={() => setSelectedId("")}>取消选中</button>
              </strong>
              {relatedEdges.length === 0 ? (
                <p className="s1-hint">这位人物还没有已解析的关系条目。</p>
              ) : (
                <ul>
                  {relatedEdges.map((edge) => (
                    <li key={edge.id}>
                      {nodeNames.get(edge.source)} — {edge.label} → {nodeNames.get(edge.target)}
                      {edge.description && <span>（{edge.description}）</span>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <ul className="relationship-edge-list" aria-label="人物关系列表">
            {graph.edges.map((edge) => (
              <li key={edge.id}>
                <strong>{nodeNames.get(edge.source)} — {edge.label} → {nodeNames.get(edge.target)}</strong>
                {edge.description && <span>{edge.description}</span>}
              </li>
            ))}
            {graph.edges.length === 0 && (
              <li className="s1-hint">人物之间还没有可解析的关系条目。</li>
            )}
          </ul>

          {graph.unlinked.length > 0 && (
            <div className="relationship-unlinked">
              <p className="s1-hint">以下关系条目还没对应到两位人物：</p>
              <ul>
                {graph.unlinked.map((item) => (
                  <li key={item.id}>{item.name}{item.description ? `：${item.description}` : ""}</li>
                ))}
              </ul>
            </div>
          )}

          {graph.nodes.length >= 2 && (
            <form className="relationship-form" onSubmit={(event) => void submit(event)}>
              <div className="relationship-form-row">
                <select aria-label="关系人物 A" value={sourceId}
                  onChange={(event) => setSourceId(event.target.value)}>
                  <option value="">人物 A</option>
                  {graph.nodes.map((node) => (
                    <option key={node.id} value={node.id}>{node.name}</option>
                  ))}
                </select>
                <select aria-label="关系人物 B" value={targetId}
                  onChange={(event) => setTargetId(event.target.value)}>
                  <option value="">人物 B</option>
                  {graph.nodes.map((node) => (
                    <option key={node.id} value={node.id}>{node.name}</option>
                  ))}
                </select>
                <input aria-label="关系名称" placeholder="关系，如 师徒" value={label}
                  maxLength={50} onChange={(event) => setLabel(event.target.value)} />
              </div>
              <div className="relationship-form-row">
                <input aria-label="关系说明" placeholder="关系说明（可选）" value={note}
                  onChange={(event) => setNote(event.target.value)} />
                <button type="submit" className="secondary-button" disabled={busy || readOnly}>
                  添加关系
                </button>
              </div>
              {formError && <p className="bible-error" role="alert">{formError}</p>}
            </form>
          )}
        </>
      )}
    </section>
  );
}