import type { EditBatch, RecoveryReceipt } from "../types";

export interface EditJob {
  idempotencyKey: string;
  batch: EditBatch;
}

interface EditQueueOptions {
  send: (job: EditJob) => Promise<RecoveryReceipt>;
  onAck?: (receipt: RecoveryReceipt) => void;
  onError: (error: unknown) => void;
}

interface IdleWaiter {
  resolve: () => void;
  reject: (error: unknown) => void;
}

/** Serialize durable edits and pause all writes after the first failure. */
export class EditQueue {
  private jobs: EditJob[] = [];
  private waiters: IdleWaiter[] = [];
  private running = false;
  private paused = false;
  private disposed = false;
  private failure: unknown = null;

  constructor(private readonly options: EditQueueOptions) {}

  get pendingCount(): number {
    return this.jobs.length;
  }

  /** Add an edit without changing its stable idempotency key. */
  enqueue(job: EditJob): void {
    if (this.disposed) throw new Error("Editor queue is closed");
    this.jobs.push(job);
    void this.pump();
  }

  /** Retry the unacknowledged head job, preserving its request identity. */
  retry(): void {
    if (this.disposed || this.running || !this.paused) return;
    this.paused = false;
    this.failure = null;
    void this.pump();
  }

  /** Resolve only after every queued edit has a durable receipt. */
  whenIdle(): Promise<void> {
    if (this.disposed) return Promise.reject(new Error("Editor queue is closed"));
    if (!this.jobs.length && !this.running) return Promise.resolve();
    if (this.paused) return Promise.reject(this.failure);
    return new Promise((resolve, reject) => this.waiters.push({ resolve, reject }));
  }

  /** Stop future sends when the editor is replaced. */
  dispose(): void {
    this.disposed = true;
    this.jobs = [];
    this.rejectWaiters(new Error("Editor queue is closed"));
  }

  private async pump(): Promise<void> {
    if (this.running || this.paused || this.disposed || !this.jobs.length) return;
    this.running = true;
    try {
      while (this.jobs.length && !this.paused && !this.disposed) {
        const job = this.jobs[0];
        try {
          const receipt = await this.options.send(job);
          this.jobs.shift();
          if (!this.disposed) this.options.onAck?.(receipt);
        } catch (error) {
          this.pause(error);
        }
      }
    } finally {
      this.running = false;
      if (!this.disposed && !this.jobs.length) this.resolveWaiters();
    }
  }

  private pause(error: unknown): void {
    this.paused = true;
    this.failure = error;
    this.options.onError(error);
    this.rejectWaiters(error);
  }

  private rejectWaiters(error: unknown): void {
    const waiters = this.waiters.splice(0);
    waiters.forEach((waiter) => waiter.reject(error));
  }

  private resolveWaiters(): void {
    const waiters = this.waiters.splice(0);
    waiters.forEach((waiter) => waiter.resolve());
  }
}
