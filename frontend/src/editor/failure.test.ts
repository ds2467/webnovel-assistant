import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { classifyFailure, isRecoveryInvalid } from "./failure";

describe("classifyFailure", () => {
  it("409 PROJECT_READ_ONLY is not a version conflict", () => {
    const info = classifyFailure(new ApiError("read only", "PROJECT_READ_ONLY", 409));
    expect(info.kind).toBe("readonly");
    expect(info.message).toContain("只读");
  });

  it("fine-grained RECOVERY_* codes route to the disposal workflow", () => {
    for (const code of [
      "RECOVERY_INVALID", "RECOVERY_LOG_INVALID", "RECOVERY_CHAIN_BROKEN",
      "RECOVERY_CHECKSUM_MISMATCH", "RECOVERY_BASE_HASH_MISMATCH",
      "RECOVERY_RESULT_HASH_MISMATCH", "RECOVERY_NO_CANDIDATE",
    ]) {
      const info = classifyFailure(new ApiError("bad", code, 409));
      expect(info.kind).toBe("recovery-invalid");
      expect(isRecoveryInvalid(info.kind)).toBe(true);
    }
  });

  it("STALE_FILE and generic 409 stay conflicts", () => {
    expect(classifyFailure(new ApiError("stale", "STALE_FILE", 409)).kind).toBe("conflict");
    expect(classifyFailure(new ApiError("other", "SOMETHING", 409)).kind).toBe("conflict");
  });

  it("network failures are offline", () => {
    expect(classifyFailure(new TypeError("Failed to fetch")).kind).toBe("offline");
  });

  it("unknown errors are generic", () => {
    expect(classifyFailure(new Error("boom")).kind).toBe("error");
  });
});
