import { expect, it, vi } from "vitest";
import type { BookAnalysisRecord, ConsistencyReport, ReviewNote } from "../types";
import {
  buildAnalysisSnapshot, buildAssistantSnapshot, buildDetachedUrl, buildReviewSnapshot,
  captureWindowBounds, hostSnapshotMessage, normalizeBounds, parseDetachedMessage, parseDetachedSpec,
  parseWindowBounds, viewSignalMessage, windowFeatures, type DetachedSpec,
} from "./detached";
import { createDetachedHost, type DetachedWindowHandle } from "./detachedHost";

const spec: DetachedSpec = {
  kind: "review", projectId: "p-1", projectName: "霜落长河",
  chapterId: "c-1", chapterTitle: "玉佩里的温度", title: "复盘与质检",
};

const note = (over: Partial<ReviewNote>): ReviewNote => ({
  id: "n-1", chapterId: "c-1", author: "编辑", quote: "「你走。」他说。", body: "对白节奏很好。",
  status: "open", createdAt: "", updatedAt: "", ...over,
});

const consistency: ConsistencyReport = {
  chapterId: "c-1", sourceHashes: {}, generatedAt: "2026-12-14T03:20:00Z", mode: "rules",
  checkedChapterCount: 3,
  readiness: { ready: true, missing: [], inputs: [] },
  issues: [{
    severity: "warning", code: "SUMMARY_STALE", message: "章摘要与当前正文哈希不一致",
    chapterId: "c-1", entityId: "s-1", quote: "玉佩",
  }],
};

const analysis: BookAnalysisRecord = {
  id: "ba-1", title: "《雪中》拆书", filename: "雪中.txt", charCount: 12000, chapterCount: 8,
  chapterTitles: [], excerpt: "开篇雪景", textHash: "t", model: "deepseek-chat", totalTokens: 3200,
  estimatedCostCny: 0.0123, createdAt: "", updatedAt: "",
  report: {
    summary: "冷冽克制的开篇。", structure: "三幕递进。", pacing: "前慢后快。", style: "短句为主。",
    characters: [{ name: "徐凤年", role: "主角", arc: "从纨绔到担当。" }],
    hooks: ["雪夜截杀"], techniques: ["以景衬人"], advice: ["控制长句比例"],
  },
};

it("test_窗口特性_记忆位置离开可视区时改为居中", () => {
  const onScreen = windowFeatures("review", { left: 40, top: 50, width: 700, height: 800 }, {
    availWidth: 1920, availHeight: 1080, availLeft: 0, availTop: 0,
  });
  expect(onScreen).toContain("left=40");
  expect(onScreen).toContain("top=50");

  // 拔掉副屏后记住的坐标落在工作区外：必须回到主屏中央而不是开到看不见的地方。
  const offScreen = windowFeatures("review", { left: 4000, top: 2600, width: 700, height: 800 }, {
    availWidth: 1920, availHeight: 1080, availLeft: 0, availTop: 0,
  });
  expect(offScreen).toContain("left=610");
  expect(offScreen).toContain("top=140");
});

it("test_拆离快照_分节条目形状非法时拒绝接收", () => {
  const invalid = hostSnapshotMessage("review", {
    kind: "review", title: "复盘", sections: [{ label: "可疑点", items: null }],
  } as unknown as Parameters<typeof hostSnapshotMessage>[1]);
  expect(parseDetachedMessage(invalid)).toBeNull();
});

it("test_拆离规格_URL往返与非法参数拒绝", () => {
  expect(parseDetachedSpec("")).toBeNull();
  expect(parseDetachedSpec("?detached=bogus&projectId=p-1")).toBeNull();
  // 复盘/AI 任务必须有作品；拆书可以没有（未打开作品时也能看报告）
  expect(parseDetachedSpec("?detached=review&projectName=x")).toBeNull();
  expect(parseDetachedSpec("?detached=analysis&projectName=拆书")).toMatchObject({ kind: "analysis", projectId: "" });

  const url = buildDetachedUrl("http://localhost:5199/preview.html?old=1#hash", spec);
  const parsedUrl = new URL(url);
  expect(parsedUrl.pathname).toBe("/preview.html");
  expect(parsedUrl.hash).toBe("");
  expect(parsedUrl.searchParams.get("old")).toBeNull();
  expect(parseDetachedSpec(parsedUrl.search)).toEqual(spec);
});

it("test_窗口bounds_校验与开窗位置特征", () => {
  expect(normalizeBounds(null)).toBeNull();
  expect(normalizeBounds({ left: 0, top: 0, width: 300, height: 200 })).toBeNull();
  expect(normalizeBounds({ left: Number.NaN, top: 0, width: 760, height: 860 })).toBeNull();
  expect(normalizeBounds({ left: 12.4, top: 20.6, width: 760.2, height: 860.9 }))
    .toEqual({ left: 12, top: 21, width: 760, height: 861 });
  expect(parseWindowBounds("not-json")).toBeNull();
  expect(parseWindowBounds(JSON.stringify({ left: 5, top: 6, width: 720, height: 640 })))
    .toEqual({ left: 5, top: 6, width: 720, height: 640 });

  // jsdom 等尺寸为 0 的环境不记录，避免覆盖已记住的位置
  expect(captureWindowBounds({ screenX: 0, screenY: 0, outerWidth: 0, outerHeight: 0 })).toBeNull();
  expect(captureWindowBounds({ screenX: 100, screenY: 80, outerWidth: 820, outerHeight: 900 }))
    .toEqual({ left: 100, top: 80, width: 820, height: 900 });

  const centered = windowFeatures("review", null, { availWidth: 1440, availHeight: 900 });
  expect(centered).toContain("width=760");
  expect(centered).toContain("height=860");
  expect(centered).toContain("left=340");
  expect(centered).toContain("top=20");
  const remembered = windowFeatures("review", { left: 50, top: 60, width: 700, height: 640 }, { availWidth: 1440, availHeight: 900 });
  expect(remembered).toContain("width=700");
  expect(remembered).toContain("height=640");
  expect(remembered).toContain("left=50");
  expect(remembered).toContain("top=60");
  // 小屏收缩到工作区内
  const small = windowFeatures("analysis", null, { availWidth: 500, availHeight: 400 });
  expect(small).toContain("width=500");
  expect(small).toContain("height=400");
  expect(small).toContain("left=0");
  expect(small).toContain("top=0");
});

it("test_拆离消息_协议校验拒绝异源与不匹配快照", () => {
  expect(parseDetachedMessage(null)).toBeNull();
  expect(parseDetachedMessage({ channel: "other", from: "view", type: "hello", kind: "review" })).toBeNull();
  expect(parseDetachedMessage({ channel: "shimo-detached", from: "view", type: "hello", kind: "nope" })).toBeNull();
  expect(parseDetachedMessage(viewSignalMessage("review", "hello"))).toMatchObject({ from: "view", type: "hello" });
  expect(parseDetachedMessage(viewSignalMessage("assistant", "refresh"))).toMatchObject({ type: "refresh" });

  const snapshot = buildAssistantSnapshot({
    projectName: "霜落长河", pending: { candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0 },
  });
  const ok = hostSnapshotMessage("assistant", snapshot);
  expect(parseDetachedMessage(ok)).toMatchObject({ from: "host", type: "snapshot", kind: "assistant" });
  // 快照自身的 kind 与消息声明的 kind 不一致时丢弃
  expect(parseDetachedMessage({ ...hostSnapshotMessage("assistant", snapshot), kind: "review" })).toBeNull();
  expect(parseDetachedMessage({ ...ok, snapshot: { kind: "assistant", title: 1, sections: [] } })).toBeNull();
});

it("test_复盘快照_批注一致性待确认", () => {
  const snapshot = buildReviewSnapshot({
    projectName: "霜落长河", chapterOrder: 3, chapterTitle: "玉佩里的温度",
    notes: [note({ id: "n-1" }), note({ id: "n-2", status: "resolved", body: "建议保留。", author: "", quote: "" })],
    pending: { candidates: 1, recovery: 0, conflicts: 0, memoryPending: 2 },
    consistency,
    now: "2026-12-14T03:30:00Z",
  });
  expect(snapshot.title).toBe("复盘与质检 · 第 3 章 玉佩里的温度");
  expect(snapshot.subtitle).toBe("霜落长河 · 1 条批注待处理");
  expect(snapshot.updatedAt).toBe("2026-12-14T03:30:00Z");
  const [notes, consist, pending] = snapshot.sections;
  expect(notes.title).toBe("本章批注（2）");
  expect(notes.items[0]).toMatchObject({ badge: "待处理", tone: "warn", title: "对白节奏很好。" });
  expect(notes.items[0].detail).toContain("原文：“「你走。」他说。”");
  expect(notes.items[1]).toMatchObject({ badge: "已解决", tone: "ok", title: "建议保留。" });
  expect(notes.items[1].detail).toBe("未署名");
  expect(consist.title).toContain("一致性检查（");
  expect(consist.items[0]).toMatchObject({ badge: "提醒", tone: "warn", title: "章摘要与当前正文哈希不一致" });
  expect(consist.items[0].detail).toContain("SUMMARY_STALE");
  expect(pending.items.map((item) => item.badge)).toEqual(["候选", "记忆"]);
  expect(pending.items[1].title).toBe("2 条记忆待确认入典");

  // 没有批注 / 没有不一致 / 没有待确认：给出如实空文案
  const clean = buildReviewSnapshot({
    projectName: "霜落长河", notes: [], pending: { candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0 },
    consistency: { ...consistency, issues: [] },
  });
  expect(clean.title).toBe("复盘与质检");
  expect(clean.sections[0].empty).toContain("本章还没有批注");
  expect(clean.sections[1].empty).toBe("规则检查没有发现一致性问题（已检查 3 章）。");
  expect(clean.sections[2].empty).toBe("没有待确认的任务。");
  // 一致性结果未读取到时如实说明
  const noConsistency = buildReviewSnapshot({
    projectName: "霜落长河", notes: [], pending: { candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0 },
    consistency: null,
  });
  expect(noConsistency.sections[1].empty).toContain("尚未读取到一致性检查结果");
});

it("test_AI任务快照_待确认事项与当前工作面", () => {
  const snapshot = buildAssistantSnapshot({
    projectName: "霜落长河", chapterOrder: 3, chapterTitle: "玉佩里的温度",
    activeWorkspace: "审查", pending: { candidates: 2, recovery: 1, conflicts: 1, memoryPending: 0 },
    now: "2026-12-14T03:30:00Z",
  });
  expect(snapshot.title).toBe("AI 任务 · 待确认事项");
  expect(snapshot.subtitle).toBe("霜落长河 · 第 3 章 玉佩里的温度");
  const [pending, workspace] = snapshot.sections;
  expect(pending.title).toBe("待确认任务（3 项）");
  expect(pending.items.map((item) => item.badge)).toEqual(["候选", "待恢复", "冲突"]);
  expect(pending.items[0].title).toBe("2 份候选稿待采纳或放弃");
  expect(workspace.items[0]).toMatchObject({ badge: "打开中", title: "助手 · 审查" });

  const idle = buildAssistantSnapshot({
    projectName: "霜落长河", pending: { candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0 },
  });
  expect(idle.sections[0].empty).toContain("当前没有待确认的 AI 任务");
  expect(idle.sections[1].items[0]).toMatchObject({ badge: "未打开", title: "右栏助手未打开" });
});

it("test_拆书报告快照_全文与空报告", () => {
  const snapshot = buildAnalysisSnapshot(analysis, { subtitle: "霜落长河 · 拆书", now: "2026-12-14T03:30:00Z" });
  expect(snapshot.title).toBe("拆书报告 · 《雪中》拆书");
  const titles = snapshot.sections.map((section) => section.title);
  expect(titles).toContain("概览");
  expect(titles).toContain("总评");
  expect(titles).toContain("结构布局");
  expect(titles).toContain("节奏与爽点");
  expect(titles).toContain("文风特征");
  expect(titles).toContain("关键人物（1）");
  expect(titles).toContain("钩子 / 爽点（1）");
  expect(titles).toContain("可借鉴技巧（1）");
  expect(titles).toContain("写作建议（1）");
  const overview = snapshot.sections[0].items;
  expect(overview.find((item) => item.id === "overview:size")?.title).toBe("12,000 字 · 8 章");
  expect(snapshot.sections.find((s) => s.id === "summary")?.items[0].title).toBe("冷冽克制的开篇。");
  expect(snapshot.sections.find((s) => s.id === "characters")?.items[0])
    .toMatchObject({ badge: "主角", title: "徐凤年", detail: "从纨绔到担当。" });

  const emptyReport = buildAnalysisSnapshot({ ...analysis, report: null });
  expect(emptyReport.sections.find((s) => s.id === "report")?.empty).toContain("还没有生成拆书报告");
  const noRecord = buildAnalysisSnapshot(null);
  expect(noRecord.title).toBe("拆书报告");
  expect(noRecord.sections[0].empty).toContain("没有选中的拆书记录");
});

it("test_拆离宿主_开窗复用推送与来源校验", () => {
  const postMessage = vi.fn();
  const focus = vi.fn();
  const handle: DetachedWindowHandle = { closed: false, postMessage, focus };
  const openWindow = vi.fn().mockReturnValue(handle);
  const host = createDetachedHost({
    openWindow, baseHref: () => "http://localhost:5199/preview.html", origin: () => "http://localhost:5199",
    readBounds: () => ({ left: 40, top: 50, width: 700, height: 800 }), screen: () => undefined,
  });
  const snapshot = buildReviewSnapshot({
    projectName: "霜落长河", notes: [note({})], pending: { candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0 },
    consistency: null,
  });

  expect(host.open(spec, snapshot)).toEqual({ ok: true, reused: false });
  expect(openWindow).toHaveBeenCalledTimes(1);
  const [url, name, features] = openWindow.mock.calls[0];
  expect(new URL(url).searchParams.get("detached")).toBe("review");
  expect(name).toBe("shimo-detached-review");
  expect(features).toContain("width=700");
  expect(features).toContain("left=40");
  expect(host.isOpen("review")).toBe(true);

  // 子窗口 hello：把当前快照回推给这个窗口
  const hello = { origin: "http://localhost:5199", source: handle, data: viewSignalMessage("review", "hello") };
  expect(host.handleMessage(hello)).toEqual({ kind: "review", type: "hello" });
  expect(postMessage).toHaveBeenCalledTimes(1);
  const [message, target] = postMessage.mock.calls[0];
  expect(target).toBe("http://localhost:5199");
  expect(message).toMatchObject({ channel: "shimo-detached", from: "host", type: "snapshot", kind: "review" });
  expect(message.snapshot.sections[0].items[0].title).toBe("对白节奏很好。");

  // 异源 / 非本窗口来源 / 无效消息一律忽略
  expect(host.handleMessage({ ...hello, origin: "https://evil.example" })).toBeNull();
  expect(host.handleMessage({ ...hello, source: {} })).toBeNull();
  expect(host.handleMessage({ ...hello, data: { channel: "shimo-detached", from: "host" } })).toBeNull();
  expect(postMessage).toHaveBeenCalledTimes(1);

  // 已打开时再次点击：聚焦原窗口并回推最新快照，不新开窗
  const updated = { ...snapshot, subtitle: "更新后" };
  expect(host.open(spec, updated)).toEqual({ ok: true, reused: true });
  expect(openWindow).toHaveBeenCalledTimes(1);
  expect(focus).toHaveBeenCalledTimes(1);

  // 数据变化时 publish 推送给打开着的窗口
  host.publish({ ...updated, subtitle: "再次更新" });
  expect(postMessage).toHaveBeenCalledTimes(3);
  expect(postMessage.mock.calls.at(-1)?.[0].snapshot.subtitle).toBe("再次更新");

  // 子窗口关闭后再点：重新开窗
  handle.closed = true;
  expect(host.isOpen("review")).toBe(false);
  expect(host.open(spec, snapshot)).toEqual({ ok: true, reused: false });
  expect(openWindow).toHaveBeenCalledTimes(2);

  // 浏览器拦截弹窗：如实返回 blocked
  const blockedHost = createDetachedHost({
    openWindow: () => null, baseHref: () => "http://localhost:5199/preview.html",
    origin: () => "http://localhost:5199", readBounds: () => null, screen: () => undefined,
  });
  expect(blockedHost.open(spec, snapshot)).toEqual({ ok: false, blocked: true });
  expect(blockedHost.isOpen("review")).toBe(false);
});
