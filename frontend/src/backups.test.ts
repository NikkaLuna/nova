import { describe, expect, it } from "vitest";
import { backupReason } from "./backups";

describe("backup labels", () => {
  it("describes why each backup exists", () => {
    expect(backupReason("manual")).toBe("Manual backup");
    expect(backupReason("pre-restore")).toBe("Before a restore");
    expect(backupReason("pre-migration-v1")).toBe("Before upgrading from version 1");
    expect(backupReason("phase-one")).toBe("phase one");
  });
});
