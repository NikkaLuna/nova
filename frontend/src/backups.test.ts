import { describe, expect, it } from "vitest";
import { backupReason, oneDriveSummary, type OneDriveState } from "./backups";

describe("backup labels", () => {
  it("describes why each backup exists", () => {
    expect(backupReason("manual")).toBe("Manual backup");
    expect(backupReason("pre-restore")).toBe("Before a restore");
    expect(backupReason("pre-migration-v1")).toBe("Before upgrading from version 1");
    expect(backupReason("phase-one")).toBe("phase one");
  });
});

describe("OneDrive copy status", () => {
  const state = (changes: Partial<OneDriveState>): OneDriveState => ({
    settings: { enabled: true, account: "", folder: "Nova Backups" }, account: "nova@example.com", app_registration: true,
    destination: "OneDrive", copies: 0, pending: 0, authentication: { status: "cached", error: null, dependencies: true },
    status: {}, ...changes,
  });
  it("reports only recorded results", () => {
    expect(oneDriveSummary(state({ settings: { enabled: false, account: "", folder: "Nova Backups" } }))).toBe("Off. Backups stay only on this computer.");
    expect(oneDriveSummary(state({}))).toBe("On. No copy has reached OneDrive yet.");
    expect(oneDriveSummary(state({ status: { error: "OneDrive is unreachable." } }))).toBe("Last attempt failed: OneDrive is unreachable.");
    expect(oneDriveSummary(state({ copies: 2, pending: 1, status: { last_success_at: "2026-12-23T16:00:00+00:00" } })))
      .toBe("Verified on OneDrive · 2 copies. 1 backup waiting to copy.");
  });
});
