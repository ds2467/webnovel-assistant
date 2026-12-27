import { describe, expect, it, vi } from "vitest";
import { EditQueue } from "./EditQueue";
import type { EditBatch, RecoveryReceipt } from "../types";

const batch: EditBatch = {
  baseFileHash: "a".repeat(64),
  editorRevision: 0,
  textOps: [{ start: 0, end: 0, text: "字" }],
  provenanceOps: [{ origin: "human", start: 0, end: 0, newEnd: 1 }],
};

function receipt(editorRevision: number): RecoveryReceipt {
  return {
    seq: editorRevision + 1,
    requestHash: "request",
    resultSeq: editorRevision + 1,
    checksum: "checksum",
    editorRevision,
  };
}

describe("EditQueue", () => {
  it("test_连续编辑_请求严格串行", async () => {
    let active = 0;
    let maximum = 0;
    const send = vi.fn(async (job: { batch: EditBatch }) => {
      active += 1;
      maximum = Math.max(maximum, active);
      await new Promise((resolve) => setTimeout(resolve, 5));
      active -= 1;
      return receipt(job.batch.editorRevision);
    });
    const queue = new EditQueue({ send, onError: vi.fn() });

    queue.enqueue({ idempotencyKey: "one", batch });
    queue.enqueue({ idempotencyKey: "two", batch: { ...batch, editorRevision: 1 } });
    await queue.whenIdle();

    expect(maximum).toBe(1);
    expect(send).toHaveBeenCalledTimes(2);
  });

  it("test_断网重试_复用原幂等键", async () => {
    const send = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(receipt(0));
    const queue = new EditQueue({ send, onError: vi.fn() });
    queue.enqueue({ idempotencyKey: "stable-key", batch });
    await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(1));

    queue.retry();
    await queue.whenIdle();

    expect(send.mock.calls[0][0].idempotencyKey).toBe("stable-key");
    expect(send.mock.calls[1][0].idempotencyKey).toBe("stable-key");
  });

  it("test_队列销毁_未确认编辑的等待者收到失败", async () => {
    let resolveSend!: (value: RecoveryReceipt) => void;
    const send = vi.fn(() => new Promise<RecoveryReceipt>((resolve) => { resolveSend = resolve; }));
    const queue = new EditQueue({ send, onError: vi.fn() });
    queue.enqueue({ idempotencyKey: "pending", batch });
    await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(1));
    const idle = queue.whenIdle();

    queue.dispose();

    await expect(idle).rejects.toThrow("Editor queue is closed");
    await expect(queue.whenIdle()).rejects.toThrow("Editor queue is closed");
    resolveSend(receipt(0));
  });
});
