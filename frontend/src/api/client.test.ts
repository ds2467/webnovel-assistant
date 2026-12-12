import { describe, expect, it, vi } from "vitest";
import { WorkbenchApi } from "./client";

const envelope = (data: unknown, status = 200) => new Response(
  JSON.stringify({ code: 0, message: "success", data }),
  { status, headers: { "Content-Type": "application/json" } },
);

describe("WorkbenchApi", () => {
  it("test_会话请求_凭证仅位于请求头", async () => {
    const project = { projectId: "project-1", name: "作品" };
    const session = { projectId: "project-1", pageToken: "page-secret", csrfToken: "csrf-secret" };
    const fetcher = vi.fn()
      .mockResolvedValueOnce(envelope(project, 201))
      .mockResolvedValueOnce(envelope(session, 201))
      .mockResolvedValueOnce(envelope([]));
    const api = new WorkbenchApi(
      { startupToken: "startup-secret", csrfToken: "csrf-secret" },
      fetcher as unknown as typeof fetch,
    );

    await api.createProject("C:/Writing", "作品");
    await api.openSession("project-1");
    await api.listChapters("project-1");

    expect(fetcher.mock.calls.every(([url]) => !String(url).includes("secret"))).toBe(true);
    const headers = new Headers(fetcher.mock.calls[2][1].headers);
    expect(headers.get("Authorization")).toBe("Bearer startup-secret");
    expect(headers.get("X-Page-Token")).toBe("page-secret");
  });

  it("test_大纲与章卡写入_使用PATCH契约", async () => {
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(envelope({})));
    const api = new WorkbenchApi(
      { startupToken: "startup", csrfToken: "csrf" }, fetcher as unknown as typeof fetch,
    );

    await api.updateOutline("project-1", { volumes: [] });
    await api.upsertCard("project-1", "chapter-1", { goal: "目标" });

    expect(fetcher.mock.calls.map(([, init]) => init.method)).toEqual(["PATCH", "PATCH"]);
  });

  it("test_章节删除_204响应返回空值并携带条件头", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    const api = new WorkbenchApi(
      { startupToken: "startup", csrfToken: "csrf" }, fetcher as unknown as typeof fetch,
    );

    await expect(api.deleteChapter("project-1", "c-1", "a".repeat(64))).resolves.toBeUndefined();

    const [url, init] = fetcher.mock.calls[0];
    expect(String(url)).toBe("/api/v1/projects/project-1/chapters/c-1");
    expect(init.method).toBe("DELETE");
    const headers = new Headers(init.headers);
    expect(headers.get("If-Match")).toBe("a".repeat(64));
    expect(headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("test_素材更新与规则检查_区分写凭证和只读计算", async () => {
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(envelope({})));
    const api = new WorkbenchApi(
      { startupToken: "startup", csrfToken: "csrf" }, fetcher as unknown as typeof fetch,
    );

    await api.updateMaterial("project-1", "m-1", { body: "新内容" }, "a".repeat(64));
    await api.checkConsistency("project-1", "c-1");
    await api.compareVersions("project-1", "c-1", "s-1");

    const writeHeaders = new Headers(fetcher.mock.calls[0][1].headers);
    expect(writeHeaders.get("If-Match")).toBe("a".repeat(64));
    expect(writeHeaders.get("Idempotency-Key")).toBeTruthy();
    expect(writeHeaders.get("X-CSRF-Token")).toBe("csrf");
    const checkHeaders = new Headers(fetcher.mock.calls[1][1].headers);
    expect(checkHeaders.get("X-CSRF-Token")).toBeNull();
    expect(String(fetcher.mock.calls[2][0])).toContain("leftSnapshotId=s-1");
    expect(String(fetcher.mock.calls[2][0])).not.toContain("rightSnapshotId");
  });
});
