export interface UpdateStatus {
  currentVersion: string;
  currentBuild: number;
  versionLabel: string;
  buildCommit?: string;
  buildTime?: string;
  canInstall: boolean;
  status: "update_available" | "up_to_date" | "no_release";
  available: boolean;
  latestTag: string | null;
  latestVersion: string | null;
  latestBuild: number | null;
  notes: string;
  publishedAt: string | null;
  assetSize: number;
  releaseUrl: string;
  message: string;
}

export interface UpdateDownloadResult {
  ready: boolean;
  fileName: string;
  size: number;
  versionLabel: string;
  message: string;
}

export interface UpdateApplyResult {
  started: boolean;
  versionLabel: string;
  logPath: string;
  message: string;
}