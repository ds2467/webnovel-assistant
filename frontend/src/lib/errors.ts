/**
 * Extract a human-readable message from an unknown thrown value.
 * Falls back to `fallback` when the value carries no message.
 */
export function messageOf(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}
