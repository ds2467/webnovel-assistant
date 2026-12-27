import { describe, expect, it, vi } from "vitest";
import { applyUpdate, checkForUpdate, downloadUpdate } from "./update";

const bootstrap = { startupToken: "startup-secret", csrfToken: "csrf-secret" };
const envelope = (data: unknown, status = 200) => new Response(
  JSON.stringify({ code: status >= 400 ? "ERR" : 0, message: status >= 400 ? "失败" : "success", data }),
  { status, headers: { "Content-Type": "application/json" } },
);

describe("update api", () => {
  it("test_更新接口_携带启动凭证与写请求CSRF", async () => {
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(envelope({ ok: true })));
    await checkForUpdate(bootstrap, false, fetcher as unknown as typeof fetch);
    await checkForUpdate(bootstrap, true, fetcher as unknown as typeof fetch);
    await downloadUpdate(bootstrap, fetcher as unknown as typeof fetch);
    await applyUpdate(bootstrap, fetcher as unknown as typeof fetch);

    expect(fetcher.mock.calls.map(([url]) => String(url))).toEqual([
      "/api/update/check",
      "/api/update/check?refresh=true",
      "/api/update/download",
      "/api/update/apply",
    ]);
    for (const [, init] of fetcher.mock.calls) {
      expect(new Headers(init.headers).get("Authorization")).toBe("Bearer startup-secret");
    }
    expect(new Headers(fetcher.mock.calls[0][1].headers).get("X-CSRF-Token")).toBeNull();
    expect(new Headers(fetcher.mock.calls[2][1].headers).get("X-CSRF-Token")).toBe("csrf-secret");
    expect(new Headers(fetcher.mock.calls[3][1].headers).get("X-CSRF-Token")).toBe("csrf-secret");
  });

  it("test_更新失败_抛出带服务端消息的错误", async () => {
    const fetcher = vi.fn().mockResolvedValue(envelope(null, 502));
    await expect(
      downloadUpdate(bootstrap, fetcher as unknown as typeof fetch),
    ).rejects.toMatchObject({ message: "失败", code: "ERR", status: 502 });
  });
});