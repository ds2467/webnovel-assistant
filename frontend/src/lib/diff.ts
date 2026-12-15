/**
 * Line-level diff for previewing candidate text against the current chapter.
 * Deliberately small: no dependencies, bounded memory, and stable output for tests.
 */

export type LineDiffOp = "equal" | "insert" | "delete";

export interface LineDiffRow {
  op: LineDiffOp;
  text: string;
}

const MAX_CELLS = 4_000_000;

function splitLines(text: string): string[] {
  const normalized = text.replace(/\r\n?/g, "\n");
  return normalized.length === 0 ? [] : normalized.split("\n");
}

/** Compute a longest-common-subsequence line diff from `before` to `after`. */
export function diffLines(before: string, after: string): LineDiffRow[] {
  const left = splitLines(before);
  const right = splitLines(after);
  if (left.length * right.length > MAX_CELLS) {
    return [
      ...left.map((text) => ({ op: "delete" as const, text })),
      ...right.map((text) => ({ op: "insert" as const, text })),
    ];
  }
  const rows: LineDiffRow[] = [];
  const width = right.length + 1;
  const table = new Uint32Array((left.length + 1) * width);
  for (let i = left.length - 1; i >= 0; i -= 1) {
    for (let j = right.length - 1; j >= 0; j -= 1) {
      table[i * width + j] = left[i] === right[j]
        ? table[(i + 1) * width + j + 1] + 1
        : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
    }
  }
  let i = 0;
  let j = 0;
  while (i < left.length && j < right.length) {
    if (left[i] === right[j]) {
      rows.push({ op: "equal", text: left[i] });
      i += 1;
      j += 1;
    } else if (table[(i + 1) * width + j] >= table[i * width + j + 1]) {
      rows.push({ op: "delete", text: left[i] });
      i += 1;
    } else {
      rows.push({ op: "insert", text: right[j] });
      j += 1;
    }
  }
  while (i < left.length) {
    rows.push({ op: "delete", text: left[i] });
    i += 1;
  }
  while (j < right.length) {
    rows.push({ op: "insert", text: right[j] });
    j += 1;
  }
  return rows;
}

/** Mirror the backend append rule: blank chapters take the candidate as-is. */
export function appendCandidateBody(currentBody: string, candidateText: string): string {
  const body = currentBody.replace(/\r\n?/g, "\n");
  const text = candidateText.replace(/\r\n?/g, "\n").trim();
  if (!body.trim()) return text;
  return `${body}\n\n${text}`;
}

/** Summarize how many lines changed, used for compact diff captions. */
export function diffSummary(rows: LineDiffRow[]): { added: number; removed: number } {
  return rows.reduce(
    (total, row) => {
      if (row.op === "insert") total.added += 1;
      else if (row.op === "delete") total.removed += 1;
      return total;
    },
    { added: 0, removed: 0 },
  );
}
