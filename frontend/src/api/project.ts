import type {
  ProjectMetadataInput,
  ChapterRecord,
  VolumeInfo,
  WritingStats,
  Project,
  ProjectSummary,
  SessionInfo,
  ProjectOverview,
} from "../types";
import type { ApiRuntime } from "./core";

export const projectMethods = {
  listProjects(this: ApiRuntime): Promise<ProjectSummary[]> {
    return this.request("/api/v1/projects");
  },

  async createProject(this: ApiRuntime, root: string, name: string): Promise<Project> {
    return this.request("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify({ root, name, platform: "无" }),
    }, true);
  },

  getProjectOverview(this: ApiRuntime, projectId: string): Promise<ProjectOverview> {
    return this.request(`/api/v1/projects/${projectId}/overview`);
  },

  getWritingStats(this: ApiRuntime, projectId: string): Promise<WritingStats> {
    return this.request(`/api/v1/projects/${projectId}/stats`);
  },

  listVolumes(this: ApiRuntime, projectId: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes`);
  },

  addVolume(this: ApiRuntime, projectId: string, name: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes`, {
      method: "POST",
      body: JSON.stringify({ name }),
    }, true);
  },

  renameVolume(this: ApiRuntime, projectId: string, volume: string, name: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }, true);
  },

  deleteVolume(this: ApiRuntime, projectId: string, volume: string): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/${encodeURIComponent(volume)}`, {
      method: "DELETE",
    }, true);
  },

  reorderVolumes(this: ApiRuntime, projectId: string, names: string[]): Promise<VolumeInfo[]> {
    return this.request(`/api/v1/projects/${projectId}/volumes/order`, {
      method: "PUT",
      body: JSON.stringify({ names }),
    }, true);
  },

  moveChapter(this: ApiRuntime, projectId: string, chapterId: string, volume: string, position: number): Promise<ChapterRecord> {
    return this.request(`/api/v1/projects/${projectId}/chapters/${chapterId}/moves`, {
      method: "POST",
      body: JSON.stringify({ volume, position }),
    }, true);
  },

  renameProject(this: ApiRuntime, projectId: string, name: string): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }, true);
  },

  updateProjectMetadata(this: ApiRuntime, projectId: string, payload: ProjectMetadataInput): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }, true);
  },

  updateShelfState(this: ApiRuntime,
    projectId: string,
    payload: { pinned?: boolean; archived?: boolean },
  ): Promise<ProjectSummary> {
    return this.request(`/api/v1/projects/${projectId}/shelf`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  },

  deleteProject(this: ApiRuntime,
    projectId: string,
    payload: { confirmation: string; deleteFiles: boolean; confirmName: string },
  ): Promise<void> {
    return this.request(`/api/v1/projects/${projectId}`, {
      method: "DELETE",
      body: JSON.stringify(payload),
    }, true);
  },

  async openSession(this: ApiRuntime, projectId: string): Promise<SessionInfo> {
    const session = await this.request<SessionInfo>(`/api/v1/projects/${projectId}/sessions`, {
      method: "POST",
    }, true);
    this.session = session;
    return session;
  },
};
