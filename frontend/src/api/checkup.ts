import type { CheckupReport } from "../types";
import type { ApiRuntime } from "./core";

export const checkupMethods = {
  /** B4: advisory one-click checkup for a saved chapter; read-only, never blocks saving. */
  runCheckup(this: ApiRuntime, projectId: string, chapterId: string): Promise<CheckupReport> {
    return this.request(`/api/v1/projects/${projectId}/checkups`, {
      method: "POST", body: JSON.stringify({ chapterId }),
    });
  },
};
