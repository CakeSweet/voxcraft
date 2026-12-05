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

export function shouldAutoDownloadOnCheck() {
    // O atualizador apenas avisa quando há uma nova versão; o download só inicia após ação explícita do usuário.
    return false;
}

export function resolveUpdateAction({ hasUpdate = false, isDownloaded = false } = {}) {
    if (!hasUpdate) return "check";
    return isDownloaded ? "install" : "download";
}

export function formatDownloadProgressText(downloaded, contentLength) {
    const percent = computeProgressPercent(downloaded, contentLength);
    const suffix = percent === null ? "" : ` (${percent}%)`;
    return `Baixando a atualização${suffix}…`;
}
