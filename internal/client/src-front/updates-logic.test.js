import test from "node:test";
import assert from "node:assert/strict";
import {
    computeProgressPercent,
    formatDownloadProgressText,
    isRpmTarget,
    resolveUpdateAction,
    shouldAutoDownloadOnCheck,
} from "./updates-logic.js";

test("isRpmTarget identifies Fedora/RPM updater targets", () => {
    assert.equal(isRpmTarget("linux-x86_64-rpm"), true);
    assert.equal(isRpmTarget(" linux-aarch64-rpm "), true);
    assert.equal(isRpmTarget("linux-x86_64-deb"), false);
    assert.equal(isRpmTarget("windows-x86_64"), false);
    assert.equal(isRpmTarget(null), false);
});

test("computeProgressPercent handles missing, partial, and overflowing sizes", () => {
    assert.equal(computeProgressPercent(1024, 0), null);
    assert.equal(computeProgressPercent(1024, undefined), null);
    assert.equal(computeProgressPercent(250, 1000), 25);
    assert.equal(computeProgressPercent(1500, 1000), 100);
    assert.equal(computeProgressPercent(-10, 1000), 0);
});

test("formatDownloadProgressText formats percentage when content length is known", () => {
    assert.equal(formatDownloadProgressText(500, 1000), "Baixando a atualização (50%)…");
    assert.equal(formatDownloadProgressText(500, 0), "Baixando a atualização…");
});

test("shouldAutoDownloadOnCheck never auto-downloads without explicit user action", () => {
    assert.equal(
        shouldAutoDownloadOnCheck({ auto: true, hasUpdate: true, isDownloaded: false }),
        false,
    );
    assert.equal(
        shouldAutoDownloadOnCheck({ auto: true, hasUpdate: true, isDownloaded: true }),
        false,
    );
    assert.equal(
        shouldAutoDownloadOnCheck({ auto: false, hasUpdate: true, isDownloaded: false }),
        false,
    );
    assert.equal(
        shouldAutoDownloadOnCheck({ auto: true, hasUpdate: false, isDownloaded: false }),
        false,
    );
});

test("resolveUpdateAction follows explicit check -> download -> install lifecycle", () => {
    assert.equal(resolveUpdateAction({ hasUpdate: false, isDownloaded: false }), "check");
    assert.equal(resolveUpdateAction({ hasUpdate: true, isDownloaded: false }), "download");
    assert.equal(resolveUpdateAction({ hasUpdate: true, isDownloaded: true }), "install");
});
