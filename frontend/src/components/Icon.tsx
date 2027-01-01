import type { ReactNode, SVGProps } from "react";

export type IconName =
  | "book" | "folder" | "plus" | "panel" | "save" | "chevron"
  | "snapshot" | "recovery" | "export" | "backup" | "check"
  | "alert" | "retry" | "close" | "shield" | "edit" | "trash"
  | "minimize" | "maximize" | "restore"
  | "bulb" | "spark" | "cards" | "upload" | "more" | "analysis"
  | "undo" | "redo" | "copy" | "paste" | "selectAll" | "search" | "format" | "user" | "speaker"
  | "highlight" | "typewriter" | "markdown" | "paragraphFocus" | "wordHud" | "popout" | "settings";

const paths: Record<IconName, ReactNode> = {
  book: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H11v16H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H13v16h4.5a2.5 2.5 0 0 1 2.5 2.5z"/></>,
  folder: <path d="M3 7.5V6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  panel: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/></>,
  save: <><path d="M5 3h12l4 4v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v6h9V3M8 21v-7h8v7"/></>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  snapshot: <><circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/></>,
  recovery: <><path d="M4 10a8 8 0 1 1 2 7"/><path d="M4 4v6h6"/></>,
  export: <><path d="M14 3h5a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-5"/><path d="M12 3H5a2 2 0 0 0-2 2v5M12 7l-4 4 4 4M8 11h10"/></>,
  backup: <><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  alert: <><path d="M12 3 2.8 20h18.4z"/><path d="M12 9v5M12 17h.01"/></>,
  retry: <><path d="M20 11a8 8 0 1 0-2 6"/><path d="M20 5v6h-6"/></>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  minimize: <path d="M5 12h14"/>,
  maximize: <rect x="5" y="5" width="14" height="14" rx="1.5"/>,
  restore: <><path d="M9 5H5v4"/><path d="M15 5h4v4"/><path d="M5 15v4h4"/><path d="M19 15v4h-4"/></>,
  shield: <><path d="M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/></>,
  edit: <><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></>,
  trash: <><path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="m6 7 1 13h10l1-13"/></>,
  bulb: <><path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1.1 2h5c.1-.8.5-1.5 1.1-2A6 6 0 0 0 12 3z"/></>,
  spark: <><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></>,
  cards: <><rect x="4" y="6" width="13" height="14" rx="2"/><path d="M8 6V4h10a2 2 0 0 1 2 2v12h-2"/><path d="M8 11h5M8 15h5"/></>,
  upload: <><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></>,
  more: <><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></>,
  analysis: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/><path d="M8 9h5M8 12h3.5"/></>,
  undo: <><path d="M9 5 4 10l5 5"/><path d="M4 10h10a6 6 0 0 1 6 6v2"/></>,
  redo: <><path d="m15 5 5 5-5 5"/><path d="M20 10H10a6 6 0 0 0-6 6v2"/></>,
  copy: <><rect x="8" y="8" width="11" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h2"/></>,
  paste: <><rect x="5" y="5" width="14" height="16" rx="2"/><path d="M9 5V3h6v2M9 11h6M9 15h4"/></>,
  selectAll: <><rect x="4" y="4" width="16" height="16" rx="2" strokeDasharray="3 2.5"/><circle cx="12" cy="12" r="2.2" fill="currentColor" stroke="none"/></>,
  search: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/></>,
  format: <><path d="M4 6h16M4 12h10M4 18h12"/><path d="m18 13 .9 2.1L21 16l-2.1.9L18 19l-.9-2.1L15 16l2.1-.9z"/></>,
  user: <><circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/></>,
  speaker: <><path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11"/></>,
  highlight: <><path d="M9.5 14.5 4 20l5.5-1 8.5-8.5-4-4z"/><path d="m13.5 4.5 2-2 4 4-2 2"/><path d="M4 20h6"/></>,
  typewriter: <><rect x="4" y="4" width="16" height="11" rx="2"/><path d="M7.5 8h9M7.5 11.5h5"/><path d="M8 19h8"/></>,
  markdown: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15V9l2.5 3L12 9v6M15 9v6M13.5 13l1.5 2 1.5-2"/></>,
  paragraphFocus: <><path d="M4 8V5a1 1 0 0 1 1-1h3M20 8V5a1 1 0 0 0-1-1h-3M4 16v3a1 1 0 0 0 1 1h3M20 16v3a1 1 0 0 1-1 1h-3"/><path d="M8 12h8"/></>,
  wordHud: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10h6M7 14h4M16 10v4M14.5 12.5 16 14l1.5-1.5"/></>,
  popout: <><path d="M13 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-7"/><path d="M14 4h6v6M20 4l-8 8"/></>,
  settings: <><path d="M4 7h9M18 7h2M4 17h3M12 17h8"/><circle cx="15.5" cy="7" r="2.2"/><circle cx="9.5" cy="17" r="2.2"/></>,
};

/** Render one consistent manuscript-line icon without an external UI library. */
export function Icon({ name, ...props }: { name: IconName } & SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.55"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
      {paths[name]}
    </svg>
  );
}
