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
});
