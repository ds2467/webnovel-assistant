/**
 * Product scope switch for the current release line.
 *
 * 1.0 ships only the minimal writing loop: project, chapter, editing/saving,
 * crash recovery, and Markdown export. Extended modules are already implemented
 * and frozen on the backend; this flag only controls whether their entries are
 * rendered in the workbench shell. Flip it in a later iteration to re-expose
 * them without touching module code.
 */
export const EXTENDED_ENTRIES_ENABLED = false;
