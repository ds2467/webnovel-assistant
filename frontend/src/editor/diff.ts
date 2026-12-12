import type { ProvenanceOperation, TextOperation } from "../types";

/** Normalize line endings before calculating server-side text ranges. */
export function normalizeText(value: string): string {
  return value.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
}

/** Create one minimal edit using Python-compatible Unicode code-point offsets. */
export function createTextOperation(
  previousValue: string,
  nextValue: string,
): TextOperation | null {
  const previous = Array.from(normalizeText(previousValue));
  const next = Array.from(normalizeText(nextValue));
  if (previous.join("") === next.join("")) return null;

  let prefix = 0;
  while (prefix < previous.length && prefix < next.length && previous[prefix] === next[prefix]) {
    prefix += 1;
  }
  let suffix = 0;
  while (
    suffix < previous.length - prefix &&
    suffix < next.length - prefix &&
    previous[previous.length - 1 - suffix] === next[next.length - 1 - suffix]
  ) {
    suffix += 1;
  }
  return {
    start: prefix,
    end: previous.length - suffix,
    text: next.slice(prefix, next.length - suffix).join(""),
  };
}

/** Mark the user's replacement range as human-authored provenance. */
export function toProvenanceOperation(operation: TextOperation): ProvenanceOperation {
  return {
    origin: "human",
    start: operation.start,
    end: operation.end,
    newEnd: operation.start + Array.from(normalizeText(operation.text)).length,
  };
}
