/**
 * Single source of truth for optional workbench entries.
 * 1.1 exposes data-safety workflows while the other extended modules stay frozen.
 */
export const RELEASE_SCOPE = {
  bible: false,
  outline: false,
  tools: false,
  snapshots: true,
  backups: true,
} as const;
