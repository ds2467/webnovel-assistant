import { ApiClientCore, type StripThis } from "./core";
export { ApiError } from "./core";
import { projectMethods } from "./project";
import { chapterMethods } from "./chapter";
import { backupMethods } from "./backup";
import { settingsMethods } from "./settings";
import { materialsMethods } from "./materials";
import { styleMethods } from "./style";
import { aiMethods } from "./ai";
import { creativeMethods } from "./creative";
import { libraryMethods } from "./library";
import { memoryMethods } from "./memory";
import { syncMethods } from "./sync";
import { checkupMethods } from "./checkup";

/**
 * Workbench client facade. Domain groups live in sibling modules and are
 * merged onto the prototype so every existing `api.method(...)` call keeps
 * its exact signature.
 */
export interface WorkbenchApi
  extends StripThis<typeof projectMethods>, StripThis<typeof chapterMethods>, StripThis<typeof backupMethods>, StripThis<typeof settingsMethods>, StripThis<typeof materialsMethods>, StripThis<typeof styleMethods>, StripThis<typeof aiMethods>, StripThis<typeof creativeMethods>, StripThis<typeof libraryMethods>, StripThis<typeof memoryMethods>, StripThis<typeof syncMethods>, StripThis<typeof checkupMethods> {}

export class WorkbenchApi extends ApiClientCore {}

Object.assign(
  WorkbenchApi.prototype,
  projectMethods,
  chapterMethods,
  backupMethods,
  settingsMethods,
  materialsMethods,
  styleMethods,
  aiMethods,
  creativeMethods,
  libraryMethods,
  memoryMethods,
  syncMethods,
  checkupMethods,
);
