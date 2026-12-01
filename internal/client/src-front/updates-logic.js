export function isRpmTarget(target) {
    return typeof target === "string" && target.trim().endsWith("-rpm");
}

export function computeProgressPercent(downloaded, contentLength) {
    if (typeof contentLength !== "number" || !Number.isFinite(contentLength) || contentLength <= 0) {
        return null;
    }
    const safeDownloaded = typeof downloaded === "number" && Number.isFinite(downloaded)
        ? Math.max(0, downloaded)
        : 0;
    return Math.max(0, Math.min(100, Math.floor((safeDownloaded / contentLength) * 100)));
}

export function shouldAutoDownloadOnCheck({ auto, hasUpdate, isDownloaded }) {
    return Boolean(auto && hasUpdate && !isDownloaded);
}

export function formatDownloadProgressText(downloaded, contentLength) {
    const percent = computeProgressPercent(downloaded, contentLength);
    const suffix = percent === null ? "" : ` (${percent}%)`;
    return `Baixando a atualização${suffix}…`;
}
