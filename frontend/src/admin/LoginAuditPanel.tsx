import { useCallback, useEffect, useState, type FormEvent } from "react";
import { getAdminLoginAudit } from "../api/centralAdmin";
import type { LoginAuditPage } from "../types/admin";

const PAGE_SIZE = 50;

const REASON_LABELS: Record<string, string> = {
  login: "登录成功",
  setup: "初始化管理员",
  register: "注册并登录",
  bad_credentials: "用户名或密码错误",
  disabled: "账号已停用",
  admin_create: "管理员开号",
  admin_update: "管理员修改账号",
  admin_reset: "管理员重置密码",
};

function reasonLabel(reason: string): string {
  const key = (reason || "").split(":")[0];
  return REASON_LABELS[key] || reason || "—";
}

function formatTime(value: string): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

interface QueryState {
  username: string;
  ok: "" | "ok" | "fail";
  start: string;
  end: string;
  offset: number;
}

export function LoginAuditPanel() {
  const [username, setUsername] = useState("");
  const [ok, setOk] = useState<"" | "ok" | "fail">("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [query, setQuery] = useState<QueryState>({
    username: "",
    ok: "",
    start: "",
    end: "",
    offset: 0,
  });
  const [page, setPage] = useState<LoginAuditPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async (current: QueryState) => {
    setLoading(true);
    setError("");
    try {
      setPage(await getAdminLoginAudit({
        username: current.username.trim(),
        ok: current.ok,
        start: current.start,
        end: current.end,
        limit: PAGE_SIZE,
        offset: current.offset,
      }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "加载登录记录失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(query);
  }, [load, query]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setQuery({ username, ok, start, end, offset: 0 });
  }

  function reset() {
    setUsername("");
    setOk("");
    setStart("");
    setEnd("");
    setQuery({ username: "", ok: "", start: "", end: "", offset: 0 });
  }

  function turnPage(delta: number) {
    if (!page) return;
    const next = Math.max(0, Math.min(query.offset + delta, Math.max(0, page.total - PAGE_SIZE)));
    setQuery((current) => ({ ...current, offset: next }));
  }

  const items = page?.items || [];
  const total = page?.total || 0;
  const hasPrev = query.offset > 0;
  const hasNext = query.offset + PAGE_SIZE < total;

  return (
    <section className="admin-panel">
      <div className="admin-panel-head">
        <div>
          <h2>登录记录</h2>
          <p className="admin-muted">
            记录登录成功、失败、注册与管理员开号/重置密码事件；日期按北京时间自然日筛选。
          </p>
        </div>
      </div>

      <form className="admin-actions-row admin-filter-row" onSubmit={submit}>
        <label className="admin-inline-label">
          用户名
          <input
            value={username}
            placeholder="支持模糊匹配"
            onChange={(event) => setUsername(event.target.value)}
          />
        </label>
        <label className="admin-inline-label">
          结果
          <select value={ok} onChange={(event) => setOk(event.target.value as "" | "ok" | "fail")}>
            <option value="">全部</option>
            <option value="ok">成功</option>
            <option value="fail">失败</option>
          </select>
        </label>
        <label className="admin-inline-label">
          开始日期
          <input type="date" value={start} onChange={(event) => setStart(event.target.value)} />
        </label>
        <label className="admin-inline-label">
          结束日期
          <input type="date" value={end} onChange={(event) => setEnd(event.target.value)} />
        </label>
        <button type="submit" className="admin-btn admin-btn-primary">筛选</button>
        <button type="button" className="admin-btn" onClick={reset}>清空</button>
      </form>

      {error && <div className="admin-alert admin-alert-error" role="alert">{error}</div>}

      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>时间</th>
              <th>用户名</th>
              <th>结果</th>
              <th>原因 / 动作</th>
              <th>IP</th>
            </tr>
          </thead>
          <tbody>
            {loading && items.length === 0 && (
              <tr><td colSpan={5} className="admin-empty">正在加载登录记录…</td></tr>
            )}
            {!loading && items.length === 0 && (
              <tr><td colSpan={5} className="admin-empty">没有符合条件的登录记录</td></tr>
            )}
            {items.map((item) => (
              <tr key={item.id}>
                <td>{formatTime(item.createdAt)}</td>
                <td>{item.username || "—"}</td>
                <td>
                  <span className={`admin-badge ${item.ok ? "is-ok" : "is-danger"}`}>
                    {item.ok ? "成功" : "失败"}
                  </span>
                </td>
                <td>{reasonLabel(item.reason)}</td>
                <td>{item.ip || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="admin-actions-row admin-pagination">
        <span className="admin-muted">共 {total} 条记录</span>
        <button type="button" className="admin-btn admin-btn-sm" disabled={!hasPrev || loading} onClick={() => turnPage(-PAGE_SIZE)}>
          上一页
        </button>
        <button type="button" className="admin-btn admin-btn-sm" disabled={!hasNext || loading} onClick={() => turnPage(PAGE_SIZE)}>
          下一页
        </button>
      </div>
    </section>
  );
}